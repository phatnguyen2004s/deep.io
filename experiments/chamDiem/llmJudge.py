import json
import os
import re
import time
from pathlib import Path

from deepio.query.orchestrator import Orchestrator
from deepio.query.retrieve.rerank import rerankText

store = os.environ["DEEPIO_STORE"]
base = Path(__file__).resolve().parents[2] / "data" / "bench" / "chamDiem"
data = json.loads((base / f"{store}.json").read_text(encoding="utf-8"))
orc = Orchestrator()
llm, rr = orc.llm, orc.reranker
HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
VI = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "verdict": {"type": "string", "enum": ["traLoi", "motPhan", "khong"]}}, "required": ["i", "verdict"]}}},
    "required": ["items"]}
JUDGE = """Bạn chấm xem từng đoạn tài liệu có chứa thông tin trả lời câu hỏi hay không.
Câu hỏi: {q}

{passages}

Với mỗi đoạn [i], chọn một nhãn:
- traLoi: đoạn chứa đúng thông tin cần để trả lời (đúng đối tượng, đúng kỳ báo cáo, đúng số hiệu, đúng mã).
- motPhan: đoạn chỉ chứa một phần thông tin cần.
- khong: đoạn không chứa thông tin cần, hoặc nói về đối tượng, kỳ, số hiệu hay mã khác với câu hỏi.
Chỉ trả JSON."""
TRANSLATE = "Dịch câu hỏi sau sang tiếng Anh, giữ nguyên mã, số và tên riêng. Chỉ in câu đã dịch.\n\n{q}"


def english(text: str) -> bool:
    letters = sum(ch.isalpha() for ch in text)
    return letters > 40 and len(VI.findall(text)) / letters < 0.01


out = []
t0 = time.time()
for k, rec in enumerate(data["rows"]):
    pool = rec["pool"]
    top = sorted(range(len(pool)), key=lambda i: -pool[i]["s"]["base"])[:8]
    chunks = orc.store.getChunks([pool[i]["chunkId"] for i in top])
    ps = []
    for n, i in enumerate(top):
        ch = chunks.get(pool[i]["chunkId"])
        ql = rec["question"].lower()
        body = HEX.sub(lambda m, ql=ql: m.group(0) if m.group(0).lower() in ql else m.group(0)[:10] + "…", ch.displayText if ch else "")
        ps.append(f"[{n + 1}] {pool[i]['file']}\n{re.sub(chr(10) + '+', chr(10), body)[:900]}")
    t1 = time.time()
    resp = llm.chat([{"role": "user", "content": JUDGE.format(q=rec["question"], passages="\n\n".join(ps))}], jsonSchema=SCHEMA,
                    temperature=0.0, maxTokens=400)
    judgeS = time.time() - t1
    try:
        items = {int(x["i"]): x["verdict"] for x in json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL))["items"]}
    except Exception:
        items = {}
    verdict = {pool[i]["chunkId"]: items.get(n + 1, "?") for n, i in enumerate(top)}
    en = None
    allCh = orc.store.getChunks([c["chunkId"] for c in pool])
    enIdx = [i for i, c in enumerate(pool) if c["chunkId"] in allCh and english(allCh[c["chunkId"]].displayText)]
    enScores = {}
    if enIdx:
        r = llm.chat([{"role": "user", "content": TRANSLATE.format(q=rec["question"])}], temperature=0.0, maxTokens=120)
        en = re.sub(r"<think>.*?</think>", "", r.text, flags=re.DOTALL).strip().splitlines()[0].strip() if r.text.strip() else None
        if en:
            sc = rr.score(en, [rerankText(allCh[pool[i]["chunkId"]]) for i in enIdx])
            enScores = {pool[i]["chunkId"]: round(float(s), 5) for i, s in zip(enIdx, sc)}
    out.append({"id": rec["id"], "verdict": verdict, "judgeS": round(judgeS, 2), "en": en, "enScores": enScores})
    if k % 20 == 0:
        print(store, k, f"{time.time() - t0:.0f}s", flush=True)
(base / f"{store}Llm.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print("done", store, len(out), f"{time.time() - t0:.0f}s")

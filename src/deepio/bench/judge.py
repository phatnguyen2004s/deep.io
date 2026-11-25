from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SCHEMA = {
    "type": "object",
    "properties": {"claims": {"type": "array", "items": {
        "type": "object",
        "properties": {"text": {"type": "string"}, "cited": {"type": "array", "items": {"type": "string"}},
                       "supportedByCited": {"type": "boolean"}, "supportedByContext": {"type": "boolean"}},
        "required": ["text", "cited", "supportedByCited", "supportedByContext"]}}},
    "required": ["claims"],
}

PROMPT = """Bạn là giám khảo kiểm tra câu trả lời có trung thành với nguồn hay không. Chỉ trả JSON.

Bước 1: tách CÂU TRẢ LỜI thành các mệnh đề nhỏ nhất kiểm tra được đúng sai (mỗi mệnh đề một ý, một con số).
Bước 2: với mỗi mệnh đề:
- cited: các mã nguồn [S..] gắn với câu chứa mệnh đề đó trong câu trả lời (để trống nếu không có).
- supportedByCited: true nếu riêng các nguồn trong cited đủ để khẳng định mệnh đề (con số phải khớp, có thể là phép tính đơn giản từ số trong nguồn).
- supportedByContext: true nếu bất kỳ nguồn nào bên dưới đủ để khẳng định mệnh đề.
Không chấm các câu dẫn dắt không mang thông tin.

NGUỒN
{sources}

CÂU HỎI: {question}

CÂU TRẢ LỜI:
{answer}"""


def judgeRow(llm, row: dict, cacheDir: Path) -> dict | None:
    if row["type"] == "none" or row["status"].endswith("refused") or not row.get("sources"):
        return None
    sources = "\n\n".join(f"[{s['sid']}] {s['text']}" for s in row["sources"])
    prompt = PROMPT.format(sources=sources, question=row["question"], answer=row["answer"])
    key = hashlib.sha256((llm.name + prompt).encode()).hexdigest()
    hit = cacheDir / f"{key}.json"
    if hit.exists():
        data = json.loads(hit.read_text(encoding="utf-8"))
    else:
        resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=SCHEMA, temperature=0.0, maxTokens=1500)
        try:
            data = json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip())
        except json.JSONDecodeError:
            return {"error": True}
        hit.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    claims = data.get("claims") or []
    if not claims:
        return {"claims": 0}
    n = len(claims)
    return {"claims": n,
            "faithfulness": round(sum(c["supportedByContext"] or c["supportedByCited"] for c in claims) / n, 3),
            "citationRecall": round(sum(bool(c["cited"]) and c["supportedByCited"] for c in claims) / n, 3),
            "uncited": sum(not c["cited"] for c in claims),
            "unsupported": [c["text"][:160] for c in claims if not (c["supportedByContext"] or c["supportedByCited"])],
            "uncitedOrUnsupported": [c["text"][:160] for c in claims if not (c["cited"] and c["supportedByCited"])]}


def runJudge(qaPath: Path, model: str | None = None) -> dict:
    from ..models.registry import getLlm
    from ..settings import loadSettings

    s = loadSettings()
    llm = getLlm(s, model)
    cache = s.path("paths.cacheDir") / "judge"
    cache.mkdir(parents=True, exist_ok=True)
    data = json.loads(qaPath.read_text(encoding="utf-8"))
    out = []
    for r in data["rows"]:
        j = judgeRow(llm, r, cache)
        r["judge"] = j
        if j and "faithfulness" in j:
            out.append(j)
    summary = {"judgeModel": llm.name, "answersJudged": len(out),
               "faithfulness": round(sum(j["faithfulness"] for j in out) / max(1, len(out)), 3),
               "citationRecall": round(sum(j["citationRecall"] for j in out) / max(1, len(out)), 3),
               "claims": sum(j["claims"] for j in out),
               "unsupportedClaims": sum(len(j["unsupported"]) for j in out)}
    data["judge"] = summary
    qaPath.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary

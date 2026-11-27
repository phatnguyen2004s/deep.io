import json
import os
import re
import time
from pathlib import Path

from deepio.bench.qa import goldHit
from deepio.query.analyze import analyze
from deepio.query.orchestrator import Orchestrator
from deepio.query.retrieve.hybrid import LISTS, hybridSearch
from deepio.query.retrieve.rerank import neededIds, rerankText

store = os.environ["DEEPIO_STORE"]
root = Path(__file__).resolve().parents[2] / "data"
out = root / "bench" / "chamDiem"
out.mkdir(parents=True, exist_ok=True)
gold = json.loads((root / f"{store}Corpus/questionsV2.json").read_text(encoding="utf-8"))
rows = {}
for line in (root / f"bench/v2/{store}2/qaRows.jsonl").read_text(encoding="utf-8").splitlines():
    r = json.loads(line)
    rows[r["id"]] = r
HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
SUMMARY = re.compile(r"tóm tắt|tổng quan|giới thiệu|summary|abstract|overview", re.IGNORECASE)
orc = Orchestrator()
rr = orc.reranker
cfg = orc.s.get("retrieval")
docCtx: dict[str, str] = {}


def context(docId: str) -> str:
    if docId in docCtx:
        return docCtx[docId]
    chs = orc.store.getChunks([f"{docId}_c{k}" for k in range(1, 15)])
    paras = [c for k in range(1, 15) if (c := chs.get(f"{docId}_c{k}")) and c.payload.representation == "main"
             and c.payload.elementType.value in ("paragraph", "listItem") and len(c.displayText) >= 60
             and "dữ liệu mẫu" not in c.displayText.lower()]
    pick = next((c for c in paras if SUMMARY.search(" ".join(c.payload.headingPath))), paras[0] if paras else None)
    text = ""
    if pick:
        body = pick.displayText.split("\n", 1)[-1] if pick.payload.headingPath else pick.displayText
        text = re.sub(r"\s+", " ", body).strip()[:220]
    docCtx[docId] = text
    return text


def condense(text: str, query: str) -> str:
    keep = {m.lower() for m in HEX.findall(query)}
    out, last = [], None
    for line in text.split("\n"):
        line = HEX.sub(lambda m: m.group(0) if m.group(0).lower() in keep else m.group(0)[:10] + "…", line)
        if line.startswith("Bảng") and "Các hàng:" in line:
            line = line.split("Các hàng:")[0].strip()
        if " = " in line and " / " in line:
            head, cell = line.rsplit(" / ", 1)
            if " = " in cell and "=" not in head:
                if head == last and out:
                    out[-1] += "; " + cell
                else:
                    out.append(f"{head}: {cell}")
                last = head
                continue
        last = None
        out.append(line)
    return "\n".join(out)


def texts(c, chunkMap, query, mode):
    ch = chunkMap[c.chunkId]
    foc = [chunkMap[x] for x in c.extras.get("reprIds", []) if x in chunkMap and chunkMap[x].payload.representation == "row"]
    m = mode.lower()
    base = rerankText(ch, maxChars=4000 if "long" in m else 1800, focus=foc)
    if "cond" in m:
        base = condense(base, query)
    if "ctx" in m:
        ctx = context(ch.payload.docId)
        if ctx:
            first, _, rest = base.partition("\n")
            base = f"{first}\nNội dung chính: {ctx}\n{rest}"
    return base


ALL = {"base": 512, "long": 1024, "ctx": 512, "cond": 512, "ctxCond": 512, "ctxCondLong": 1024, "ctxTok": 1024, "ctxLong": 1024}
MODES = {m: ALL[m] for m in os.environ.get("MODES", ",".join(ALL)).split(",")}
prev = {}
if (out / f"{store}.json").exists() and "MODES" in os.environ:
    prev = {r["id"]: r for r in json.loads((out / f"{store}.json").read_text(encoding="utf-8"))["rows"]}
    prevTiming = json.loads((out / f"{store}.json").read_text(encoding="utf-8"))["timing"]
res = []
t0 = time.time()
timing = {m: 0.0 for m in MODES}
tok = rr.model.tokenizer
for k, g in enumerate(gold):
    text = rows.get(g["id"], {}).get("rewritten") or g["question"]
    q = analyze(text)
    cands = hybridSearch(q, orc.embedder, orc.vs, denseK=cfg["denseTopK"], sparseK=cfg["sparseTopK"], rrfK=cfg["rrfK"],
                         bm25=orc.bm25(), bm25K=cfg.get("bm25TopK", 50), payloadOf=orc.store.payloads,
                         use=tuple(cfg.get("lists", LISTS)), multiRepr=cfg.get("multiRepr", True))
    chunkMap = orc.store.getChunks(neededIds(cands, cfg["rerankCandidates"]))
    pool = [c for c in cands[:cfg["rerankCandidates"]] if c.chunkId in chunkMap]
    isNone = g["type"] == "none"
    rec = {"id": g["id"], "store": store, "type": g["type"], "skill": g.get("skill"), "split": g.get("split"), "question": text,
           "correct": rows.get(g["id"], {}).get("correct"), "keys": q.entityKeys,
           "pool": [{"chunkId": c.chunkId, "gold": (not isNone) and goldHit(c.payload, g), "rrfRank": i + 1,
                     "file": c.payload.get("fileName"), "type": str(c.payload.get("elementType")),
                     "entity": bool(set(q.entityKeys) & set(c.payload.get("entityKeys", []))), "s": {}, "tok": {}} for i, c in enumerate(pool)]}
    for mode, ml in MODES.items():
        ps = [texts(c, chunkMap, q.text, mode) for c in pool]
        t1 = time.time()
        sc = rr.model.compute_score([[q.text, p] for p in ps], normalize=True, max_length=ml) if ps else []
        timing[mode] += time.time() - t1
        sc = sc if isinstance(sc, list) else [sc]
        for item, s, p in zip(rec["pool"], sc, ps):
            item["s"][mode] = round(float(s), 5)
            if mode in ("base", "ctxCond"):
                item["tok"][mode] = len(tok(q.text, p)["input_ids"])
    if g["id"] in prev:
        old = {c["chunkId"]: c for c in prev[g["id"]]["pool"]}
        for item in rec["pool"]:
            o = old.get(item["chunkId"])
            if o:
                item["s"] = {**o["s"], **item["s"]}
                item["tok"] = {**o["tok"], **item["tok"]}
    res.append(rec)
    if k % 25 == 0:
        print(store, k, f"{time.time() - t0:.0f}s", {m: round(v, 1) for m, v in timing.items()}, flush=True)
if prev:
    timing = {**prevTiming, **timing}
(out / f"{store}.json").write_text(json.dumps({"timing": timing, "n": len(res), "rows": res}, ensure_ascii=False), encoding="utf-8")
print("done", store, len(res), f"{time.time() - t0:.0f}s", {m: round(v, 1) for m, v in timing.items()})

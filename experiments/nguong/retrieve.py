import json
import os
import time
from pathlib import Path

from deepio.bench.qa import goldHit
from deepio.query.analyze import analyze
from deepio.query.orchestrator import Orchestrator
from deepio.query.retrieve.hybrid import LISTS, hybridSearch
from deepio.query.retrieve.rerank import neededIds, rerank

store = os.environ["DEEPIO_STORE"]
root = Path(__file__).resolve().parents[2] / "data"
gold = json.loads((root / f"{store}Corpus/questionsV2.json").read_text(encoding="utf-8"))
rows = {r["id"]: r for r in map(json.loads, (root / f"bench/v2/{store}2/qaRows.jsonl").read_text(encoding="utf-8").splitlines())}
out = root / "bench" / "nguong" / f"{store}.json"; out.parent.mkdir(parents=True, exist_ok=True)
orc = Orchestrator()
r = orc.s.get("retrieval")
res = []
t0 = time.time()
for k, g in enumerate(gold):
    row = rows.get(g["id"], {})
    text = row.get("rewritten") or g["question"]
    q = analyze(text)
    cands = hybridSearch(q, orc.embedder, orc.vs, denseK=r["denseTopK"], sparseK=r["sparseTopK"], rrfK=r["rrfK"],
                         bm25=orc.bm25(), bm25K=r.get("bm25TopK", 50), payloadOf=orc.store.payloads,
                         use=tuple(r.get("lists", LISTS)), multiRepr=r.get("multiRepr", True))
    chunkMap = orc.store.getChunks(neededIds(cands, r["rerankCandidates"]))
    top = rerank(q.text, cands, chunkMap, orc.reranker, r["rerankCandidates"], r["finalTopK"])
    pool = sorted((c for c in cands if c.rerank is not None), key=lambda c: -(c.rerank or 0.0))
    isNone = g["type"] == "none"
    res.append({"id": g["id"], "store": store, "type": g["type"], "skill": g.get("skill"), "split": g.get("split"),
                "question": text, "correct": row.get("correct"), "status": row.get("status"),
                "falseRefusal": row.get("falseRefusal"), "citeGood": row.get("citeGood"), "citeTotal": row.get("citeTotal"),
                "pool": [{"s": round(float(c.rerank or 0.0), 5), "gold": (not isNone) and goldHit(c.payload, g),
                          "file": c.payload.get("fileName"), "p": [c.payload.get("pageStart"), c.payload.get("pageEnd")],
                          "rrfRank": cands.index(c) + 1} for c in pool]})
    if k % 20 == 0:
        print(store, k, f"{time.time() - t0:.0f}s", flush=True)
out.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
print("done", store, len(res), f"{time.time() - t0:.0f}s")

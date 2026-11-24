from __future__ import annotations

import csv
import json
import math
import statistics
import time
from pathlib import Path

from .qa import goldHit

KS = (1, 5, 10)


def _metrics(ranks: list[int | None]) -> dict:
    n = len(ranks)
    out = {f"recall@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 3) for k in KS}
    out["mrr@10"] = round(sum(1 / r for r in ranks if r and r <= 10) / n, 3)
    out["ndcg@10"] = round(sum(1 / math.log2(r + 1) for r in ranks if r and r <= 10) / n, 3)
    return out


def _rank(payloads: list[dict], g: dict) -> int | None:
    return next((i + 1 for i, p in enumerate(payloads) if goldHit(p, g)), None)


def runRetrieval(questionsPath: Path, outDir: Path) -> dict:
    from ..models.registry import getEmbedder, getReranker
    from ..query.analyze import analyze
    from ..query.retrieve.hybrid import hybridSearch
    from ..query.retrieve.rerank import rerank
    from ..settings import loadSettings
    from ..store.db import Store
    from ..store.vector.qdrantStore import VectorStore

    s = loadSettings()
    r = s.get("retrieval")
    store, vs = Store(), VectorStore(s)
    emb, rer = getEmbedder(s), getReranker(s)
    gold = [g for g in json.loads(questionsPath.read_text(encoding="utf-8")) if g["type"] != "none"]
    rows = []
    for g in gold:
        t0 = time.perf_counter()
        q = analyze(g["question"])
        cands = hybridSearch(q, emb, vs, denseK=r["denseTopK"], sparseK=r["sparseTopK"], rrfK=r["rrfK"])
        dense = sorted([c for c in cands if c.rankDense], key=lambda c: c.rankDense)
        sparse = sorted([c for c in cands if c.rankSparse], key=lambda c: c.rankSparse)
        rrfOnly = sorted(cands, key=lambda c: -c.rrf)
        chunkMap = store.getChunks([c.chunkId for c in cands[: r["rerankCandidates"]]])
        top = rerank(q.text, cands, chunkMap, rer, r["rerankCandidates"], r["rerankCandidates"])
        rec = {"id": g["id"], "type": g["type"], "file": g["file"], "question": g["question"],
               "dense": _rank([c.payload for c in dense], g), "sparse": _rank([c.payload for c in sparse], g),
               "hybridRrf": _rank([c.payload for c in rrfOnly], g), "hybridBoost": _rank([c.payload for c in cands], g),
               "hybridRerank": _rank([c.payload for c in top], g), "seconds": round(time.perf_counter() - t0, 2),
               "top1": cands[0].payload.get("fileName") if cands else None}
        rows.append(rec)
    methods = ("dense", "sparse", "hybridRrf", "hybridBoost", "hybridRerank")
    summary = {"questions": len(rows), "methods": {m: _metrics([x[m] for x in rows]) for m in methods},
               "byType": {t: {m: _metrics([x[m] for x in rows if x["type"] == t]) for m in methods}
                          for t in ("text", "table", "chart") if any(x["type"] == t for x in rows)},
               "latencyP50": round(statistics.median(x["seconds"] for x in rows), 2)}
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "retrieval.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    with (outDir / "retrieval.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return summary

from __future__ import annotations

import csv
import json
import math
import random
import statistics
import time
from pathlib import Path

from .qa import goldHit

KS = (1, 5, 10, 30)

FUSED = {
    "hybridMvp": (("dense", "sparse"), False),
    "hybridBm25": (("dense", "sparse", "bm25"), False),
    "hybridBm25Entity": (("dense", "sparse", "bm25", "entity"), False),
    "hybridMultiRepr": (("dense", "sparse"), True),
    "hybridFull": (("dense", "sparse", "bm25", "entity"), True),
}
RERANKED = ("hybridMvp", "hybridBm25Entity", "hybridFull")
SINGLE = {
    "dense": ("dense", False), "denseMultiRepr": ("dense", True), "sparseBgeM3": ("sparse", False),
    "bm25Syllable": ("bm25Syllable", False), "bm25Word": ("bm25", False), "bm25WordMultiRepr": ("bm25", True),
}
LABEL = {
    "dense": "Dense BGE-M3", "denseMultiRepr": "Dense + đa biểu diễn", "sparseBgeM3": "Sparse BGE-M3",
    "bm25Syllable": "BM25 âm tiết", "bm25Word": "BM25 tách từ (pyvi)", "bm25WordMultiRepr": "BM25 tách từ + đa biểu diễn",
    "hybridMvp": "Hybrid dense + sparse (MVP)", "hybridBm25": "+ BM25 tách từ", "hybridBm25Entity": "+ BM25 + khớp mã",
    "hybridMultiRepr": "Hybrid MVP + đa biểu diễn", "hybridFull": "+ BM25 + khớp mã + đa biểu diễn",
    "hybridMvp+rerank": "Hybrid MVP + rerank", "hybridBm25Entity+rerank": "+ BM25 + khớp mã + rerank",
    "hybridFull+rerank": "Đầy đủ + rerank",
}


def _metrics(ranks: list[int | None]) -> dict:
    n = max(1, len(ranks))
    out = {f"recall@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 3) for k in KS}
    out["mrr@10"] = round(sum(1 / r for r in ranks if r and r <= 10) / n, 3)
    out["ndcg@10"] = round(sum(1 / math.log2(r + 1) for r in ranks if r and r <= 10) / n, 3)
    return out


def _rank(payloads: list[dict], g: dict) -> int | None:
    return next((i + 1 for i, p in enumerate(payloads) if goldHit(p, g)), None)


class Bench:
    def __init__(self):
        from ..models.registry import getEmbedder, getReranker
        from ..query.retrieve.bm25 import loadIndex
        from ..settings import loadSettings
        from ..store.db import Store
        from ..store.vector.qdrantStore import VectorStore

        self.s = loadSettings()
        self.r = self.s.get("retrieval")
        self.store, self.vs = Store(), VectorStore(self.s)
        self.emb, self.rer = getEmbedder(self.s), getReranker(self.s)
        cache = self.s.path("paths.dbPath").parent
        self.bm25 = {m: loadIndex(self.store, m, cache) for m in ("word", "syllable")}

    def lists(self, q, multiRepr: bool) -> dict:
        from ..query.retrieve.hybrid import searchLists

        out = searchLists(q, self.emb, self.vs, denseK=self.r["denseTopK"], sparseK=self.r["sparseTopK"],
                          bm25=self.bm25["word"], bm25K=self.r.get("bm25TopK", 50), payloadOf=self.store.payloads,
                          multiRepr=multiRepr)
        syl = searchLists(q, self.emb, self.vs, denseK=1, sparseK=1, bm25=self.bm25["syllable"],
                          bm25K=self.r.get("bm25TopK", 50), payloadOf=self.store.payloads, multiRepr=multiRepr)
        out["bm25Syllable"] = syl["bm25"]
        return out

    def fuse(self, q, lists, use):
        from ..query.retrieve.hybrid import fuseLists

        return fuseLists(q, lists, use, rrfK=self.r["rrfK"], parentPayloadOf=self.store.payloads)

    def rerank(self, q, cands):
        from ..query.retrieve.rerank import rerank

        n = self.r["rerankCandidates"]
        from ..query.retrieve.rerank import neededIds

        chunkMap = self.store.getChunks(neededIds(cands, n))
        return rerank(q.text, cands, chunkMap, self.rer, n, n)


def runRetrieval(questionsPath: Path, outDir: Path, withRerank: bool = True) -> dict:
    from ..query.analyze import analyze

    b = Bench()
    gold = [g for g in json.loads(questionsPath.read_text(encoding="utf-8")) if g["type"] != "none"]
    rows = []
    for g in gold:
        t0 = time.perf_counter()
        q = analyze(g["question"])
        lists = {False: b.lists(q, False), True: b.lists(q, True)}
        rec = {"id": g["id"], "type": g["type"], "file": g["file"], "question": g["question"]}
        for name, (kind, mr) in SINGLE.items():
            cands = b.fuse(q, lists[mr], (kind,)) if kind != "bm25Syllable" else \
                b.fuse(q, {"bm25Syllable": lists[mr]["bm25Syllable"]}, ("bm25Syllable",))
            rec[name] = _rank([c.payload for c in cands], g)
        fused = {}
        for name, (use, mr) in FUSED.items():
            fused[name] = b.fuse(q, lists[mr], use)
            rec[name] = _rank([c.payload for c in fused[name]], g)
        if withRerank:
            for name in RERANKED:
                top = b.rerank(q, fused[name])
                rec[f"{name}+rerank"] = _rank([c.payload for c in top], g)
        rec["seconds"] = round(time.perf_counter() - t0, 2)
        rows.append(rec)
        print(f"{rec['id']} {rec['seconds']}s full+rerank={rec.get('hybridFull+rerank')}", flush=True)
    methods = [m for m in rows[0] if m in LABEL]
    summary = {"questions": len(rows), "labels": {m: LABEL[m] for m in methods},
               "methods": {m: _metrics([x[m] for x in rows]) for m in methods},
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


TEMPLATES = {"cve": "Lỗ hổng {v} được mô tả thế nào?", "ipv4": "Địa chỉ IP {v} liên quan đến sự kiện gì?",
             "domain": "Tên miền {v} xuất hiện trong cảnh báo nào?", "sha256": "Mã băm {v} là của tệp nào?",
             "md5": "Mã băm {v} là của tệp nào?", "sha1": "Mã băm {v} là của tệp nào?"}


def runExactMatch(outDir: Path, perKind: int = 40, seed: int = 20261124) -> dict:
    from ..query.analyze import analyze

    b = Bench()
    main = [c for c in b.store.allChunks() if c.payload.representation == "main"]
    owners: dict[str, set[str]] = {}
    for c in main:
        for k in c.payload.entityKeys:
            if k.split(":", 1)[0] in TEMPLATES:
                owners.setdefault(k, set()).add(c.chunkId)
    rnd = random.Random(seed)
    keys = []
    for kind in TEMPLATES:
        ks = sorted(k for k in owners if k.startswith(kind + ":"))
        rnd.shuffle(ks)
        keys += ks[:perKind]
    rows = []
    for k in keys:
        kind, v = k.split(":", 1)
        q = analyze(TEMPLATES[kind].format(v=v.upper() if kind == "cve" else v))
        lists = b.lists(q, True)
        rec = {"key": k, "kind": kind, "owners": len(owners[k])}
        for name, use in (("dense", ("dense",)), ("sparseBgeM3", ("sparse",)), ("bm25Word", ("bm25",)),
                          ("hybridMvp", ("dense", "sparse")), ("hybridFull", ("dense", "sparse", "bm25", "entity"))):
            cands = b.fuse(q, lists, use)
            rec[name] = next((i + 1 for i, c in enumerate(cands) if c.chunkId in owners[k]), None)
        rows.append(rec)
    methods = ("dense", "sparseBgeM3", "bm25Word", "hybridMvp", "hybridFull")
    summary = {"queries": len(rows), "byKind": {kd: sum(1 for r in rows if r["kind"] == kd) for kd in TEMPLATES},
               "methods": {m: {"hit@1": round(sum(1 for r in rows if r[m] == 1) / max(1, len(rows)), 3),
                               "hit@5": round(sum(1 for r in rows if r[m] and r[m] <= 5) / max(1, len(rows)), 3)}
                           for m in methods}}
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "exactMatch.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    return summary

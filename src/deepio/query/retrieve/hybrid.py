from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from ...models.base import Embedder
from ...store.vector.qdrantStore import VectorStore
from ..analyze import QueryInfo


@dataclass
class Candidate:
    chunkId: str
    elementIds: list[str]
    payload: dict
    rankDense: int | None = None
    rankSparse: int | None = None
    scoreDense: float | None = None
    scoreSparse: float | None = None
    rrf: float = 0.0
    boost: float = 0.0
    rerank: float | None = None
    extras: dict = field(default_factory=dict)

    @property
    def fused(self) -> float:
        return self.rrf + self.boost


def rrfFuse(lists: list[list], k: int = 60) -> dict[str, float]:
    scores: dict[str, float] = {}
    for lst in lists:
        for rank, cid in enumerate(lst, 1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return scores


def _periodOverlap(payload: dict, q: QueryInfo) -> bool:
    if not q.periods or not payload.get("periodStart"):
        return False
    ps, pe = dt.date.fromisoformat(payload["periodStart"]), dt.date.fromisoformat(payload["periodEnd"])
    return any(p.start <= pe and ps <= p.end for p in q.periods)


def hybridSearch(q: QueryInfo, embedder: Embedder, vs: VectorStore, *, denseK: int = 50, sparseK: int = 50,
                  rrfK: int = 60, entityBoost: float = 0.02, periodBoost: float = 0.01,
                  stats: dict | None = None) -> list[Candidate]:
    dense = embedder.embedDense([q.text])[0]
    sparse = embedder.embedSparse([q.text])[0] if embedder.supportsSparse else None
    dHits = vs.searchDense(dense, denseK)
    sHits = vs.searchSparse(sparse, sparseK) if sparse else []
    eHits = vs.searchDense(dense, 20, {"entityKeys": q.entityKeys}) if q.entityKeys else []
    cands: dict[str, Candidate] = {}
    for hits, kind in ((dHits, "dense"), (sHits, "sparse"), (eHits, "entity")):
        for rank, h in enumerate(hits, 1):
            cid = h.payload["chunkId"]
            c = cands.setdefault(cid, Candidate(cid, h.payload["elementIds"], h.payload))
            if kind == "dense":
                c.rankDense, c.scoreDense = rank, h.score
            elif kind == "sparse":
                c.rankSparse, c.scoreSparse = rank, h.score
    fused = rrfFuse([[h.payload["chunkId"] for h in dHits], [h.payload["chunkId"] for h in sHits]], rrfK)
    qkeys = set(q.entityKeys)
    for cid, c in cands.items():
        c.rrf = fused.get(cid, 0.0)
        if qkeys and qkeys & set(c.payload.get("entityKeys", [])):
            c.boost += entityBoost * len(qkeys & set(c.payload.get("entityKeys", [])))
        if _periodOverlap(c.payload, q):
            c.boost += periodBoost
    if stats is not None:
        stats.update(dense=len(dHits), sparse=len(sHits), entity=len(eHits), merged=len(cands),
                     entityMatch=sum(1 for c in cands.values() if qkeys & set(c.payload.get("entityKeys", []))),
                     periodMatch=sum(1 for c in cands.values() if _periodOverlap(c.payload, q)))
    return sorted(cands.values(), key=lambda c: -c.fused)

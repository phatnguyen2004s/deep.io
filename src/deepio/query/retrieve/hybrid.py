from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from ...models.base import Embedder
from ...store.vector.qdrantStore import VectorStore
from ..analyze import QueryInfo

LISTS = ("dense", "sparse", "bm25", "entity")


@dataclass
class Candidate:
    chunkId: str
    elementIds: list[str]
    payload: dict
    rankDense: int | None = None
    rankSparse: int | None = None
    rankBm25: int | None = None
    rankEntity: int | None = None
    scoreDense: float | None = None
    scoreSparse: float | None = None
    scoreBm25: float | None = None
    rrf: float = 0.0
    boost: float = 0.0
    rerank: float | None = None
    extras: dict = field(default_factory=dict)

    @property
    def fused(self) -> float:
        return self.rrf + self.boost


@dataclass
class Hit:
    chunkId: str
    payload: dict
    score: float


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


def _qdrantHits(points) -> list[Hit]:
    return [Hit(p.payload["chunkId"], p.payload, p.score) for p in points]


def searchLists(q: QueryInfo, embedder: Embedder, vs: VectorStore, *, denseK: int = 50, sparseK: int = 50,
                bm25=None, bm25K: int = 50, payloadOf=None, multiRepr: bool = True) -> dict[str, list[Hit]]:
    flt = None if multiRepr else {"mainOnly": True}
    dense = embedder.embedDense([q.text])[0]
    sparse = embedder.embedSparse([q.text])[0] if embedder.supportsSparse else None
    out = {"dense": _qdrantHits(vs.searchDense(dense, denseK, flt)),
           "sparse": _qdrantHits(vs.searchSparse(sparse, sparseK, flt)) if sparse else [], "bm25": [], "entity": []}
    if bm25 is not None and payloadOf is not None:
        from .bm25 import tokenize

        res = bm25.search(tokenize(q.text), bm25K * 3 if not multiRepr else bm25K)
        pays = payloadOf([cid for cid, _ in res])
        hits = [Hit(cid, pays[cid], s) for cid, s in res if cid in pays]
        if not multiRepr:
            hits = [h for h in hits if h.payload.get("representation", "main") == "main"]
        out["bm25"] = hits[:bm25K]
        if q.entityKeys:
            ids = bm25.exact(q.entityKeys, 40)
            pays = payloadOf(ids)
            hits = [Hit(cid, pays[cid], 1.0) for cid in ids if cid in pays]
            out["entity"] = [h for h in hits if multiRepr or h.payload.get("representation", "main") == "main"][:20]
    elif q.entityKeys:
        out["entity"] = _qdrantHits(vs.searchDense(dense, 20, {"entityKeys": q.entityKeys}))
    return out


def _parent(h: Hit) -> str:
    return h.payload.get("parentChunkId") or h.chunkId


def fuseLists(q: QueryInfo, lists: dict[str, list[Hit]], use: tuple[str, ...] = LISTS, *, rrfK: int = 60,
              entityBoost: float = 0.02, periodBoost: float = 0.01, parentPayloadOf=None,
              stats: dict | None = None) -> list[Candidate]:
    cands: dict[str, Candidate] = {}
    ranked: dict[str, list[str]] = {}
    needParent = set()
    for kind in use:
        order: list[str] = []
        for h in lists.get(kind, []):
            pid = _parent(h)
            if pid in order:
                continue
            order.append(pid)
            c = cands.get(pid)
            if c is None:
                pay = h.payload if pid == h.chunkId else None
                if pay is None:
                    needParent.add(pid)
                c = cands[pid] = Candidate(pid, h.payload["elementIds"], pay or dict(h.payload))
            if pid != h.chunkId:
                c.extras.setdefault("via", []).append(f"{kind}:{h.payload.get('representation')}")
                ids = c.extras.setdefault("reprIds", [])
                if h.chunkId not in ids and len(ids) < 4:
                    ids.append(h.chunkId)
                if h.payload.get("representation") == "row" and h.payload.get("rowStart") is not None:
                    c.extras.setdefault("rows", set()).add(h.payload["rowStart"])
            rank = len(order)
            if kind == "dense" and c.rankDense is None:
                c.rankDense, c.scoreDense = rank, h.score
            elif kind == "sparse" and c.rankSparse is None:
                c.rankSparse, c.scoreSparse = rank, h.score
            elif kind == "bm25" and c.rankBm25 is None:
                c.rankBm25, c.scoreBm25 = rank, h.score
            elif kind == "entity" and c.rankEntity is None:
                c.rankEntity = rank
        ranked[kind] = order
    if needParent and parentPayloadOf is not None:
        pays = parentPayloadOf(list(needParent))
        for pid in needParent:
            if pid in pays:
                cands[pid].payload = pays[pid]
    for pid in needParent:
        p = cands[pid].payload
        if p.get("parentChunkId"):
            p = {**p, "representation": "main", "parentChunkId": None, "chunkId": pid}
            cands[pid].payload = p
    fused = rrfFuse([ranked[k] for k in use if k in ranked], rrfK)
    qkeys = set(q.entityKeys)
    for cid, c in cands.items():
        c.rrf = fused.get(cid, 0.0)
        if qkeys and qkeys & set(c.payload.get("entityKeys", [])):
            c.boost += entityBoost * len(qkeys & set(c.payload.get("entityKeys", [])))
        if _periodOverlap(c.payload, q):
            c.boost += periodBoost
    if stats is not None:
        stats.update({k: len(lists.get(k, [])) for k in LISTS}, merged=len(cands),
                     viaRepr=sum(1 for c in cands.values() if c.extras.get("via")),
                     entityMatch=sum(1 for c in cands.values() if qkeys & set(c.payload.get("entityKeys", []))),
                     periodMatch=sum(1 for c in cands.values() if _periodOverlap(c.payload, q)))
    return sorted(cands.values(), key=lambda c: -c.fused)


def hybridSearch(q: QueryInfo, embedder: Embedder, vs: VectorStore, *, denseK: int = 50, sparseK: int = 50,
                  rrfK: int = 60, entityBoost: float = 0.02, periodBoost: float = 0.01, bm25=None, bm25K: int = 50,
                  payloadOf=None, use: tuple[str, ...] = LISTS, multiRepr: bool = True,
                  stats: dict | None = None) -> list[Candidate]:
    lists = searchLists(q, embedder, vs, denseK=denseK, sparseK=sparseK, bm25=bm25, bm25K=bm25K,
                        payloadOf=payloadOf, multiRepr=multiRepr)
    return fuseLists(q, lists, use, rrfK=rrfK, entityBoost=entityBoost, periodBoost=periodBoost,
                     parentPayloadOf=payloadOf, stats=stats)

from __future__ import annotations

from ...models.base import Reranker
from ...schema import Chunk
from .hybrid import Candidate


def rerankText(ch: Chunk, maxChars: int = 1800) -> str:
    return ch.embedText[:maxChars]


def rerank(question: str, cands: list[Candidate], chunks: dict[str, Chunk], reranker: Reranker,
           nCandidates: int = 30, topK: int = 8) -> list[Candidate]:
    pool = [c for c in cands[:nCandidates] if c.chunkId in chunks]
    scores = reranker.score(question, [rerankText(chunks[c.chunkId]) for c in pool])
    for c, s in zip(pool, scores):
        c.rerank = s
    pool.sort(key=lambda c: -(c.rerank or 0.0))
    return pool[:topK]

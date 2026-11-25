from __future__ import annotations

from ...models.base import Reranker
from ...schema import Chunk
from .hybrid import Candidate


def rerankText(ch: Chunk, maxChars: int = 1800, focus: list[Chunk] | None = None) -> str:
    if not focus:
        return ch.embedText[:maxChars]
    head = "\n".join(f.embedText.splitlines()[-1] for f in focus)
    return (head + "\n" + ch.embedText)[:maxChars]


def neededIds(cands: list[Candidate], n: int) -> list[str]:
    ids = []
    for c in cands[:n]:
        ids.append(c.chunkId)
        ids += c.extras.get("reprIds", [])
    return ids


def rerank(question: str, cands: list[Candidate], chunks: dict[str, Chunk], reranker: Reranker,
           nCandidates: int = 30, topK: int = 8) -> list[Candidate]:
    pool = [c for c in cands[:nCandidates] if c.chunkId in chunks]
    texts = [rerankText(chunks[c.chunkId], focus=[chunks[r] for r in c.extras.get("reprIds", [])
                                                  if r in chunks and chunks[r].payload.representation == "row"])
             for c in pool]
    scores = reranker.score(question, texts)
    for c, s in zip(pool, scores):
        c.rerank = s
    pool.sort(key=lambda c: -(c.rerank or 0.0))
    return pool[:topK]

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ...models.base import Reranker
from ...schema import Chunk
from .hybrid import Candidate

SUMMARY = re.compile(r"tóm tắt|tổng quan|giới thiệu|summary|abstract|overview", re.IGNORECASE)
CONTEXT_SCAN = 14
CONTEXT_CHARS = 220
_WS = re.compile(r"\s+")


@dataclass
class RerankOptions:
    maxChars: int = 1800
    maxLength: int = 512
    docContext: bool = False
    entityBoost: float = 0.0
    entityKeys: list[str] = field(default_factory=list)

    @classmethod
    def fromConfig(cls, r: dict, entityKeys: list[str] | None = None) -> RerankOptions:
        return cls(maxChars=r.get("rerankMaxChars", 1800), maxLength=r.get("rerankMaxLength", 512),
                   docContext=bool(r.get("rerankDocContext", False)), entityBoost=float(r.get("rerankEntityBoost", 0.0)),
                   entityKeys=list(entityKeys or []))


class DocContext:
    def __init__(self, getChunks: Callable[[list[str]], dict[str, Chunk]]):
        self.getChunks = getChunks
        self.cache: dict[str, str] = {}

    def __call__(self, docId: str) -> str:
        if docId not in self.cache:
            self.cache[docId] = self._build(docId)
        return self.cache[docId]

    def _build(self, docId: str) -> str:
        ids = [f"{docId}_c{k}" for k in range(1, CONTEXT_SCAN + 1)]
        chs = self.getChunks(ids)
        paras = [c for i in ids if (c := chs.get(i)) and c.payload.representation == "main"
                 and c.payload.elementType.value in ("paragraph", "listItem") and len(c.displayText) >= 60
                 and "dữ liệu mẫu" not in c.displayText.lower()]
        pick = next((c for c in paras if SUMMARY.search(" ".join(c.payload.headingPath))), paras[0] if paras else None)
        if not pick:
            return ""
        body = pick.displayText.split("\n", 1)[-1] if pick.payload.headingPath else pick.displayText
        return _WS.sub(" ", body).strip()[:CONTEXT_CHARS]


def rerankText(ch: Chunk, maxChars: int = 1800, focus: list[Chunk] | None = None, context: str = "") -> str:
    text = ch.embedText
    if focus:
        text = "\n".join(f.embedText.splitlines()[-1] for f in focus) + "\n" + text
    text = text[:maxChars]
    if context:
        first, _, rest = text.partition("\n")
        text = f"{first}\nNội dung chính: {context}\n{rest}"
    return text


def neededIds(cands: list[Candidate], n: int) -> list[str]:
    ids = []
    for c in cands[:n]:
        ids.append(c.chunkId)
        ids += c.extras.get("reprIds", [])
    return ids


def boosted(score: float, payload: dict, keys: list[str], boost: float) -> float:
    if boost and keys and set(keys) & set(payload.get("entityKeys") or []):
        return score + (1 - score) * boost
    return score


def rerank(question: str, cands: list[Candidate], chunks: dict[str, Chunk], reranker: Reranker,
           nCandidates: int = 30, topK: int = 8, opts: RerankOptions | None = None,
           context: Callable[[str], str] | None = None) -> list[Candidate]:
    o = opts or RerankOptions()
    pool = [c for c in cands[:nCandidates] if c.chunkId in chunks]
    texts = []
    for c in pool:
        ch = chunks[c.chunkId]
        focus = [chunks[r] for r in c.extras.get("reprIds", []) if r in chunks and chunks[r].payload.representation == "row"]
        ctx = context(ch.payload.docId) if (o.docContext and context) else ""
        texts.append(rerankText(ch, o.maxChars, focus, ctx))
    scores = reranker.score(question, texts, maxLength=o.maxLength)
    for c, s in zip(pool, scores):
        c.rerank = boosted(s, c.payload, o.entityKeys, o.entityBoost)
        if c.rerank != s:
            c.extras["entityBoost"] = True
    pool.sort(key=lambda c: -(c.rerank or 0.0))
    return pool[:topK]

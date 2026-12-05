from __future__ import annotations

from .._litellm import LitellmHttp


class LitellmReranker:
    def __init__(self, api: LitellmHttp, model: str, maxChars: int = 4000):
        self.api = api
        self.model = model
        self.maxChars = maxChars
        self.name = f"litellm:{model}"

    def score(self, query: str, passages: list[str], maxLength: int = 512) -> list[float]:
        if not passages:
            return []
        return self.api.rerank(self.model, query, [p[: self.maxChars] for p in passages])

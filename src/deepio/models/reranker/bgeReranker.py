from __future__ import annotations

import threading

_LOCK = threading.Lock()


class BgeReranker:
    def __init__(self, model: str = "BAAI/bge-reranker-v2-m3", device: str = "mps"):
        from FlagEmbedding import FlagReranker

        self.model = FlagReranker(model, use_fp16=device != "cpu", devices=device)
        self.name = f"flag:{model}"

    def score(self, query: str, passages: list[str], maxLength: int = 512) -> list[float]:
        if not passages:
            return []
        with _LOCK:
            scores = self.model.compute_score([[query, p] for p in passages], normalize=True, max_length=maxLength)
        return [float(s) for s in (scores if isinstance(scores, list) else [scores])]

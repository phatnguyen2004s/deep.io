from __future__ import annotations

from .._ollama import OllamaHttp
from ..base import SparseVector


class OllamaEmbedder:
    supportsSparse = False

    def __init__(self, http: OllamaHttp, model: str, batchSize: int = 32):
        self.http = http
        self.model = model
        self.batchSize = batchSize
        self.name = f"ollama:{model}"

    def embedDense(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batchSize):
            out.extend(self.http.embed(self.model, texts[i : i + self.batchSize]))
        return out

    def embedSparse(self, texts: list[str]) -> list[SparseVector]:
        raise NotImplementedError("Ollama không trả sparse; dùng provider 'flag' (BGE-M3 FlagEmbedding)")

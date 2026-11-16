from __future__ import annotations

import threading

_LOCK = threading.Lock()

from ..base import SparseVector


class BgeM3Embedder:
    supportsSparse = True

    def __init__(self, model: str = "BAAI/bge-m3", device: str = "mps", batchSize: int = 16):
        from FlagEmbedding import BGEM3FlagModel

        self.model = BGEM3FlagModel(model, use_fp16=device != "cpu", devices=device)
        self.batchSize = batchSize
        self.name = f"flag:{model}"

    def _encode(self, texts: list[str], sparse: bool):
        with _LOCK:
            return self._encodeUnlocked(texts, sparse)

    def _encodeUnlocked(self, texts: list[str], sparse: bool):
        return self.model.encode(
            texts, batch_size=self.batchSize, return_dense=True, return_sparse=sparse,
            return_colbert_vecs=False,
        )

    def embedDense(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._encode(texts, sparse=False)["dense_vecs"]]

    def embedSparse(self, texts: list[str]) -> list[SparseVector]:
        weights = self._encode(texts, sparse=True)["lexical_weights"]
        return [{int(k): float(v) for k, v in w.items()} for w in weights]

from __future__ import annotations

import atexit
import contextlib
import threading
import uuid

from qdrant_client import QdrantClient, models

from ...schema import Chunk
from ...settings import Settings, loadSettings

_CLIENTS: dict[str, QdrantClient] = {}
_LOCK = threading.RLock()


@atexit.register
def _closeAll() -> None:
    for c in _CLIENTS.values():
        with contextlib.suppress(Exception):
            c.close()
    _CLIENTS.clear()


def _client(s: Settings) -> QdrantClient:
    key = s.get("qdrant.mode")
    if key not in _CLIENTS:
        if key == "local":
            p = s.path("qdrant.path")
            p.mkdir(parents=True, exist_ok=True)
            _CLIENTS[key] = QdrantClient(path=str(p))
        else:
            _CLIENTS[key] = QdrantClient(url=s.get("qdrant.url"))
    return _CLIENTS[key]


class _Locked:

    def __init__(self, client: QdrantClient):
        self._c = client

    def __getattr__(self, name):
        attr = getattr(self._c, name)
        if not callable(attr):
            return attr

        def call(*a, **kw):
            with _LOCK:
                return attr(*a, **kw)

        return call


def pointId(chunkId: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunkId))


class VectorStore:
    def __init__(self, s: Settings | None = None):
        self.s = s or loadSettings()
        self.client = _Locked(_client(self.s))
        self.name = self.s.get("qdrant.collection")

    def ensure(self, dim: int, reset: bool = False) -> None:
        if reset and self.client.collection_exists(self.name):
            self.client.delete_collection(self.name)
        if not self.client.collection_exists(self.name):
            self.client.create_collection(
                self.name,
                vectors_config={"dense": models.VectorParams(size=dim, distance=models.Distance.COSINE)},
                sparse_vectors_config={"sparse": models.SparseVectorParams()},
            )

    def deleteDoc(self, docId: str) -> None:
        if self.client.collection_exists(self.name):
            self.client.delete(self.name, points_selector=models.FilterSelector(filter=models.Filter(
                must=[models.FieldCondition(key="docId", match=models.MatchValue(value=docId))])))

    def countDoc(self, docId: str) -> int:
        if not self.client.collection_exists(self.name):
            return 0
        return self.client.count(self.name, count_filter=models.Filter(
            must=[models.FieldCondition(key="docId", match=models.MatchValue(value=docId))]), exact=True).count

    def upsert(self, chunks: list[Chunk], dense: list[list[float]], sparse: list[dict[int, float]]) -> None:
        pts = []
        for c, d, sp in zip(chunks, dense, sparse):
            payload = c.payload.toJsonDict() | {"chunkId": c.chunkId, "elementIds": c.elementIds}
            pts.append(models.PointStruct(
                id=pointId(c.chunkId), payload=payload,
                vector={"dense": d, "sparse": models.SparseVector(indices=list(sp.keys()), values=list(sp.values()))},
            ))
        for i in range(0, len(pts), 128):
            self.client.upsert(self.name, pts[i : i + 128])

    def _filter(self, flt: dict | None) -> models.Filter | None:
        if not flt:
            return None
        must = []
        if flt.get("entityKeys"):
            must.append(models.FieldCondition(key="entityKeys", match=models.MatchAny(any=flt["entityKeys"])))
        if flt.get("docIds"):
            must.append(models.FieldCondition(key="docId", match=models.MatchAny(any=flt["docIds"])))
        if flt.get("mainOnly"):
            must.append(models.FieldCondition(key="representation", match=models.MatchValue(value="main")))
        return models.Filter(must=must) if must else None

    def searchDense(self, vec: list[float], limit: int, flt: dict | None = None):
        return self.client.query_points(self.name, query=vec, using="dense", limit=limit,
                                        query_filter=self._filter(flt), with_payload=True).points

    def searchSparse(self, sp: dict[int, float], limit: int, flt: dict | None = None):
        q = models.SparseVector(indices=list(sp.keys()), values=list(sp.values()))
        return self.client.query_points(self.name, query=q, using="sparse", limit=limit,
                                        query_filter=self._filter(flt), with_payload=True).points

    def count(self) -> int:
        return self.client.count(self.name).count if self.client.collection_exists(self.name) else 0

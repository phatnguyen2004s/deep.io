from __future__ import annotations

import hashlib
import math
import pickle
import re
import threading
import unicodedata
from collections import Counter
from pathlib import Path

from ...ingest.enrich.entities import entityKeys, extractEntities

_TOKEN = re.compile(r"[\w%]+(?:[.,/:-][\w%]+)*", re.UNICODE)
_LOCK = threading.Lock()
_CACHE: dict[tuple, BM25Index] = {}
VERSION = "v2"
STOP = {"và", "của", "các", "là", "có", "được", "cho", "trong", "theo", "với", "về", "này", "những", "một", "đã",
        "the", "of", "and", "to", "in", "a", "is", "for", "on", "by", "bao", "nhiêu", "gì", "nào", "ai"}


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").lower()


def _syllables(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(_norm(text)) if t not in STOP]


def _words(text: str) -> list[str]:
    from pyvi import ViTokenizer

    out = []
    for line in _norm(text).splitlines():
        if line.strip():
            out += [t for t in ViTokenizer.tokenize(line).split() if _TOKEN.fullmatch(t.replace("_", "a"))]
    return [t for t in out if t not in STOP]


def tokenize(text: str, mode: str = "word") -> list[str]:
    ents = ["#" + k for k in entityKeys(extractEntities(text, withPeriods=False))]
    if mode == "syllable":
        toks = _syllables(text)
    elif mode == "word":
        toks = _words(text)
    else:
        w = _words(text)
        toks = w + [s for t in w if "_" in t for s in t.split("_")]
    return toks + ents


class BM25Index:
    def __init__(self, ids: list[str], docs: list[list[str]], k1: float = 1.2, b: float = 0.75):
        self.ids, self.k1, self.b = ids, k1, b
        self.lens = [len(d) for d in docs]
        self.avg = sum(self.lens) / max(1, len(docs))
        self.post: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(docs):
            for t, f in Counter(d).items():
                self.post.setdefault(t, []).append((i, f))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.post.items()}

    def search(self, tokens: list[str], limit: int = 50, allow: set[str] | None = None) -> list[tuple[str, float]]:
        scores: dict[int, float] = {}
        for t in set(tokens):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, f in self.post[t]:
                norm = f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
                scores[i] = scores.get(i, 0.0) + idf * norm
        ranked = sorted(scores.items(), key=lambda x: -x[1])
        out = []
        for i, s in ranked:
            if allow is not None and self.ids[i] not in allow:
                continue
            out.append((self.ids[i], s))
            if len(out) >= limit:
                break
        return out

    def mentions(self, key: str) -> bool:
        if self.exact([key], 1):
            return True
        parts = [x for x in re.split(r"[-.:/]", key.split(":", 1)[-1]) if len(x) >= 4]
        return bool(parts) and max(parts, key=len) in self.post

    def exact(self, keys: list[str], limit: int = 50) -> list[str]:
        hits: Counter = Counter()
        for k in keys:
            for i, _ in self.post.get("#" + k, []):
                hits[i] += 1
        return [self.ids[i] for i, _ in sorted(hits.items(), key=lambda x: (-x[1], self.lens[x[0]]))[:limit]]


def _signature(chunks) -> str:
    h = hashlib.sha1()
    for c in sorted(chunks, key=lambda c: c.chunkId):
        h.update(c.chunkId.encode())
    return h.hexdigest()[:16]


def loadIndex(store, mode: str = "word", cacheDir: Path | None = None) -> BM25Index:
    chunks = store.allChunks()
    sig = _signature(chunks)
    key = (id(store.conn), mode, VERSION, sig)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        path = cacheDir / f"bm25.{mode}.{VERSION}.{sig}.pkl" if cacheDir else None
        if path and path.exists():
            idx = pickle.loads(path.read_bytes())
        else:
            idx = BM25Index([c.chunkId for c in chunks], [tokenize(c.embedText, mode) for c in chunks])
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                for old in path.parent.glob(f"bm25.{mode}.*.pkl"):
                    old.unlink()
                path.write_bytes(pickle.dumps(idx))
        if len(_CACHE) > 4:
            _CACHE.clear()
        _CACHE[key] = idx
        return idx

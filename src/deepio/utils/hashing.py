import hashlib
from pathlib import Path


def sha256Bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256File(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def sha256Text(text: str) -> str:
    return sha256Bytes(text.encode("utf-8"))

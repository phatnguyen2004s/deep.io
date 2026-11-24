from __future__ import annotations

from pathlib import Path

from ..settings import loadSettings


def assetsDir(docId: str) -> Path:
    d = loadSettings().path("paths.assetsDir") / docId
    d.mkdir(parents=True, exist_ok=True)
    return d


def saveAsset(docId: str, name: str, data: bytes) -> str:
    p = assetsDir(docId) / name
    p.write_bytes(data)
    return str(p.relative_to(loadSettings().path("paths.dataDir").parent))


def resolve(relPath: str) -> Path:
    p = Path(relPath)
    return p if p.is_absolute() else loadSettings().path("paths.dataDir").parent / p


def assetUrl(relPath: str) -> str:
    base = loadSettings().path("paths.assetsDir").resolve()
    try:
        return "/assets/" + str(resolve(relPath).resolve().relative_to(base))
    except ValueError:
        return "/" + str(relPath).replace("data/assets", "assets", 1)

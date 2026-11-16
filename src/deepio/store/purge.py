from __future__ import annotations

import shutil
from pathlib import Path

from ..settings import Settings, loadSettings
from .db import Store
from .vector.qdrantStore import VectorStore


def _rmFile(p: Path) -> bool:
    if p.is_file():
        p.unlink()
        return True
    return False


def _rmDir(p: Path) -> int:
    if not p.is_dir():
        return 0
    n = sum(1 for x in p.rglob("*") if x.is_file())
    shutil.rmtree(p)
    return n


def _inside(base: Path, p: Path) -> bool:
    base, p = base.resolve(), p.resolve()
    return base in p.parents


def _ownCacheFiles(docId: str, store: Store, cacheDir: Path) -> list[Path]:
    doc = store.getDocument(docId)
    if doc is None:
        return []
    shared = set()
    for other in store.listDocuments():
        if other["docId"] != docId and (o := store.getDocument(other["docId"])) is not None:
            shared.update(o.cacheFiles)
    out = []
    for rel in dict.fromkeys(doc.cacheFiles):
        p = cacheDir / rel
        if rel not in shared and _inside(cacheDir, p):
            out.append(p)
    return out


def _traceFiles(docId: str, tracesDir: Path) -> list[Path]:
    if not tracesDir.is_dir():
        return []
    return [p for p in tracesDir.glob("*.json") if docId in p.read_text(encoding="utf-8", errors="ignore")]


def purgeDocument(docId: str, store: Store | None = None, vs: VectorStore | None = None,
                  s: Settings | None = None) -> dict:
    s = s or loadSettings()
    store = store or Store()
    vs = vs or VectorStore(s)
    meta = next((d for d in store.listDocuments() if d["docId"] == docId), None)
    if meta is None:
        raise KeyError(docId)

    dataDir = s.path("paths.dataDir")
    cacheDir = s.path("paths.cacheDir")
    tracesDir = s.path("paths.tracesDir")
    assets = s.path("paths.assetsDir") / docId
    parsed = s.path("paths.parsedDir") / f"{docId}.json"
    rendered = dataDir / "rendered" / f"{docId}.pdf"
    rawDir = s.path("paths.rawDir")
    raw = rawDir / meta["fileName"]
    for p in (assets, parsed, rendered):
        if not _inside(dataDir, p):
            raise ValueError(f"Đường dẫn ngoài thư mục dữ liệu: {p}")

    counts = store.countDocument(docId)
    points = vs.countDoc(docId)
    caches = _ownCacheFiles(docId, store, cacheDir)

    vs.deleteDoc(docId)
    store.deleteDocument(docId)

    rawOk = _inside(rawDir, raw) and not store.docIdsByFileName(meta["fileName"])
    result = {
        "docId": docId, "fileName": meta["fileName"],
        "sqlite": counts,
        "qdrantPoints": points,
        "assetFiles": _rmDir(assets),
        "parsedJson": _rmFile(parsed),
        "renderedPdf": _rmFile(rendered),
        "rawFile": _rmFile(raw) if rawOk else False,
        "cacheFiles": sum(_rmFile(p) for p in caches),
        "traceFiles": sum(_rmFile(p) for p in _traceFiles(docId, tracesDir)),
    }
    leftover = [p for p in (assets, parsed, rendered, *caches) if p.exists()] + _traceFiles(docId, tracesDir)
    if rawOk and raw.exists():
        leftover.append(raw)
    result["remaining"] = {"sqlite": store.countDocument(docId), "qdrantPoints": vs.countDoc(docId),
                           "files": len(leftover)}
    return result

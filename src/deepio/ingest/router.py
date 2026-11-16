from __future__ import annotations

import zipfile
from functools import lru_cache
from pathlib import Path

import yaml

from ..schema import DocType, SourceFormat
from ..settings import CONFIG_DIR
from .enrich.normalize import stripAccents

SUPPORTED = (".pdf", ".docx", ".txt")


class UnsupportedFormat(Exception):
    pass


def detectFormat(path: Path) -> SourceFormat:
    head = path.read_bytes()[:8]
    if head.startswith(b"%PDF"):
        return SourceFormat.PDF
    if head.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as z:
                if "word/document.xml" in z.namelist():
                    return SourceFormat.DOCX
        except zipfile.BadZipFile:
            pass
        raise UnsupportedFormat(f"{path.name}: tệp ZIP nhưng không phải DOCX (ngoài phạm vi)")
    if head.startswith((b"\xd0\xcf\x11\xe0",)):
        raise UnsupportedFormat(f"{path.name}: DOC/XLS định dạng cũ (ngoài phạm vi)")
    sample = path.read_bytes()[:4096]
    if b"\x00" in sample and not sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise UnsupportedFormat(f"{path.name}: tệp nhị phân không hỗ trợ")
    return SourceFormat.TXT


@lru_cache(maxsize=1)
def _rules() -> dict[str, list[str]]:
    return yaml.safe_load((CONFIG_DIR / "dictionaries/docTypes.yaml").read_text(encoding="utf-8"))


def detectDocType(fileName: str, title: str | None) -> DocType:
    key = stripAccents(f"{fileName} {title or ''}").lower().replace("_", " ")
    for dtype, words in _rules().items():
        if any(w in key for w in words):
            return DocType(dtype)
    return DocType.OTHER


def iterFiles(paths: list[Path]):
    for p in paths:
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in SUPPORTED and not f.name.startswith((".", "~$")):
                    yield f
        elif p.is_file():
            yield p

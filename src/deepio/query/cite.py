from __future__ import annotations

import re

from ..schema import Citation, Table
from .context import Source

_WS = re.compile(r"\s+")
PAIR = re.compile(r"\s*([^=\n]+?)\s*=\s*(\S+)")


def _n(s: str) -> str:
    return _WS.sub(" ", s.lower()).strip()


def attach(rawCitations: list[dict], sources: dict[str, Source]) -> list[Citation]:
    out = []
    for c in rawCitations:
        src = sources.get(c["sourceId"])
        if src is None:
            continue
        el = src.elements[0]
        cit = Citation(sourceId=c["sourceId"], quote=c.get("quote", ""), elementId=el.elementId, docId=el.docId,
                       fileName=el.provenance.fileName, page=el.provenance.pageStart,
                       bbox=el.provenance.locations[0].bbox if el.provenance.locations else None)
        if isinstance(el, Table) and "=" in cit.quote:
            for m in PAIR.finditer(cit.quote):
                key = _n(m.group(1))
                for line, cell in src.cells.items():
                    lk = _n(line.rpartition("=")[0])
                    if lk == key or (key and lk.endswith(key)):
                        if cell.cellId not in cit.cellIds:
                            cit.cellIds.append(cell.cellId)
                        if len(cit.cellIds) == 1:
                            cit.page = cell.page or cit.page
                            cit.bbox = cell.bbox or cit.bbox
                        break
        out.append(cit)
    return out

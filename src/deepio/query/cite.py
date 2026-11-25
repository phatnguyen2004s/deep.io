from __future__ import annotations

import re

from ..schema import Citation, Table
from .context import Source
from .locate import QuoteLocator, overlap

_WS = re.compile(r"\s+")
PAIR = re.compile(r"\s*([^=\n]+?)\s*=\s*(\S+)")


def _n(s: str) -> str:
    return _WS.sub(" ", s.lower()).strip()


def _cellFor(key: str, cells: dict) -> object | None:
    exact = None
    suffix = None
    for line, cell in cells.items():
        lk = _n(line.rpartition("=")[0])
        if lk == key:
            exact = cell
            break
        if suffix is None and key and lk.endswith(" / " + key):
            suffix = cell
    return exact or suffix


def _cellByText(quote: str, table: Table):
    best, score = None, 0.0
    for c in table.cells:
        if c.isHeader or not c.text or len(c.text) < 4:
            continue
        sc = overlap(quote, c.text) if len(quote) <= len(c.text) * 1.5 else overlap(c.text, quote)
        if sc > score:
            best, score = c, sc
    return best if score >= 0.6 else None


def attach(rawCitations: list[dict], sources: dict[str, Source], locator: QuoteLocator | None = None) -> list[Citation]:
    locator = locator or QuoteLocator()
    out = []
    for c in rawCitations:
        src = sources.get(c["sourceId"])
        if src is None:
            continue
        quote = c.get("quote", "")
        el = locator.bestElement(src.elements, quote)
        page, bbox = locator.place(el, quote) if not isinstance(el, Table) else \
            (el.provenance.shownPageStart, el.provenance.shownBbox)
        cit = Citation(sourceId=c["sourceId"], quote=quote, elementId=el.elementId, docId=el.docId,
                       fileName=el.provenance.fileName, page=page, bbox=bbox)
        if isinstance(el, Table) and "=" not in cit.quote:
            cell = _cellByText(quote, el)
            if cell is not None:
                cit.cellIds = [cell.cellId]
                cit.page = cell.page or cit.page
                cit.bbox = cell.bbox or cit.bbox
        if isinstance(el, Table) and "=" in cit.quote:
            for m in PAIR.finditer(cit.quote):
                cell = _cellFor(_n(m.group(1)), src.cells)
                if cell is None:
                    continue
                if cell.cellId not in cit.cellIds:
                    cit.cellIds.append(cell.cellId)
                if len(cit.cellIds) == 1 and cell.page is not None:
                    cit.page = cell.page
                    cit.bbox = cell.bbox or cit.bbox
        out.append(cit)
    return out

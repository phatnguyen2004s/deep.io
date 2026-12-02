from __future__ import annotations

import re

from ...schema import Document, Table
from .build import RawCell, buildTable
from .label import fold, labelKeys, tableLabels

FURNITURE_CHARS = 80
INT_RE = re.compile(r"^\d{1,4}$")


def _rowTexts(t: Table, row: int) -> list[str]:
    return [fold(c.text) for c in sorted(t.cells, key=lambda c: c.col) if c.row == row]


def _headTexts(t: Table) -> list[list[str]]:
    return [_rowTexts(t, r) for r in range(t.nHeaderRows)]


def _firstInt(t: Table, row: int) -> int | None:
    c = next((x for x in t.cells if x.row == row and x.col == 0), None)
    txt = (c.text or "").strip() if c else ""
    return int(txt) if INT_RE.match(txt) else None


def _lastInt(t: Table) -> int | None:
    for r in range(t.nRows - 1, t.nHeaderRows - 1, -1):
        v = _firstInt(t, r)
        if v is not None:
            return v
    return None


def _dataLike(t: Table) -> bool:
    head = [c.text for c in t.cells if c.isHeader and c.text.strip()]
    return bool(head) and sum(any(ch.isdigit() for ch in x) for x in head) / len(head) >= 0.5


def _furniture(els) -> bool:
    for e in els:
        txt = (e.text or "").strip()
        if isinstance(e, Table) or len(txt) > FURNITURE_CHARS or labelKeys(txt):
            return False
    return True


def continuation(prev: Table, nxt: Table, between, prevLabel: str = "", nextLabel: str = "") -> str | None:
    if prev.provenance.pageEnd is None or nxt.provenance.pageStart != prev.provenance.pageEnd + 1:
        return None
    if prev.nCols < 2 or nxt.nCols > prev.nCols or not _furniture(between):
        return None
    narrower = nxt.nCols < prev.nCols
    if labelKeys(nextLabel) and not (labelKeys(nextLabel) & labelKeys(prevLabel)):
        return None
    if nxt.caption and fold(nxt.caption) != fold(prev.caption or "") and not re.search(r"\btiep\b", fold(nxt.caption)):
        return None
    if not narrower and nxt.nHeaderRows and _headTexts(nxt) == _headTexts(prev)[:nxt.nHeaderRows]:
        return "repeatedHeader"
    last = _lastInt(prev)
    first = _firstInt(nxt, 0)
    if last is not None and first == last + 1:
        return "rowSequence"
    if narrower:
        return None
    if nxt.nHeaderRows == 0 or _dataLike(nxt):
        return "noHeader"
    return None


def _raw(t: Table, rowOffset: int = 0, skip: int = 0, header: bool = True) -> list[RawCell]:
    out = []
    for c in t.cells:
        if c.row < skip:
            continue
        out.append(RawCell(row=c.row - skip + rowOffset, col=c.col, text=c.text, rowspan=c.rowSpan, colspan=c.colSpan,
                           isHeader=True if (header and c.isHeader) else None, page=c.page, bbox=c.bbox))
    return out


def merge(prev: Table, nxt: Table, how: str) -> Table:
    skip = nxt.nHeaderRows if how == "repeatedHeader" else 0
    cells = _raw(prev) + _raw(nxt, rowOffset=prev.nRows, skip=skip, header=False)
    prov = prev.provenance.model_copy(update={"locations": prev.provenance.locations + nxt.provenance.locations})
    t = buildTable(elementId=prev.elementId, docId=prev.docId, cells=cells, provenance=prov, caption=prev.caption,
                   headingPath=prev.headingPath, order=prev.order, parentId=prev.parentId)
    t.entities = prev.entities
    t.mergedFrom = list(dict.fromkeys([*(prev.mergedFrom or [prev.elementId]), *(nxt.mergedFrom or [nxt.elementId])]))
    keep = [f for f in prev.flags + nxt.flags if f.startswith("stitch:") or f in ("rowSequenceGap", "splitRowJoined")]
    t.flags = list(dict.fromkeys(t.flags + keep + [f"restitch:{how}", "multipage"]))
    return t


def prepareTables(doc: Document) -> dict:
    from ..summarize import summarizeTables

    stats = {"merged": 0, "captions": 0}
    labels = tableLabels(doc.elements)
    els = list(doc.elements)
    out: list = []
    changed: dict[str, Table] = {}
    lastTable = None
    for el in els:
        if isinstance(el, Table) and lastTable is not None:
            prev = out[lastTable]
            between = out[lastTable + 1:]
            how = continuation(prev, el, between, labels.get(prev.elementId, ""), labels.get(el.elementId, ""))
            if how:
                out[lastTable] = merge(prev, el, how)
                changed[prev.elementId] = out[lastTable]
                stats["merged"] += 1
                continue
        out.append(el)
        if isinstance(el, Table):
            lastTable = len(out) - 1
    if changed:
        summarizeTables(list(changed.values()), None)
    for el in out:
        if isinstance(el, Table) and not (el.caption or "").strip():
            lab = labels.get(el.elementId, "")
            if labelKeys(lab):
                el.caption = lab
                stats["captions"] += 1
    doc.elements = out
    return stats

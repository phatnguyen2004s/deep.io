from __future__ import annotations

import re
import statistics

from ...schema import Table
from ..enrich.normalize import normalizeText
from .build import RawCell, buildTable, locationFor

CONT_RE = re.compile(r"\(?\s*tiếp( theo)?\s*\)?", re.IGNORECASE)


def _k(s: str) -> str:
    return re.sub(r"\s+", "", normalizeText(s or "")).lower()


def _rowsText(cells: list[RawCell], rows: range) -> list[str]:
    return [_k(c.text) for c in sorted(cells, key=lambda c: (c.row, c.col)) if c.row in rows]


def _colLefts(cells: list[RawCell], page: int | None) -> dict[int, float]:
    by: dict[int, list[float]] = {}
    for c in cells:
        if c.colspan == 1 and c.bbox is not None and (page is None or c.page == page):
            by.setdefault(c.col, []).append(c.bbox.x0)
    return {k: statistics.median(v) for k, v in by.items()}


def _aligned(prevCells: list[RawCell], cells: list[RawCell], prevPage: int, page: int, tol: float = 14.0) -> bool:
    a, b = _colLefts(prevCells, prevPage), _colLefts(cells, page)
    shared = set(a) & set(b)
    if len(shared) < max(2, min(len(a), len(b)) // 2):
        return False
    return all(abs(a[k] - b[k]) <= tol for k in shared)


def _edges(prevCells, cells, prevPage, page, heights) -> bool:
    prevB = [c.bbox.y1 for c in prevCells if c.page == prevPage and c.bbox is not None]
    newT = [c.bbox.y0 for c in cells if c.bbox is not None]
    hp, hn = heights.get(prevPage), heights.get(page)
    if not prevB or not newT or not hp or not hn:
        return False
    return max(prevB) >= 0.6 * hp and min(newT) <= 0.4 * hn


def _seqGap(merged: list[RawCell], joinRow: int) -> bool:
    col0 = {c.row: c.text.strip() for c in merged if c.col == 0}
    a, b = col0.get(joinRow - 1, ""), col0.get(joinRow, "")
    return a.isdigit() and b.isdigit() and int(b) != int(a) + 1


def tryStitch(sink, rawTables: dict, cells: list[RawCell], pageNo: int | None, cap: str | None,
              heights: dict[int, float]) -> bool:
    if not sink.doc.elements or not isinstance(sink.doc.elements[-1], Table) or pageNo is None:
        return False
    prev: Table = sink.doc.elements[-1]
    if prev.elementId not in rawTables or prev.provenance.pageEnd != pageNo - 1:
        return False
    nCols = max(c.col + c.colspan for c in cells)
    if nCols != prev.nCols:
        return False
    contCap = bool(cap and CONT_RE.search(cap))
    if cap and not contCap and cap != prev.caption:
        return False
    prevCells, prevCap = rawTables[prev.elementId]
    prevHead = _rowsText(prevCells, range(prev.nHeaderRows))
    flagged = max((c.row + c.rowspan for c in cells if c.isHeader), default=0)
    headRows = 0
    if prev.nHeaderRows and _rowsText(cells, range(prev.nHeaderRows)) == prevHead:
        headRows = prev.nHeaderRows
    elif flagged and _rowsText(cells, range(flagged)) == prevHead:
        headRows = flagged
    geometric = _aligned(prevCells, cells, pageNo - 1, pageNo) and _edges(prevCells, cells, pageNo - 1, pageNo, heights)
    if not headRows and not (contCap or geometric):
        return False
    for c in cells:
        if c.row >= headRows:
            c.isHeader = None
    offset = prev.nRows - headRows
    merged = list(prevCells)
    first = headRows
    firstCells = [c for c in cells if c.row == first]
    splitRow = bool(firstCells) and not any(c.col == 0 and c.text.strip() for c in firstCells)
    if splitRow:
        lastRow = prev.nRows - 1
        for c in firstCells:
            tgt = next((x for x in merged if x.row <= lastRow < x.row + x.rowspan and x.col == c.col), None)
            if tgt is not None:
                tgt.text = (tgt.text + " " + c.text).strip()
            else:
                c.row = lastRow
                merged.append(c)
        cells = [c for c in cells if c.row != first or c in merged]
        for c in cells:
            if c.row > first and c not in merged:
                c.row -= 1
    added = [c for c in cells if c.row >= headRows and c not in merged]
    for c in added:
        c.row += offset
        merged.append(c)
    locs = prev.provenance.locations + locationFor(added or cells)
    t = buildTable(elementId=prev.elementId, docId=prev.docId, cells=merged,
                    provenance=prev.provenance.model_copy(update={"locations": locs}), caption=prevCap,
                    headingPath=prev.headingPath, order=prev.order, parentId=prev.parentId)
    t.entities = prev.entities
    t.mergedFrom = list(dict.fromkeys([*(prev.mergedFrom or [prev.elementId]), f"{prev.elementId}+p{pageNo}"]))
    how = "repeatedHeader" if headRows else ("continuationCaption" if contCap else "geometry")
    carry = [f for f in prev.flags if f.startswith("stitch:") or f in ("rowSequenceGap", "splitRowJoined")]
    t.flags = t.flags + list(dict.fromkeys(carry + [f"stitch:{how}"]))
    if splitRow:
        t.flags.append("splitRowJoined")
    if _seqGap(merged, prev.nRows):
        t.flags.append("rowSequenceGap")
    if "multipage" not in t.flags:
        t.flags.append("multipage")
    sink.doc.elements[-1] = t
    rawTables[prev.elementId] = (merged, prevCap)
    return True

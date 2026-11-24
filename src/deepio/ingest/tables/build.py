from __future__ import annotations

import html
import re
from dataclasses import dataclass

from ...schema import BBox, Cell, Location, Provenance, Table
from ...utils.ids import cellId
from ..enrich.normalize import normalizeText
from ..enrich.numbers import fmtMachine, numberStyle, parseQuantity

TOTAL_RE = re.compile(r"^(tổng|cộng|total)\b", re.IGNORECASE)
IP_RE = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
RATE_RE = re.compile(r"tỷ lệ|tỉ lệ|%|bình quân|\brate\b|\bavg\b", re.IGNORECASE)


@dataclass
class RawCell:
    row: int
    col: int
    text: str
    rowspan: int = 1
    colspan: int = 1
    isHeader: bool | None = None
    page: int | None = None
    bbox: BBox | None = None


def _grid(cells: list[RawCell]) -> tuple[int, int, dict[tuple[int, int], RawCell]]:
    owner: dict[tuple[int, int], RawCell] = {}
    nRows = nCols = 0
    for c in cells:
        for r in range(c.row, c.row + c.rowspan):
            for k in range(c.col, c.col + c.colspan):
                owner[(r, k)] = c
        nRows = max(nRows, c.row + c.rowspan)
        nCols = max(nCols, c.col + c.colspan)
    return nRows, nCols, owner


def _guessHeaderRows(cells: list[RawCell], nRows: int, nCols: int, owner) -> int:
    flagged = {c.row for c in cells if c.isHeader}
    if flagged:
        n = 0
        while n in flagged:
            n += 1
        span = max((c.row + c.rowspan for c in cells if c.isHeader and c.row < n), default=n)
        return max(n, span)
    first = [owner.get((0, k)) for k in range(nCols)]
    if not first or any(c is None for c in first):
        return 1 if nRows > 1 else 0
    if any(parseQuantity(c.text) is not None for c in first if c.col > 0):
        return 0
    return max(c.row + c.rowspan for c in first)


def buildTable(*, elementId: str, docId: str, cells: list[RawCell], provenance: Provenance,
                caption: str | None, headingPath: list[str], order: int, parentId: str | None,
                rowHeaderCols: int = 1) -> Table:
    for c in cells:
        c.text = normalizeText(c.text)
    nRows, nCols, owner = _grid(cells)
    nHead = _guessHeaderRows(cells, nRows, nCols, owner)
    style = numberStyle([c.text for c in cells if c.row >= nHead and c.col >= rowHeaderCols])

    def colPath(k: int) -> list[str]:
        out: list[str] = []
        for r in range(nHead):
            c = owner.get((r, k))
            if c and c.text and (not out or out[-1] != c.text):
                out.append(c.text)
        return out

    def _rowPath(r: int, width: int) -> list[str]:
        out: list[str] = []
        for k in range(min(width, nCols)):
            c = owner.get((r, k))
            if c and c.text and (not out or out[-1] != c.text):
                out.append(c.text)
        return out

    width = rowHeaderCols
    while width < nCols - 1:
        paths = [tuple(_rowPath(r, width)) for r in range(nHead, nRows)]
        if len(set(paths)) == len(paths):
            break
        width += 1
    rowPaths = {r: _rowPath(r, width) for r in range(nRows)}

    def rowPath(r: int) -> list[str]:
        return rowPaths.get(r, [])

    outCells: list[Cell] = []
    flags: list[str] = []
    for c in sorted(cells, key=lambda x: (x.row, x.col)):
        header = c.row < nHead
        q = None if header else parseQuantity(c.text, style)
        outCells.append(Cell(
            cellId=cellId(elementId, c.row, c.col), row=c.row, col=c.col, rowSpan=c.rowspan, colSpan=c.colspan,
            isHeader=header, text=c.text, quantity=q,
            colPath=[] if header else colPath(c.col), rowPath=[] if header else rowPath(c.row),
            page=c.page, bbox=c.bbox,
        ))

    records = []
    for r in range(nHead, nRows):
        rec = {}
        for k in range(nCols):
            c = owner.get((r, k))
            if c is None:
                continue
            key = " / ".join(colPath(k)) or f"Cột {k + 1}"
            q = parseQuantity(c.text, style)
            rec[key] = q.value if (q and k >= rowHeaderCols) else c.text
        records.append(rec)

    flags += validateTotals(outCells, nHead, nRows, nCols, rowHeaderCols)
    if style:
        flags.append(f"numberFormat:{style}")
    pages = sorted({c.page for c in cells if c.page is not None})
    text = linearize(outCells, caption)
    return Table(
        elementId=elementId, docId=docId, headingPath=headingPath, parentId=parentId, order=order,
        text=text, provenance=provenance, caption=caption, nRows=nRows, nCols=nCols, nHeaderRows=nHead,
        cells=outCells, contentHtml=toHtml(outCells, nRows), contentRecords=records,
        flags=flags + (["multipage"] if len(pages) > 1 else []),
    )


def toHtml(cells: list[Cell], nRows: int) -> str:
    parts = ["<table>"]
    for r in range(nRows):
        parts.append("<tr>")
        for c in (x for x in cells if x.row == r):
            tag = "th" if c.isHeader else "td"
            a = (f' rowspan="{c.rowSpan}"' if c.rowSpan > 1 else "") + (f' colspan="{c.colSpan}"' if c.colSpan > 1 else "")
            parts.append(f"<{tag}{a}>{html.escape(c.text)}</{tag}>")
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def toMarkdown(cells: list[Cell], nRows: int, nCols: int) -> str:
    owner = {}
    for c in cells:
        for r in range(c.row, c.row + c.rowSpan):
            for k in range(c.col, c.col + c.colSpan):
                owner[(r, k)] = c
    lines = []
    for r in range(nRows):
        lines.append("| " + " | ".join((owner[(r, k)].text if (r, k) in owner else "") for k in range(nCols)) + " |")
        if r == 0:
            lines.append("|" + "---|" * nCols)
    return "\n".join(lines)


def cellLine(c: Cell) -> str:
    v = fmtMachine(c.quantity.value) + ("%" if c.quantity.unit == "%" else "") if c.quantity else c.text
    key = " / ".join([*c.rowPath, *c.colPath]) or f"r{c.row}c{c.col}"
    return f"{key} = {v}"


def linearize(cells: list[Cell], caption: str | None) -> str:
    lines = [caption] if caption else []
    for c in cells:
        if c.isHeader or not c.text:
            continue
        if c.rowPath and c.text in c.rowPath and c.col < len(c.rowPath):
            continue
        lines.append(cellLine(c))
    return "\n".join(lines)


def validateTotals(cells: list[Cell], nHead: int, nRows: int, nCols: int, rhc: int) -> list[str]:
    flags: list[str] = []
    checked = 0
    by = {(c.row, c.col): c for c in cells}
    paths: dict[int, list[str]] = {}
    for c in cells:
        if not c.isHeader and c.colPath and c.col not in paths:
            paths[c.col] = c.colPath

    def isRate(k: int) -> bool:
        return bool(RATE_RE.search(" ".join(paths.get(k, []))))

    def qv(r: int, k: int) -> float | None:
        c = by.get((r, k))
        return c.quantity.value if c is not None and c.quantity and c.quantity.unit != "%" else None

    totalRows = [r for r in range(nHead, nRows)
                 if any((c := by.get((r, k))) and TOTAL_RE.match(c.text.strip()) for k in range(rhc))]
    for i, tr in enumerate(totalRows):
        start = (totalRows[i - 1] + 1) if i else nHead
        for k in range(rhc, nCols):
            tot = qv(tr, k)
            if tot is None or isRate(k):
                continue
            vals = [v for r in range(start, tr) if (v := qv(r, k)) is not None]
            if not vals:
                continue
            checked += 1
            if abs(sum(vals) - tot) > 0.5:
                flags.append(f"totalMismatch:r{tr}c{k}")
    for k in range(rhc, nCols):
        path = paths.get(k, [])
        if len(path) != 1 or not TOTAL_RE.match(path[0]):
            continue
        word = TOTAL_RE.sub("", path[0]).strip().lower()
        others = [j for j in range(rhc, nCols) if j != k and not isRate(j) and paths.get(j)
                  and not TOTAL_RE.match(paths[j][-1])]
        members = [j for j in others if word and paths[j][-1].strip().lower() == word] or others
        if not members:
            continue
        for r in range(nHead, nRows):
            tot = qv(r, k)
            vals = [qv(r, j) for j in members]
            if tot is None or any(v is None for v in vals):
                continue
            checked += 1
            if abs(sum(vals) - tot) > 0.5:
                flags.append(f"totalColMismatch:r{r}c{k}")
    if any(not c.isHeader and c.col >= rhc and c.quantity is None and re.fullmatch(r"[\d.,\s%+-]*\d[\d.,\s%+-]*", c.text)
           and not IP_RE.fullmatch(c.text.strip()) for c in cells):
        flags.append("unparsedNumber")
    if checked and not any(f.startswith("total") for f in flags):
        flags.append("totalsOk")
    return flags


def locationFor(cells: list[RawCell]) -> list[Location]:
    byPage: dict[int | None, list[BBox]] = {}
    for c in cells:
        if c.bbox is not None:
            byPage.setdefault(c.page, []).append(c.bbox)
    locs = []
    for p, boxes in sorted(byPage.items(), key=lambda x: (x[0] or 0)):
        locs.append(Location(page=p, bbox=BBox(x0=min(b.x0 for b in boxes), y0=min(b.y0 for b in boxes),
                                                 x1=max(b.x1 for b in boxes), y1=max(b.y1 for b in boxes))))
    return locs

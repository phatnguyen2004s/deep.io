from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..ingest.enrich.entities import joinSplitHex
from ..ingest.enrich.numbers import numbersInText
from ..ingest.imageQuality import LOWRES_NOTE, UNREADABLE_NOTE
from ..ingest.tables.build import cellLine, toMarkdown
from ..schema import Cell, Chart, Chunk, Element, Figure, Table
from .guard import INJECTION_NOTE, stripInjection
from .retrieve.hybrid import Candidate

SCAN_NOTE = "Văn bản nhận dạng từ trang scan (OCR), có thể sai chính tả."


@dataclass
class Source:
    sid: str
    elementIds: list[str]
    elements: list[Element]
    chunkIds: list[str]
    fileName: str
    header: str
    body: str
    display: str
    cells: dict[str, Cell] = field(default_factory=dict)
    numbers: list[float] = field(default_factory=list)
    isEstimate: bool = False
    rerank: float | None = None
    injected: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return f"{self.header}\n{self.body}"


def _loc(el: Element) -> str:
    p = el.provenance
    if p.shownPageStart:
        a, b = p.shownPageStart, p.shownPageEnd
        return f"tr. {a}" + (f"–{b}" if b and b != a else "")
    loc = p.locations[0] if p.locations else None
    if loc and loc.lineStart:
        return f"dòng {loc.lineStart}–{loc.lineEnd}"
    return ""


def _spanLoc(ch: Chunk) -> str:
    a, b = ch.payload.pageStart, ch.payload.pageEnd
    if not a:
        return ""
    return f"tr. {a}" + (f"–{b}" if b and b != a else "")


_TITLE = re.compile(r"^Tài liệu: (.+?) \(")


def _docTitle(ch: Chunk) -> str:
    m = _TITLE.match(ch.embedText or "")
    t = m.group(1).strip() if m else ""
    return "" if not t or t == ch.payload.fileName else t


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").split())


def _rowMatch(rowPath: list[str], q: str) -> int:
    return sum(1 for p in rowPath if p and len(_fold(p)) > 1 and _fold(p) in q)


def _tableMarkdown(t: Table, sel: list[Cell]) -> str:
    order = list(dict.fromkeys(x.row for x in sel))
    head = sorted({c.row for c in t.cells if c.isHeader and c.row not in order})
    rows = head + order
    remap = {r: i for i, r in enumerate(rows)}
    picked = [c for c in t.cells if c.row in remap]
    cells = [c.model_copy(update={"row": remap[c.row], "rowSpan": 1}) for c in picked]
    return toMarkdown(cells, len(rows), t.nCols)


def _rowKeys(t: Table, row: int) -> list[str]:
    return [_fold(c.text) for c in t.cells if c.row == row and not c.isHeader and c.text and len(_fold(c.text)) >= 4
            and any(ch.isalpha() for ch in c.text) and (not any(ch.isdigit() for ch in c.text) or len(c.text) >= 8)]


def _matchedRows(els: list[Element], fq: str, body: str, limit: int = 4) -> tuple[str, dict[str, Cell]]:
    if not fq:
        return "", {}
    fb = _fold(body)
    parts, cells = [], {}
    for t in els:
        if not isinstance(t, Table):
            continue
        rows = sorted({c.row for c in t.cells if not c.isHeader})
        hits = []
        for r in rows:
            keys = [k for k in _rowKeys(t, r) if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", fq)]
            if keys:
                hits.append((max(len(k) for k in keys), r, keys))
        hits.sort(key=lambda x: -x[0])
        heads = [_fold(c.text) for c in t.cells if c.isHeader and c.text]
        headed = bool(heads) and all(h in fb for h in heads)
        pick = [r for _, r, keys in hits[:limit] if not headed or not all(f"| {k} |" in fb for k in keys)]
        if not pick:
            continue
        sel = [c for c in t.cells if c.row in pick and not c.isHeader and c.text]
        parts.append(f"(Hàng của {t.caption or 'bảng'} khớp câu hỏi)\n{_tableMarkdown(t, sel)}")
        cells.update({cellLine(c): c for c in sel})
    return "\n".join(parts), cells


def buildSources(cands: list[Candidate], chunks: dict[str, Chunk], elements: dict[str, Element],
                  maxSources: int = 6, maxChars: int = 7000, question: str = "", tableFormat: str = "cells",
                  rowExpand: bool = False) -> list[Source]:
    fq = _fold(question)
    sources: list[Source] = []
    byKey: dict[str, Source] = {}
    used = 0
    for c in cands:
        ch = chunks.get(c.chunkId)
        if ch is None:
            continue
        els = [elements[e] for e in ch.elementIds if e in elements]
        if not els:
            continue
        span = ch.payload.chunker != "docBased"
        key = ch.chunkId if span else "|".join(ch.elementIds)
        main = els[0]
        if span:
            body, cells = ch.displayText, {}
            if rowExpand:
                extra, extraCells = _matchedRows(els, fq, body)
                if extra:
                    body += "\n" + extra
                    cells.update(extraCells)
            est = any(p.isEstimate for e in els if isinstance(e, Chart) for s_ in e.series for p in s_.points)
        elif isinstance(main, Table):
            rows = (ch.payload.rowStart, ch.payload.rowEnd)
            sel = [x for x in main.cells if not x.isHeader and x.text and
                   (rows[0] is None or rows[0] <= x.row <= rows[1])]
            focus = c.extras.get("rows") or set()
            hit = {x.row: _rowMatch(x.rowPath, fq) for x in sel} if fq else {}
            if focus or any(hit.values()):
                sel = sorted(sel, key=lambda x: (-hit.get(x.row, 0), x.row not in focus, x.row, x.col))
            cells = {cellLine(x): x for x in sel}
            if tableFormat == "markdown":
                body = "\n".join([main.caption or "Bảng", _tableMarkdown(main, sel)])
            else:
                lines = [cellLine(x) for x in sel if not (x.col < len(x.rowPath) and x.text in x.rowPath)]
                body = "\n".join([main.caption or "Bảng"] + lines)
            if any(f.startswith("totalMismatch") for f in main.flags):
                body += "\n(Lưu ý: hàng Tổng không khớp tổng các hàng, cần soát lại.)"
            est = False
        elif isinstance(main, Chart):
            body, cells = main.text, {}
            est = any(p.isEstimate for s in main.series for p in s.points)
            src = "đọc từ dữ liệu gốc của biểu đồ" if main.valueSource and main.valueSource.value == "chartXml" else \
                "trích từ ảnh biểu đồ" + (", có giá trị ước lượng" if est else "")
            body += f"\n(Nguồn số liệu: {src}.)"
        elif isinstance(main, Figure):
            body, cells, est = main.caption or main.text or "Hình", {}, False
        else:
            body, cells, est = "\n".join(e.text for e in els), {}, False
        flags = {f for e in els for f in getattr(e, "flags", [])}
        notes = []
        if "unreadable" in flags:
            notes.append(UNREADABLE_NOTE)
        if "lowResolution" in flags:
            notes.append(LOWRES_NOTE)
        if "scan" in flags:
            notes.append(SCAN_NOTE)
        body, removed = stripInjection(joinSplitHex(body))
        if removed:
            notes.append(INJECTION_NOTE)
        if notes:
            body += "\n(" + " ".join(notes) + ")"
        if key in byKey:
            s = byKey[key]
            if isinstance(main, Table) and body not in s.body:
                extra = [ln for ln in body.splitlines()[1:] if ln not in s.body]
                s.body += "\n" + "\n".join(extra)
                s.cells.update(cells)
                s.chunkIds.append(c.chunkId)
                s.display += "\n" + ch.displayText
            continue
        if len(sources) >= maxSources or used + len(body) > maxChars and sources:
            continue
        sid = f"S{len(sources) + 1}"
        head = "" if span else " > ".join(main.headingPath)
        title = _docTitle(ch)
        loc = _spanLoc(ch) if span else _loc(main)
        header = f"[{sid}] {main.provenance.fileName}" + (f" | Tài liệu: {title}" if title else "") + \
                 (f" | {loc}" if loc else "") + \
                 (f" | Mục: {head}" if head else "")
        s = Source(sid=sid, elementIds=ch.elementIds, elements=els, chunkIds=[c.chunkId],
                   fileName=main.provenance.fileName, header=header, body=body,
                   display=stripInjection(joinSplitHex(ch.displayText))[0], cells=cells, isEstimate=est, rerank=c.rerank,
                   injected=removed)
        sources.append(s)
        byKey[key] = s
        used += len(body)
    for s in sources:
        s.numbers = numbersInText(s.body) + numbersInText(s.display)
    return sources


_DQ = re.compile(r'"([^"\n]*)"')


def curlyQuotes(text: str) -> str:
    return _DQ.sub(r"“\1”", text).replace('"', "”")


def renderContext(sources: list[Source]) -> str:
    return "\n\n".join(curlyQuotes(s.text) for s in sources)

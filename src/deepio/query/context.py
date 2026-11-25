from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ingest.enrich.numbers import numbersInText
from ..ingest.tables.build import cellLine
from ..schema import Cell, Chart, Chunk, Element, Table
from .retrieve.hybrid import Candidate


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


def buildSources(cands: list[Candidate], chunks: dict[str, Chunk], elements: dict[str, Element],
                  maxSources: int = 6, maxChars: int = 7000) -> list[Source]:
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
        key = "|".join(ch.elementIds)
        main = els[0]
        if isinstance(main, Table):
            rows = (ch.payload.rowStart, ch.payload.rowEnd)
            sel = [x for x in main.cells if not x.isHeader and x.text and
                   (rows[0] is None or rows[0] <= x.row <= rows[1])]
            focus = c.extras.get("rows") or set()
            if focus:
                sel = sorted(sel, key=lambda x: (x.row not in focus, x.row, x.col))
            lines = [cellLine(x) for x in sel if not (x.col < len(x.rowPath) and x.text in x.rowPath)]
            cells = {cellLine(x): x for x in sel}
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
        else:
            body, cells, est = "\n".join(e.text for e in els), {}, False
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
        head = " > ".join(main.headingPath)
        header = f"[{sid}] {main.provenance.fileName}" + (f" | {_loc(main)}" if _loc(main) else "") + \
                 (f" | Mục: {head}" if head else "")
        s = Source(sid=sid, elementIds=ch.elementIds, elements=els, chunkIds=[c.chunkId],
                   fileName=main.provenance.fileName, header=header, body=body, display=ch.displayText,
                   cells=cells, isEstimate=est, rerank=c.rerank)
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

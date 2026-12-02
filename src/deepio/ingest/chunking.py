from __future__ import annotations

from ..schema import Chart, Chunk, ChunkPayload, Document, Entities, Figure, Heading, Table
from .enrich.entities import entityKeys, extractEntities
from .imageQuality import UNREADABLE_NOTE
from .tables.build import cellLine, toMarkdown

MAX_CHARS = 900
TABLE_CHARS = 1500


def _prefix(doc: Document, headingPath: list[str], periods: str) -> str:
    parts = [f"Tài liệu: {doc.title or doc.fileName} ({doc.fileName})"]
    if headingPath:
        parts.append("Mục: " + " > ".join(headingPath))
    if periods:
        parts.append("Kỳ: " + periods)
    return " | ".join(parts)


def _mergeEntities(items: list[Entities]) -> Entities:
    out = Entities()
    for e in items:
        for f in type(e).model_fields:
            cur = getattr(out, f)
            for v in getattr(e, f):
                if v not in cur:
                    cur.append(v)
    return out


def _payload(doc: Document, el, ents: Entities, docPeriods, **extra) -> ChunkPayload:
    periods = ents.periods or docPeriods
    return ChunkPayload(
        docId=doc.docId, fileName=doc.fileName, docType=doc.docType, elementType=el.elementType,
        headingPath=el.headingPath, pageStart=el.provenance.shownPageStart, pageEnd=el.provenance.shownPageEnd,
        periodStart=min(p.start for p in periods).isoformat() if periods else None,
        periodEnd=max(p.end for p in periods).isoformat() if periods else None,
        entityKeys=entityKeys(ents), **extra,
    )


def rowGroups(t: Table, dataRows: list[int], budget: int = TABLE_CHARS) -> list[list[int]]:
    width: dict[int, int] = {}
    head = 4 * t.nCols
    for c in t.cells:
        if c.isHeader:
            head += len(c.text) + 3
        else:
            width[c.row] = width.get(c.row, 2) + len(c.text) + 3
    groups, cur, size = [], [], head
    for r in dataRows:
        w = width.get(r, 2)
        if cur and size + w > budget:
            groups.append(cur)
            cur, size = [], head
        cur.append(r)
        size += w
    if cur:
        groups.append(cur)
    return groups or [[]]


def chunkDocument(doc: Document, minChars: int = 0, tableChars: int = TABLE_CHARS) -> list[Chunk]:
    docEnts = extractEntities(f"{doc.title or ''} {doc.fileName.replace('_', ' ')}")
    docPeriods = docEnts.periods
    periodLabel = ", ".join(p.label for p in docPeriods)
    chunks: list[Chunk] = []
    counter = [0]

    def newId() -> str:
        counter[0] += 1
        return f"{doc.docId}_c{counter[0]}"

    buf: list = []

    def flushText():
        nonlocal buf
        if not buf:
            return
        el0 = buf[0]
        body = "\n".join(("- " if e.elementType.value == "listItem" else "") + e.text for e in buf)
        head = " > ".join(el0.headingPath)
        display = (f"{head}\n{body}" if head else body)
        ents = _mergeEntities([e.entities for e in buf])
        payload = _payload(doc, el0, ents, docPeriods)
        payload.pageEnd = max((e.provenance.shownPageEnd or 0) for e in buf) or payload.pageEnd
        chunks.append(Chunk(chunkId=newId(), elementIds=[e.elementId for e in buf],
                            embedText=_prefix(doc, el0.headingPath, periodLabel) + "\n" + body,
                            displayText=display, payload=payload, entities=ents))
        buf = []

    for el in doc.elements:
        if isinstance(el, Heading):
            flushText()
            continue
        if isinstance(el, (Table, Chart, Figure)):
            flushText()
        if isinstance(el, Table):
            chunks.extend(_tableChunks(doc, el, newId, periodLabel, docPeriods, tableChars))
            continue
        if isinstance(el, Chart):
            ents = el.entities
            body = (el.summaryText or "") + "\n" + el.text
            main = Chunk(chunkId=newId(), elementIds=[el.elementId],
                         embedText=_prefix(doc, el.headingPath, periodLabel) + "\n" + body,
                         displayText=el.text, payload=_payload(doc, el, ents, docPeriods), entities=ents)
            chunks.append(main)
            chunks.extend(_chartReprs(doc, el, main, newId, periodLabel))
            continue
        if isinstance(el, Figure):
            if el.caption:
                shown = el.caption + ("\n(" + UNREADABLE_NOTE + ")" if "unreadable" in el.flags else "")
                chunks.append(Chunk(chunkId=newId(), elementIds=[el.elementId],
                                    embedText=_prefix(doc, el.headingPath, periodLabel) + "\n" + shown,
                                    displayText=shown, payload=_payload(doc, el, el.entities, docPeriods)))
            continue
        if buf and (buf[0].parentId != el.parentId or sum(len(e.text) for e in buf) + len(el.text) > MAX_CHARS):
            flushText()
        buf.append(el)
    flushText()
    return mergeSmall(chunks, minChars) if minChars else chunks


def _textMain(c: Chunk) -> bool:
    return c.payload.representation == "main" and c.payload.elementType.value in ("paragraph", "listItem")


def _near(a: Chunk, b: Chunk) -> bool:
    pa, pb = a.payload.pageEnd or a.payload.pageStart, b.payload.pageStart
    return pa is None or pb is None or abs(pb - pa) <= 1


def _join(group: list[Chunk]) -> Chunk:
    if len(group) == 1:
        return group[0]
    head = group[0]
    body = "\n".join(c.embedText.split("\n", 1)[1] if "\n" in c.embedText else c.embedText for c in group[1:])
    payload = head.payload.model_copy(update={
        "pageEnd": max((c.payload.pageEnd or c.payload.pageStart or 0) for c in group) or head.payload.pageEnd,
        "entityKeys": list(dict.fromkeys(k for c in group for k in c.payload.entityKeys))})
    return Chunk(chunkId=head.chunkId, elementIds=[e for c in group for e in c.elementIds],
                 embedText=head.embedText + "\n" + body, displayText="\n".join(c.displayText for c in group),
                 payload=payload, entities=_mergeEntities([c.entities for c in group]))


def mergeSmall(chunks: list[Chunk], minChars: int) -> list[Chunk]:
    groups: list[list[Chunk]] = []
    for c in chunks:
        last = groups[-1] if groups else None
        if (last and _textMain(c) and _textMain(last[-1]) and _near(last[-1], c)
                and sum(len(x.displayText) for x in last) < minChars):
            last.append(c)
        else:
            groups.append([c])
    if len(groups) > 1:
        tail, prev = groups[-1], groups[-2]
        if (all(_textMain(c) for c in tail + prev[-1:]) and sum(len(x.displayText) for x in tail) < minChars
                and _near(prev[-1], tail[0])):
            groups.pop()
            groups[-1] = prev + tail
    return [_join(g) for g in groups]


def _tableChunks(doc: Document, t: Table, newId, periodLabel: str, docPeriods, tableChars: int = TABLE_CHARS) -> list[Chunk]:
    dataRows = sorted({c.row for c in t.cells if not c.isHeader})
    groups = rowGroups(t, dataRows, tableChars)
    headerCells = [c for c in t.cells if c.isHeader]
    out = []
    for gi, rows in enumerate(groups):
        rowset = set(rows)
        cells = headerCells + [c for c in t.cells if c.row in rowset]
        remap = {r: i for i, r in enumerate(sorted({c.row for c in cells}))}
        mdCells = [c.model_copy(update={"row": remap[c.row], "rowSpan": min(c.rowSpan, len(remap) - remap[c.row])})
                    for c in cells]
        md = toMarkdown(mdCells, len(remap), t.nCols)
        part = f" (phần {gi + 1}/{len(groups)})" if len(groups) > 1 else ""
        cap = (t.caption or "Bảng") + part
        lines = "\n".join(cellLine(c) for c in cells if not c.isHeader and c.text and not (c.col < len(c.rowPath) and c.text in c.rowPath))
        cols = " | ".join(dict.fromkeys(" / ".join(c.colPath) for c in t.cells if not c.isHeader and c.colPath))
        embed = (f"{_prefix(doc, t.headingPath, periodLabel)}\n{cap}\nCột: {cols}\n"
                 f"{t.summaryText or ''}\n{lines}")
        ents = extractEntities(md + " " + cap)
        payload = _payload(doc, t, ents, docPeriods, rowStart=rows[0] if rows else None,
                           rowEnd=rows[-1] if rows else None)
        pages = sorted({c.page for c in cells if c.page and not c.isHeader})
        if pages:
            payload.pageStart, payload.pageEnd = pages[0], pages[-1]
        main = Chunk(chunkId=newId(), elementIds=[t.elementId], embedText=embed,
                     displayText=f"{cap}\n{md}", payload=payload, entities=ents)
        out.append(main)
        out.extend(_rowReprs(doc, t, main, rows, newId, periodLabel))
    if out:
        head = (f"{_prefix(doc, t.headingPath, periodLabel)}\n{t.caption or 'Bảng'}\n"
                f"Cột: {' | '.join(dict.fromkeys(' / '.join(c.colPath) for c in t.cells if not c.isHeader and c.colPath))}"
                f"\nHàng: {', '.join(dict.fromkeys(' / '.join(c.rowPath) for c in t.cells if c.rowPath))[:600]}\n"
                f"{t.summaryText or ''}")
        out.append(_repr(out[0], newId(), "summary", head))
    return out


def _repr(parent: Chunk, chunkId: str, kind: str, text: str, **extra) -> Chunk:
    payload = parent.payload.model_copy(update={"representation": kind, "parentChunkId": parent.chunkId, **extra})
    return Chunk(chunkId=chunkId, elementIds=parent.elementIds, embedText=text, displayText=text, payload=payload,
                 entities=extractEntities(text, withPeriods=False))


def _rowReprs(doc: Document, t: Table, parent: Chunk, rows: list[int], newId, periodLabel: str) -> list[Chunk]:
    if len(rows) < 2:
        return []
    out = []
    cap = t.caption or "Bảng"
    for r in rows:
        cells = [c for c in t.cells if c.row == r and not c.isHeader and c.text]
        if not cells:
            continue
        label = " / ".join(dict.fromkeys(x for c in cells for x in c.rowPath)) or f"hàng {r}"
        vals = "; ".join(f"{' / '.join(c.colPath) or f'cột {c.col}'} = {c.text}" for c in cells
                         if not (c.col < len(c.rowPath) and c.text in c.rowPath))
        text = f"{_prefix(doc, t.headingPath, periodLabel)}\n{cap}\n{label}: {vals}"
        page = next((c.page for c in cells if c.page), None)
        extra = {"rowStart": r, "rowEnd": r}
        if page:
            extra |= {"pageStart": page, "pageEnd": page}
        out.append(_repr(parent, newId(), "row", text, **extra))
    return out


def _chartReprs(doc: Document, ch: Chart, parent: Chunk, newId, periodLabel: str) -> list[Chunk]:
    name = ch.caption or ch.title or "Biểu đồ"
    pre = _prefix(doc, ch.headingPath, periodLabel)
    out = [_repr(parent, newId(), "summary", f"{pre}\n{name}\n{ch.summaryText or ''}")]
    cats: dict[str, list[str]] = {}
    for s in ch.series:
        for p in s.points:
            if p.value is not None:
                cats.setdefault(p.category, []).append(f"{s.name} = {p.value:g}")
    if len(cats) > 1:
        for cat, vals in cats.items():
            out.append(_repr(parent, newId(), "row", f"{pre}\n{name}\n{cat}: " + "; ".join(vals)))
    return out

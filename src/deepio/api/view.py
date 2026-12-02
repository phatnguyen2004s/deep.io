from __future__ import annotations

import html
import re
from functools import lru_cache

from ..query.trail import TYPE_LABEL
from ..schema import Answer, Chart, Element, Table, Trace
from ..store.assets import assetUrl
from ..store.db import Store

STATUS_LABEL = {"verified": "Đã kiểm chứng", "estimate": "Có giá trị ước lượng", "partial": "Kiểm chứng một phần",
                "refused": "Từ chối trả lời", "clarify": "Cần làm rõ"}
PAIR = re.compile(r"\s*([^=\n]+?)\s*(?:=|≈)\s*([^\s]+)")
_WS = re.compile(r"\s+")


def _n(s: str) -> str:
    return _WS.sub(" ", (s or "").lower()).strip()


def vi(v: float | None) -> str:
    if v is None:
        return ""
    if float(v).is_integer():
        return f"{int(v):,}".replace(",", ".")
    return f"{v:,.2f}".rstrip("0").rstrip(".").replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def statusOf(ans: Answer, sources) -> str:
    if ans.status.value == "clarify":
        return "clarify"
    if ans.status.value == "refused":
        return "refused"
    if ans.status.value == "partial":
        return "partial"
    cited = {c.sourceId for c in ans.citations}
    if any(s.isEstimate for s in sources if s.sid in cited):
        return "estimate"
    return "verified"


def answerHtml(text: str, cited: list[str] | None = None) -> str:
    text = text or ""
    if cited and not re.search(r"\[S\d+\]", text):
        text = text.rstrip() + " " + "".join(f"[{sid}]" for sid in cited)
    from .render import renderAnswer

    return renderAnswer(text)


@lru_cache(maxsize=16)
def _pdf(path: str):
    import pymupdf

    return pymupdf.open(path)


def _page(path: str | None, page: int):
    if not path:
        return None
    try:
        return _pdf(path)[page - 1]
    except Exception:
        return None


def _r(r) -> list[float]:
    return [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]


def _quoteBoxes(pdfPath: str | None, page: int, quote: str, within: list[float] | None = None) -> list[list[float]]:
    pg = _page(pdfPath, page)
    if pg is None or not quote:
        return []
    q = quote.strip().strip("…").strip()

    def find(cand):
        rects = pg.search_for(cand) if len(cand) >= 6 else []
        if within:
            rects = [r for r in rects if r.y0 >= within[1] - 3 and r.y1 <= within[3] + 3] or rects
        return rects

    rects = find(q)
    if rects:
        return [_r(r) for r in rects[:8]]
    words = q.split()
    head, tail = find(" ".join(words[:6])), find(" ".join(words[-6:])) if len(words) > 6 else []
    if head and tail and tail[0].y0 >= head[0].y0:
        h, t = head[0], tail[0]
        if abs(t.y0 - h.y0) < 2:
            return [_r(h | t)]
        left, right = (within[0], within[2]) if within else (56.0, pg.rect.width - 56)
        boxes = [[round(h.x0, 1), round(h.y0, 1), round(right, 1), round(h.y1, 1)]]
        if t.y0 - h.y1 > 2:
            boxes.append([round(left, 1), round(h.y1, 1), round(right, 1), round(t.y0, 1)])
        boxes.append([round(left, 1), round(t.y0, 1), round(t.x1, 1), round(t.y1, 1)])
        return boxes
    if head:
        return [_r(r) for r in head[:2]]
    return []


def _cellBoxesRendered(pdfPath: str | None, page: int, cells, within: list[float] | None) -> list[list[float]]:
    pg = _page(pdfPath, page)
    if pg is None:
        return []
    out = []
    for c in cells:
        rects = [r for r in pg.search_for(c.text) if not within or (within[1] - 3 <= r.y0 <= within[3] + 3)]
        rowRects = []
        for label in c.rowPath[:1]:
            rowRects = [r for r in pg.search_for(label) if not within or (within[1] - 3 <= r.y0 <= within[3] + 3)]
        if rowRects and rects:
            rects = sorted(rects, key=lambda r: min(abs(r.y0 - rr.y0) for rr in rowRects))
        if rects:
            out.append(_r(rects[0]))
    return out


def _txtView(meta: dict, el: Element, cells) -> dict | None:
    from ..ingest.parsers.txtParser import decodeBytes

    path = meta.get("sourcePath")
    loc = el.provenance.locations[0] if el.provenance.locations else None
    if not path or not loc or not loc.lineStart:
        return None
    try:
        from pathlib import Path

        text, _ = decodeBytes(Path(path).read_bytes())
    except OSError:
        return None
    lines = text.splitlines()
    a, b = loc.lineStart, loc.lineEnd or loc.lineStart
    marks = []
    for c in cells:
        for i in range(a, b + 1):
            ln = lines[i - 1] if i - 1 < len(lines) else ""
            if c.text in ln and all(rp in ln for rp in c.rowPath[:1]):
                marks.append(i)
                break
    lo, hi = max(1, a - 30), min(len(lines), b + 30)
    if len(lines) <= 300:
        lo, hi = 1, len(lines)
    return {"lines": [[i, lines[i - 1]] for i in range(lo, hi + 1)], "hl": [a, b], "marks": marks}


def _tableHtml(t: Table, hitIds: set[str]) -> str:
    parts = ['<div class="tableWrap"><table>']
    headRows = list(range(t.nHeaderRows))
    if headRows:
        parts.append("<thead>")
    for r in range(t.nRows):
        if r == t.nHeaderRows and headRows:
            parts.append("</thead><tbody>")
        cells = [c for c in t.cells if c.row == r]
        isTotal = any(c.col == 0 and _n(c.text) in ("tổng", "tổng cộng", "cộng") for c in cells)
        parts.append('<tr class="totalRow">' if isTotal else "<tr>")
        for c in cells:
            span = (f' rowspan="{c.rowSpan}"' if c.rowSpan > 1 else "") + (f' colspan="{c.colSpan}"' if c.colSpan > 1 else "")
            if c.isHeader:
                parts.append(f"<th{span}>{html.escape(c.text)}</th>")
            else:
                cls = " ".join(filter(None, ["num" if c.quantity else "", "hit" if c.cellId in hitIds else ""]))
                attr = f' class="{cls}"' if cls else ""
                parts.append(f"<td{span}{attr}>{html.escape(c.text)}</td>")
        parts.append("</tr>")
    parts.append("</tbody></table></div>" if headRows else "</table></div>")
    return "".join(parts)


def _chartHits(ch: Chart, quotes: list[str]) -> set[tuple[str, int]]:
    hits = set()
    for q in quotes:
        for m in PAIR.finditer(q):
            key = _n(m.group(1))
            for si, s in enumerate(ch.series):
                for p in s.points:
                    k = _n(f"{s.name} / {p.category}")
                    if key == k or key.endswith(_n(p.category)) and _n(s.name) in key:
                        hits.add((p.category, si))
    return hits


def _chartData(ch: Chart, hits: set[tuple[str, int]]) -> dict | None:
    series = [{"name": s.name, "points": [{"c": p.category, "v": p.value, "est": p.isEstimate, "hit": (p.category, si) in hits}
                                          for p in s.points if p.value is not None]}
              for si, s in enumerate(ch.series)]
    series = [s for s in series if s["points"]]
    if not series:
        return None
    return {"type": ch.chartType.value, "unit": ch.unit or "", "xAxis": ch.xAxis or "", "yAxis": ch.yAxis or "", "series": series}


def _chartTable(ch: Chart, quotes: list[str]) -> tuple[str, bool]:
    cats: list[str] = []
    for s in ch.series:
        for p in s.points:
            if p.category not in cats:
                cats.append(p.category)
    hits = _chartHits(ch, quotes)
    anyEst = False
    head = "".join(f"<th>{html.escape(s.name)}</th>" for s in ch.series)
    rows = []
    for cat in cats:
        tds = [f"<td>{html.escape(cat)}</td>"]
        for si, s in enumerate(ch.series):
            p = next((x for x in s.points if x.category == cat), None)
            if p is None or p.value is None:
                tds.append("<td></td>")
                continue
            anyEst |= p.isEstimate
            cls = "num" + (" hit" if (cat, si) in hits else "")
            txt = ("≈ " if p.isEstimate else "") + vi(p.value)
            tds.append(f'<td class="{cls}">{html.escape(txt)}</td>')
        rows.append("<tr>" + "".join(tds) + "</tr>")
    x = html.escape(ch.xAxis or "Danh mục")
    table = (f'<div class="tableWrap"><table><thead><tr><th>{x}</th>{head}</tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table></div>')
    return table, anyEst


def _branch(ch: Chart) -> str:
    vs = ch.valueSource.value if ch.valueSource else ""
    return {"chartXml": "Biểu đồ Word gốc: giá trị đọc chính xác từ chart XML.",
            "textLabel": "Biểu đồ trong PDF: VLM đọc cấu trúc, giá trị khớp với nhãn số trong lớp văn bản.",
            "vlm": "Biểu đồ dạng ảnh: giá trị do VLM đọc từ hình."}.get(vs, "")


def _location(el: Element) -> tuple[str, int | None]:
    p = el.provenance
    if p.pageStart:
        return (f"Trang {p.pageStart}" + (f"–{p.pageEnd}" if p.pageEnd and p.pageEnd != p.pageStart else ""),
                p.pageStart)
    loc = p.locations[0] if p.locations else None
    if loc and loc.lineStart:
        return f"Dòng {loc.lineStart}–{loc.lineEnd}", None
    if loc and loc.blockIndex is not None:
        return f"Khối {loc.blockIndex}", None
    return "", None


def sourceView(src, citations, store: Store) -> dict:
    cits = [c for c in citations if c.sourceId == src.sid]
    el = next((e for e in src.elements if cits and e.elementId == cits[0].elementId), src.elements[0])
    doc = store.getDocument(el.docId)
    meta = doc.metadata if doc else {}
    quotes = [c.quote for c in citations if c.sourceId == src.sid]
    cellIds = {cid for c in citations if c.sourceId == src.sid for cid in c.cellIds}
    locLabel, page = _location(el)
    p0, p1 = el.provenance.pageStart, el.provenance.pageEnd
    if page and cits and cits[0].page and p0 and p1 and p0 <= cits[0].page <= p1:
        page = cits[0].page
    etype = el.elementType.value
    view = {"sid": src.sid, "elementId": el.elementId, "type": etype, "typeLabel": TYPE_LABEL.get(etype, etype),
            "fileName": el.provenance.fileName, "location": locLabel, "page": page,
            "headingPath": el.headingPath, "quotes": quotes, "rerank": src.rerank}
    loc0 = next((loc for loc in el.provenance.locations if loc.page or loc.renderPage), None)
    rendered = page is None and loc0 is not None and loc0.renderPage is not None
    vpage = page or (loc0.renderPage if rendered else None)
    if vpage and doc:
        pdfPath = meta.get("renderedPdf") if rendered else meta.get("sourcePath")
        pg = next((p for p in doc.pages if p.number == vpage), None)
        if pg and pg.imagePath:
            view["pageImage"] = assetUrl(pg.imagePath)
            view["pageW"], view["pageH"] = pg.width, pg.height
        if rendered:
            bbox = loc0.renderBbox
            view["location"] = f"Trang {vpage} (bản dựng từ DOCX)"
        else:
            bbox = next((loc.bbox for loc in el.provenance.locations if loc.page == page and loc.bbox), None)
        view["elementBox"] = bbox.asList() if bbox else None
        boxes: list[list[float]] = []
        if isinstance(el, Table):
            hit = [c for c in el.cells if c.cellId in cellIds]
            if rendered:
                boxes = _cellBoxesRendered(pdfPath, vpage, hit, view["elementBox"])
            else:
                boxes = [c.bbox.asList() for c in hit if c.bbox and c.page == page]
        elif not isinstance(el, Chart):
            for q in quotes:
                boxes += _quoteBoxes(pdfPath, vpage, q, view["elementBox"] if rendered else None)
        view["boxes"] = boxes or ([view["elementBox"]] if view.get("elementBox") else [])
    elif el.provenance.sourceFormat.value == "txt":
        hit = [c for c in getattr(el, "cells", []) if c.cellId in cellIds]
        view["textView"] = _txtView(meta, el, hit)
    if isinstance(el, Table):
        view["extract"] = {"kind": "table", "label": el.caption or "Bảng", "html": _tableHtml(el, cellIds),
                           "flags": [f for f in el.flags if f != "multipage"],
                           "note": "Bảng ghép từ nhiều trang." if "multipage" in el.flags else ""}
    elif isinstance(el, Chart):
        tbl, est = _chartTable(el, quotes)
        img = assetUrl(el.imagePath) if el.imagePath and not view.get("pageImage") else None
        view["extract"] = {"kind": "chart", "label": el.caption or el.title or "Biểu đồ", "html": tbl,
                           "chart": _chartData(el, _chartHits(el, quotes)), "image": img, "note": _branch(el) + (" Giá trị có dấu ≈ là ước lượng." if est else "")}
    else:
        text = "\n".join(e.text for e in src.elements)
        marked = html.escape(text)
        for q in quotes:
            qe = html.escape(q.strip().strip("…").strip())
            if qe and qe in marked:
                marked = marked.replace(qe, f"<mark>{qe}</mark>")
        view["extract"] = {"kind": "text", "label": "Đoạn nguồn", "html": marked.replace("\n", "<br>")}
    return view


def checksView(ans: Answer, attempts: int, sources) -> list[list[str]]:
    out: list[list[str]] = []
    if ans.status.value == "clarify":
        return [["info", "Các nguồn cho ra nhiều đáp án khác nhau mà câu hỏi chưa nêu rõ: hỏi lại trước khi trả lời."]]
    if ans.status.value == "refused":
        out.append(["ok", "Không đưa ra con số nào: các nguồn truy hồi được không chứa thông tin trả lời câu hỏi."])
        for w in ans.warnings:
            out.append(["info", w])
        return out
    from ..query.verify.checks import checkLines

    out += checkLines(ans.checks, [c.sourceId for c in ans.citations],
                       [{"formula": n.formula, "value": n.value, "operands": n.operands} for n in ans.numbers])
    cited = {c.sourceId for c in ans.citations}
    if any(s.isEstimate for s in sources if s.sid in cited):
        out.append(["warn", "Có giá trị đọc từ biểu đồ không có nhãn số; câu trả lời là số ước lượng."])
    if attempts > 1:
        out.append(["info", "Lần sinh đầu không qua kiểm chứng, hệ thống đã sinh lại một lần."])
    return out


def debugView(trace: Trace, query, sources, raw: dict | None, store: Store) -> dict:
    inCtx = {cid for s in sources for cid in s.chunkIds}
    chunks = store.getChunks([r.chunkId for r in trace.retrieved])
    rows = []
    for r in trace.retrieved:
        ch = chunks.get(r.chunkId)
        rows.append({"elementId": r.elementIds[0] if r.elementIds else r.chunkId,
                     "type": ch.payload.elementType.value if ch else "", "rrf": r.scoreRrf, "rerank": r.scoreRerank,
                     "inContext": r.chunkId in inCtx})
    ents = ", ".join(query.entityKeys) if query and query.entityKeys else "không có CVE, IP, hash, mã MITRE"
    periods = ", ".join(f"{p.label} → {p.start}…{p.end}" for p in query.periods) if query and query.periods \
        else "không nêu kỳ"
    return {"entities": ents, "period": periods, "retrieval": rows,
            "timings": {s.name + (f"#{s.info['attempt']}" if s.info.get("attempt") else ""): s.ms for s in trace.stages},
            "llm": raw or {}, "traceId": trace.traceId}


def _calcChart(o, status: str) -> dict | None:
    if status in ("refused", "clarify") or not getattr(o, "lastCalc", None):
        return None
    from ..query.calc import chartOf

    try:
        ch = chartOf(o.lastCalc)
    except Exception:
        return None
    if ch:
        smap = {x.sid: x for x in o.lastSources or []}
        ch["from"] = []
        for sid in ch.get("sourceIds") or []:
            src = smap.get(sid)
            if src is None:
                continue
            el = next((e for e in src.elements if isinstance(e, (Table, Chart))), None)
            name = (getattr(el, "caption", None) or getattr(el, "title", None) or "") if el is not None else ""
            name = re.sub(r"\s+", " ", name).strip()
            m = re.match(r"(?i)(phụ lục|bảng|biểu đồ|hình)\s+[\w.]+", name)
            if m:
                short = m.group(0)
            elif sum(c.isupper() for c in name) > 0.6 * sum(c.isalpha() for c in name):
                short = name[:1] + name[1:].lower()
            else:
                short = name
            ch["from"].append({"sid": sid, "label": short if len(short) <= 48 else short[:47] + "…", "file": src.fileName})
    return ch


def buildAnswerView(o, ans: Answer, trace: Trace) -> dict:
    sources = o.lastSources
    cited = sorted(dict.fromkeys(c.sourceId for c in ans.citations),
                   key=lambda x: int(x[1:]) if x[1:].isdigit() else 99)
    smap = {s.sid: s for s in sources}
    srcViews = [sourceView(smap[sid], ans.citations, o.store) for sid in cited if sid in smap]
    st = statusOf(ans, sources)
    return {
        "status": st, "statusLabel": STATUS_LABEL[st],
        "answerHtml": answerHtml(ans.answer, cited if st not in ("refused", "clarify") else None),
        "clarify": ans.clarify,
        "sources": srcViews, "checks": checksView(ans, o.lastAttempts, sources),
        "warnings": [w for w in ans.warnings if not w.startswith(("L1", "L2", "L3", "L4", "Có giá trị ước lượng"))],
        "numbers": [n.toJsonDict() for n in ans.numbers],
        "calcChart": _calcChart(o, st),
        "debug": debugView(trace, o.lastQuery, sources, o.lastRaw, o.store),
        "elapsedMs": round(sum(s.ms for s in trace.stages if not s.name.startswith("load"))),
    }

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pymupdf

from ...schema import BBox, Document, Location, Page, Table, ValueSource
from ...store.assets import saveAsset
from ...utils.logging import getLogger
from ..charts.make import addChart, seriesFromVlm
from ..enrich.normalize import normalizeText
from ..enrich.numbers import parseNumber
from ..layout.pdfText import PdfTextFixer
from ..tables.build import RawCell, buildTable
from .base import CAPTION_RE, ElementSink, headingLevelFromText

log = getLogger("pdf")
SKIP_LABELS = {"page_header", "page_footer", "footnote"}


@lru_cache(maxsize=1)
def _converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})


def _bbox(b, pageH: float) -> BBox:
    t = b.to_top_left_origin(pageH)
    return BBox(x0=round(t.l, 1), y0=round(t.t, 1), x1=round(t.r, 1), y1=round(t.b, 1))


def _fixSplitHeaders(cells: list[RawCell]) -> list[RawCell]:
    head = [c for c in cells if c.isHeader]
    if not head or not any(c.colspan > 1 for c in head if c.row == 0):
        return cells
    nHead = max(c.row + c.rowspan for c in head)
    if nHead < 2:
        return cells
    out = list(cells)
    for top in [c for c in head if c.row == 0 and c.colspan == 1 and c.rowspan == 1]:
        below = [c for c in head if c.col == top.col and c.colspan == 1 and 0 < c.row < nHead]
        if below and len(below) == nHead - 1:
            top.text = " ".join([top.text, *[b.text for b in sorted(below, key=lambda x: x.row)]]).strip()
            top.rowspan = nHead
            out = [c for c in out if c not in below]
    return out


def _dataLabels(words) -> list[float]:
    nums = [(w, v) for w in words if (v := parseNumber(w[4])) is not None]
    ticks: set[int] = set()
    for axis in (0, 1):
        groups: dict[int, list[int]] = {}
        for i, (w, _) in enumerate(nums):
            key = round(((w[2] if axis == 0 else w[1]) + (w[2] if axis == 0 else w[3])) / 2 / 3)
            groups.setdefault(key, []).append(i)
        for idx in groups.values():
            if len(idx) < 3:
                continue
            vals = sorted(nums[i][1] for i in idx)
            diffs = {round(b - a, 6) for a, b in zip(vals, vals[1:])}
            if len(diffs) == 1:
                ticks.update(idx)
    return [v for i, (_, v) in enumerate(nums) if i not in ticks]


def _captionText(item, ddoc, fixer: PdfTextFixer) -> str:
    parts = []
    for ref in getattr(item, "captions", None) or []:
        cap = ref.resolve(ddoc)
        text = normalizeText(getattr(cap, "text", "") or "")
        prov = cap.prov[0] if getattr(cap, "prov", None) else None
        if prov:
            text = fixer.repair(prov.page_no, _bbox(prov.bbox, ddoc.pages[prov.page_no].size.height), text)
        if text:
            parts.append(text)
    return normalizeText(" ".join(parts)) if parts else normalizeText(item.caption_text(ddoc))


_CHART_VI = {"bar": "cột", "line": "đường", "pie": "tròn", "area": "vùng", "scatter": "điểm", "other": "khác"}


class PdfParser:
    name = "docling+pymupdf"

    def __init__(self, vlm=None, pageDpi: int = 110):
        self.vlm = vlm
        self.pageDpi = pageDpi

    def parse(self, path: Path, doc: Document, onStage=None) -> Document:
        from docling_core.types.doc import PictureItem, TableItem

        stage = onStage or (lambda text, detail=None, kind="step": {"text": text, "detail": detail})
        ev = stage("Phân tích bố cục trang bằng Docling", kind="layout")
        ddoc = _converter().convert(str(path)).document
        pdf = pymupdf.open(path)
        fixer = PdfTextFixer(pdf)
        ev["detail"] = f"{len(pdf)} trang, {sum(1 for _ in ddoc.iterate_items())} khối nội dung"
        stage(f"Lưu ảnh {len(pdf)} trang để đối chiếu dẫn chứng", f"{self.pageDpi} dpi", kind="pages")
        for i, pg in enumerate(pdf):
            img = pg.get_pixmap(dpi=self.pageDpi).tobytes("png")
            doc.pages.append(Page(number=i + 1, width=pg.rect.width, height=pg.rect.height,
                                  imagePath=saveAsset(doc.docId, f"page_{i + 1}.png", img)))
        sink = ElementSink(doc, f"{self.name}")
        pending: tuple[str, list[Location]] | None = None
        usedCaptions: set[str] = set()
        rawTables: dict[str, tuple[list[RawCell], str | None]] = {}

        def flush():
            nonlocal pending
            if pending:
                sink.paragraph(pending[0], pending[1])
                pending = None

        stage("Đọc đoạn văn, bảng và biểu đồ theo thứ tự trang", kind="read")
        nPic = 0
        for item, _lvl in ddoc.iterate_items():
            label = str(getattr(item, "label", ""))
            label = label.split(".")[-1].lower()
            prov = item.prov[0] if getattr(item, "prov", None) else None
            pageNo = prov.page_no if prov else None
            pageH = ddoc.pages[pageNo].size.height if prov else 0
            locs = [Location(page=pageNo, bbox=_bbox(prov.bbox, pageH))] if prov else []
            if label in SKIP_LABELS:
                continue
            if isinstance(item, TableItem):
                cap = pending[0] if pending else (_captionText(item, ddoc, fixer) or None)
                pending = None
                if cap:
                    usedCaptions.add(cap)
                cells = self._tableCells(item, pageNo, pageH, fixer)
                if not cells:
                    continue
                nRows = max(c.row + c.rowspan for c in cells)
                nCols = max(c.col + c.colspan for c in cells)
                if self._tryMerge(sink, rawTables, cells, pageNo, cap):
                    stage(f"Bảng trang {pageNo}: nối tiếp bảng ở trang trước", f"thêm {nRows} hàng", kind="table")
                    continue
                stage(f"Bảng trang {pageNo}: {nRows} hàng × {nCols} cột", cap, kind="table")
                t = sink.table(cells, locs, cap)
                rawTables[t.elementId] = (cells, cap)
                continue
            if isinstance(item, PictureItem):
                cap = pending[0] if pending else (_captionText(item, ddoc, fixer) or None)
                pending = None
                if cap:
                    usedCaptions.add(cap)
                nPic += 1
                where = f"trang {locs[0].page}" if locs else f"thứ {nPic}"
                ev = stage(f"Hình {where}: đọc số liệu bằng mô hình thị giác" if self.vlm is not None
                           else f"Hình {where}: lưu ảnh", cap, kind="chart")
                nBefore = len(doc.elements)
                self._picture(sink, pdf, locs, cap)
                last = doc.elements[-1] if len(doc.elements) > nBefore else None
                if last is not None and last.elementType.value == "chart":
                    pts = sum(len(getattr(se, "points", []) or []) for se in last.series)
                    ev["detail"] = (f"Biểu đồ {_CHART_VI.get(last.chartType.value, last.chartType.value)}: {len(last.series)} chuỗi, {pts} điểm dữ liệu"
                                    + (f" · {cap}" if cap else ""))
                elif self.vlm is not None:
                    ev["detail"] = "Không đọc được số liệu: lưu dạng hình" + (f" · {cap}" if cap else "")
                continue
            text = normalizeText(getattr(item, "text", "") or "")
            if locs:
                text = fixer.repair(pageNo, locs[0].bbox, text)
            if not text or text in usedCaptions:
                continue
            if label == "title":
                doc.title = doc.title or text
                if not sink.path:
                    continue
            if CAPTION_RE.match(text) and len(text) < 200:
                flush()
                pending = (text, locs)
            elif label in ("section_header", "title"):
                flush()
                sink.heading(text, headingLevelFromText(text), locs)
            elif label == "list_item":
                flush()
                sink.listItem(text, locs)
            else:
                flush()
                sink.paragraph(text, locs)
        flush()
        return doc


    @staticmethod
    def _tableCells(item, pageNo: int | None, pageH: float, fixer: PdfTextFixer | None = None) -> list[RawCell]:
        cells = []
        for c in item.data.table_cells:
            bbox = _bbox(c.bbox, pageH) if c.bbox is not None else None
            text = c.text or ""
            if fixer is not None and bbox is not None:
                text = fixer.repair(pageNo, bbox, normalizeText(text))
            cells.append(RawCell(
                row=c.start_row_offset_idx, col=c.start_col_offset_idx,
                rowspan=max(1, c.end_row_offset_idx - c.start_row_offset_idx),
                colspan=max(1, c.end_col_offset_idx - c.start_col_offset_idx),
                text=text, isHeader=bool(c.column_header) or None, page=pageNo, bbox=bbox,
            ))
        seen, uniq = set(), []
        for c in cells:
            if (c.row, c.col) in seen:
                continue
            for r in range(c.row, c.row + c.rowspan):
                for k in range(c.col, c.col + c.colspan):
                    seen.add((r, k))
            uniq.append(c)
        return _fixSplitHeaders(uniq)

    @staticmethod
    def _tryMerge(sink: ElementSink, rawTables: dict, cells: list[RawCell], pageNo, cap) -> bool:
        if not sink.doc.elements or not isinstance(sink.doc.elements[-1], Table) or pageNo is None:
            return False
        prev: Table = sink.doc.elements[-1]
        if prev.elementId not in rawTables or prev.provenance.pageEnd != pageNo - 1:
            return False
        nCols = max(c.col + c.colspan for c in cells)
        if nCols != prev.nCols:
            return False
        if cap and "tiếp theo" not in cap.lower() and cap != prev.caption:
            return False
        prevCells, prevCap = rawTables[prev.elementId]
        prevHead = [c.text for c in prevCells if c.row < prev.nHeaderRows]
        headRows = max((c.row + c.rowspan for c in cells if c.isHeader), default=0)
        newHead = [c.text for c in cells if c.row < headRows]
        if headRows and newHead != prevHead:
            return False
        offset = prev.nRows - headRows
        merged = list(prevCells)
        first = headRows
        firstCells = [c for c in cells if c.row == first]
        if firstCells and not any(c.col == 0 and c.text.strip() for c in firstCells):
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
                if c.row > first:
                    c.row -= 1
        for c in cells:
            if c.row < headRows or c in merged:
                continue
            c.row += offset
            c.isHeader = None if not c.isHeader else c.isHeader
            merged.append(c)
        locs = prev.provenance.locations + [Location(page=pageNo, bbox=None)]
        t = buildTable(elementId=prev.elementId, docId=prev.docId, cells=merged,
                        provenance=prev.provenance.model_copy(update={"locations": locs}), caption=prevCap,
                        headingPath=prev.headingPath, order=prev.order, parentId=prev.parentId)
        t.entities = prev.entities
        t.mergedFrom = [prev.elementId, f"{prev.elementId}+p{pageNo}"]
        if "multipage" not in t.flags:
            t.flags.append("multipage")
        sink.doc.elements[-1] = t
        rawTables[prev.elementId] = (merged, prevCap)
        return True


    def _picture(self, sink: ElementSink, pdf, locs: list[Location], caption: str | None) -> None:
        if not locs:
            return
        loc = locs[0]
        page = pdf[loc.page - 1]
        b = loc.bbox
        rect = pymupdf.Rect(b.x0, b.y0, b.x1, b.y1)
        png = page.get_pixmap(clip=rect, dpi=200).tobytes("png")
        imagePath = saveAsset(sink.doc.docId, f"crop_p{loc.page}_{int(b.y0)}.png", png)
        wl = page.get_text("words", clip=rect)
        words = [w[4] for w in wl]
        labels = _dataLabels(wl)
        if self.vlm is None:
            sink.figure(locs, caption, imagePath)
            return
        from ..charts.vlmReader import readChartImage, snapToLabels

        try:
            data = readChartImage(self.vlm, png, textHint=" ".join(words)[:1500])
            sink.doc.cacheFiles.append(data["_cacheFile"])
        except Exception as e:
            log.warning("VLM lỗi trên %s tr.%s: %s", sink.doc.fileName, loc.page, e)
            sink.figure(locs, caption, imagePath)
            return
        if not data.get("series"):
            sink.figure(locs, caption, imagePath)
            return
        series, snapped = snapToLabels(data["series"], labels) if labels else (data["series"], False)
        data["series"] = series
        addChart(sink, locs, chartType=data.get("chartType", "other"), title=data.get("title"), caption=caption,
                  series=seriesFromVlm(data, labelsUsed=False),
                  valueSource=ValueSource.TEXT_LABEL if snapped else ValueSource.VLM,
                  hasLabels=data.get("hasDataLabels"), imagePath=imagePath)

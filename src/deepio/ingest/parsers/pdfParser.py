from __future__ import annotations

from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import pymupdf

from ...schema import BBox, Document, Location, Page, ValueSource
from ...store.assets import saveAsset
from ...utils.logging import getLogger
from ..charts.make import addChart, isChartData, seriesFromVector, seriesFromVlm
from ..enrich.normalize import normalizeText
from ..enrich.numbers import parseNumber
from ..imageQuality import assess, embeddedDpi
from ..layout.pdfText import PdfTextFixer
from ..scanPage import isScanned, readScannedPage
from ..tables.build import RawCell
from ..tables.stitch import tryStitch
from .base import CAPTION_RE, ElementSink, headingLevelFromText

log = getLogger("pdf")
SKIP_LABELS = {"page_header", "page_footer", "footnote"}
MIN_CHART_W, MIN_CHART_H = 110, 70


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
        below = [c for c in out if c.col == top.col and c.colspan == 1 and 0 < c.row < nHead]
        spanning = [c for c in out if c.colspan > 1 and c.col <= top.col < c.col + c.colspan and 0 < c.row < nHead]
        if spanning or any(b.rowspan > nHead - b.row for b in below):
            continue
        top.text = " ".join([top.text, *[b.text for b in sorted(below, key=lambda x: x.row)]]).strip()
        top.rowspan = nHead
        out = [c for c in out if c not in below]
    return out


def _dataLabels(words) -> list[float]:
    nums = [(w, v) for w in words if (v := parseNumber(w[4].strip().rstrip("%"))) is not None]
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
            diffs = {round(b - a, 6) for a, b in pairwise(vals)}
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
        heights = {n: p.size.height for n, p in ddoc.pages.items()}

        def flush():
            nonlocal pending
            if pending:
                sink.paragraph(pending[0], pending[1])
                pending = None

        stage("Đọc đoạn văn, bảng và biểu đồ theo thứ tự trang", kind="read")
        scanned = [i + 1 for i, pg in enumerate(pdf) if isScanned(pg)]
        nPic = 0
        for item, _lvl in ddoc.iterate_items():
            label = str(getattr(item, "label", ""))
            label = label.split(".")[-1].lower()
            prov = item.prov[0] if getattr(item, "prov", None) else None
            pageNo = prov.page_no if prov else None
            pageH = ddoc.pages[pageNo].size.height if prov else 0
            locs = [Location(page=pageNo, bbox=_bbox(prov.bbox, pageH))] if prov else []
            if label in SKIP_LABELS or pageNo in scanned:
                continue
            if isinstance(item, TableItem):
                cap = pending[0] if pending else (_captionText(item, ddoc, fixer) or None)
                pending = None
                if cap:
                    usedCaptions.add(cap)
                cells = self._tableCells(item, pageNo, pageH, fixer)
                ocrFlags: list[str] = []
                if locs and not any(c.text.strip() for c in cells):
                    cells, ocrFlags = self._ocrTable(pdf, locs[0])
                    if "unreadable" in ocrFlags:
                        stage(f"Bảng ảnh trang {pageNo}: ảnh quá mờ, không đọc số liệu", cap, kind="table")
                        self._unreadable(sink, pdf, locs, cap)
                        continue
                    if cells:
                        stage(f"Bảng ảnh trang {pageNo}: nhận dạng chữ (OCR)", ", ".join(ocrFlags), kind="table")
                    elif not any(c.text.strip() for c in cells):
                        stage(f"Vùng ảnh trang {pageNo} không phải bảng: lưu dạng hình", cap, kind="chart")
                        self._picture(sink, pdf, locs, cap)
                        continue
                if not cells:
                    continue
                nRows = max(c.row + c.rowspan for c in cells)
                nCols = max(c.col + c.colspan for c in cells)
                if tryStitch(sink, rawTables, cells, pageNo, cap, heights):
                    stage(f"Bảng trang {pageNo}: nối tiếp bảng ở trang trước", f"thêm {nRows} hàng", kind="table")
                    continue
                stage(f"Bảng trang {pageNo}: {nRows} hàng × {nCols} cột", cap, kind="table")
                t = sink.table(cells, locs, cap)
                if ocrFlags:
                    t.flags += ["imageTable", *ocrFlags]
                    continue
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
                if not sink.attachCaption(text):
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
        for pageNo in scanned:
            stage(f"Trang {pageNo} là bản scan: nhận dạng chữ toàn trang", kind="read")
            self._scanned(sink, pdf, pageNo)
        return doc

    def _scanned(self, sink: ElementSink, pdf, pageNo: int) -> None:
        page = pdf[pageNo - 1]
        blocks = readScannedPage(page, pageNo, self.vlm)
        cap, capLocs = None, []
        for b in blocks:
            locs = [Location(page=pageNo, bbox=b["bbox"])] if b.get("bbox") else [Location(page=pageNo)]
            if b["kind"] == "table":
                t = sink.table(b["cells"], locs, cap)
                t.flags += b["flags"]
                cap = None
                continue
            if cap:
                sink.paragraph(cap, capLocs)
                cap = None
            text = b["text"]
            if CAPTION_RE.match(text) and len(text) < 200:
                cap, capLocs = text, locs
                continue
            if text.isupper() and len(text) < 120:
                el = sink.heading(text, 1, locs)
            else:
                el = sink.paragraph(text, locs)
            if el is not None:
                el.flags += b["flags"]
        if cap:
            sink.paragraph(cap, capLocs)

    def _unreadable(self, sink: ElementSink, pdf, locs: list[Location], caption: str | None):
        loc = locs[0]
        b = loc.bbox
        png = pdf[loc.page - 1].get_pixmap(clip=pymupdf.Rect(b.x0, b.y0, b.x1, b.y1), dpi=150).tobytes("png")
        fig = sink.figure(locs, caption, saveAsset(sink.doc.docId, f"blur_p{loc.page}_{int(b.y0)}.png", png))
        fig.flags += ["unreadable", "blur:severe"]
        return fig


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

    def _ocrTable(self, pdf, loc: Location) -> tuple[list[RawCell], list[str]]:
        from ..tables.ocrTable import DPI, readImageTable

        page = pdf[loc.page - 1]
        b = loc.bbox
        rect = pymupdf.Rect(b.x0, b.y0, b.x1, b.y1)
        if page.get_text("words", clip=rect):
            return [], []
        png = page.get_pixmap(clip=rect, dpi=DPI).tobytes("png")
        quality = assess(embeddedDpi(page, rect), png)
        if quality == "severe":
            return [], ["unreadable"]
        try:
            cells, flags = readImageTable(png, b, loc.page, self.vlm)
            return cells, flags + (["lowResolution"] if quality == "mild" and cells else [])
        except Exception as e:
            log.warning("OCR bảng ảnh lỗi tr.%s: %s", loc.page, e)
            return [], []

    def _namesFromVlm(self, sink: ElementSink, vec: dict, png: bytes) -> bool:
        from ..charts.vlmReader import readChartImage

        try:
            data = readChartImage(self.vlm, png)
            sink.doc.cacheFiles.append(data["_cacheFile"])
        except Exception as e:
            log.warning("VLM lỗi khi đọc nhãn trục %s: %s", sink.doc.fileName, e)
            return False
        vser = data.get("series") or []
        if not vser:
            return False
        names = [str(p.get("category", "")) for p in vser[0].get("points", [])]
        if any(len(s["points"]) != len(names) for s in vec["series"]):
            return False
        for s in vec["series"]:
            for p, name in zip(s["points"], names):
                p["category"] = name
        if len(vser) == len(vec["series"]) and len(vec["series"]) > 1:
            for s, v in zip(vec["series"], vser):
                if s["name"].startswith("Chuỗi "):
                    s["name"] = v.get("name") or s["name"]
        return True

    def _picture(self, sink: ElementSink, pdf, locs: list[Location], caption: str | None) -> None:
        if not locs:
            return
        from ..charts.vector import chartFrame, isVectorChart, readVectorChart

        loc = locs[0]
        page = pdf[loc.page - 1]
        b = loc.bbox
        rect = pymupdf.Rect(b.x0, b.y0, b.x1, b.y1)
        frame = chartFrame(page, rect)
        png = page.get_pixmap(clip=frame, dpi=200).tobytes("png")
        imagePath = saveAsset(sink.doc.docId, f"crop_p{loc.page}_{int(b.y0)}.png", png)
        if isVectorChart(page, frame):
            vec = readVectorChart(page, rect)
            if vec is not None:
                extra = ["branch:vector"]
                if vec.get("needsCategories") and self.vlm is not None:
                    extra.append("categoriesFromVlm" if self._namesFromVlm(sink, vec, png) else "categoriesMissing")
                elif vec.get("needsCategories"):
                    extra.append("categoriesMissing")
                loc.bbox = BBox(x0=round(frame.x0, 1), y0=round(frame.y0, 1), x1=round(frame.x1, 1), y1=round(frame.y1, 1))
                exact = all(p["snapped"] for s in vec["series"] for p in s["points"])
                addChart(sink, locs, chartType=vec["chartType"], title=vec["title"], caption=caption,
                          series=seriesFromVector(vec), valueSource=ValueSource.TEXT_LABEL if exact else ValueSource.VECTOR,
                          hasLabels=vec["hasDataLabels"], imagePath=imagePath, unit=vec["unit"],
                          extraFlags=extra)
                return
        wl = page.get_text("words", clip=frame)
        words = [w[4] for w in wl]
        labels = _dataLabels(wl)
        if self.vlm is None or frame.width < MIN_CHART_W or frame.height < MIN_CHART_H:
            sink.figure(locs, caption, imagePath)
            return
        quality = assess(embeddedDpi(page, frame), png)
        if quality == "severe":
            fig = sink.figure(locs, caption, imagePath)
            fig.flags += ["unreadable", "blur:severe"]
            return
        from ..charts.vlmReader import readChartImage, snapToLabels

        try:
            data = readChartImage(self.vlm, png, textHint=" ".join(words)[:1500])
            sink.doc.cacheFiles.append(data["_cacheFile"])
        except Exception as e:
            log.warning("VLM lỗi trên %s tr.%s: %s", sink.doc.fileName, loc.page, e)
            sink.figure(locs, caption, imagePath)
            return
        if not isChartData(data):
            sink.figure(locs, caption, imagePath)
            return
        series, snapped = snapToLabels(data["series"], labels) if labels else (data["series"], False)
        data["series"] = series
        addChart(sink, locs, chartType=data.get("chartType", "other"), title=data.get("title"), caption=caption,
                  series=seriesFromVlm(data), valueSource=ValueSource.TEXT_LABEL if snapped else ValueSource.VLM,
                  hasLabels=data.get("hasDataLabels"), imagePath=imagePath,
                  extraFlags=["branch:raster"] + (["lowResolution"] if quality == "mild" else []))

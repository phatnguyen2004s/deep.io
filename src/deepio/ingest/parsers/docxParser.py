from __future__ import annotations

import io
from pathlib import Path

from docx import Document as DocxDocument
from docx.oxml.ns import qn

from ...schema import Document, Location, ValueSource
from ...store.assets import saveAsset
from ..charts.docxXml import parseChartXml
from ..charts.make import addChart, isChartData, seriesFromVlm, seriesFromXml
from ..enrich.normalize import normalizeText
from ..imageQuality import assess, imageDpi
from ..tables.build import RawCell
from .base import CAPTION_RE, ElementSink, headingLevelFromText

NS_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"


def _tooSmall(img: bytes) -> bool:
    try:
        from PIL import Image

        w, h = Image.open(io.BytesIO(img)).size
    except Exception:
        return False
    return w < 220 or h < 140


def _pText(pEl) -> str:
    return "".join(t.text or "" for t in pEl.iter(qn("w:t")))


def _style(pEl, stylesById: dict[str, str]) -> str:
    ps = pEl.find(qn("w:pPr") + "/" + qn("w:pStyle"))
    return stylesById.get(ps.get(qn("w:val")), ps.get(qn("w:val"))) if ps is not None else "Normal"


def _tableCells(tblEl) -> list[RawCell]:
    cells: list[RawCell] = []
    above: dict[int, RawCell] = {}
    for r, tr in enumerate(tblEl.findall(qn("w:tr"))):
        isHeaderRow = tr.find(qn("w:trPr") + "/" + qn("w:tblHeader")) is not None
        col = 0
        for tc in tr.findall(qn("w:tc")):
            pr = tc.find(qn("w:tcPr"))
            span = 1
            vmerge = None
            if pr is not None:
                gs = pr.find(qn("w:gridSpan"))
                if gs is not None:
                    span = int(gs.get(qn("w:val")))
                vm = pr.find(qn("w:vMerge"))
                if vm is not None:
                    vmerge = vm.get(qn("w:val")) or "continue"
            text = "\n".join(_pText(p) for p in tc.findall(qn("w:p"))).strip()
            if vmerge == "continue" and col in above:
                above[col].rowspan += 1
            else:
                c = RawCell(row=r, col=col, text=text, colspan=span, isHeader=True if isHeaderRow else None)
                cells.append(c)
                for k in range(col, col + span):
                    above[k] = c
            col += span
    return cells


class DocxParser:
    name = "python-docx"

    def __init__(self, vlm=None):
        self.vlm = vlm

    def parse(self, path: Path, doc: Document) -> Document:
        d = DocxDocument(str(path))
        stylesById = {s.style_id: s.name for s in d.styles}
        sink = ElementSink(doc, self.name)
        part = d.part
        pendingCaption: str | None = None
        block = -1

        def flushCaption():
            nonlocal pendingCaption
            if pendingCaption:
                sink.paragraph(pendingCaption, [Location(blockIndex=block)])
                pendingCaption = None

        for el in d.element.body:
            if el.tag not in (qn("w:p"), qn("w:tbl")):
                continue
            block += 1
            loc = [Location(blockIndex=block)]
            if el.tag == qn("w:tbl"):
                cells = _tableCells(el)
                if cells:
                    sink.table(cells, loc, pendingCaption)
                pendingCaption = None
                continue
            style = _style(el, stylesById)
            text = normalizeText(_pText(el))
            charts = el.findall(f".//{{{NS_C}}}chart")
            blips = el.findall(f".//{{{NS_A}}}blip")
            if charts:
                for c in charts:
                    rel = part.rels[c.get(f"{{{NS_R}}}id")]
                    data = parseChartXml(rel.target_part.blob)
                    addChart(sink, loc, chartType=data["chartType"], title=data["title"], caption=pendingCaption,
                              series=seriesFromXml(data), valueSource=ValueSource.CHART_XML,
                              hasLabels=data["hasDataLabels"], imagePath=None, extraFlags=["branch:chartXml"])
                pendingCaption = None
                continue
            if blips:
                extents = el.findall(f".//{{{NS_WP}}}extent")
                for i, b in enumerate(blips):
                    img = part.rels[b.get(f"{{{NS_R}}}embed")].target_part.blob
                    widthPt = int(extents[i].get("cx")) / 12700 if i < len(extents) and extents[i].get("cx") else None
                    self._image(sink, loc, img, pendingCaption, widthPt)
                pendingCaption = None
                continue
            if not text:
                continue
            if style == "Title":
                doc.title = doc.title or text
                continue
            if style.startswith("Heading"):
                flushCaption()
                lvl = int(style.split()[-1]) if style.split()[-1].isdigit() else headingLevelFromText(text)
                sink.heading(text, lvl, loc)
            elif CAPTION_RE.match(text):
                flushCaption()
                if not sink.attachCaption(text):
                    pendingCaption = text
            elif style.startswith("List"):
                flushCaption()
                sink.listItem(text, loc)
            else:
                flushCaption()
                sink.paragraph(text, loc)
        flushCaption()
        return doc

    def _image(self, sink: ElementSink, loc, img: bytes, caption: str | None, widthPt: float | None = None) -> None:
        imagePath = saveAsset(sink.doc.docId, f"img_{loc[0].blockIndex}.png", img)
        if self.vlm is None or _tooSmall(img):
            sink.figure(loc, caption, imagePath)
            return
        quality = assess(imageDpi(img, widthPt), img)
        if quality == "severe":
            fig = sink.figure(loc, caption, imagePath)
            fig.flags += ["unreadable", "blur:severe"]
            return
        from ..charts.vlmReader import readChartImage

        try:
            data = readChartImage(self.vlm, img)
            sink.doc.cacheFiles.append(data["_cacheFile"])
        except Exception as e:
            fig = sink.figure(loc, caption, imagePath)
            fig.text = (caption or "") + f" (không đọc được biểu đồ: {e.__class__.__name__})"
            return
        if not isChartData(data):
            sink.figure(loc, caption, imagePath)
            return
        addChart(sink, loc, chartType=data.get("chartType", "other"), title=data.get("title"), caption=caption,
                  series=seriesFromVlm(data), valueSource=ValueSource.VLM,
                  hasLabels=data.get("hasDataLabels"), imagePath=imagePath,
                  extraFlags=["branch:raster"] + (["lowResolution"] if quality == "mild" else []))

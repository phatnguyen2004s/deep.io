from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Emu, Pt
from PIL import Image, ImageFilter

from ..ingest.layout.docxRender import sofficeBin

CHART_CT = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PALETTE = ["#2E548A", "#C83538", "#4890BD", "#D2AE6D", "#5CC6D0", "#35426E"]
DEGRADE = {"mild": (0.62, 0.8, 45), "severe": (0.2, 2.8, 10)}


def degradePng(data: bytes, level: str | None) -> bytes:
    if not level:
        return data
    scale, blur, quality = DEGRADE[level]
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    im = im.filter(ImageFilter.GaussianBlur(blur))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def vn(v: float, decimals: int = 0) -> str:
    s = f"{v:,.{decimals}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


class DocBuilder:
    def __init__(self, fileStem: str, title: str, docType: str):
        self.fileStem = fileStem
        self.title = title
        self.docType = docType
        self.doc = Document()
        st = self.doc.styles["Normal"]
        st.font.name = "Times New Roman"
        st.font.size = Pt(12)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        for s in self.doc.sections:
            s.left_margin = s.right_margin = Cm(2.2)
            s.top_margin = s.bottom_margin = Cm(2.0)
        self.tables: list[dict] = []
        self.charts: list[dict] = []
        self.figures: list[dict] = []
        self.anchors: dict[str, str] = {}
        self.nCharts = 0
        self.doc.add_heading(title, 0)
        self.para("Dữ liệu mẫu phục vụ thử nghiệm hệ thống deep.io. Mọi số liệu, tên người, mã CVE và địa chỉ "
                  "trong tài liệu là giả lập.")

    def heading(self, text: str, level: int = 1):
        self.doc.add_heading(text, level)

    def para(self, text: str, anchor: str | None = None):
        self.doc.add_paragraph(text)
        if anchor:
            self.anchors[anchor] = text

    def bullet(self, text: str):
        self.doc.add_paragraph(text, style="List Bullet")

    def pageBreak(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def table(self, caption: str, grid: list[list], merges: list[tuple[int, int, int, int]] | None = None,
              headerRows: int = 1, widths: list[float] | None = None, repeatHeader: bool = False,
              cases: list[str] | None = None, fontSize: float = 10.5, captionAfter: bool = False):
        if caption and not captionAfter:
            self.doc.add_paragraph(caption)
        nRows, nCols = len(grid), len(grid[0])
        t = self.doc.add_table(rows=nRows, cols=nCols)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        merges = merges or []
        covered = set()
        for r0, c0, r1, c1 in merges:
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (r, c) != (r0, c0):
                        covered.add((r, c))
        for i, row in enumerate(grid):
            for j, v in enumerate(row):
                if v is None or (i, j) in covered:
                    continue
                cell = t.cell(i, j)
                cell.text = str(v)
                for p in cell.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(fontSize)
                        run.bold = i < headerRows
        for r0, c0, r1, c1 in merges:
            text = grid[r0][c0]
            m = t.cell(r0, c0).merge(t.cell(r1, c1))
            m.text = "" if text is None else str(text)
            for p in m.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(fontSize)
                    run.bold = r0 < headerRows
        for ri, row in enumerate(t.rows):
            trPr = row._tr.get_or_add_trPr()
            trPr.append(trPr.makeelement(qn("w:cantSplit"), {qn("w:val"): "true"}))
            if repeatHeader and ri < headerRows:
                trPr.append(trPr.makeelement(qn("w:tblHeader"), {qn("w:val"): "true"}))
        if widths:
            t.autofit = False
            for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths):
                gc.set(qn("w:w"), str(int(w * 567)))
            tblPr = t._tbl.tblPr
            tblPr.append(tblPr.makeelement(qn("w:tblLayout"), {qn("w:type"): "fixed"}))
            for row in t.rows:
                for j, w in enumerate(widths):
                    row.cells[j].width = Cm(w)
        if caption and captionAfter:
            self.doc.add_paragraph(caption)
        cells = []
        for i, row in enumerate(grid):
            for j, v in enumerate(row):
                if (i, j) in covered:
                    continue
                span = next(((r1 - r0 + 1, c1 - c0 + 1) for r0, c0, r1, c1 in merges if (r0, c0) == (i, j)), (1, 1))
                cells.append({"row": i, "col": j, "rowSpan": span[0], "colSpan": span[1],
                              "text": "" if v is None else str(v), "isHeader": i < headerRows})
        self.tables.append({"caption": caption, "nRows": nRows, "nCols": nCols, "nHeaderRows": headerRows,
                            "cells": cells, "repeatHeader": repeatHeader, "cases": cases or []})
        return t

    def nativeChart(self, caption: str, kind: str, categories: list[str], series: list[tuple[str, list[float]]],
                    title: str, labels: bool = True, unit: str | None = None, widthCm: float = 15.0,
                    heightCm: float = 8.5):
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
        from pptx.util import Pt as PPt

        xl = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "stackedBar": XL_CHART_TYPE.COLUMN_STACKED,
              "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE}[kind]
        data = CategoryChartData()
        data.categories = categories
        for name, vals in series:
            data.add_series(name, vals)
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        gf = slide.shapes.add_chart(xl, 0, 0, Emu(int(widthCm * 360000)), Emu(int(heightCm * 360000)), data)
        ch = gf.chart
        ch.has_title = True
        ch.chart_title.text_frame.text = title
        ch.chart_title.text_frame.paragraphs[0].runs[0].font.size = PPt(12)
        ch.has_legend = len(series) > 1 or kind == "pie"
        if ch.has_legend:
            ch.legend.position = XL_LEGEND_POSITION.BOTTOM
            ch.legend.include_in_layout = False
        if labels:
            pl = ch.plots[0]
            pl.has_data_labels = True
            pl.data_labels.show_value = True
            pl.data_labels.font.size = PPt(9)
            if kind == "pie":
                pl.data_labels.show_category_name = False
        cp = gf.chart_part
        xlsxBlob = cp.chart_workbook.xlsx_part.blob
        chartBlob = cp.blob
        self.nCharts += 1
        n = self.nCharts
        pkg = self.doc.part.package
        part = Part(PackURI(f"/word/charts/chart{n}.xml"), CHART_CT, chartBlob, pkg)
        xpart = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{n}.xlsx"), XLSX_CT, xlsxBlob, pkg)
        part.relate_to(xpart, RT.PACKAGE)
        rId = self.doc.part.relate_to(part, RT.CHART)
        cx, cy = int(widthCm * 360000), int(heightCm * 360000)
        xml = (f'<w:r {nsdecls("w", "wp", "a", "c", "r")}><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
               f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
               f'<wp:docPr id="{1000 + n}" name="Chart {n}"/><wp:cNvGraphicFramePr/>'
               f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
               f'<c:chart r:id="{rId}"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
        p = self.doc.add_paragraph()
        p._p.append(parse_xml(xml))
        self.doc.add_paragraph(caption)
        self.charts.append(self._chartGold(caption, kind, categories, series, title, labels, unit, "native"))

    def imageChart(self, caption: str, kind: str, categories: list[str], series: list[tuple[str, list[float]]],
                   title: str, labels: bool = True, unit: str | None = None, widthCm: float = 14.0,
                   decimals: int = 0, degrade: str | None = None):
        fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=170)
        fmt = (lambda v: vn(v, decimals) + ("%" if unit == "%" else ""))
        if kind == "pie":
            vals = series[0][1]
            lab = [f"{c}\n{fmt(v)}" for c, v in zip(categories, vals)] if labels else categories
            ax.pie(vals, labels=lab, colors=PALETTE[: len(vals)], startangle=90, counterclock=False,
                   wedgeprops={"linewidth": 1, "edgecolor": "white"}, textprops={"fontsize": 8})
            ax.axis("equal")
        elif kind == "line":
            for i, (name, vals) in enumerate(series):
                ax.plot(categories, vals, marker="o", color=PALETTE[i], label=name)
                if labels:
                    for x, v in zip(categories, vals):
                        ax.annotate(fmt(v), (x, v), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=7)
        else:
            import numpy as np

            x = np.arange(len(categories))
            if kind == "stackedBar":
                bottom = np.zeros(len(categories))
                for i, (name, vals) in enumerate(series):
                    bars = ax.bar(x, vals, 0.6, bottom=bottom, color=PALETTE[i], label=name)
                    if labels:
                        ax.bar_label(bars, labels=[fmt(v) for v in vals], label_type="center", fontsize=7,
                                     color="white")
                    bottom += np.array(vals)
            else:
                w = 0.8 / len(series)
                for i, (name, vals) in enumerate(series):
                    bars = ax.bar(x + (i - (len(series) - 1) / 2) * w, vals, w, color=PALETTE[i], label=name)
                    if labels:
                        ax.bar_label(bars, labels=[fmt(v) for v in vals], padding=2, fontsize=7)
            ax.set_xticks(x, categories, fontsize=8)
        if kind != "pie":
            ax.spines[["top", "right"]].set_visible(False)
            if unit:
                ax.set_ylabel(unit)
            if len(series) > 1:
                ax.legend(fontsize=7, frameon=False)
        ax.set_title(title, fontsize=10)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        plt.close(fig)
        self.doc.add_picture(io.BytesIO(degradePng(buf.getvalue(), degrade)), width=Cm(widthCm))
        self.doc.add_paragraph(caption)
        gold = self._chartGold(caption, kind, categories, series, title, labels, unit, "image")
        if degrade:
            gold["degrade"] = degrade
        self.charts.append(gold)

    def imageFigure(self, caption: str, drawer, degrade: str | None = None):
        fig, ax = plt.subplots(figsize=(6.0, 3.2), dpi=150)
        drawer(ax)
        ax.set_axis_off()
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        plt.close(fig)
        self.doc.add_picture(io.BytesIO(degradePng(buf.getvalue(), degrade)), width=Cm(13))
        self.doc.add_paragraph(caption)
        self.figures.append({"caption": caption, "isChart": False})

    @staticmethod
    def _chartGold(caption, kind, categories, series, title, labels, unit, embed) -> dict:
        return {"caption": caption, "chartType": kind, "title": title, "hasDataLabels": labels, "unit": unit,
                "embed": embed, "categories": list(categories),
                "series": [{"name": n, "values": [float(v) for v in vals]} for n, vals in series]}

    def save(self, outDir: Path, fmt: str) -> Path:
        outDir.mkdir(parents=True, exist_ok=True)
        docx = outDir / f"{self.fileStem}.docx"
        self.doc.save(docx)
        if fmt == "docx":
            return docx
        pdf = toPdf(docx, outDir)
        docx.unlink()
        return pdf


def toPdf(docx: Path, outDir: Path) -> Path:
    exe = sofficeBin()
    if exe is None:
        raise RuntimeError("Cần LibreOffice để chuyển DOCX sang PDF")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([exe, f"-env:UserInstallation=file://{tmp}/lo", "--headless", "--convert-to", "pdf",
                        "--outdir", tmp, str(docx)], check=True, capture_output=True, timeout=240)
        out = outDir / f"{docx.stem}.pdf"
        shutil.move(str(Path(tmp) / f"{docx.stem}.pdf"), out)
    return out

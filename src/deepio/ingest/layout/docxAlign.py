from __future__ import annotations

import re
import unicodedata

import pymupdf

from ...schema import BBox, Chart, Document, Figure, Page, Table
from ...store.assets import saveAsset


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "").lower()).strip()


def _probe(el) -> list[str]:
    if isinstance(el, (Table, Chart, Figure)) and getattr(el, "caption", None):
        return [el.caption, " ".join(el.caption.split()[:6])]
    if isinstance(el, Table):
        first = [c.text for c in el.cells if c.text][:3]
        return [" ".join(first)] + first
    words = (el.text or "").split()
    return [" ".join(words[:8]), " ".join(words[:5])] if words else []


def _union(rects) -> BBox:
    return BBox(x0=round(min(r.x0 for r in rects), 1), y0=round(min(r.y0 for r in rects), 1),
                x1=round(max(r.x1 for r in rects), 1), y1=round(max(r.y1 for r in rects), 1))


def align(doc: Document, pdfPath, dpi: int = 110) -> int:
    pdf = pymupdf.open(pdfPath)
    doc.pages = []
    for i, pg in enumerate(pdf):
        img = pg.get_pixmap(dpi=dpi).tobytes("png")
        doc.pages.append(Page(number=i + 1, width=pg.rect.width, height=pg.rect.height,
                              imagePath=saveAsset(doc.docId, f"page_{i + 1}.png", img)))
    texts = [_norm(p.get_text()) for p in pdf]
    cursor, placed = 0, 0
    for el in doc.elements:
        loc = el.provenance.locations[0] if el.provenance.locations else None
        if loc is None:
            continue
        for probe in _probe(el):
            key = _norm(probe)
            if len(key) < 4:
                continue
            page = next((i for i in range(cursor, len(texts)) if key in texts[i]), None)
            if page is None:
                continue
            rects = pdf[page].search_for(probe)
            if not rects:
                continue
            box = _union(rects[:1])
            if isinstance(el, Table):
                cellRects = []
                for c in el.cells:
                    if c.text:
                        rs = [r for r in pdf[page].search_for(c.text) if r.y0 >= box.y0 - 2]
                        if rs:
                            cellRects.append(rs[0])
                if cellRects:
                    box = _union([pymupdf.Rect(box.x0, box.y0, box.x1, box.y1), *cellRects])
            elif len((el.text or "").split()) > 8:
                tail = " ".join(el.text.split()[-5:])
                ends = [r for r in pdf[page].search_for(tail) if r.y0 >= box.y0 - 2]
                if ends:
                    box = _union([pymupdf.Rect(box.x0, box.y0, box.x1, box.y1), ends[0]])
            elif isinstance(el, (Chart, Figure)):
                below = [d["rect"] for d in pdf[page].get_drawings() if box.y1 - 2 <= d["rect"].y0 <= box.y1 + 340]
                below += [pymupdf.Rect(i["bbox"]) for i in pdf[page].get_image_info() if i["bbox"][1] >= box.y1 - 2]
                if below:
                    box = _union([pymupdf.Rect(box.x0, box.y0, box.x1, box.y1), *below])
            loc.renderPage, loc.renderBbox = page + 1, box
            cursor = page
            placed += 1
            break
    doc.metadata["renderedPdf"] = str(pdfPath)
    return placed

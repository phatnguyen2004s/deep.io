from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from ..schema import BBox, Element

_NONW = re.compile(r"[^\w%]+")


def quoteKey(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").lower().replace("­", "")
    s = re.sub(r"-\s*\n\s*", "", s)
    return _NONW.sub(" ", s).strip()


def _windows(k: str, size: int = 32) -> list[str]:
    if len(k) <= size:
        return [k] if k else []
    step = max(8, size // 2)
    return [k[i : i + size] for i in range(0, len(k) - size + 1, step)] + [k[-size:]]


def overlap(quote: str, text: str) -> float:
    ws = _windows(quoteKey(quote))
    if not ws:
        return 0.0
    t = quoteKey(text)
    return sum(w in t for w in ws) / len(ws)


@lru_cache(maxsize=32)
def _pdf(path: str):
    import pymupdf

    return pymupdf.open(path)


def _pageText(path: str | None, page: int, clip: BBox | None) -> str:
    if not path:
        return ""
    try:
        pg = _pdf(path)[page - 1]
    except Exception:
        return ""
    if clip is None:
        return pg.get_text()
    import pymupdf

    r = pymupdf.Rect(clip.x0 - 2, clip.y0 - 2, clip.x1 + 2, clip.y1 + 2)
    return pg.get_text(clip=r)


def _elementText(e) -> str:
    cells = getattr(e, "cells", None)
    if cells:
        return " ".join(c.text for c in cells if c.text)
    return e.text or getattr(e, "caption", None) or ""


class QuoteLocator:
    def __init__(self, store=None):
        self.store = store
        self.meta: dict[str, dict] = {}

    def _docMeta(self, docId: str) -> dict:
        if docId not in self.meta:
            doc = self.store.getDocument(docId) if self.store is not None else None
            self.meta[docId] = doc.metadata if doc else {}
        return self.meta[docId]

    def bestElement(self, elements: list[Element], quote: str) -> Element:
        if len(elements) == 1 or not quote:
            return elements[0]
        scored = [(overlap(quote, _elementText(e)), -i, e) for i, e in enumerate(elements)]
        best = max(scored, key=lambda x: (x[0], x[1]))
        return best[2] if best[0] > 0 else elements[0]

    def place(self, el: Element, quote: str) -> tuple[int | None, BBox | None]:
        prov = el.provenance
        locs = [loc for loc in prov.locations if (loc.page or loc.renderPage)]
        if not locs:
            return prov.shownPageStart, prov.shownBbox
        pages = list(dict.fromkeys(loc.page or loc.renderPage for loc in locs))
        first = locs[0]
        if len(pages) == 1 or not quote or self.store is None:
            return pages[0], first.bbox if first.page else first.renderBbox
        meta = self._docMeta(el.docId)
        best, bestScore = first, -1.0
        for loc in locs:
            rendered = loc.page is None
            path = meta.get("renderedPdf") if rendered else meta.get("sourcePath")
            clip = loc.renderBbox if rendered else loc.bbox
            score = overlap(quote, _pageText(path, loc.page or loc.renderPage, clip))
            if score > bestScore + 1e-9:
                best, bestScore = loc, score
        if bestScore <= 0:
            return pages[0], first.bbox if first.page else first.renderBbox
        return best.page or best.renderPage, best.bbox if best.page else best.renderBbox

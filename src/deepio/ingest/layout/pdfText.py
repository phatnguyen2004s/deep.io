from __future__ import annotations

import re
import unicodedata

import pymupdf

from ...schema import BBox
from ..enrich.normalize import normalizeText


def visualText(chars: list[tuple[float, float, float, float, str]]) -> str:
    lines: list[dict] = []
    for ch in sorted(chars, key=lambda c: (c[2], c[0])):
        for ln in lines:
            overlap = min(ln["y1"], ch[3]) - max(ln["y0"], ch[2])
            if overlap > 0.5 * min(ln["y1"] - ln["y0"], ch[3] - ch[2]):
                ln["chars"].append(ch)
                break
        else:
            lines.append({"y0": ch[2], "y1": ch[3], "chars": [ch]})
    out = []
    for ln in sorted(lines, key=lambda x: x["y0"]):
        cs = sorted(ln["chars"], key=lambda c: c[0])
        glyphs = [c for c in cs if not c[4].isspace()]
        kept = []
        for c in cs:
            if c[4].isspace() and any(min(c[1], g[1]) - max(c[0], g[0]) > 0.5 * min(c[1] - c[0], g[1] - g[0])
                                      for g in glyphs):
                continue
            kept.append(c[4])
        line = "".join(kept).strip()
        if line:
            out.append(line)
    return " ".join(out)


_BREAK = re.compile(r"([A-Za-z0-9@/_.:-]+)-\n([A-Za-z0-9@/_.:-]+)")


def _glyphKey(text: str) -> list[str]:
    return sorted(ch for ch in unicodedata.normalize("NFC", text) if not ch.isspace())


class PdfTextFixer:
    def __init__(self, pdf: pymupdf.Document):
        self.pdf = pdf
        self.pages: dict[int, list[tuple[float, float, float, float, str]]] = {}
        self.breaks: dict[int, list[tuple[str, str]]] = {}

    def keepHyphens(self, pageNo: int | None, text: str) -> str:
        if not text or self.pdf is None or pageNo is None or pageNo < 1 or pageNo > len(self.pdf):
            return text
        if pageNo not in self.breaks:
            self.breaks[pageNo] = _BREAK.findall(self.pdf[pageNo - 1].get_text())
        for a, b in self.breaks[pageNo]:
            tok = f"{a}-{b}"
            if not (set(tok) & set(".@/") or any(ch.isdigit() for ch in tok)):
                continue
            if a + b in text and tok not in text:
                text = text.replace(a + b, tok)
        return text

    def _chars(self, pageNo: int) -> list[tuple[float, float, float, float, str]]:
        if pageNo not in self.pages:
            chars = []
            raw = self.pdf[pageNo - 1].get_text("rawdict")
            for block in raw["blocks"]:
                for line in block.get("lines", []):
                    y0, y1 = line["bbox"][1], line["bbox"][3]
                    for span in line["spans"]:
                        for c in span["chars"]:
                            chars.append((c["bbox"][0], c["bbox"][2], y0, y1, c["c"]))
            self.pages[pageNo] = chars
        return self.pages[pageNo]

    def repair(self, pageNo: int | None, bbox: BBox | None, text: str) -> str:
        return self.keepHyphens(pageNo, self._repair(pageNo, bbox, text))

    def _repair(self, pageNo: int | None, bbox: BBox | None, text: str) -> str:
        if not text or pageNo is None or bbox is None:
            return text
        pad = 2.0
        inside = [c for c in self._chars(pageNo)
                  if c[0] >= bbox.x0 - pad and c[1] <= bbox.x1 + pad and (c[2] + c[3]) / 2 >= bbox.y0 - pad
                  and (c[2] + c[3]) / 2 <= bbox.y1 + pad]
        fixed = normalizeText(visualText(inside))
        if fixed and fixed != text and _glyphKey(fixed) == _glyphKey(text):
            return fixed
        return text

from __future__ import annotations

import pymupdf

SEVERE_DPI = 60
MILD_DPI = 140
MIN_WORDS = 3
UNREADABLE_NOTE = "ẢNH MỜ: không đọc được số liệu trong hình, không suy đoán con số."
LOWRES_NOTE = "Ảnh có độ phân giải thấp: số liệu đọc được có thể sai, cần nêu rõ khi trả lời."


def embeddedDpi(page: pymupdf.Page, rect: pymupdf.Rect) -> float | None:
    best = None
    for info in page.get_image_info():
        bb = pymupdf.Rect(info["bbox"])
        inter = bb & rect
        if bb.is_empty or inter.is_empty:
            continue
        if inter.get_area() < 0.5 * min(bb.get_area(), rect.get_area()):
            continue
        dpi = min(info["width"] / max(bb.width / 72, 1e-6), info["height"] / max(bb.height / 72, 1e-6))
        best = dpi if best is None else min(best, dpi)
    return best


def imageDpi(img: bytes, widthPt: float | None) -> float | None:
    if not widthPt:
        return None
    from io import BytesIO

    from PIL import Image

    try:
        w = Image.open(BytesIO(img)).size[0]
    except Exception:
        return None
    return w / (widthPt / 72)


def readableWords(png: bytes) -> int:
    from .tables.ocrTable import _engine

    out = _engine()(png)
    return sum(1 for t, s in zip(out.txts or [], out.scores or []) if t and len(t.strip()) >= 2 and s >= 0.85)


def assess(dpi: float | None, png: bytes) -> str:
    if dpi is None:
        return "clear"
    if dpi < SEVERE_DPI and readableWords(png) < MIN_WORDS:
        return "severe"
    if dpi < MILD_DPI:
        return "mild"
    return "clear"

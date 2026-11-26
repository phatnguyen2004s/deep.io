from __future__ import annotations

import difflib
import hashlib
import json
import re
import unicodedata

import pymupdf

from ..schema import BBox
from ..settings import loadSettings
from ..utils.logging import getLogger
from .tables.build import RawCell

log = getLogger("scanPage")

DPI = 200
PROMPT = ("Đây là ảnh một trang tài liệu scan tiếng Việt. Chép lại NGUYÊN VĂN toàn bộ chữ trên trang theo thứ tự đọc, "
          "giữ đúng dấu tiếng Việt, chữ số, ký hiệu và địa chỉ email. Mỗi tiêu đề hoặc đoạn văn viết trên một dòng riêng. "
          "CHỈ khi trên ảnh có bảng kẻ ô thì chép bảng đó dạng Markdown: mỗi hàng một dòng dạng | ô | ô |, hàng đầu là "
          "tiêu đề cột, không thêm dòng ---. Văn bản thường KHÔNG đưa vào bảng. "
          "Không thêm, không bớt, không tóm tắt, không giải thích.")
_DIGITS = re.compile(r"\d+")


def isScanned(page: pymupdf.Page) -> bool:
    if page.get_text("text").strip():
        return False
    area = page.rect.get_area()
    cover = sum((pymupdf.Rect(i["bbox"]) & page.rect).get_area() for i in page.get_image_info())
    return area > 0 and cover / area >= 0.5


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", "", s)


def _transcribe(vlm, png: bytes) -> str:
    cache = loadSettings().path("paths.cacheDir") / "vlm"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(vlm.name.encode() + PROMPT.encode() + png).hexdigest()
    hit = cache / f"scan_{key}.json"
    if hit.exists():
        return json.loads(hit.read_text(encoding="utf-8"))["text"]
    resp = vlm.readImage(png, PROMPT, maxTokens=4000)
    text = re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip()
    text = re.sub(r"^```\w*\n?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    hit.write_text(json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8")
    return text


def _ocrLines(png: bytes) -> list[tuple[str, tuple[float, float, float, float]]]:
    from .tables.ocrTable import ocrWords

    words = sorted(ocrWords(png), key=lambda w: (w.cy, w.x0))
    lines: list[list] = []
    for w in words:
        if lines and abs(w.cy - lines[-1][-1].cy) < 0.6 * (w.y1 - w.y0):
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for ln in lines:
        ln.sort(key=lambda w: w.x0)
        out.append((" ".join(w.text for w in ln), (min(w.x0 for w in ln), min(w.y0 for w in ln),
                                                    max(w.x1 for w in ln), max(w.y1 for w in ln))))
    return out


def _fixDigits(text: str, ocr: str) -> str:
    a, b = _DIGITS.findall(text), _DIGITS.findall(ocr)
    if len(a) != len(b) or a == b:
        return text
    it = iter(b)
    return _DIGITS.sub(lambda m: next(it), text)


def _match(line: str, ocr: list[tuple[str, tuple]], used: set[int], maxRun: int = 4) -> tuple[list[int], float]:
    p = _plain(line)
    best: list[int] = []
    score = 0.0
    for i in range(len(ocr)):
        run: list[int] = []
        for j in range(i, min(len(ocr), i + maxRun)):
            if j in used:
                break
            run.append(j)
            r = difflib.SequenceMatcher(None, p, "".join(_plain(ocr[k][0]) for k in run)).ratio()
            if r > score:
                best, score = list(run), r
    return best, score


def _union(ocr, idx):
    bs = [ocr[k][1] for k in idx]
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))


def readScannedPage(page: pymupdf.Page, pageNo: int, vlm) -> list[dict]:
    png = page.get_pixmap(dpi=DPI).tobytes("png")
    scale = 72 / DPI
    ocr = _ocrLines(png)

    def box(b):
        return BBox(x0=round(b[0] * scale, 1), y0=round(b[1] * scale, 1), x1=round(b[2] * scale, 1), y1=round(b[3] * scale, 1))

    if vlm is None:
        return [{"kind": "paragraph", "text": t, "bbox": box(b), "flags": ["ocr:rapidocr"]} for t, b in ocr]
    try:
        text = _transcribe(vlm, png)
    except Exception as e:
        log.warning("VLM lỗi khi chép trang scan %s: %s", pageNo, e)
        return [{"kind": "paragraph", "text": t, "bbox": box(b), "flags": ["ocr:rapidocr"]} for t, b in ocr]
    blocks: list[dict] = []
    used: set[int] = set()
    table: list[list[str]] = []
    tableBoxes: list[tuple] = []

    def flushTable():
        nonlocal table, tableBoxes
        body = table[1:]
        if table and (len(table[0]) < 2 or sum(sum(1 for c in r if c) <= 1 for r in body) > len(body) / 2):
            for r in body or table:
                text = " ".join(c for c in r if c)
                idx, score = _match(text, ocr, used)
                bb = _union(ocr, idx) if idx and score >= 0.45 else None
                if bb:
                    used.update(idx)
                blocks.append({"kind": "paragraph", "text": text, "bbox": box(bb) if bb else None,
                               "flags": ["scan", "ocr:vlmText"]})
            table, tableBoxes = [], []
            return
        if table:
            width = max(len(r) for r in table)
            cells = [RawCell(row=i, col=k, text=(r[k] if k < len(r) else ""), isHeader=i == 0 or None, page=pageNo)
                     for i, r in enumerate(table) for k in range(width)]
            bb = (min(b[0] for b in tableBoxes), min(b[1] for b in tableBoxes), max(b[2] for b in tableBoxes),
                  max(b[3] for b in tableBoxes)) if tableBoxes else (0, 0, page.rect.width / scale, page.rect.height / scale)
            blocks.append({"kind": "table", "cells": cells, "bbox": box(bb), "flags": ["scan", "ocr:vlmText"]})
        table, tableBoxes = [], []

    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"\|?\s*:?-{2,}.*", line):
            continue
        if line.startswith("|"):
            row = [c.strip() for c in line.strip("|").split("|")]
            idx, score = _match(" ".join(row), ocr, used, maxRun=1)
            if idx and score >= 0.5:
                used.update(idx)
                tableBoxes.append(_union(ocr, idx))
                fixed = _fixDigits(" | ".join(row), ocr[idx[0]][0])
                row = [c.strip() for c in fixed.split(" | ")] if fixed.count(" | ") == len(row) - 1 else row
            table.append(row)
            continue
        flushTable()
        line = line.lstrip("#").strip()
        idx, score = _match(line, ocr, used)
        bb = None
        if idx and score >= 0.45:
            used.update(idx)
            bb = _union(ocr, idx)
            line = _fixDigits(line, " ".join(ocr[k][0] for k in idx))
        blocks.append({"kind": "paragraph", "text": line, "bbox": box(bb) if bb else None,
                       "flags": ["scan", "ocr:vlmText"]})
    flushTable()
    return blocks

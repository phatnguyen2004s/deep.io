from __future__ import annotations

import hashlib
import json
import re
import statistics
from dataclasses import dataclass
from functools import lru_cache

from ...schema import BBox
from ...settings import CONFIG_DIR, loadSettings
from ...utils.logging import getLogger
from .build import RawCell

log = getLogger("ocrTable")
DPI = 300
_DIGITS = re.compile(r"\d")

SCHEMA = {
    "type": "object",
    "properties": {
        "isTable": {"type": "boolean"},
        "nHeaderRows": {"type": "integer"},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
    },
    "required": ["isTable", "nHeaderRows", "rows"],
}


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@lru_cache(maxsize=1)
def _engine():
    from rapidocr import RapidOCR

    return RapidOCR()


def ocrWords(png: bytes) -> list[Word]:
    out = _engine()(png)
    words = []
    for txt, box in zip(out.txts or [], out.boxes if out.boxes is not None else []):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        if txt and txt.strip():
            words.append(Word(txt.strip(), min(xs), min(ys), max(xs), max(ys)))
    return words


def _rows(words: list[Word]) -> list[list[Word]]:
    if not words:
        return []
    h = statistics.median(w.y1 - w.y0 for w in words)
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        if rows and abs(w.cy - statistics.mean(x.cy for x in rows[-1])) < 0.6 * h:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w.x0) for r in rows]


def _cols(words: list[Word]) -> list[tuple[float, float]]:
    spans: list[list[float]] = []
    for w in sorted(words, key=lambda w: w.x0):
        if spans and w.x0 <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], w.x1)
        else:
            spans.append([w.x0, w.x1])
    return [(a, b) for a, b in spans]


def ocrGrid(words: list[Word]) -> tuple[list[list[str]], list[list[Word | None]]]:
    rows, cols = _rows(words), _cols(words)
    texts, boxes = [], []
    for r in rows:
        line: list[list[Word]] = [[] for _ in cols]
        for w in r:
            k = next((i for i, (a, b) in enumerate(cols) if a - 1 <= (w.x0 + w.x1) / 2 <= b + 1), 0)
            line[k].append(w)
        texts.append([" ".join(x.text for x in ws) for ws in line])
        boxes.append([Word(" ".join(x.text for x in ws), min(x.x0 for x in ws), min(x.y0 for x in ws),
                           max(x.x1 for x in ws), max(x.y1 for x in ws)) if ws else None for ws in line])
    return texts, boxes


def _prompt() -> str:
    return (CONFIG_DIR / "prompts/tableVlm.v1.j2").read_text(encoding="utf-8")


def vlmGrid(vlm, png: bytes) -> dict | None:
    if vlm is None:
        return None
    prompt = _prompt()
    cache = loadSettings().path("paths.cacheDir") / "vlm"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(vlm.name.encode() + prompt.encode() + png).hexdigest()
    hit = cache / f"{key}.json"
    if hit.exists():
        return json.loads(hit.read_text(encoding="utf-8"))
    try:
        resp = vlm.readImage(png, prompt, jsonSchema=SCHEMA, maxTokens=3000)
        data = json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip())
    except Exception as e:
        log.warning("VLM lỗi khi chép bảng ảnh: %s", e)
        return None
    data["_cacheFile"] = f"vlm/{key}.json"
    hit.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _digits(s: str) -> str:
    return "".join(_DIGITS.findall(s or ""))


def readImageTable(png: bytes, rect: BBox, pageNo: int, vlm=None) -> tuple[list[RawCell], list[str]]:
    words = ocrWords(png)
    oTexts, oBoxes = ocrGrid(words)
    data = vlmGrid(vlm, png)
    flags = ["ocr:rapidocr"]
    vRows = [list(map(str, r)) for r in (data or {}).get("rows") or [] if isinstance(r, list)]
    nHead = int((data or {}).get("nHeaderRows") or 1)
    sameShape = bool(vRows) and len(vRows) == len(oTexts) and all(len(r) == len(oTexts[0]) for r in vRows) and \
        all(len(r) == len(vRows[0]) for r in oTexts)
    if sameShape:
        texts, boxes = vRows, oBoxes
        flags.append("ocr:vlmText")
        fixed = 0
        for i, row in enumerate(texts):
            for k, v in enumerate(row):
                o = oTexts[i][k]
                if _digits(o) and _digits(v) and _digits(v) != _digits(o):
                    row[k] = o
                    fixed += 1
        if fixed:
            flags.append(f"ocr:digitsFromOcr={fixed}")
    elif data and data.get("isTable") and vRows:
        width = max(len(r) for r in vRows)
        texts = [r + [""] * (width - len(r)) for r in vRows]
        boxes = [[None] * width for _ in texts]
        flags.append("ocr:vlmOnly")
    elif oTexts:
        texts, boxes = oTexts, oBoxes
        flags.append("ocr:ocrText")
    else:
        return [], flags
    scale = 72 / DPI
    cells = []
    for i, row in enumerate(texts):
        for k, v in enumerate(row):
            b = boxes[i][k] if i < len(boxes) and k < len(boxes[i]) else None
            bbox = BBox(x0=round(rect.x0 + b.x0 * scale, 1), y0=round(rect.y0 + b.y0 * scale, 1),
                        x1=round(rect.x0 + b.x1 * scale, 1), y1=round(rect.y0 + b.y1 * scale, 1)) if b else None
            cells.append(RawCell(row=i, col=k, text=v.strip(), isHeader=i < nHead or None, page=pageNo, bbox=bbox))
    return cells, flags

from __future__ import annotations

import re
from functools import lru_cache

import yaml

from ...schema import Quantity
from ...settings import CONFIG_DIR

NUM_RE = re.compile(
    r"(?<![\w.,/-])(?P<num>[-−]?\d{1,3}(?:\.\d{3})+(?:,\d+)?|[-−]?\d+\.\d+|[-−]?\d+(?:,\d+)?)"
    r"(?P<pct>\s?%)?(?:\s?(?P<scale>nghìn|ngàn|triệu|tỷ)\b)?(?![\w/-])"
)


@lru_cache(maxsize=1)
def _units() -> dict:
    return yaml.safe_load((CONFIG_DIR / "dictionaries/units.yaml").read_text(encoding="utf-8"))


VI_HINT = re.compile(r"\d,\d{1,2}(?!\d)|\d{1,3}(?:\.\d{3})+,\d")
EN_HINT = re.compile(r"(?<![\d.])\d+\.\d{1,2}(?![\d.])|\d{1,3}(?:,\d{3})+\.\d")


def numberStyle(texts: list[str]) -> str | None:
    vi = sum(1 for t in texts if VI_HINT.search(t or ""))
    en = sum(1 for t in texts if EN_HINT.search(t or ""))
    if vi and en:
        return "mixed"
    return "vi" if vi else ("en" if en else None)


def parseNumber(token: str, style: str | None = None) -> float | None:
    t = token.strip().replace("−", "-").replace(" ", "")
    if style == "en":
        if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
            return float(t.replace(",", ""))
        if re.fullmatch(r"-?\d+(\.\d+)?", t):
            return float(t)
        return None
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
        return float(t.replace(".", "").replace(",", "."))
    if re.fullmatch(r"-?\d+,\d+", t):
        return float(t.replace(",", "."))
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", t):
        return float(t.replace(",", ""))
    if re.fullmatch(r"-?\d+(\.\d+)?", t):
        return float(t)
    return None


def parseQuantity(text: str, style: str | None = None) -> Quantity | None:
    s = (text or "").strip()
    m = NUM_RE.fullmatch(s)
    if not m:
        return None
    v = parseNumber(m.group("num"), "en" if style == "en" else None)
    if v is None:
        return None
    scale = _units()["scale"].get(m.group("scale") or "", 1.0)
    unit = "%" if m.group("pct") else None
    return Quantity(raw=s, value=v * scale, unit=unit, scale=scale)


def fmtMachine(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.4f}".rstrip("0").rstrip(".")


_SKIP = re.compile(
    r"CVE-\d{4}-\d+|\bT\d{4}(?:\.\d{3})?\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-fA-F]{32,64}\b|"
    r"(?i:\b(?:tháng|tuần|quý|năm|ngày|bảng|hình|mục|bước|phần|khối|nhóm|lớp|tầng|top|t|q|l)\s*\d+\b)|"
    r"\b\d{1,2}:\d{2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{1,2}/\d{4}\b|\bR-\d+\b|\bv?\d+\.\d+\.\d+\b|\bSC-\d{4}-\d+\b"
)


def numbersInText(text: str) -> list[float]:
    cleaned = _SKIP.sub(" ", text or "")
    out = []
    for m in NUM_RE.finditer(cleaned):
        v = parseNumber(m.group("num"))
        if v is not None:
            scale = _units()["scale"].get(m.group("scale") or "", 1.0)
            out.append(v * scale)
    return out

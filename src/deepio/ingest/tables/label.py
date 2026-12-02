from __future__ import annotations

import re
import unicodedata

from ...schema import Element, Table

LABEL_RE = re.compile(r"\b(phu luc|bang|bieu)\s+(?:so\s+)?([0-9]{1,3}|[ivxlc]{1,6})(?![\w.])", re.IGNORECASE)
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
_KIND = {"phu luc": "phuLuc", "bang": "bang", "bieu": "bang"}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").split())


def _num(tok: str) -> int | None:
    tok = tok.lower()
    if tok.isdigit():
        return int(tok)
    if not all(ch in _ROMAN for ch in tok):
        return None
    total = 0
    for i, ch in enumerate(tok):
        v = _ROMAN[ch]
        total += -v if i + 1 < len(tok) and _ROMAN[tok[i + 1]] > v else v
    return total


def labelKeys(text: str) -> set[tuple[str, int]]:
    out = set()
    for kind, tok in LABEL_RE.findall(fold(text)):
        n = _num(tok)
        if n:
            out.add((_KIND[kind.lower()], n))
    return out


def tableLabels(elements: list[Element]) -> dict[str, str]:
    out = {}
    for i, el in enumerate(elements):
        if not isinstance(el, Table):
            continue
        parts = [el.caption or ""]
        if not labelKeys(el.caption or ""):
            for prev in reversed(elements[max(0, i - 3):i]):
                txt = (prev.text or "").strip()
                if isinstance(prev, Table) or len(txt) > 160:
                    break
                if LABEL_RE.match(fold(txt)):
                    parts.insert(0, txt)
                    break
        if el.headingPath and fold(el.headingPath[-1]) not in fold(" ".join(parts)):
            parts.append(el.headingPath[-1])
        out[el.elementId] = " · ".join(p for p in parts if p).strip()
    return out

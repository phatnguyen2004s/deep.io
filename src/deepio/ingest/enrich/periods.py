from __future__ import annotations

import calendar
import datetime as dt
import re

from ...schema import Period

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
Q = re.compile(r"\b(?:quý|quy|q)\s*(i{1,3}|iv|[1-4])\s*(?:/|-|năm|nam|\s)\s*(20\d{2})\b", re.IGNORECASE)
M = re.compile(r"\btháng\s*(1[0-2]|0?[1-9])\s*(?:/|-|năm|\s)\s*(20\d{2})\b", re.IGNORECASE)
H = re.compile(r"\b(?:(6|sáu)\s*tháng\s*(đầu|cuối)\s*năm|h([12])\s*/?)\s*(20\d{2})\b", re.IGNORECASE)
Y = re.compile(r"\bnăm\s*(20\d{2})\b", re.IGNORECASE)
D = re.compile(r"\b(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])/(20\d{2})\b")


def _month(y: int, m: int) -> tuple[dt.date, dt.date]:
    return dt.date(y, m, 1), dt.date(y, m, calendar.monthrange(y, m)[1])


def findPeriods(text: str) -> list[Period]:
    out: list[Period] = []
    spans: list[tuple[int, int]] = []

    def add(m, label, start, end):
        if any(a <= m.start() < b for a, b in spans):
            return
        spans.append((m.start(), m.end()))
        out.append(Period(label=label, start=start, end=end))

    for m in H.finditer(text or ""):
        y = int(m.group(4))
        first = (m.group(2) or "").lower() == "đầu" or m.group(3) == "1"
        add(m, f"H{1 if first else 2}/{y}", dt.date(y, 1 if first else 7, 1), dt.date(y, 6, 30) if first else dt.date(y, 12, 31))
    for m in Q.finditer(text or ""):
        q = m.group(1).lower()
        q = ROMAN.get(q) or int(q)
        y = int(m.group(2))
        start, _ = _month(y, 3 * q - 2)
        _, end = _month(y, 3 * q)
        add(m, f"Q{q}/{y}", start, end)
    for m in M.finditer(text or ""):
        mo, y = int(m.group(1)), int(m.group(2))
        add(m, f"{mo:02d}/{y}", *_month(y, mo))
    for m in D.finditer(text or ""):
        d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        add(m, d.isoformat(), d, d)
    for m in Y.finditer(text or ""):
        y = int(m.group(1))
        add(m, str(y), dt.date(y, 1, 1), dt.date(y, 12, 31))
    return out


def overlaps(a: Period, start: dt.date, end: dt.date) -> bool:
    return a.start <= end and start <= a.end

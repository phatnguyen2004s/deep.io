from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, replace

from ..schema import Period
from .analyze import QueryInfo, analyze

MAX_PARTS = 4
CODE_KINDS = ("cve", "ipv4", "ipv6", "md5", "sha1", "sha256", "domain")
_UNIT = r"(?:tháng|quý)"
_TOKEN = rf"{_UNIT}\s*\d{{1,2}}(?:\s*(?:/|-)\s*\d{{4}}|\s+năm\s+\d{{4}})?"
_JOIN = r"\s*(?:,\s*(?:và\s+)?|và|hoặc|với|đến|tới|so với)\s*"
_GROUP = re.compile(rf"(?:từ\s+)?{_TOKEN}(?:{_JOIN}(?:{_UNIT}\s*)?\d{{1,2}}(?:\s*(?:/|-)\s*\d{{4}}|\s+năm\s+\d{{4}})?)+(?:\s*(?:/|năm)\s*(\d{{4}}))?",
                    re.IGNORECASE)
_PART = re.compile(rf"({_UNIT})?\s*(\d{{1,2}})(?:\s*(?:/|-)\s*(\d{{4}})|\s+năm\s+(\d{{4}}))?", re.IGNORECASE)
_ASK = r"(?:ai|bao nhiêu|nào|gì|khi nào|ngày nào|mấy|những|các)"
_CLAUSE = re.compile(rf",?\s+(?:và|còn)\s+(?={_ASK}\b)", re.IGNORECASE)
_YEAR = re.compile(r"\b(20\d{2}|19\d{2})\b")


@dataclass
class Plan:
    kind: str
    parts: list[QueryInfo]
    reason: str


def _period(unit: str, n: int, year: int) -> Period | None:
    if unit.startswith("q"):
        if not 1 <= n <= 4:
            return None
        m0 = 3 * (n - 1) + 1
        end = dt.date(year, m0 + 2, calendar.monthrange(year, m0 + 2)[1])
        return Period(label=f"Q{n}/{year}", start=dt.date(year, m0, 1), end=end)
    if not 1 <= n <= 12:
        return None
    return Period(label=f"{n:02d}/{year}", start=dt.date(year, n, 1), end=dt.date(year, n, calendar.monthrange(year, n)[1]))


def _human(p: Period) -> str:
    return f"quý {p.label[1:]}" if p.label.startswith("Q") else f"tháng {p.label.lstrip('0')}"


def _byPeriods(q: QueryInfo) -> Plan | None:
    m = _GROUP.search(q.text)
    if m:
        unit, years = "tháng", _YEAR.findall(q.text)
        tail = m.group(1)
        found = []
        for pm in _PART.finditer(m.group(0)):
            unit = (pm.group(1) or unit).lower()
            year = pm.group(3) or pm.group(4) or tail or (years[0] if years else None)
            if year is None:
                return None
            p = _period(unit, int(pm.group(2)), int(year))
            if p and p.label not in {x.label for x in found}:
                found.append(p)
        if len(found) >= 2:
            parts = [replace(q, text=q.text[:m.start()] + _human(p) + q.text[m.end():], periods=[p]) for p in found[:MAX_PARTS]]
            return Plan("periods", parts, "nhiều mốc thời gian: " + ", ".join(p.label for p in found[:MAX_PARTS]))
    leaves = [p for p in q.periods if not any(o is not p and p.start <= o.start and o.end <= p.end for o in q.periods)]
    if len(leaves) >= 2:
        parts = [replace(q, text=f"{q.text} (chỉ xét {_human(p)})", periods=[p]) for p in leaves[:MAX_PARTS]]
        return Plan("periods", parts, "nhiều mốc thời gian: " + ", ".join(p.label for p in leaves[:MAX_PARTS]))
    return None


def _byCodes(q: QueryInfo) -> Plan | None:
    keys = [k for k in q.entityKeys if k.split(":")[0] in CODE_KINDS]
    if len(keys) < 2:
        return None
    parts = []
    for k in keys[:MAX_PARTS]:
        text = q.text
        for o in keys:
            if o == k:
                continue
            code = re.escape(o.split(":", 1)[1])
            for pat in (rf"\s*(?:,|\bvà\b|\bhoặc\b)\s*{code}", rf"{code}\s*(?:,|\bvà\b|\bhoặc\b)\s*", code):
                text, n = re.subn(pat, " ", text, count=1, flags=re.IGNORECASE)
                if n:
                    break
        parts.append(replace(q, text=re.sub(r"\s{2,}", " ", text).strip(), entityKeys=[k]))
    return Plan("codes", parts, "nhiều mã định danh: " + ", ".join(k.split(":", 1)[1] for k in keys[:MAX_PARTS]))


def _byClauses(q: QueryInfo) -> Plan | None:
    pieces = [s.strip(" ,") for s in _CLAUSE.split(q.text)]
    if len(pieces) < 2 or any(len(s.split()) < 5 for s in pieces):
        return None
    if not re.search(rf"\b{_ASK}\b", pieces[0], re.IGNORECASE):
        return None
    parts = [analyze(s if s.endswith("?") else s + "?", q.refDate) for s in pieces[:MAX_PARTS]]
    return Plan("clauses", parts, "nhiều vế hỏi độc lập")


def decompose(q: QueryInfo) -> Plan | None:
    for f in (_byPeriods, _byCodes, _byClauses):
        plan = f(q)
        if plan:
            return plan
    return None


def mergePeriods(q: QueryInfo, plan: Plan) -> QueryInfo:
    if plan.kind != "periods":
        return q
    known = {p.label for p in q.periods}
    extra = [p for s in plan.parts for p in s.periods if p.label not in known]
    return replace(q, periods=q.periods + extra) if extra else q

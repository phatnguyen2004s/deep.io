from __future__ import annotations

import inspect
import json
import re
import time
import unicodedata
from collections.abc import Callable

from ..ingest.enrich.numbers import fmtMachine, parseNumber
from ..schema import Table
from ..utils.logging import getLogger
from .context import Source

log = getLogger("calc")

CALC_Q = re.compile(r"tổng|cộng lại|chênh lệch|trung bình|nhiều nhất|ít nhất|cao nhất|thấp nhất|lớn nhất|nhỏ nhất|"
                    r"tăng bao nhiêu|giảm bao nhiêu|gấp bao nhiêu|nhiều hơn|ít hơn|cao hơn|thấp hơn|so với",
                    re.IGNORECASE)
TOTAL_ROW = re.compile(r"^\s*(tổng|cộng|total)\b", re.IGNORECASE)
AGGS = ["sum", "mean", "max", "min", "count", "value"]
COMBINE = ["none", "sum", "diff", "ratio", "pctChange"]
_PART = {"type": "object", "properties": {
    "column": {"type": "string"}, "agg": {"type": "string", "enum": AGGS},
    "where": {"type": "array", "items": {"type": "object", "properties": {
        "column": {"type": "string"}, "contains": {"type": "string"}}, "required": ["column", "contains"]}}},
    "required": ["column", "agg", "where"]}


def specSchema(sids: list[str]) -> dict:
    return {"type": "object", "properties": {
        "needCalc": {"type": "boolean"}, "sourceId": {"type": "string", "enum": sids or ["S1"]},
        "a": _PART, "b": _PART, "combine": {"type": "string", "enum": COMBINE}},
        "required": ["needCalc", "sourceId", "a", "b", "combine"]}


PROMPT = """Bạn lập phiếu yêu cầu tính toán trên bảng để trả lời câu hỏi. Không tự tính, chỉ điền phiếu JSON.
- needCalc = false nếu câu hỏi chỉ cần đọc một giá trị có sẵn, không cần cộng, trừ, chia, tìm lớn nhất, nhỏ nhất.
- sourceId: mã bảng cần tính. a: phép trên một cột: column là tên cột chứa số; agg là sum (tổng), mean (trung bình),
  max, min, count (đếm hàng), value (lấy một giá trị); where lọc hàng: cột nào chứa chữ gì (để trống nếu lấy mọi hàng).
- combine: none nếu chỉ cần a; sum = a + b (cộng giá trị của hai hàng, hai đơn vị khác nhau); diff = a - b; ratio = a / b; pctChange = (a - b) / b * 100. Khi combine = none, điền b giống a.
- Dùng đúng tên cột và chữ trong bảng.

CÂU HỎI: {question}

CÁC BẢNG (tên cột và vài hàng đầu):
{tables}"""


def _n(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or "")).lower()).strip()


def isCalcQuestion(text: str) -> bool:
    return bool(CALC_Q.search(text or ""))


def tableSources(sources: list[Source]) -> list[tuple[Source, Table]]:
    return [(s, s.elements[0]) for s in sources if isinstance(s.elements[0], Table) and s.elements[0].contentRecords]


def frame(t: Table):
    import pandas as pd

    return pd.DataFrame(t.contentRecords)


def _num(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return parseNumber(str(v).strip().rstrip("%").strip()) if v is not None else None


def _col(df, name: str) -> str | None:
    want = _n(name)
    cols = {c: _n(c) for c in df.columns}
    for c, n in cols.items():
        if n == want:
            return c
    for c, n in cols.items():
        if want and (want in n or n in want):
            return c
    return None


def _labelCol(df) -> str | None:
    for c in df.columns:
        if df[c].map(lambda v: _num(v) is None).mean() > 0.6:
            return c
    return None


def _part(df, p: dict) -> dict | None:
    col = _col(df, p.get("column", ""))
    if col is None:
        return None
    rows = df[~df.apply(lambda r: any(TOTAL_ROW.match(str(v)) for v in r.values if isinstance(v, str)), axis=1)]
    conds = []
    for w in p.get("where") or []:
        wc = _col(df, w.get("column", ""))
        val = _n(w.get("contains"))
        if wc is None or not val:
            continue
        rows = rows[rows[wc].map(lambda v, val=val: val in _n(v))]
        conds.append(f"{wc} chứa “{w.get('contains')}”")
    vals = [(i, _num(v)) for i, v in rows[col].items()]
    vals = [(i, v) for i, v in vals if v is not None]
    agg = p.get("agg", "value")
    if agg == "count":
        return {"value": float(len(rows)), "formula": str(len(rows)), "operands": [],
                "desc": f"số hàng{(' có ' + ', '.join(conds)) if conds else ''}"}
    if not vals:
        return None
    nums = [v for _, v in vals]
    lab = _labelCol(df)
    where = f" ({', '.join(conds)})" if conds else ""
    if agg in ("value",) or len(nums) == 1:
        return {"value": nums[0], "formula": fmtMachine(nums[0]), "operands": nums[:1], "desc": f"{col}{where}"}
    if agg == "sum":
        return {"value": sum(nums), "formula": " + ".join(fmtMachine(v) for v in nums), "operands": nums,
                "desc": f"tổng {col}{where}, {len(nums)} hàng"}
    if agg == "mean":
        return {"value": sum(nums) / len(nums), "formula": f"({' + '.join(fmtMachine(v) for v in nums)}) / {len(nums)}",
                "operands": nums, "desc": f"trung bình {col}{where}, {len(nums)} hàng"}
    pick = max(vals, key=lambda x: x[1]) if agg == "max" else min(vals, key=lambda x: x[1])
    who = f" tại {df.loc[pick[0], lab]}" if lab is not None else ""
    return {"value": pick[1], "formula": fmtMachine(pick[1]), "operands": [pick[1]],
            "desc": f"{'lớn' if agg == 'max' else 'nhỏ'} nhất của {col}{where}{who}"}


def execute(spec: dict, tables: dict[str, Table]) -> dict | None:
    if not spec.get("needCalc"):
        return None
    t = tables.get(spec.get("sourceId", ""))
    if t is None:
        return None
    df = frame(t)
    a = _part(df, spec.get("a") or {})
    if a is None:
        return None
    comb = spec.get("combine", "none")
    if comb == "none":
        return {**a, "sourceId": spec["sourceId"]}
    b = _part(df, spec.get("b") or {})
    if b is None or (comb in ("ratio", "pctChange") and not b["value"]):
        return {**a, "sourceId": spec["sourceId"]}
    fa, fb = f"({a['formula']})" if "+" in a["formula"] else a["formula"], \
        f"({b['formula']})" if "+" in b["formula"] else b["formula"]
    if comb == "sum":
        val, f = a["value"] + b["value"], f"{fa} + {fb}"
    elif comb == "diff":
        val, f = a["value"] - b["value"], f"{fa} - {fb}"
    elif comb == "ratio":
        val, f = a["value"] / b["value"], f"{fa} / {fb}"
    else:
        val, f = (a["value"] - b["value"]) / b["value"] * 100, f"({fa} - {fb}) / {fb} * 100"
    return {"value": val, "formula": f, "operands": a["operands"] + b["operands"], "sourceId": spec["sourceId"],
            "desc": f"{ {'sum': 'tổng', 'diff': 'chênh lệch', 'ratio': 'tỷ số', 'pctChange': '% thay đổi'}[comb]} giữa "
                    f"{a['desc']} và {b['desc']}"}


def _preview(s: Source, t: Table, rows: int = 4) -> str:
    df = frame(t)
    head = df.head(rows).to_dict("records")
    return f"[{s.sid}] {t.caption or 'Bảng'} | {len(df)} hàng | cột: {list(df.columns)}\n" + \
        "\n".join(json.dumps(r, ensure_ascii=False)[:300] for r in head)


def planAndRun(llm, question: str, sources: list[Source], onThinking: Callable[[str], None] | None = None) -> dict | None:
    pairs = tableSources(sources)
    if not pairs or not isCalcQuestion(question):
        return None
    prompt = PROMPT.format(question=question, tables="\n\n".join(_preview(s, t) for s, t in pairs))
    spec = None
    extra = {"onThinking": onThinking} if onThinking and "onThinking" in inspect.signature(llm.chat).parameters else {}
    t0 = time.perf_counter()
    for _ in range(2):
        try:
            resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=specSchema([s.sid for s, _ in pairs]),
                            temperature=0.0, maxTokens=400, **extra)
            spec = json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip())
            break
        except Exception as e:
            log.warning("Lập phiếu tính lỗi: %s", e)
            continue
    if spec is None:
        return None
    try:
        res = execute(spec, {s.sid: t for s, t in pairs})
    except Exception:
        return None
    if res is None:
        return None
    res["spec"] = spec
    res["planMs"] = round((time.perf_counter() - t0) * 1000)
    return res


def contextNote(res: dict) -> str:
    return (f"\n\nKẾT QUẢ TÍNH SẴN BẰNG PANDAS từ bảng [{res['sourceId']}] (đã kiểm tra, dùng nếu câu hỏi cần):\n"
            f"- {res['desc']}: {res['formula']} = {fmtMachine(round(res['value'], 4))}\n"
            f"Nếu dùng kết quả này, khai báo trong \"numbers\": value {fmtMachine(round(res['value'], 4))}, "
            f"formula \"{res['formula']}\", operands là [{res['sourceId']}].")

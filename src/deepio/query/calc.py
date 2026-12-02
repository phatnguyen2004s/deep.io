from __future__ import annotations

import inspect
import json
import re
import time
import unicodedata
from collections.abc import Callable

import pandas as pd

from ..ingest.enrich.numbers import fmtMachine, numbersInText, parseNumber
from ..schema import Chart, Table
from ..utils.logging import getLogger
from .context import Source

log = getLogger("calc")

CALC_Q = re.compile(r"tổng|cộng lại|chênh lệch|trung bình|(?:nhiều|ít|cao|thấp|lớn|nhỏ)(?:\s+\S+){0,6}?\s+nhất|"
                    r"tăng bao nhiêu|giảm bao nhiêu|gấp bao nhiêu|nhiều hơn|ít hơn|cao hơn|thấp hơn|so với",
                    re.IGNORECASE)
SUPER = re.compile(r"(?:nhiều|ít|cao|thấp|lớn|nhỏ)(?:\s+\S+){0,6}?\s+nhất", re.IGNORECASE)
CHART_Q = re.compile(r"(?<!\w)(?:vẽ|biểu đồ|đồ thị|trực quan hóa|trực quan hoá)(?!\w)", re.IGNORECASE)
TOTAL_ROW = re.compile(r"^\s*(tổng|cộng|total)\b", re.IGNORECASE)
AGGS = ["sum", "mean", "max", "min", "count", "value"]
LIST_AGG = "list"
CHART_ROWS = 25
EXTREME_ROWS = 10
COMBINE = ["none", "sum", "diff", "ratio", "pctOf", "share", "pctChange"]
PCT = ("pctOf", "share", "pctChange")
CALC_SCOPES = ("tinhToan", "soSanh")


def _partSchema(aggs: list[str]) -> dict:
    return {"type": "object", "properties": {
        "sourceId": {"type": "string"}, "quote": {"type": "string"},
        "column": {"type": "string"}, "agg": {"type": "string", "enum": aggs},
        "where": {"type": "array", "items": {"type": "object", "properties": {
            "column": {"type": "string"}, "contains": {"type": "string"}}, "required": ["column", "contains"]}}},
        "required": ["column", "agg", "where"]}


def specSchema(sids: list[str], chart: bool = False) -> dict:
    part = _partSchema(AGGS + [LIST_AGG] if chart else AGGS)
    return {"type": "object", "properties": {
        "needCalc": {"type": "boolean"}, "sourceId": {"type": "string", "enum": sids or ["S1"]},
        "a": part, "b": part, "combine": {"type": "string", "enum": COMBINE}},
        "required": ["needCalc", "sourceId", "a", "b", "combine"]}


CHART_PROMPT = """

CÂU HỎI YÊU CẦU VẼ BIỂU ĐỒ: needCalc = true. Muốn so sánh nhiều hàng của một cột thì agg = list (lấy giá trị từng hàng,
lọc bằng where nếu câu hỏi chỉ nêu vài hàng) và combine = none; muốn đặt hai cột cạnh nhau trên cùng các hàng thì a và b
đều là list trên hai cột đó. Hai giá trị riêng lẻ thì vẫn dùng value cho a, b và combine như thường."""


PROMPT = """Bạn lập phiếu yêu cầu tính toán trên bảng để trả lời câu hỏi. Không tự tính, chỉ điền phiếu JSON.
- needCalc = false nếu câu hỏi chỉ cần đọc một giá trị có sẵn, không cần cộng, trừ, chia, tìm lớn nhất, nhỏ nhất.
- sourceId: mã bảng cần tính. a: phép trên một cột: column là tên cột chứa số; agg là sum (tổng), mean (trung bình),
  max, min, count (đếm hàng), value (lấy một giá trị); where lọc hàng: cột nào chứa chữ gì (để trống nếu lấy mọi hàng).
- combine: none nếu chỉ cần a; sum = a + b (cộng giá trị của hai hàng, hai đơn vị khác nhau); diff = a - b; ratio = a / b; pctOf = a / b * 100 (a chiếm bao nhiêu phần trăm của tổng b); share = a / (a + b) * 100 (a chiếm bao nhiêu phần trăm khi tổng là a + b: hỏi “tỷ lệ đã …” mà bảng có cột “đã …” và “chưa …” thì dùng share, không dùng ratio); pctChange = (a - b) / b * 100. Khi combine = none, điền b giống a.
- Mỗi phần a, b có sourceId riêng: hai số có thể nằm ở hai bảng hoặc hai nguồn khác nhau.
- Nếu số cần dùng nằm trong đoạn văn chứ không ở bảng: điền sourceId của đoạn đó, quote là cụm chép nguyên văn ngắn chứa đúng một số cần dùng, column để trống, agg = value.
- Dùng đúng tên cột và chữ trong bảng.

CÂU HỎI: {question}

CÁC BẢNG (tên cột và vài hàng đầu):
{tables}

CÁC ĐOẠN VĂN CÓ SỐ:
{texts}"""


def _n(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or "")).lower()).strip()


def wantsChart(text: str) -> bool:
    return bool(CHART_Q.search(text or ""))


def isCalcQuestion(text: str, scope: str | None = None) -> bool:
    return scope in CALC_SCOPES or bool(CALC_Q.search(text or "")) or wantsChart(text)


def tableSources(sources: list[Source]) -> list[tuple[Source, Table | Chart]]:
    out = []
    for s in sources:
        t = next((e for e in s.elements if (isinstance(e, Table) and e.contentRecords)
                  or (isinstance(e, Chart) and len(chartRecords(e)) > 1)), None)
        if t is not None:
            out.append((s, t))
    return out


def textSources(sources: list[Source]) -> dict[str, Source]:
    return {s.sid: s for s in sources if numbersInText(getattr(s, "body", ""))}


def _textPreview(s: Source, limit: int = 700) -> str:
    lines = [ln.strip() for ln in s.body.splitlines() if any(ch.isdigit() for ch in ln)]
    return f"[{s.sid}] " + " | ".join(lines)[:limit]


def _textPart(src: Source, p: dict) -> dict | None:
    quote = _n(p.get("quote"))
    if not quote:
        return None
    body = _n(src.body)
    if quote not in body:
        words = quote.split()
        if not words or sum(w in body for w in words) / len(words) < 0.8:
            return None
    nums = numbersInText(p.get("quote") or "")
    nums = [v for v in nums if any(abs(v - x) < 1e-9 for x in numbersInText(src.body))]
    if len(nums) != 1:
        return None
    q = re.sub(r"\s+", " ", str(p.get("quote"))).strip()
    return {"value": nums[0], "formula": fmtMachine(nums[0]), "operands": nums, "desc": f"số trong {src.sid}: “{p.get('quote')}”",
            "label": q if len(q) <= 40 else q[:39] + "…", "column": "", "points": []}


def pandasEval(expr: str) -> float:
    return float(pd.eval(expr, engine="python"))


def chartRecords(ch: Chart) -> list[dict]:
    rows: dict[str, dict] = {}
    for sr in ch.series:
        for pt in sr.points:
            if pt.value is None:
                continue
            rows.setdefault(pt.category, {"Nhãn": pt.category})[sr.name or ch.yAxis or "Giá trị"] = pt.value
    return list(rows.values())


def frame(t: Table | Chart):
    return pd.DataFrame(chartRecords(t) if isinstance(t, Chart) else t.contentRecords)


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


LABEL_NAME = re.compile(r"tên|đơn vị|tỉnh|thành phố|nhãn|quốc gia|tổ chức|nhóm|sản phẩm", re.IGNORECASE)
CODE = re.compile(r"^[A-Z]{0,4}\d[\w.\-]*$")


def _labelCol(df) -> str | None:
    text = [c for c in df.columns if df[c].map(lambda v: _num(v) is None).mean() > 0.6]
    named = [c for c in text if LABEL_NAME.search(str(c))]
    words = [c for c in text if df[c].map(lambda v: not CODE.match(str(v).strip())).mean() > 0.8]
    for pool in (named and [c for c in named if c in words] or named, words, text):
        if pool:
            return pool[0]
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
                "desc": f"số hàng{(' có ' + ', '.join(conds)) if conds else ''}", "column": str(col), "points": []}
    if not vals:
        return None
    nums = [v for _, v in vals]
    lab = _labelCol(df)
    where = f" ({', '.join(conds)})" if conds else ""
    hint = next((str(w.get("contains")) for w in p.get("where") or [] if w.get("contains")), "")

    def name(i) -> str:
        v = str(df.loc[i, lab]).strip() if lab is not None else ""
        return re.sub(r"\s+", " ", v) or hint or f"Hàng {i + 1}"

    points = [{"c": name(i), "v": v} for i, v in vals]
    base = {"column": str(col), "points": points}
    if agg == LIST_AGG:
        return {**base, "value": max(nums), "formula": ", ".join(fmtMachine(v) for v in nums), "operands": nums, "list": True,
                "desc": f"{col}{where} của {len(nums)} hàng"}
    if agg in ("value",) or len(nums) == 1:
        return {**base, "value": nums[0], "formula": fmtMachine(nums[0]), "operands": nums[:1], "desc": f"{col}{where}",
                "raw": _raw(rows.loc[vals[0][0], col], nums[0]), "label": name(vals[0][0])}
    if agg == "sum":
        return {**base, "value": float(pd.Series(nums).sum()), "formula": " + ".join(fmtMachine(v) for v in nums), "operands": nums,
                "desc": f"tổng {col}{where}, {len(nums)} hàng", "label": f"Tổng {col}"}
    if agg == "mean":
        return {**base, "value": float(pd.Series(nums).mean()), "formula": f"({' + '.join(fmtMachine(v) for v in nums)}) / {len(nums)}",
                "operands": nums, "desc": f"trung bình {col}{where}, {len(nums)} hàng", "label": f"Trung bình {col}"}
    pick = max(vals, key=lambda x: x[1]) if agg == "max" else min(vals, key=lambda x: x[1])
    who = f" tại {df.loc[pick[0], lab]}" if lab is not None else ""
    return {**base, "value": pick[1], "formula": fmtMachine(pick[1]), "operands": [pick[1]], "pick": name(pick[0]), "agg": agg,
            "desc": f"{'lớn' if agg == 'max' else 'nhỏ'} nhất của {col}{where}{who}", "raw": _raw(rows.loc[pick[0], col], pick[1]),
            "label": name(pick[0])}


def _raw(cell, value: float) -> str | None:
    txt = str(cell).strip()
    got = parseNumber(txt)
    return txt if got is not None and abs(got - value) < 1e-9 and txt != fmtMachine(value) else None


def _run(p: dict, default: str, tables: dict[str, Table], texts: dict[str, Source]) -> tuple[dict | None, str]:
    sid = p.get("sourceId") or default
    if p.get("quote") and sid in texts:
        return _textPart(texts[sid], p), sid
    if sid not in tables and default in tables:
        sid = default
    if sid in tables:
        return _part(frame(tables[sid]), p), sid
    return None, sid


def _doubleCount(spec: dict, comb: str, sa: str, sb: str) -> bool:
    a, b = spec.get("a") or {}, spec.get("b") or {}
    return (comb in ("sum", "diff") and sa == sb and a.get("agg") in ("sum", "mean", "count", "max", "min")
            and _n(a.get("column")) == _n(b.get("column")) and not a.get("where"))


def execute(spec: dict, tables: dict[str, Table], texts: dict[str, Source] | None = None) -> dict | None:
    if not spec.get("needCalc"):
        return None
    texts = texts or {}
    a, sa = _run(spec.get("a") or {}, spec.get("sourceId", ""), tables, texts)
    if a is None:
        return None
    comb = spec.get("combine", "none")
    if comb in ("ratio", "pctOf") and _n((spec.get("a") or {}).get("column")).startswith("đã") \
            and _n((spec.get("b") or {}).get("column")).startswith("chưa"):
        comb = "share"
    if a.get("list"):
        b, sb = _run(spec.get("b") or {}, spec.get("sourceId", ""), tables, texts)
        extra = [b] if b is not None and b.get("list") and sb == sa and b["column"] != a["column"] else []
        return {**a, "sourceId": sa, "sourceIds": [sa], "parts": [a] + extra,
                "operands": a["operands"] + [x for p in extra for x in p["operands"]]}
    if comb == "none":
        return {**a, "sourceId": sa, "sourceIds": [sa], "parts": [a]}
    b, sb = _run(spec.get("b") or {}, spec.get("sourceId", ""), tables, texts)
    if b is not None and b.get("list"):
        b = None
    if b is not None and _doubleCount(spec, comb, sa, sb):
        b = None
    if b is None or (comb in ("ratio", "pctOf", "pctChange") and not b["value"]) or (comb == "share" and not a["value"] + b["value"]):
        return {**a, "sourceId": sa, "sourceIds": [sa]}
    fa, fb = f"({a['formula']})" if "+" in a["formula"] else a["formula"], \
        f"({b['formula']})" if "+" in b["formula"] else b["formula"]
    ma, mb = fmtMachine(a["value"]), fmtMachine(b["value"])
    expr = {"sum": f"{ma} + {mb}", "diff": f"{ma} - {mb}", "ratio": f"{ma} / {mb}",
            "pctOf": f"{ma} / {mb} * 100", "share": f"{ma} / ({ma} + {mb}) * 100", "pctChange": f"({ma} - {mb}) / {mb} * 100"}[comb]
    f = {"sum": f"{fa} + {fb}", "diff": f"{fa} - {fb}", "ratio": f"{fa} / {fb}", "pctOf": f"{fa} / {fb} * 100",
         "share": f"{fa} / ({fa} + {fb}) * 100", "pctChange": f"({fa} - {fb}) / {fb} * 100"}[comb]
    val = pandasEval(expr)
    return {"value": val, "formula": f, "operands": a["operands"] + b["operands"], "sourceId": sa, "combine": comb,
            "sourceIds": list(dict.fromkeys([sa, sb])), "parts": [a, b],
            "desc": f"{ {'sum': 'tổng', 'diff': 'chênh lệch', 'ratio': 'tỷ số', 'pctOf': 'phần trăm', 'share': 'tỷ trọng %', 'pctChange': '% thay đổi'}[comb]} giữa "
                    f"{a['desc']} và {b['desc']}"}


def _preview(s: Source, t: Table, rows: int = 4) -> str:
    df = frame(t)
    head = df.head(rows).to_dict("records")
    name = t.caption or getattr(t, "title", None) or ("Biểu đồ" if isinstance(t, Chart) else "Bảng")
    return f"[{s.sid}] {name} | {len(df)} hàng | cột: {list(df.columns)}\n" + \
        "\n".join(json.dumps(r, ensure_ascii=False)[:300] for r in head)


def planAndRun(llm, question: str, sources: list[Source], onThinking: Callable[[str], None] | None = None,
               scope: str | None = None) -> dict | None:
    pairs = tableSources(sources)
    tableIds = {s.sid for s, _ in pairs}
    texts = {k: v for k, v in textSources(sources).items() if k not in tableIds}
    if not (pairs or texts) or not isCalcQuestion(question, scope):
        return None
    chart = wantsChart(question)
    prompt = PROMPT.format(question=question, tables="\n\n".join(_preview(s, t) for s, t in pairs) or "(không có)",
                           texts="\n".join(_textPreview(s) for s in texts.values()) or "(không có)") + (CHART_PROMPT if chart else "")
    spec = None
    extra = {"onThinking": onThinking} if onThinking and "onThinking" in inspect.signature(llm.chat).parameters else {}
    t0 = time.perf_counter()
    for _ in range(2):
        try:
            resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=specSchema([s.sid for s in sources], chart),
                            temperature=0.0, maxTokens=400, **extra)
            spec = json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip())
            break
        except Exception as e:
            log.warning("Lập phiếu tính lỗi: %s", e)
            continue
    if spec is None:
        return None
    if not spec.get("needCalc") and SUPER.search(question or ""):
        try:
            resp = llm.chat([{"role": "user", "content": prompt + "\n\nLƯU Ý: câu hỏi tìm giá trị lớn nhất hoặc nhỏ nhất nên needCalc = true, agg = max hoặc min."}],
                            jsonSchema=specSchema([s.sid for s in sources], chart), temperature=0.0, maxTokens=400, **extra)
            spec = json.loads(re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip())
        except Exception as e:
            log.warning("Lập lại phiếu tính lỗi: %s", e)
    if not spec.get("needCalc"):
        return {"skipped": True, "spec": spec}
    try:
        res = execute(spec, {s.sid: t for s, t in pairs}, texts)
    except Exception as e:
        log.warning("Chạy phiếu tính lỗi: %s · %s", e, json.dumps(spec, ensure_ascii=False)[:600])
        return None
    if res is None:
        log.warning("Phiếu tính không ra kết quả: %s", json.dumps(spec, ensure_ascii=False)[:600])
        return None
    res["spec"] = spec
    res["planMs"] = round((time.perf_counter() - t0) * 1000)
    return res


def _shortVal(v: float) -> str:
    return _vnNum(round(v, 2))


def chartOf(res: dict | None) -> dict | None:
    """Biểu đồ so sánh dựng thẳng từ kết quả pandas: hai giá trị của một phép so sánh, hoặc các hàng của một cột."""
    if not res or not res.get("parts"):
        return None
    parts, comb = res["parts"], res.get("combine")
    src = ", ".join(res.get("sourceIds") or [res["sourceId"]])
    if res.get("list"):
        rows = [p["c"] for p in parts[0]["points"]]
        note = ""
        if len(rows) > CHART_ROWS:
            top = sorted(parts[0]["points"], key=lambda p: -p["v"])[:CHART_ROWS]
            rows = [p["c"] for p in top]
            note = f"{CHART_ROWS}/{len(parts[0]['points'])} hàng có {parts[0]['column']} lớn nhất"
        series = []
        for p in parts:
            got = {q["c"]: q["v"] for q in p["points"]}
            series.append({"name": p["column"], "points": [{"c": c, "v": got[c]} for c in rows if c in got]})
        if len(series) == 1:
            vs = [q["v"] for q in series[0]["points"]]
            hi, lo = max(vs), min(vs)
            for q in series[0]["points"]:
                q["hit"] = q["v"] == hi
            note = note or (f"Lớn nhất {_shortVal(hi)}, nhỏ nhất {_shortVal(lo)}, chênh {_shortVal(hi - lo)}" if len(vs) > 1 else "")
        return {"type": "bar", "series": series, "unit": "", "yAxis": "", "title": "So sánh " + " và ".join(p["column"] for p in parts),
                "note": note, "sourceIds": res.get("sourceIds") or [res["sourceId"]], "src": src}
    if comb and len(parts) == 2:
        a, b = parts
        la, lb = a.get("label") or a["desc"], b.get("label") or b["desc"]
        if la == lb:
            la, lb = a["desc"], b["desc"]
        pa, pb = {"c": la, "v": a["value"]}, {"c": lb, "v": b["value"]}
        word = {"sum": "Tổng", "diff": "Chênh lệch", "ratio": "Tỷ số", "pctOf": "Tỷ lệ", "share": "Tỷ trọng",
                "pctChange": "Thay đổi"}[comb]
        val = _shortVal(res["value"]) + ("%" if comb in PCT else "")
        if comb in ("diff", "pctChange", "ratio"):
            big, small = (pa, pb) if a["value"] >= b["value"] else (pb, pa)
            big["hit"] = True
            small["gap"] = big["v"] - small["v"]
        col = a.get("column") or b.get("column") or ""
        return {"type": "bar", "series": [{"name": col or "Giá trị", "points": [pa, pb]}], "unit": "", "yAxis": col,
                "title": f"So sánh {la} và {lb}", "note": f"{word}: {val}", "sourceIds": res.get("sourceIds"), "src": src}
    a = parts[0]
    pts = a.get("points") or []
    if len(pts) < 2:
        return None
    if a.get("agg") in ("max", "min"):
        order = sorted(pts, key=lambda p: -p["v"] if a["agg"] == "max" else p["v"])[:EXTREME_ROWS]
        pts = [{**p, "hit": p["c"] == a.get("pick") and p["v"] == a["value"]} for p in order]
        title = f"{len(pts)} hàng {'lớn' if a['agg'] == 'max' else 'nhỏ'} nhất · {a['column']}"
        note = f"{'Lớn' if a['agg'] == 'max' else 'Nhỏ'} nhất: {a.get('pick')} ({_shortVal(a['value'])}) trên {len(a['points'])} hàng"
    elif len(pts) <= CHART_ROWS:
        title = f"Các hàng của {a['column']}"
        note = f"{a.get('label') or a['desc']}: {_shortVal(a['value'])}"
    else:
        return None
    return {"type": "bar", "series": [{"name": a["column"], "points": pts}], "unit": "", "yAxis": a["column"],
            "title": title, "note": note, "sourceIds": res.get("sourceIds"), "src": src}


def shown(res: dict) -> float:
    return round(res["value"], 1) if res.get("combine") in PCT else round(res["value"], 4)


def contextNote(res: dict) -> str:
    ids = res.get("sourceIds") or [res["sourceId"]]
    if res.get("list"):
        lines = "\n".join(f"- {p['column']} · {q['c']}: {fmtMachine(q['v'])}" for p in res["parts"] for q in p["points"][:80])
        return (f"\n\nCÁC GIÁ TRỊ ĐỌC BẰNG PANDAS từ nguồn {', '.join(f'[{i}]' for i in ids)} (đã kiểm tra):\n{lines}\n"
                "Hệ thống tự vẽ biểu đồ so sánh từ đúng các giá trị này ngay dưới câu trả lời, nên KHÔNG chép lại bảng hay "
                "danh sách từng hàng, không đánh số thứ tự. Câu trả lời chỉ gồm 2–3 câu nhận xét: hàng lớn nhất, hàng nhỏ nhất "
                "(kèm số), nhóm nổi bật nếu có; chỉ dùng đúng các số trên, không tự tính số khác. Trích dẫn (quote) chép một hàng "
                "của bảng nguồn chứa số được nêu.")
    asIs = f" (nguồn ghi “{res['raw']}”, giữ đúng cách viết này)" if res.get("raw") and not res.get("combine") else ""
    return (f"\n\nKẾT QUẢ TÍNH SẴN BẰNG PANDAS từ nguồn {', '.join(f'[{i}]' for i in ids)} (đã kiểm tra, dùng nếu câu hỏi cần):\n"
            f"- {res['desc']}: {res['formula']} = {fmtMachine(shown(res))}{asIs}\n"
            f"Nếu dùng kết quả này, khai báo trong \"numbers\": value {fmtMachine(shown(res))}, "
            f"formula \"{res['formula']}\", operands là {ids}. Không tự tính lại số khác.")


NO_CALC_NOTE = ("\n\nCÂU HỎI CẦN TÍNH NHƯNG CHƯA CÓ KẾT QUẢ PANDAS: chỉ nêu các số chép từ nguồn. Nếu buộc phải tính, "
                "khai báo đủ công thức trong \"numbers\"; hệ thống tính lại mọi công thức bằng pandas và thay số sai.")


def _vnNum(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{round(v):,}".replace(",", ".")
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")


def fixNumbers(ans: dict) -> list[str]:
    from ..ingest.enrich.numbers import NUM_RE, parseNumber
    from .verify.checks import _calcClose, safeEval

    fixes = []
    text = ans.get("answer") or ""
    for n in ans.get("numbers") or []:
        if not isinstance(n, dict):
            continue
        try:
            got = safeEval(n.get("formula", ""))[0]
            old = float(n.get("value"))
        except Exception as e:
            log.debug("Bỏ qua công thức %s: %s", n.get("formula"), e)
            continue
        if _calcClose(old, got) or _calcClose(old, got * 100):
            continue
        new = round(got, 2)

        def repl(m, old=old, new=new):
            v = parseNumber(m.group("num"))
            return _vnNum(new) + (m.group(0)[len(m.group("num")):]) if v is not None and abs(v - old) < 1e-6 * max(1.0, abs(old)) else m.group(0)

        text = NUM_RE.sub(repl, text)
        n["value"] = new
        fixes.append(f"{n.get('formula')} = {_vnNum(new)} (mô hình ghi {_vnNum(old)})")
    ans["answer"] = text
    return fixes


def usesResult(answer: str, res: dict) -> bool:
    from ..ingest.enrich.numbers import numbersInText
    from .verify.checks import _close

    want = shown(res)
    return any(_close(v, want) or _close(v, res["value"]) for v in numbersInText(answer or ""))

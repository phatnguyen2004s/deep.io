from __future__ import annotations

import ast
import operator
import re

from ...ingest.enrich.numbers import NUM_RE, fmtMachine, numbersInText, parseNumber
from ...schema import CheckResult
from ..context import Source

REFUSAL = "không tìm thấy thông tin"
_WS = re.compile(r"\s+")


_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "″": '"', "‘": "'", "’": "'"})


def _n(s: str) -> str:
    return _WS.sub(" ", (s or "").translate(_QUOTES).lower()).strip()


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-6, 1e-3 * abs(b)) or (abs(b) >= 1 and abs(a - b) <= 0.051)


def _calcClose(a: float, b: float) -> bool:
    if float(b).is_integer() and float(a).is_integer():
        return a == b
    return _close(a, b)


def isRefusal(answer: dict) -> bool:
    return answer.get("status") == "refused" or REFUSAL in (answer.get("answer") or "").lower()


def l1Source(ans: dict, sources: dict[str, Source]) -> CheckResult:
    bad = [c["sourceId"] for c in ans.get("citations", []) if c["sourceId"] not in sources]
    inText = set(re.findall(r"S\d+", ans.get("answer", "")))
    bad += [s for s in inText if s not in sources]
    if not ans.get("citations"):
        detail = ("Có mã nguồn trong câu nhưng thiếu danh sách citations kèm đoạn trích nguyên văn (quote)."
                  if inText else "Câu trả lời không có trích dẫn nào.")
        return CheckResult(level="L1", passed=False, detail=detail)
    return CheckResult(level="L1", passed=not bad, detail=f"Mã nguồn không tồn tại: {sorted(set(bad))}" if bad else "")


def _quoteOk(quote: str, src: Source) -> bool:
    q = _n(quote)
    if not q:
        return False
    hay = _n(src.body) + "\n" + _n(src.display)
    if q in hay:
        return True
    if "=" in quote:
        key, _, val = quote.rpartition("=")
        k = _n(key)
        v = parseNumber(val.strip().rstrip("%").strip())
        for line in src.body.splitlines():
            if "=" not in line:
                continue
            lk, _, lv = line.rpartition("=")
            if _n(lk) == k or (k and (k in _n(lk) or _n(lk) in k)):
                lvn = parseNumber(lv.strip().replace("(ước lượng)", "").rstrip("%").strip())
                if v is not None and lvn is not None and _close(v, lvn):
                    return True
                if _n(lv) == _n(val):
                    return True
    toks = [t for t in re.findall(r"\w+", q) if len(t) > 1]
    if not toks:
        return False
    hayToks = set(re.findall(r"\w+", hay))
    return sum(t in hayToks for t in toks) / len(toks) >= 0.85


SNAP_MIN = 0.8


def _spans(text: str, size: int) -> list[str]:
    out = []
    for line in text.splitlines():
        words = line.split()
        if len(words) <= size + 2:
            out.append(line.strip())
            continue
        for i in range(0, len(words) - size + 1, max(1, size // 4)):
            out.append(" ".join(words[i : i + size]))
    return [x for x in out if x]


def snapQuote(quote: str, src: Source) -> tuple[str, float] | None:
    q = _n(quote)
    if len(q) < 12 or "=" in quote:
        return None
    from difflib import SequenceMatcher

    size = max(3, len(quote.split()))
    best, score = None, 0.0
    for span in _spans(src.body + "\n" + src.display, size):
        sm = SequenceMatcher(None, q, _n(span), autojunk=False)
        if sm.real_quick_ratio() < score:
            continue
        r = sm.ratio()
        if r > score:
            best, score = span, r
    return (best, score) if best and score >= SNAP_MIN else None


def dropBadQuotes(ans: dict, sources: dict[str, Source]) -> int:
    cites = ans.get("citations", [])
    keep = [c for c in cites if c.get("sourceId") in sources and (_quoteOk(c.get("quote", ""), sources[c["sourceId"]])
                                                                  or snapQuote(c.get("quote", ""), sources[c["sourceId"]]))]
    if not keep or len(keep) == len(cites):
        return 0
    kept = {c.get("sourceId") for c in keep}
    if any(sid not in kept for sid in set(re.findall(r"S\d+", ans.get("answer", ""))) if sid in sources):
        return 0
    ans["citations"] = keep
    return len(cites) - len(keep)


def l2Quote(ans: dict, sources: dict[str, Source]) -> CheckResult:
    bad, snapped = [], 0
    for c in ans.get("citations", []):
        if c["sourceId"] not in sources or _quoteOk(c.get("quote", ""), sources[c["sourceId"]]):
            continue
        fix = snapQuote(c.get("quote", ""), sources[c["sourceId"]])
        if fix:
            c["quoteModel"], c["quote"] = c["quote"], fix[0]
            snapped += 1
            continue
        bad.append(c["quote"][:80])
    detail = f"Quote không khớp nguồn: {bad}" if bad else (f"Kéo {snapped} quote về đoạn nguyên văn gần nhất" if snapped else "")
    return CheckResult(level="L2", passed=not bad, detail=detail)


def _citedNumbers(ans: dict, sources: dict[str, Source]) -> list[float]:
    ids = {c["sourceId"] for c in ans.get("citations", [])} | set(re.findall(r"S\d+", ans.get("answer", "")))
    nums: list[float] = []
    for sid in ids:
        if sid in sources:
            nums += sources[sid].numbers
    return nums


_LIST_MARK = re.compile(r"(?m)^\s*(?:[-*+]\s+)?\d{1,3}[.)]\s+")
_MD_RULE = re.compile(r"(?m)^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
_HEADING = re.compile(r"(?m)^\s*#{1,6}\s+")
_TEX_CMD = re.compile(r"\\[a-zA-Z]+")
_PCT_MUL = re.compile(r"[*×]\s*100(?![\d.,])|(?<![\d.,])100\s*[*×]")
_PCT_CONST = re.compile(r"(?:\\times|\\cdot|[×*·])\s*\{?100\}?(?![\d.,])")


def answerNumbersText(answer: str) -> str:
    t = re.sub(r"\[?S\d+\]?", " ", answer or "")
    t = _LIST_MARK.sub(" ", t)
    t = _MD_RULE.sub(" ", t)
    t = _HEADING.sub(" ", t)
    t = t.replace("{,}", ",").replace("{.}", ".")
    t = _PCT_CONST.sub(" ", t)
    t = _TEX_CMD.sub(" ", t)
    return re.sub(r"[${}|*_`]", " ", t)


def _formulaOperands(ans: dict) -> list[float]:
    out: list[float] = []
    for n in ans.get("numbers", []):
        try:
            out += safeEval(str(n.get("formula", "")))[1]
        except (ValueError, SyntaxError, TypeError, ZeroDivisionError, KeyError):
            continue
    return out


_MATH_SEG = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|\$([^$\n]+?)\$", re.DOTALL)
_FRAC = ("\\dfrac", "\\tfrac", "\\frac")
_TEX_OPS = {"\\times": "*", "\\cdot": "*", "\\div": "/"}


def _brace(tex: str, i: int) -> tuple[str, int]:
    while i < len(tex) and tex[i].isspace():
        i += 1
    if i >= len(tex) or tex[i] != "{":
        raise ValueError("thiếu {")
    depth, j = 0, i
    while j < len(tex):
        depth += {"{": 1, "}": -1}.get(tex[j], 0)
        if depth == 0:
            return tex[i + 1:j], j + 1
        j += 1
    raise ValueError("thiếu }")


def texToExpr(tex: str) -> str:
    tex = tex.replace("{,}", ",").replace("\\left", "").replace("\\right", "")
    out, i = [], 0
    while i < len(tex):
        frac = next((f for f in _FRAC if tex.startswith(f, i)), None)
        if frac:
            a, i = _brace(tex, i + len(frac))
            b, i = _brace(tex, i)
            out.append(f"(({texToExpr(a)})/({texToExpr(b)}))")
            continue
        op = next((k for k in _TEX_OPS if tex.startswith(k, i)), None)
        if op:
            out.append(_TEX_OPS[op])
            i += len(op)
            continue
        if tex.startswith("\\text", i) or tex.startswith("\\mathrm", i):
            _, i = _brace(tex, i + (5 if tex.startswith("\\text", i) else 7))
            continue
        if tex[i] == "\\":
            i += 1
            while i < len(tex) and tex[i].isalpha():
                i += 1
            if i < len(tex) and not tex[i].isalnum() and tex[i - 1] == "\\":
                i += 1
            continue
        out.append({"{": "(", "}": ")"}.get(tex[i], tex[i]))
        i += 1
    return "".join(out)


def _writtenTolerance(rhs: str) -> float:
    m = re.search(r"\d+(?:[.,](\d{1,2}))?(?!\d)", rhs)
    d = len(m.group(1)) if m and m.group(1) else 0
    return 0.5 * 10 ** (-d) + 1e-9


def latexResults(answer: str, allowed: list[float]) -> list[float]:
    out: list[float] = []
    for m in _MATH_SEG.finditer(answer or ""):
        tex = next(g for g in m.groups() if g)
        parts = re.split(r"\\approx|≈|=", tex)
        if len(parts) < 2:
            continue
        try:
            value, ops = safeEval(texToExpr(parts[0]))
        except (ValueError, SyntaxError, TypeError, ZeroDivisionError, KeyError):
            continue
        if not ops or not all(o == 100 or any(_close(o, a) for a in allowed) for o in ops):
            continue
        rhs = parts[-1].replace("{,}", ",")
        written = numbersInText(rhs)
        if written and abs(abs(value) - abs(written[0])) <= _writtenTolerance(rhs):
            out.append(written[0])
    return out


def l3Number(ans: dict, sources: dict[str, Source], question: str) -> CheckResult:
    text = answerNumbersText(ans.get("answer", ""))
    allowed = _citedNumbers(ans, sources) + numbersInText(question) + _formulaOperands(ans) + \
        [float(n["value"]) for n in ans.get("numbers", []) if isinstance(n.get("value"), (int, float))]
    allowed += latexResults(ans.get("answer", ""), allowed)
    bad = [v for v in numbersInText(text) if not any(_close(v, a) or _close(abs(v), abs(a)) for a in allowed)]
    return CheckResult(level="L3", passed=not bad, detail=f"Số không có trong nguồn được trích: {bad}" if bad else "")


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("biểu thức không hợp lệ")


def safeEval(formula: str) -> tuple[float, list[float]]:
    f = formula.replace("×", "*").replace("x", "*").replace("÷", "/").replace("−", "-")
    f = re.sub(r"[^\d.,+\-*/() %]", " ", f)
    operands: list[float] = []

    def repl(m):
        v = parseNumber(m.group("num"))
        operands.append(v)
        return repr(v)

    expr = NUM_RE.sub(repl, f).replace("%", "").strip()
    _eval(ast.parse(expr, mode="eval").body)
    import pandas as pd

    return float(pd.eval(expr, engine="python")), operands


def l4Formula(ans: dict, sources: dict[str, Source]) -> CheckResult:
    errors = []
    pool = _citedNumbers(ans, sources) + [n for s in sources.values() for n in s.numbers]
    for n in ans.get("numbers", []):
        try:
            got, ops = safeEval(n.get("formula", ""))
        except Exception:
            errors.append(f"không tính được công thức '{n.get('formula')}'")
            continue
        val = n.get("value")
        if (not isinstance(val, (int, float)) or not _calcClose(float(val), got)) and not (
                isinstance(val, (int, float)) and _calcClose(float(val), got * 100)):
            errors.append(f"'{n.get('formula')}' = {got:g}, không phải {val}")
        pct = _PCT_MUL.search(str(n.get("formula", "")))
        miss = [o for o in ops if not any(_close(o, p) for p in pool) and not (pct and o == 100)]
        if miss:
            errors.append(f"toán hạng {miss} không có trong nguồn")
    return CheckResult(level="L4", passed=not errors, detail="; ".join(errors))


def checkLines(checks: list[CheckResult], citedIds: list[str], numbers: list[dict]) -> list[list[str]]:
    ids = sorted(dict.fromkeys(citedIds), key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)
    text = {
        "L1": f"Mã trích dẫn {', '.join(ids)} có trong ngữ cảnh." if ids else "Có mã trích dẫn.",
        "L2": "Đoạn trích (quote) khớp với nguồn; với bảng, khớp theo khóa hàng / cột và giá trị.",
        "L3": "Mọi con số trong câu trả lời đều có trong nguồn được trích, sau khi chuẩn hóa định dạng số.",
        "L5": "Không làm theo câu lệnh chèn trong tài liệu.",
    }
    out: list[list[str]] = []
    for c in checks:
        if c.level == "L4":
            if c.passed and numbers:
                for n in numbers:
                    try:
                        val = fmtMachine(float(n.get("value")))
                    except (TypeError, ValueError):
                        val = str(n.get("value"))
                    ops = ", ".join(dict.fromkeys(str(o) for o in n.get("operands") or []))
                    out.append(["ok", f"Tính lại: {n.get('formula', '')} = {val}; toán hạng có trong nguồn {ops}."
                                .replace(" .", ".")])
            elif c.passed:
                out.append(["ok", "Không có số tự tính trong câu trả lời."])
            else:
                out.append(["bad", f"Công thức: {c.detail}"])
            continue
        out.append(["ok", text.get(c.level, c.level)] if c.passed else ["bad", f"{c.level}: {c.detail}"])
    return out


def runChecks(ans: dict, sources: dict[str, Source], question: str) -> list[CheckResult]:
    return [l1Source(ans, sources), l2Quote(ans, sources), l3Number(ans, sources, question), l4Formula(ans, sources)]

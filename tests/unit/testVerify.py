from types import SimpleNamespace

from deepio.query.context import Source
from deepio.query.verify.checks import (
    answerNumbersText,
    l1Source,
    l2Quote,
    l3Number,
    l4Formula,
    runChecks,
    safeEval,
)


def _src():
    body = "Bảng 1\nCao / Tháng 7 = 120\nCao / Tháng 8 = 155"
    return {"S1": Source(sid="S1", elementIds=["e"], elements=[], chunkIds=["c"], fileName="a.pdf", header="[S1]",
                         body=body, display=body, numbers=[120, 155])}


def testFormulaEvalVnNumbers():
    assert safeEval("1.310 - 1.204")[0] == 106
    assert safeEval("(155 - 120) / 120 * 100")[0] > 29


def testFormulaEvalDotDecimal():
    assert safeEval("9.1") == (9.1, [9.1])
    assert safeEval("9.8 - 7.5")[0] == 9.8 - 7.5
    assert safeEval("1.234 + 1")[0] == 1235
    assert safeEval("12,5 * 2")[0] == 25


def testChecksPassAndFail():
    ok = {"answer": "Tăng 35 so với tháng 7 [S1].", "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}],
          "numbers": [{"value": 35, "formula": "155 - 120", "operands": ["S1", "S1"]}]}
    assert all(c.passed for c in runChecks(ok, _src(), "tăng bao nhiêu?"))
    bad = {"answer": "Tăng 40 [S1].", "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 160"}],
           "numbers": [{"value": 40, "formula": "160 - 120", "operands": ["S1"]}]}
    assert not l2Quote(bad, _src()).passed
    assert not l3Number({**bad, "numbers": []}, _src(), "?").passed
    assert not l4Formula(bad, _src()).passed


def testL1RequiresCitationList():
    onlyText = {"answer": "Mình dùng Qwen [S1].", "citations": [], "numbers": []}
    r = l1Source(onlyText, _src())
    assert not r.passed and "thiếu danh sách citations" in r.detail
    none = {"answer": "Mình dùng Qwen.", "citations": [], "numbers": []}
    assert not l1Source(none, _src()).passed
    ok = {"answer": "Tháng 8 là 155 [S1].", "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}]}
    assert l1Source(ok, _src()).passed
    unknown = {"answer": "x [S9].", "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}]}
    assert not l1Source(unknown, _src()).passed


def testL3IgnoresListNumberingAndMarkup():
    ans = {"answer": "Các mốc:\n\n1. **Tháng 7**: 120 [S1].\n2. **Tháng 8**: 155 [S1].\n\n"
                     "| Mức | Tháng 8 |\n|---|---|\n| Cao | 155 [S1] |",
           "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}], "numbers": []}
    assert l3Number(ans, _src(), "?").passed
    assert "1." not in answerNumbersText("1. a\n2. b")


def testL3LatexFormulaWithDeclaredConstant():
    ans = {"answer": r"Tăng $$\frac{155 - 120}{120} \times 100 \approx 29{,}17\%$$ [S1].",
           "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}],
           "numbers": [{"value": 29.17, "formula": "(155 - 120) / 120 * 100", "operands": ["S1", "S1"]}]}
    assert l3Number(ans, _src(), "?").passed
    wrong = {**ans, "answer": r"Tăng $$\frac{160 - 120}{120}$$ [S1]."}
    assert not l3Number(wrong, _src(), "?").passed


def testL3AllowsPercentConstant100OnlyAsMultiplier():
    ans = {"answer": r"Tăng $\\frac{155 - 120}{120} \\times 100 \\approx 29,17\\%$ [S1].",
           "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}],
           "numbers": [{"value": 29.17, "formula": "(155 - 120) / 120", "operands": ["S1", "S1"]}]}
    assert l3Number(ans, _src(), "?").passed
    assert not l3Number({**ans, "answer": "Có 100 cảnh báo [S1]."}, _src(), "?").passed


def testL3RecomputesLatexFormulasInAnswer():
    from deepio.query.verify.checks import latexResults
    allowed = [5040, 5901, 1253, 1325]
    ans = (r"$$\frac{5901 - 5040}{5040} \times 100 \approx 17,1\%$$ "
           r"$$\frac{1325 - 1253}{1253} \times 100 \approx 5,8\%$$ "
           r"$$\frac{9999 - 5040}{5040} \times 100 \approx 98,4\%$$")
    assert latexResults(ans, allowed) == [17.1]
    ok = {"answer": r"Tháng 8 tăng $$\frac{155 - 120}{120} \times 100 \approx 29,2\%$$ [S1].",
          "citations": [{"sourceId": "S1", "quote": "Cao / Tháng 8 = 155"}], "numbers": []}
    assert l3Number(ok, _src(), "?").passed
    assert not l3Number({**ok, "answer": ok["answer"].replace("29,2", "31,5")}, _src(), "?").passed


def testL4PercentConstantAndRounding():
    ok = {"answer": "x", "numbers": [{"value": 29.2, "formula": "(155 - 120) / 120 * 100", "operands": ["S1"]}]}
    assert l4Formula(ok, _src()).passed
    bad = {"answer": "x", "numbers": [{"value": 29.6, "formula": "(155 - 120) / 120 * 100", "operands": ["S1"]}]}
    assert not l4Formula(bad, _src()).passed
    fake = {"answer": "x", "numbers": [{"value": 200, "formula": "100 + 100", "operands": ["S1"]}]}
    assert not l4Formula(fake, _src()).passed


def testFormulaEvalApproxPrefix():
    assert safeEval("> 100") == (100.0, [100.0])
    assert safeEval("hơn 100")[0] == 100
    assert safeEval("khoảng 55")[0] == 55


def testPeriodNoteOnlyWhenNoPeriodAndManyFiles():
    from types import SimpleNamespace

    from deepio.query.orchestrator import periodNote
    cit = lambda f: SimpleNamespace(fileName=f)
    two = SimpleNamespace(citations=[cit("a.pdf"), cit("b.pdf")], answer="Có 124.579 [S1] và 125.226 [S2].")
    assert "a.pdf, b.pdf" in periodNote(SimpleNamespace(periods=[]), two)
    assert periodNote(SimpleNamespace(periods=["x"]), two) is None
    one = SimpleNamespace(citations=[cit("a.pdf")], answer="Có 124.579 [S1].")
    assert periodNote(SimpleNamespace(periods=[]), one) is None
    words = SimpleNamespace(citations=[cit("a.pdf"), cit("b.pdf")], answer="Cả hai đều yêu cầu báo cáo [S1][S2].")
    assert periodNote(SimpleNamespace(periods=[]), words) is None


def testL4ExactForIntegerSums():
    src = {"S1": SimpleNamespace(numbers=[19417.0, 31587.0], text="19.417 31.587")}
    bad = {"answer": "50.964 [S1]", "citations": [{"sourceId": "S1", "quote": "x"}],
           "numbers": [{"value": 50964, "formula": "19417 + 31587", "operands": ["S1", "S1"]}]}
    good = {**bad, "numbers": [{"value": 51004, "formula": "19417 + 31587", "operands": ["S1", "S1"]}]}
    assert not l4Formula(bad, src).passed and l4Formula(good, src).passed


def testDropBadQuotesKeepsVerifiedOnes():
    from types import SimpleNamespace

    from deepio.query.verify.checks import dropBadQuotes

    src = SimpleNamespace(body="Trong tháng, NCSC ghi nhận 49.589 điểm yếu.", display="")
    ans = {"answer": "Có 49.589 điểm yếu S1.", "citations": [
        {"sourceId": "S1", "quote": "NCSC ghi nhận 49.589 điểm yếu"}, {"sourceId": "S1", "quote": "một câu không hề có trong nguồn này"}]}
    assert dropBadQuotes(ans, {"S1": src}) == 1 and len(ans["citations"]) == 1
    only = {"answer": "x S1", "citations": [{"sourceId": "S1", "quote": "một câu không hề có trong nguồn này"}]}
    assert dropBadQuotes(only, {"S1": src}) == 0

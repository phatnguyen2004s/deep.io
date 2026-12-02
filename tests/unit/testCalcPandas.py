from types import SimpleNamespace

from deepio.query.calc import execute, fixNumbers, isCalcQuestion
from deepio.schema import Location, Provenance, Table


def _table(recs):
    return Table(elementId="t", docId="d", contentRecords=recs,
                 provenance=Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=1)]))


def _part(col, agg, where=None, sid=None, quote=""):
    return {"column": col, "agg": agg, "where": where or [], "sourceId": sid or "", "quote": quote}


def testScopeTriggersCalc():
    assert isCalcQuestion("Hà Nội và Quảng Ninh có bao nhiêu lượt kết nối?", "tinhToan")
    assert isCalcQuestion("Hà Nội và Quảng Ninh, nơi nào bị nặng hơn?", "soSanh")
    assert not isCalcQuestion("Hà Nội có bao nhiêu lượt kết nối?", "traCuu")


def testSumAcrossTwoSources():
    t1 = _table([{"Đơn vị": "Hà Nội", "Lượt": 19417.0}])
    t2 = _table([{"Đơn vị": "Quảng Ninh", "Lượt": 31587.0}])
    spec = {"needCalc": True, "sourceId": "S1", "combine": "sum",
            "a": _part("Lượt", "value", [{"column": "Đơn vị", "contains": "Hà Nội"}], "S1"),
            "b": _part("Lượt", "value", [{"column": "Đơn vị", "contains": "Quảng Ninh"}], "S2")}
    res = execute(spec, {"S1": t1, "S2": t2})
    assert res["value"] == 51004 and res["sourceIds"] == ["S1", "S2"]


def testTextOperand():
    src = SimpleNamespace(sid="S2", body="Trong tháng, hệ thống ghi nhận có 49.589 điểm yếu, lỗ hổng.")
    t = _table([{"Kỳ": "Tháng 3", "Điểm yếu": 88990.0}])
    spec = {"needCalc": True, "sourceId": "S1", "combine": "diff",
            "a": _part("Điểm yếu", "value", [], "S1"),
            "b": _part("", "value", [], "S2", "ghi nhận có 49.589 điểm yếu")}
    res = execute(spec, {"S1": t}, {"S2": src})
    assert res["value"] == 39401


def testTextOperandMustBeInSource():
    src = SimpleNamespace(sid="S2", body="Trong tháng, hệ thống ghi nhận có 49.589 điểm yếu.")
    spec = {"needCalc": True, "sourceId": "S2", "combine": "none",
            "a": _part("", "value", [], "S2", "ghi nhận có 50.000 điểm yếu"), "b": _part("", "value", [], "S2")}
    assert execute(spec, {}, {"S2": src}) is None


def testFixNumbersReplacesWrongValue():
    ans = {"answer": "Tổng là **50.964** lượt.", "numbers": [{"value": 50964, "formula": "19417 + 31587", "operands": ["S1", "S1"]}]}
    fixes = fixNumbers(ans)
    assert ans["answer"] == "Tổng là **51.004** lượt." and ans["numbers"][0]["value"] == 51004 and fixes


def testFixNumbersKeepsRightValue():
    ans = {"answer": "Tỷ lệ 65,7%.", "numbers": [{"value": 65.7, "formula": "1947 / 2964 * 100", "operands": ["S1", "S1"]}]}
    before = dict(ans)
    assert fixNumbers(ans) == [] or ans["answer"] == before["answer"]


def testChartFrameForCalc():
    from deepio.query.calc import chartRecords
    from deepio.schema import Chart

    ch = Chart.model_validate({"elementId": "c", "docId": "d", "provenance": {"docId": "d", "fileName": "a.pdf", "sourceFormat": "pdf"},
                               "series": [{"name": "Số IP", "points": [{"category": "Hà Nội", "value": 16}, {"category": "TP. Hồ Chí Minh", "value": 81}]}]})
    spec = {"needCalc": True, "sourceId": "S1", "combine": "none", "a": _part("Số IP", "max"), "b": _part("Số IP", "max")}
    res = execute(spec, {"S1": ch})
    assert len(chartRecords(ch)) == 2 and res["value"] == 81 and "TP. Hồ Chí Minh" in res["desc"]


def testShareOfTwoParts():
    t = _table([{"Nhãn": "Địa phương", "Đã phê duyệt": 1543.0, "Chưa phê duyệt": 807.0}])
    spec = {"needCalc": True, "sourceId": "S1", "combine": "share",
            "a": _part("Đã phê duyệt", "value", [], "S1"), "b": _part("Chưa phê duyệt", "value", [], "S1")}
    res = execute(spec, {"S1": t})
    from deepio.query.calc import contextNote
    assert round(res["value"], 2) == 65.66 and "= 65.7" in contextNote(res)


def testPlannerSaysNoCalc():
    import json as _json

    from deepio.query.calc import planAndRun

    class Llm:
        def chat(self, messages, jsonSchema=None, temperature=0.0, maxTokens=400):
            return SimpleNamespace(text=_json.dumps({"needCalc": False, "sourceId": "S1", "a": _part("x", "value"),
                                                     "b": _part("x", "value"), "combine": "none"}))

    t = _table([{"Tỉnh": "An Giang", "Tỷ lệ": 88.18}])
    src = SimpleNamespace(sid="S1", elements=[t], body="An Giang 88,18")
    assert planAndRun(Llm(), "Tỷ lệ của An Giang là bao nhiêu?", [src], scope="tinhToan") == {"skipped": True, "spec": _json.loads(Llm().chat([]).text)}


def testLabelPrefersNameColumnAndShareForDoneNotDone():
    t = _table([{"Mã tỉnh": "G24.012", "Tên đơn vị": "Lai Châu", "Tổng số bản quyền": 172.0},
                {"Mã tỉnh": "G24.010", "Tên đơn vị": "Lào Cai", "Tổng số bản quyền": 258.0}])
    res = execute({"needCalc": True, "sourceId": "S1", "combine": "none", "a": _part("Tổng số bản quyền", "min"),
                   "b": _part("Tổng số bản quyền", "min")}, {"S1": t})
    assert "Lai Châu" in res["desc"]
    t2 = _table([{"Nhãn": "Địa phương", "Đã phê duyệt": 1543.0, "Chưa phê duyệt": 807.0}])
    res2 = execute({"needCalc": True, "sourceId": "S1", "combine": "ratio", "a": _part("Đã phê duyệt", "value"),
                    "b": _part("Chưa phê duyệt", "value")}, {"S1": t2})
    assert round(res2["value"], 1) == 65.7


def testMatchedRowsAddsNamedRow():
    from deepio.query.context import _fold, _matchedRows
    from deepio.schema import Cell

    cells = [Cell(cellId=f"c{r}{c}", row=r, col=c, text=t, isHeader=r == 0)
             for r, row in enumerate([["Tên đơn vị", "Lượt"], ["Hà Nội", "19.417"], ["Lạng Sơn", "134.941"]]) for c, t in enumerate(row)]
    t = Table(elementId="t", docId="d", cells=cells, nRows=3, nCols=2, caption="Phụ lục 1",
              provenance=Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=1)]))
    out, got = _matchedRows([t], _fold("BHXH tỉnh Lạng Sơn có bao nhiêu lượt?"), "")
    assert "| Lạng Sơn | 134.941 |" in out and "Hà Nội" not in out and got
    assert _matchedRows([t], _fold("BHXH tỉnh Lạng Sơn?"), "| Tên đơn vị | Lượt |\n| Lạng Sơn | 134.941 |")[0] == ""
    assert "Tên đơn vị" in _matchedRows([t], _fold("BHXH tỉnh Lạng Sơn?"), "| Lạng Sơn | 134.941 |")[0]


def testCitationFindsMarkdownRowPage():
    from deepio.query.cite import _rowByMarkdown
    from deepio.schema import Cell

    rows = [["Số TT", "Tên đơn vị", "Lượt"], ["10", "Hà Nội", "19.417"], ["13", "Lạng Sơn", "134.941"]]
    cells = [Cell(cellId=f"c{r}{c}", row=r, col=c, text=t, isHeader=r == 0, page=6 if r < 2 else 8)
             for r, row in enumerate(rows) for c, t in enumerate(row)]
    t = Table(elementId="t", docId="d", cells=cells, nRows=3, nCols=3,
              provenance=Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=6)]))
    row = _rowByMarkdown("| 13 | Lạng Sơn | 134.941 |", t)
    assert row and {c.page for c in row} == {8}


def testWholeColumnTotalIsNotAddedTwice():
    t = _table([{"CVE": "A", "SL": 15468.0}, {"CVE": "B", "SL": 781.0}])
    spec = {"needCalc": True, "sourceId": "S1", "combine": "sum",
            "a": _part("SL", "sum", [], "S1"), "b": _part("SL", "value", [{"column": "CVE", "contains": "B"}], "S1")}
    res = execute(spec, {"S1": t})
    assert res["value"] == 16249 and "combine" not in res

from deepio.query.calc import chartOf, contextNote, execute, isCalcQuestion, specSchema, wantsChart
from deepio.schema import Location, Provenance, Table


def _table(recs):
    return Table(elementId="t", docId="d", contentRecords=recs,
                 provenance=Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=1)]))


def _part(col, agg, where=None, sid="S1"):
    return {"column": col, "agg": agg, "where": where or [], "sourceId": sid, "quote": ""}


CVE = _table([{"Lỗ hổng": "CVE-2022-26809", "Số máy": 15468.0}, {"Lỗ hổng": "CVE-2023-21716", "Số máy": 6697.0},
              {"Lỗ hổng": "CVE-2021-1675", "Số máy": 3000.0}])
TINH = _table([{"Tỉnh": n, "Bản quyền": v, "Máy chủ": v // 10} for n, v in
               [("Hà Nội", 900.0), ("Lai Châu", 172.0), ("Thái Nguyên", 309.0), ("Huế", 250.0), ("Tổng cộng", 1631.0)]])


def testDiffChartShowsBothValuesAndGap():
    spec = {"needCalc": True, "sourceId": "S1", "combine": "diff",
            "a": _part("Số máy", "value", [{"column": "Lỗ hổng", "contains": "CVE-2022-26809"}]),
            "b": _part("Số máy", "value", [{"column": "Lỗ hổng", "contains": "CVE-2023-21716"}])}
    ch = chartOf(execute(spec, {"S1": CVE}))
    pts = ch["series"][0]["points"]
    assert [p["c"] for p in pts] == ["CVE-2022-26809", "CVE-2023-21716"]
    assert pts[0]["hit"] and pts[1]["gap"] == 8771
    assert ch["note"] == "Chênh lệch: 8.771" and ch["sourceIds"] == ["S1"]


def testMinChartListsSmallestRowsAndSkipsTotal():
    spec = {"needCalc": True, "sourceId": "S1", "combine": "none", "a": _part("Bản quyền", "min"), "b": _part("Bản quyền", "min")}
    ch = chartOf(execute(spec, {"S1": TINH}))
    pts = ch["series"][0]["points"]
    assert [p["c"] for p in pts] == ["Lai Châu", "Huế", "Thái Nguyên", "Hà Nội"]
    assert pts[0]["hit"] and not any(p.get("hit") for p in pts[1:])


def testListAggDrawsEveryRowAndTwoColumns():
    spec = {"needCalc": True, "sourceId": "S1", "combine": "none", "a": _part("Bản quyền", "list"), "b": _part("Máy chủ", "list")}
    res = execute(spec, {"S1": TINH})
    ch = chartOf(res)
    assert [s["name"] for s in ch["series"]] == ["Bản quyền", "Máy chủ"]
    assert len(ch["series"][0]["points"]) == 4
    assert "Lai Châu: 172" in contextNote(res)


def testSingleValueHasNoChart():
    spec = {"needCalc": True, "sourceId": "S1", "combine": "none",
            "a": _part("Số máy", "value", [{"column": "Lỗ hổng", "contains": "CVE-2021-1675"}]), "b": _part("Số máy", "value")}
    assert chartOf(execute(spec, {"S1": CVE})) is None


def testChartIntentMakesCalcQuestion():
    q = "Vẽ biểu đồ số máy bị ảnh hưởng của từng lỗ hổng"
    assert wantsChart(q) and isCalcQuestion(q)
    assert not wantsChart("Lỗ hổng nào ảnh hưởng nhiều nhất?")
    assert "list" in specSchema(["S1"], True)["properties"]["a"]["properties"]["agg"]["enum"]
    assert "list" not in specSchema(["S1"])["properties"]["a"]["properties"]["agg"]["enum"]

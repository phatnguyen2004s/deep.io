from deepio.query.calc import execute, isCalcQuestion
from deepio.schema import Location, Provenance, Table


def _table():
    recs = [{"Nguồn": "Firewall", "Cảnh báo": 525.0}, {"Nguồn": "Proxy web", "Cảnh báo": 623.0},
            {"Nguồn": "EDR", "Cảnh báo": 739.0}, {"Nguồn": "Tổng", "Cảnh báo": 1887.0}]
    return Table(elementId="t", docId="d", contentRecords=recs,
                 provenance=Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=1)]))


def _part(col, agg, where=None):
    return {"column": col, "agg": agg, "where": where or []}


def testSumSkipsTotalRow():
    res = execute({"needCalc": True, "sourceId": "S1", "a": _part("Cảnh báo", "sum"), "b": _part("Cảnh báo", "sum"),
                   "combine": "none"}, {"S1": _table()})
    assert res["value"] == 1887 and res["formula"] == "525 + 623 + 739"


def testDiffAndMax():
    spec = {"needCalc": True, "sourceId": "S1", "a": _part("Cảnh báo", "value", [{"column": "Nguồn", "contains": "EDR"}]),
            "b": _part("Cảnh báo", "value", [{"column": "Nguồn", "contains": "Firewall"}]), "combine": "diff"}
    assert execute(spec, {"S1": _table()})["value"] == 214
    top = execute({**spec, "a": _part("Cảnh báo", "max"), "combine": "none"}, {"S1": _table()})
    assert top["value"] == 739 and "EDR" in top["desc"]


def testTrigger():
    assert isCalcQuestion("Long An có nhiều hơn Hà Nội bao nhiêu máy?")
    assert not isCalcQuestion("SIEM phát hiện bao nhiêu phần trăm số sự cố?")


def testSumOfTwoRows():
    spec = {"needCalc": True, "sourceId": "S1", "a": _part("Cảnh báo", "value", [{"column": "Nguồn", "contains": "EDR"}]),
            "b": _part("Cảnh báo", "value", [{"column": "Nguồn", "contains": "Firewall"}]), "combine": "sum"}
    res = execute(spec, {"S1": _table()})
    assert res["value"] == 1264 and res["formula"] == "739 + 525" and res["desc"].startswith("tổng")

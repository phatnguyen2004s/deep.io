from types import SimpleNamespace

from deepio.query.analyze import analyze
from deepio.query.generate import answerSchema
from deepio.query.orchestrator import checkClarify
from deepio.query.understand import Understanding, composeClarified

SMAP = {"S1": SimpleNamespace(fileName="NCSC_BCT_03_2024.pdf"), "S2": SimpleNamespace(fileName="BHXH_T01_2022.pdf")}


def raw(dim="ky", opts=None):
    opts = opts if opts is not None else [{"label": "Tháng 3/2024 · NCSC", "sourceId": "S1"},
                                          {"label": "Tháng 1/2022 · BHXH", "sourceId": "S2"}]
    return {"status": "clarify", "answer": "Bạn muốn xem kỳ nào?", "clarify": {"dimension": dim, "options": opts}}


def u(**kw):
    return Understanding("task", "", "x", **kw)


def testValidClarify():
    out, why = checkClarify(raw(), SMAP, analyze("Có bao nhiêu website giả mạo?"), u(), True)
    assert out and out["dimension"] == "ky" and [o["sourceId"] for o in out["options"]] == ["S1", "S2"] and not why


def testOnlyOnce():
    out, why = checkClarify(raw(), SMAP, analyze("Có bao nhiêu website giả mạo?"), u(), False)
    assert out is None and "một lần" in why


def testStatedPeriodBlocks():
    out, why = checkClarify(raw(), SMAP, analyze("Tháng 02/2022 có bao nhiêu IP kết nối CnC?"), u(period="tháng 02/2022"), True)
    assert out is None and "đã nêu" in why


def testNeedsTwoGroundedOptions():
    opts = [{"label": "Tháng 3/2024", "sourceId": "S1"}, {"label": "Tháng 5/2024", "sourceId": "S9"}]
    out, why = checkClarify(raw(opts=opts), SMAP, analyze("Có bao nhiêu website giả mạo?"), u(), True)
    assert out is None and "2 lựa chọn" in why


def testUnitAlreadyInQuestion():
    opts = [{"label": "BHXH Hà Nội", "sourceId": "S1"}, {"label": "BHXH Quảng Ninh", "sourceId": "S2"}]
    out, _ = checkClarify(raw("donVi", opts), SMAP, analyze("Số kết nối CnC của BHXH Hà Nội?"), u(), True)
    assert out is None


def testCompose():
    assert composeClarified("Có bao nhiêu website giả mạo?", "Tháng 3/2024 · NCSC") == "Có bao nhiêu website giả mạo? (Tháng 3/2024 · NCSC)"
    q = composeClarified("Có bao nhiêu website giả mạo?", "Tất cả", ["Tháng 3/2024 · NCSC", "Tháng 1/2022 · BHXH"])
    assert "từng trường hợp" in q and "Tháng 1/2022" in q


def testSchemaClarifyOnlyWhenAllowed():
    assert "clarify" not in answerSchema(["S1"])["properties"]
    s = answerSchema(["S1"], allowClarify=True)
    assert "clarify" in s["properties"]["status"]["enum"] and "clarify" in s["properties"]


def testLabelCleanup():
    opts = [{"label": "Tháng 3/2024 · NCSC_BCT_03_2024.pdf", "sourceId": "S1"}, {"label": "Tháng 8/2024 · S2", "sourceId": "S2"}]
    out, _ = checkClarify(raw(opts=opts), SMAP, analyze("Có bao nhiêu website giả mạo?"), u(), True)
    assert [o["label"] for o in out["options"]] == ["Tháng 3/2024 · NCSC_BCT_03_2024", "Tháng 8/2024"]

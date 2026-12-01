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


def testPeriodMismatchRefuses():
    from deepio.query.orchestrator import periodMismatch

    src = SimpleNamespace(header="[S1] BHXH.pdf | Tài liệu: Báo cáo tháng 01/2022", body="Tháng 01/2022 ghi nhận 1.228 IP")
    raw = {"answer": "1.228 IP [S1]", "citations": [{"sourceId": "S1"}]}
    assert periodMismatch(analyze("Tháng 02/2022 có bao nhiêu IP?").periods, raw, {"S1": src}) == ["01/2022"]
    assert periodMismatch(analyze("Tháng 01/2022 có bao nhiêu IP?").periods, raw, {"S1": src}) is None
    assert periodMismatch(analyze("Có bao nhiêu IP?").periods, raw, {"S1": src}) is None
    bare = SimpleNamespace(header="[S1] BHXH.pdf", body="ghi nhận 1.228 IP")
    assert periodMismatch(analyze("Tháng 02/2022 có bao nhiêu IP?").periods, raw, {"S1": bare}) is None


def testFilePeriods():
    from deepio.query.orchestrator import filePeriods

    assert [p.label for p in filePeriods("BHXH_QN_BC_KyThuat_ATTT_T01_2022.pdf")] == ["01/2022"]
    assert [p.label for p in filePeriods("NCSC_BCT_03_2024.pdf")] == ["03/2024"]
    assert [p.label for p in filePeriods("DongNai_SCT_BC08_2024.pdf")] == ["08/2024"]
    assert filePeriods("TT12_2022_BTTTT.pdf") == [] and filePeriods("KhanhHoa_SCT_KH39_2025.pdf") == []


def testPeriodMismatchFromFile():
    from deepio.query.orchestrator import filePeriods, periodMismatch

    bare = SimpleNamespace(header="[S1] BHXH_QN_BC_KyThuat_ATTT_T01_2022.pdf", body="ghi nhận 1.228 IP",
                           fileName="BHXH_QN_BC_KyThuat_ATTT_T01_2022.pdf")
    raw = {"answer": "1.228 IP [S1]", "citations": [{"sourceId": "S1"}]}
    assert periodMismatch(analyze("Tháng 02/2022 có bao nhiêu IP?").periods, raw, {"S1": bare}, filePeriods) == ["01/2022"]
    assert periodMismatch(analyze("Tháng 01/2022 có bao nhiêu IP?").periods, raw, {"S1": bare}, filePeriods) is None

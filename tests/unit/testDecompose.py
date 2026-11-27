from deepio.query.analyze import analyze
from deepio.query.decompose import decompose, mergePeriods


def testCoordinatedMonthsShareYear():
    q = analyze("Tháng 5 và tháng 6 năm 2026 trung tâm ghi nhận bao nhiêu cảnh báo?")
    plan = decompose(q)
    assert plan.kind == "periods"
    assert [p.periods[0].label for p in plan.parts] == ["05/2026", "06/2026"]
    assert plan.parts[0].text.startswith("tháng 5/2026")
    assert {p.label for p in mergePeriods(q, plan).periods} >= {"05/2026", "06/2026"}


def testRangeKeepsEndpointsUnderQuarter():
    plan = decompose(analyze("Tỷ lệ cảnh báo giả quý 3/2026 giảm bao nhiêu điểm phần trăm từ tháng 7 đến tháng 9?"))
    assert [p.periods[0].label for p in plan.parts] == ["07/2026", "09/2026"]


def testCodesSplitWithoutDanglingConnector():
    plan = decompose(analyze("Lỗ hổng CVE-2025-21298 và CVE-2024-38063 có điểm CVSS bao nhiêu?"))
    assert plan.kind == "codes"
    assert plan.parts[0].text == "Lỗ hổng CVE-2025-21298 có điểm CVSS bao nhiêu?"
    assert plan.parts[1].entityKeys == ["cve:cve-2024-38063"]


def testIndependentClauses():
    plan = decompose(analyze("Ai ký kế hoạch ứng phó sự cố năm 2025 của Sở Công Thương, và ai ký Quyết định 742/QĐ-BTTTT về phần mềm?"))
    assert plan.kind == "clauses" and len(plan.parts) == 2
    assert plan.parts[1].periods == []


def testSingleQuestionUntouched():
    assert decompose(analyze("Tháng 5/2026 trung tâm ghi nhận bao nhiêu cảnh báo?")) is None
    assert decompose(analyze("Trong quý 1/2026, nhóm nào xử lý nhiều phiếu nhất và bao nhiêu phiếu?")) is None

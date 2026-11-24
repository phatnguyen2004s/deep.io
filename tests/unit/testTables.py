from deepio.ingest.enrich.numbers import numberStyle, parseQuantity
from deepio.ingest.tables.build import RawCell, buildTable
from deepio.schema import Provenance


def testTotalColumnAndRateColumnSkipped():
    cells = [RawCell(0, 0, "Loại", isHeader=True), RawCell(0, 1, "Phát hiện", isHeader=True),
             RawCell(0, 2, "Phát hiện", isHeader=True), RawCell(0, 3, "Tổng phát hiện", isHeader=True),
             RawCell(0, 4, "Tỷ lệ (%)", isHeader=True),
             RawCell(1, 0, "A"), RawCell(1, 1, "3"), RawCell(1, 2, "4"), RawCell(1, 3, "7"), RawCell(1, 4, "12,5"),
             RawCell(2, 0, "B"), RawCell(2, 1, "1"), RawCell(2, 2, "2"), RawCell(2, 3, "4"), RawCell(2, 4, "40,0"),
             RawCell(3, 0, "Tổng"), RawCell(3, 1, "4"), RawCell(3, 2, "6"), RawCell(3, 3, "11"), RawCell(3, 4, "20,1")]
    t = buildTable(elementId="d1_p1_tbl2", docId="d1", cells=cells, provenance=_prov(), caption=None,
                    headingPath=[], order=1, parentId=None)
    assert "totalColMismatch:r2c3" in t.flags and not any(f.startswith("totalMismatch:") and "c4" in f for f in t.flags)
    assert "numberFormat:vi" in t.flags


def testNumberStyle():
    assert numberStyle(["1.234", "12,5"]) == "vi"
    assert numberStyle(["1,234.5", "70.1"]) == "en"
    assert numberStyle(["12,5", "70.1"]) == "mixed"
    assert parseQuantity("1,234", "en").value == 1234 and parseQuantity("1,234").value == 1.234


def _prov():
    return Provenance(docId="d1", fileName="a.pdf", sourceFormat="pdf")


def testMultilevelHeaderAndTotals():
    cells = [RawCell(0, 0, "Khối", rowspan=2, isHeader=True), RawCell(0, 1, "Tháng 4", colspan=2, isHeader=True),
             RawCell(1, 1, "Cao", isHeader=True), RawCell(1, 2, "Trung bình", isHeader=True),
             RawCell(2, 0, "A"), RawCell(2, 1, "10"), RawCell(2, 2, "1.200"),
             RawCell(3, 0, "B"), RawCell(3, 1, "5"), RawCell(3, 2, "300"),
             RawCell(4, 0, "Tổng"), RawCell(4, 1, "15"), RawCell(4, 2, "1.400")]
    t = buildTable(elementId="d1_p1_tbl1", docId="d1", cells=cells, provenance=_prov(), caption="Bảng 1",
                    headingPath=[], order=1, parentId=None)
    assert t.nHeaderRows == 2
    c = next(x for x in t.cells if x.row == 2 and x.col == 2)
    assert c.colPath == ["Tháng 4", "Trung bình"] and c.rowPath == ["A"] and c.quantity.value == 1200
    assert "A / Tháng 4 / Trung bình = 1200" in t.text
    assert t.flags == ["totalMismatch:r4c2"]
    assert t.contentRecords[0]["Tháng 4 / Cao"] == 10
    assert 'rowspan="2"' in t.contentHtml and 'colspan="2"' in t.contentHtml


def testDoclingHeaderWithoutCellsBelowGetsRowspan():
    from deepio.ingest.parsers.pdfParser import _fixSplitHeaders

    cells = [RawCell(0, 0, "Mức ưu tiên", isHeader=True), RawCell(0, 1, "Phản hồi", colspan=2, isHeader=True),
             RawCell(0, 3, "Tỷ lệ xác", isHeader=True), RawCell(1, 1, "Giờ hành chính", isHeader=True),
             RawCell(1, 2, "Ngoài giờ", isHeader=True), RawCell(1, 3, "nhận (%)", isHeader=True),
             RawCell(2, 0, "P1"), RawCell(2, 1, "15"), RawCell(2, 2, "30"), RawCell(2, 3, "4")]
    out = _fixSplitHeaders(cells)
    top = {c.col: c for c in out if c.row == 0}
    assert top[0].rowspan == 2 and top[3].rowspan == 2 and top[3].text == "Tỷ lệ xác nhận (%)"
    assert top[1].rowspan == 1 and len(out) == 9


def testTotalColumnWithoutMatchingLeafUsesAllColumns():
    cells = [RawCell(0, 0, "Đơn vị", isHeader=True), RawCell(0, 1, "Tháng 7", isHeader=True),
             RawCell(0, 2, "Tháng 8", isHeader=True), RawCell(0, 3, "Tổng quý", isHeader=True),
             RawCell(1, 0, "A"), RawCell(1, 1, "3"), RawCell(1, 2, "4"), RawCell(1, 3, "7"),
             RawCell(2, 0, "B"), RawCell(2, 1, "1"), RawCell(2, 2, "2"), RawCell(2, 3, "6")]
    t = buildTable(elementId="d1_p1_tbl3", docId="d1", cells=cells, provenance=_prov(), caption=None,
                    headingPath=[], order=1, parentId=None)
    assert "totalColMismatch:r2c3" in t.flags and "totalColMismatch:r1c3" not in t.flags

from deepio.ingest.tables.build import RawCell, buildTable
from deepio.schema import Provenance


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

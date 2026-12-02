from deepio.ingest.chunkers import Stream, spanChunks
from deepio.ingest.chunking import rowGroups
from deepio.ingest.tables.build import RawCell, buildTable
from deepio.ingest.tables.restitch import prepareTables
from deepio.schema import Document, Location, Paragraph, Provenance


def _prov(page):
    return Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=page)])


def _table(eid, page, rows, header=("STT", "Tên đơn vị", "Số lượt"), caption=None):
    cells = [RawCell(row=0, col=k, text=t, isHeader=True, page=page) for k, t in enumerate(header)] if header else []
    off = 1 if header else 0
    for r, row in enumerate(rows):
        cells += [RawCell(row=r + off, col=k, text=t, page=page) for k, t in enumerate(row)]
    return buildTable(elementId=eid, docId="d", cells=cells, provenance=_prov(page), caption=caption,
                      headingPath=[], order=0, parentId=None)


def _doc(els):
    return Document(docId="d", fileName="a.pdf", fileHash="h", sourceFormat="pdf", elements=els)


def testRepeatedHeaderAcrossPagesIsMerged():
    a = _table("t1", 7, [["1", "Hà Nội", "19.417"], ["2", "Hải Phòng", "120"]], caption="Phụ lục 1")
    b = _table("t2", 8, [["3", "Quảng Ninh", "31.587"]])
    doc = _doc([a, Paragraph(elementId="p", docId="d", text="8", provenance=_prov(8)), b])
    stats = prepareTables(doc)
    tables = [e for e in doc.elements if e.elementType.value == "table"]
    assert stats["merged"] == 1 and len(tables) == 1
    t = tables[0]
    assert t.nRows == 4 and t.provenance.pageEnd == 8 and "restitch:repeatedHeader" in t.flags
    assert [r["Tên đơn vị"] for r in t.contentRecords] == ["Hà Nội", "Hải Phòng", "Quảng Ninh"]


def testDataRowMistakenForHeaderJoinsBySequence():
    a = _table("t1", 15, [["1", "a.com", ""], ["2", "b.com", ""]], header=("STT", "IOC", "Ghi chú"))
    b = _table("t2", 16, [["4", "d.com"]], header=("3", "c.com"))
    doc = _doc([a, b])
    prepareTables(doc)
    t = doc.elements[0]
    assert len(doc.elements) == 1 and t.nRows == 5
    assert [c.text for c in t.cells if c.row == 3 and c.col == 0] == ["3"]


def testNamedNextTableIsNotMerged():
    a = _table("t1", 7, [["1", "Hà Nội", "1"]], caption="Phụ lục 1")
    b = _table("t2", 8, [["1", "Hà Nội", "2"]])
    doc = _doc([a, Paragraph(elementId="p", docId="d", text="Phụ lục 2", provenance=_prov(8)), b])
    stats = prepareTables(doc)
    assert stats["merged"] == 0 and doc.elements[2].caption == "Phụ lục 2"


def testRowGroupsFollowLength():
    t = _table("t1", 1, [[str(i), "Đơn vị " + "x" * 100, str(i * 10)] for i in range(1, 61)])
    rows = sorted({c.row for c in t.cells if not c.isHeader})
    groups = rowGroups(t, rows, 1500)
    assert len(groups) > 3 and sum(len(g) for g in groups) == 60
    assert rowGroups(t, rows[:3], 1500) == [rows[:3]]


def testSpanWithoutHeaderGetsTableHead():
    t = _table("t1", 1, [[str(i), f"Tỉnh {i}", str(i)] for i in range(1, 80)], caption="Phụ lục 1")
    doc = _doc([t])
    st = Stream(doc)
    mid = st.text.index("| 60 |")
    ch = spanChunks(doc, st, [(mid, mid + 200)], "fixed")[0]
    assert ch.displayText.startswith("Phụ lục 1 (tiếp)\n| STT | Tên đơn vị | Số lượt |")

from deepio.ingest.tables.label import labelKeys, tableLabels
from deepio.query.calc import contextNote, execute
from deepio.query.context import Source
from deepio.query.orchestrator import namesSeveralDocs
from deepio.query.tableLookup import TableIndex, lookupSource, matchColumns, matchRows, withLookup
from deepio.schema import Cell, Location, Paragraph, Provenance, Table


def _prov():
    return Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=[Location(page=14)])


def _table(eid="t4", caption=None):
    head = ["Số TT", "Tên đơn vị", "Số máy tính bị mất kết nối", "Số lượt cảnh báo"]
    data = [["1", "Hà Nội", "45", "236"], ["2", "Phú Thọ", "9", "44413"], ["3", "Đồng Tháp", "3", "1"]]
    cells = [Cell(cellId=f"h{c}", row=0, col=c, text=t, isHeader=True) for c, t in enumerate(head)]
    for r, row in enumerate(data, 1):
        cells += [Cell(cellId=f"c{r}{c}", row=r, col=c, text=t, colPath=[head[c]], rowPath=[row[1]] if c else [])
                  for c, t in enumerate(row)]
    recs = [dict(zip(head, row)) for row in data]
    return Table(elementId=eid, docId="d", cells=cells, nRows=4, nCols=4, caption=caption, contentRecords=recs,
                 headingPath=["Thống kê máy tính"], provenance=_prov())


def _para(eid, text):
    return Paragraph(elementId=eid, docId="d", text=text, provenance=_prov())


class _Store:
    def __init__(self, els):
        self.doc = type("D", (), {"elements": els})()

    def loadDocument(self, docId):
        return self.doc


def _src(el):
    return Source(sid="S1", elementIds=[el.elementId], elements=[el], chunkIds=["c1"], fileName="a.pdf",
                  header="[S1] a.pdf", body="x", display="x")


def testLabelKeysReadRomanAndArabic():
    assert labelKeys("Theo Phụ lục III báo cáo") == {("phuLuc", 3)}
    assert labelKeys("Bảng 2: Kiểm soát") == {("bang", 2)}
    assert labelKeys("trong bảng tóm tắt") == set()


def testLabelFromParagraphBeforeTable():
    els = [_para("p1", "Phụ lục 4"), _table()]
    assert tableLabels(els)["t4"].startswith("Phụ lục 4")


def testRowsAndQuotedColumn():
    t = _table()
    q = 'Theo Phụ lục 4, BHXH Phú Thọ có "số máy tính bị mất kết nối" là bao nhiêu?'
    assert matchRows(t, q) == [2]
    assert matchColumns(t, q) == [2]


def testLookupGivesCellFactAndRenumbers():
    t = _table()
    store = _Store([_para("p1", "Phụ lục 4"), t])
    q = 'Theo Phụ lục 4, BHXH Phú Thọ có "số máy tính bị mất kết nối" là bao nhiêu?'
    src, info = lookupSource(TableIndex(store), q, [_src(t)], calc=False)
    assert info["facts"] == ["Phú Thọ · Số máy tính bị mất kết nối = 9"]
    out = withLookup(src, [_src(t)])
    assert [s.sid for s in out] == ["S1", "S2"] and out[1].header.startswith("[S2]")


def testNoLookupWithoutNamedTable():
    t = _table()
    assert lookupSource(TableIndex(_Store([t])), "Phú Thọ có bao nhiêu máy mất kết nối?", [_src(t)], calc=False) is None


def testCalcKeepsSourceSpelling():
    t = Table(elementId="t", docId="d", contentRecords=[{"Rủi ro": "A10", "Điểm": "4.0"}, {"Rủi ro": "A1", "Điểm": "8.0"}],
              provenance=_prov())
    spec = {"needCalc": True, "sourceId": "S1", "combine": "none",
            "a": {"column": "Điểm", "agg": "min", "where": []}, "b": {"column": "Điểm", "agg": "min", "where": []}}
    res = execute(spec, {"S1": t})
    assert res["raw"] == "4.0" and "“4.0”" in contextNote(res)


def testSeveralDocsNamed():
    assert namesSeveralDocs("Theo kế hoạch của Bộ GD&ĐT và tham luận của An Giang, diễn tập bao lâu một lần?")
    assert not namesSeveralDocs("Diễn tập ứng cứu sự cố tổ chức bao lâu một lần?")

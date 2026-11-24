from deepio.ingest.parsers.base import ElementSink
from deepio.ingest.tables.build import RawCell
from deepio.ingest.tables.stitch import tryStitch
from deepio.schema import BBox, Document, Location

HEIGHTS = {1: 800.0, 2: 800.0}
HEAD = ["STT", "Mã", "Trạng thái"]


def _rows(start: int, n: int, page: int, y0: float, header: bool = False, flagFirst: bool = False):
    cells = []
    r = 0
    if header:
        for k, t in enumerate(HEAD):
            cells.append(RawCell(r, k, t, isHeader=True, page=page, bbox=BBox(x0=50 + 100 * k, y0=y0, x1=140 + 100 * k, y1=y0 + 15)))
        r = 1
    for i in range(n):
        y = y0 + 15 * (r + 1)
        for k, t in enumerate([str(start + i), f"CVE-2026-{start + i:05d}", "Đã vá"]):
            cells.append(RawCell(r, k, t, isHeader=True if (flagFirst and i == 0) else None, page=page,
                                 bbox=BBox(x0=50 + 100 * k, y0=y, x1=140 + 100 * k, y1=y + 15)))
        r += 1
    return cells


def _sink():
    doc = Document(docId="d1", fileName="a.pdf", fileHash="x", sourceFormat="pdf")
    sink = ElementSink(doc, "test")
    cells = _rows(1, 40, 1, 100, header=True)
    t = sink.table(cells, [Location(page=1, bbox=BBox(x0=50, y0=100, x1=340, y1=730))], "Bảng 1. Danh sách")
    return sink, {t.elementId: (cells, t.caption)}


def testFakeHeaderOnContinuationIsData():
    sink, raw = _sink()
    assert tryStitch(sink, raw, _rows(41, 10, 2, 60, flagFirst=True), 2, None, HEIGHTS)
    t = sink.doc.elements[-1]
    assert t.nRows == 51 and t.nHeaderRows == 1
    assert "stitch:geometry" in t.flags and "rowSequenceGap" not in t.flags
    assert t.provenance.pageStart == 1 and t.provenance.pageEnd == 2


def testRepeatedHeaderDropped():
    sink, raw = _sink()
    assert tryStitch(sink, raw, _rows(41, 5, 2, 60, header=True), 2, None, HEIGHTS)
    t = sink.doc.elements[-1]
    assert t.nRows == 46 and "stitch:repeatedHeader" in t.flags
    assert sum(1 for c in t.cells if c.text == "STT") == 1


def testOtherCaptionNotMerged():
    sink, raw = _sink()
    assert not tryStitch(sink, raw, _rows(1, 5, 2, 60, header=True), 2, "Bảng 2. Khác", HEIGHTS)


def testSequenceGapFlagged():
    sink, raw = _sink()
    assert tryStitch(sink, raw, _rows(45, 5, 2, 60), 2, None, HEIGHTS)
    assert "rowSequenceGap" in sink.doc.elements[-1].flags

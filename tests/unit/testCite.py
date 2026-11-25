import pymupdf

from deepio.query.cite import attach
from deepio.query.context import Source
from deepio.query.locate import QuoteLocator, overlap
from deepio.schema import BBox, Cell, Location, Paragraph, Provenance, Table


def _prov(locs):
    return Provenance(docId="d", fileName="a.pdf", sourceFormat="pdf", locations=locs)


def _para(eid, text, page):
    return Paragraph(elementId=eid, docId="d", text=text,
                     provenance=_prov([Location(page=page, bbox=BBox(x0=50, y0=50, x1=500, y1=120))]))


def _src(els, cells=None):
    return Source(sid="S1", elementIds=[e.elementId for e in els], elements=els, chunkIds=["c"], fileName="a.pdf",
                  header="[S1]", body="", display="", cells=cells or {})


def testQuoteInLaterElementTakesItsPage():
    els = [_para("e1", "Căn cứ Luật An toàn thông tin mạng năm 2015.", 1),
           _para("e2", "Căn cứ Chỉ thị số 09/CT-TTg ngày 23/02/2024 của Thủ tướng Chính phủ.", 2)]
    cit = attach([{"sourceId": "S1", "quote": "Chỉ thị số 09/CT-TTg ngày 23/02/2024"}], {"S1": _src(els)})[0]
    assert cit.elementId == "e2" and cit.page == 2


def testTableKeyPrefersExactRow():
    t = Table(elementId="t", docId="d", provenance=_prov([Location(page=3)]),
              cells=[Cell(cellId="r12", row=12, col=1, text="CVE-2025-1", rowPath=["12"], colPath=["CVE"], page=6),
                     Cell(cellId="r2", row=2, col=1, text="CVE-2025-21298", rowPath=["2"], colPath=["CVE"], page=3)])
    cells = {"12 / CVE = CVE-2025-1": t.cells[0], "2 / CVE = CVE-2025-21298": t.cells[1]}
    cit = attach([{"sourceId": "S1", "quote": "2 / CVE = CVE-2025-21298"}], {"S1": _src([t], cells)})[0]
    assert cit.cellIds == ["r2"] and cit.page == 3


def testElementSpanningPagesUsesPdfText(tmp_path):
    pdf = tmp_path / "a.pdf"
    doc = pymupdf.open()
    for txt in ("Doi ung cuu su co duoc thanh lap.", "Thuong truc Ban Chi dao ung cuu khan cap."):
        doc.new_page().insert_text((60, 80), txt, fontname="helv")
    doc.save(pdf)
    el = Paragraph(elementId="e", docId="d", text="x", provenance=_prov(
        [Location(page=1, bbox=BBox(x0=0, y0=0, x1=600, y1=800)), Location(page=2, bbox=BBox(x0=0, y0=0, x1=600, y1=800))]))

    class FakeStore:
        def getDocument(self, docId):
            return type("D", (), {"metadata": {"sourcePath": str(pdf)}})()

    page, _ = QuoteLocator(FakeStore()).place(el, "Thuong truc Ban Chi dao")
    assert page == 2
    assert overlap("Thường trực Ban Chỉ đạo", "… Thường trực Ban Chỉ đạo ứng cứu …") == 1.0


def testTablePlainQuoteUsesCellPage():
    t = Table(elementId="t", docId="d", provenance=_prov([Location(page=3), Location(page=5)]),
              cells=[Cell(cellId="a", row=1, col=1, text="Thường xuyên phổ biến chính sách", page=3),
                     Cell(cellId="b", row=9, col=1, text="Tối thiểu 1 năm/1 lần tổ chức diễn tập ứng cứu sự cố", page=5)])
    cit = attach([{"sourceId": "S1", "quote": "Tối thiểu 1 năm/1 lần tổ chức diễn tập"}], {"S1": _src([t])})[0]
    assert cit.page == 5 and cit.cellIds == ["b"]

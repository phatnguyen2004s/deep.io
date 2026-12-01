from deepio.ingest.docInfo import docInfoChunk
from deepio.query.calc import isCalcQuestion
from deepio.schema import Document, Location, Provenance


def _el(i, kind, text):
    prov = Provenance(docId="d", fileName="qd.pdf", sourceFormat="pdf", locations=[Location(page=1 if i < 5 else 2)])
    base = {"elementId": f"e{i}", "docId": "d", "order": i, "provenance": prov.model_dump(), "elementType": kind}
    return base | ({"caption": text} if kind == "figure" else {"text": text})


def testSignerAndDate():
    doc = Document.model_validate({"docId": "d", "fileName": "qd.pdf", "fileHash": "x", "sourceFormat": "pdf", "elements": [
        _el(0, "paragraph", "Số: 742/QĐ-BTTTT"), _el(1, "paragraph", "Hà Nội, ngày 22 tháng 04 năm 2022"),
        _el(2, "paragraph", "Điều 1. Ban hành kèm theo Quyết định này ..." * 3), _el(5, "heading", "KT. BỘ TRƯỞNG THỨ TRƯỞNG"),
        _el(6, "paragraph", "Nguyễn Huy Dũng"), _el(7, "heading", "PHỤ LỤC")]})
    c = docInfoChunk(doc)
    assert c.elementIds == ["e0", "e1", "e5", "e6"] and "Nguyễn Huy Dũng" in c.displayText and c.payload.chunker == "docInfo"


def testSignerAfterRecipientsInFigureCaption():
    doc = Document.model_validate({"docId": "d", "fileName": "kh.pdf", "fileHash": "x", "sourceFormat": "pdf", "elements": [
        _el(0, "paragraph", "Khánh Hòa, ngày 22 tháng 5 năm 2025"), _el(6, "heading", "Nơi nhận (VBĐT):"),
        _el(7, "listItem", "Công an tỉnh;"), _el(8, "figure", "Huỳnh Tấn Hải"), _el(9, "heading", "PHỤ LỤC 1")]})
    assert "Huỳnh Tấn Hải" in docInfoChunk(doc).displayText


def testSuperlativeWithWordsBetween():
    assert isCalcQuestion("Đơn vị nào có nhiều IP kết nối spyware nhất?")
    assert not isCalcQuestion("Đơn vị nào được nhắc đến đầu tiên?")

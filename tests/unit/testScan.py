import io

import pymupdf
from PIL import Image

from deepio.bench.docBuild import degradePng
from deepio.ingest.imageQuality import embeddedDpi
from deepio.ingest.scanPage import _fixDigits, _match, _plain, isScanned


def testPlainDropsDiacritics():
    assert _plain("Đầu mối: ông Phạm Quốc Bảo") == "daumoiongphamquocbao"


def testFixDigitsTrustsOcrNumbers():
    assert _fixDigits("Nhiệt độ 28,5 độ C, độ ẩm 48%", "Nhiet do 23,5 do C, do am 48%") == "Nhiệt độ 23,5 độ C, độ ẩm 48%"
    assert _fixDigits("Ngày 20 tháng 11", "Ngay 20 thang 11 nam 2026") == "Ngày 20 tháng 11"


def testMatchJoinsWrappedLines():
    ocr = [("Thuc hien chi dao ve bao dam", (0, 0, 10, 1)), ("an toan thong tin cuoi nam.", (0, 2, 10, 3)),
           ("Dau moi lien he", (0, 4, 10, 5))]
    idx, score = _match("Thực hiện chỉ đạo về bảo đảm an toàn thông tin cuối năm.", ocr, set())
    assert idx == [0, 1] and score > 0.9


def _pdfWithImage(scale: float) -> pymupdf.Document:
    im = Image.new("RGB", (800, 400), "white")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    data = degradePng(buf.getvalue(), "severe" if scale < 0.5 else None)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 450, 250), stream=data)
    return doc


def testEmbeddedDpiSeesDownscaledImage():
    clean = _pdfWithImage(1.0)[0]
    blurred = _pdfWithImage(0.2)[0]
    rect = pymupdf.Rect(50, 50, 450, 250)
    assert embeddedDpi(clean, rect) > 140
    assert embeddedDpi(blurred, rect) < 60


def testScannedPageDetection():
    doc = _pdfWithImage(1.0)
    page = doc[0]
    assert not isScanned(page)
    full = pymupdf.open()
    p = full.new_page()
    buf = io.BytesIO()
    Image.new("L", (600, 800), 240).save(buf, "PNG")
    p.insert_image(p.rect, stream=buf.getvalue())
    assert isScanned(p)
    p.insert_text((50, 50), "Có lớp chữ")
    assert not isScanned(p)

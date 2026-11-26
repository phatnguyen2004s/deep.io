import pymupdf

from deepio.ingest.layout.pdfText import PdfTextFixer
from deepio.query.context import _fold, _rowMatch


def _pdf(text):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), text)
    return pdf


def testKeepsDomainHyphenAcrossLineBreak():
    f = PdfTextFixer(_pdf("truy cap mail-du-\nphong.example.vn."))
    assert f.keepHyphens(1, "truy cap mail-duphong.example.vn.") == "truy cap mail-du-phong.example.vn."


def testIgnoresWordHyphenation():
    f = PdfTextFixer(_pdf("the secu-\nrity team"))
    assert f.keepHyphens(1, "the security team") == "the security team"


def testRowMatchPrefersAllLabels():
    q = _fold("Ai là trưởng ca ngày ngày 16/06/2026?")
    assert _rowMatch(["16/06/2026", "Ngày"], q) > _rowMatch(["16/06/2026", "Đêm"], q)

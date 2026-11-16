from deepio.ingest.layout.pdfText import PdfTextFixer, visualText
from deepio.schema import BBox

FALLBACK = set("ểồốảậạẹ")


def brokenLine(target, x0=90.0, step=5.0):
    main, extra, x = [], [], x0
    for ch in target:
        if ch in FALLBACK:
            main.append((x, x + step, 152.4, 165.3, " "))
            extra.append((x + .1, x + step + .1, 153.0, 165.6, ch))
        else:
            main.append((x, x + step, 152.4, 165.3, ch))
        x += step
    return main + extra


def testVisualTextPutsFallbackGlyphsBackInPlace():
    assert visualText(brokenLine("Biểu đồ 1: Số cảnh báo")) == "Biểu đồ 1: Số cảnh báo"
    assert visualText(brokenLine("ghi nhận số cảnh báo tăng mạnh")) == "ghi nhận số cảnh báo tăng mạnh"


def testRepairReordersOnlyWhenGlyphsMatch():
    fixer = PdfTextFixer(None)
    fixer.pages[1] = brokenLine("Biểu đồ 1: Số cảnh báo")
    box = BBox(x0=85, y0=150, x1=220, y1=168)
    assert fixer.repair(1, box, "Bi u đ 1: S c nh báo ể ồ ố ả") == "Biểu đồ 1: Số cảnh báo"
    assert fixer.repair(1, box, "Một câu khác hẳn") == "Một câu khác hẳn"
    assert fixer.repair(None, box, "Bi u đ") == "Bi u đ"

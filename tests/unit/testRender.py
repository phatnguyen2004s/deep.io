from deepio.api.render import renderAnswer


def testMarkdownListBoldAndCitationKept():
    out = renderAnswer("Các mốc:\n\n1. **1950**: Turing [S1].\n2. **1956**: Dartmouth [S1].")
    assert "<ol>" in out and "<strong>1950</strong>" in out and "[S1]" in out
    assert "**" not in out


def testTable():
    out = renderAnswer("| Tháng | Tổng |\n|---|---:|\n| 7 | 5040 [S1] |\n| 8 | 5901 [S3] |")
    assert '<div class="tblWrap"><table>' in out and "<th>Tháng</th>" in out and "5901 [S3]" in out


def testMathBlockAndInlineToMathml():
    out = renderAnswer(r"Tăng $$\frac{5901 - 5040}{5040} \times 100$$ và $x^2$.")
    assert out.count("<math") == 2 and '<span class="mathBlock">' in out and "<mfrac>" in out


def testDollarAmountsAreNotMath():
    assert "<math" not in renderAnswer("Giá 5 $ và 6 $ mỗi tháng.")


def testBadLatexFallsBackToCode():
    out = renderAnswer(r"$$\frac{1}{$$")
    assert "<code>" in out or "<math" in out


def testHtmlAndLinksAreNeutralised():
    out = renderAnswer("<script>alert(1)</script> [x](http://evil) ![i](http://evil/i.png)")
    assert "<script>" not in out and "<a " not in out and "<img" not in out


def testBlockMathInsideTableStaysInTable():
    out = renderAnswer("| Mức | Thay đổi |\n|---|---|\n| Cao | $$\\frac{111 - 124}{124} \\times 100 \\approx -10,5\\%$$ |\n| Thấp | 5 |")
    assert out.count("<tr>") == 3 and "<math" in out and 'class="mathBlock"' not in out and "| Cao" not in out

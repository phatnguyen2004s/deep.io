from deepio.bench.qa import contains


def testDateWrittenInWordsMatchesSlashDate():
    assert contains("được ban hành ngày **23 tháng 2 năm 2024**.", "23/02/2024")
    assert contains("ngày 23/02/2024", "23/2/2024")
    assert contains("hiệu lực từ 01-07-2024", "1/7/2024")


def testDifferentDateOrNumberStillFails():
    assert not contains("ngày 24 tháng 2 năm 2024", "23/02/2024")
    assert not contains("tổng 123/02/2024", "23/02/2024")
    assert contains("có 1.234 máy", "1.234") and not contains("có 11.234 máy", "1.234")

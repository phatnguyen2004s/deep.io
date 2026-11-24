import datetime as dt

from deepio.ingest.enrich.entities import extractEntities, refang
from deepio.ingest.enrich.numbers import numbersInText, parseNumber, parseQuantity
from deepio.ingest.enrich.periods import findPeriods


def testVnNumbers():
    assert parseNumber("1.234,5") == 1234.5
    assert parseNumber("1.204") == 1204
    assert parseNumber("12,5") == 12.5
    assert parseQuantity("12,5%").unit == "%"
    assert parseQuantity("3 nghìn").value == 3000
    assert parseQuantity("Cao") is None


def testNumbersSkipIdentifiers():
    nums = numbersInText("CVE-2026-12345 từ 10.0.0.1 lúc 08:30, kỹ thuật T1059.001, có 1.310 cảnh báo")
    assert nums == [1310]


def testEntitiesAndAliases():
    e = extractEntities("Fancy Bear dùng T1566.001, C2 hxxp://bad[.]example[.]com, CVE-2026-0001")
    assert e.threatActor == ["APT28"]
    assert e.mitre == ["T1566.001"]
    assert e.cve == ["CVE-2026-0001"]
    assert "bad.example.com" in e.domain
    assert refang("1[.]2[.]3[.]4") == "1.2.3.4"


def testPeriods():
    ps = {p.label: p for p in findPeriods("Quý III/2026, tháng 8/2026, 6 tháng đầu năm 2026")}
    assert ps["Q3/2026"].start == dt.date(2026, 7, 1) and ps["Q3/2026"].end == dt.date(2026, 9, 30)
    assert ps["08/2026"].end == dt.date(2026, 8, 31)
    assert ps["H1/2026"].end == dt.date(2026, 6, 30)


def testDefangedUrlWithBrokenBracketDoesNotCrash():
    from deepio.ingest.enrich.entities import extractEntities

    e = extractEntities("Website giả mạo https://www[.]giaohangtietkiem247[. ]com và https://a[b.com")
    assert "www.giaohangtietkiem247.com" in e.domain

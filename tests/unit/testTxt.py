import unicodedata

from deepio.ingest.parsers.txtParser import TxtParser, decodeBytes
from deepio.schema import Document

TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}


def encodeCp1258(text: str) -> bytes:
    out = bytearray()
    for ch in text:
        try:
            out += ch.encode("cp1258")
            continue
        except UnicodeEncodeError:
            pass
        nfd = unicodedata.normalize("NFD", ch)
        base = unicodedata.normalize("NFC", "".join(c for c in nfd if c not in TONES))
        tone = "".join(c for c in nfd if c in TONES)
        out += (base + tone).encode("cp1258")
    return bytes(out)


def testCp1258AndAsciiTable(tmp_path):
    text = "BÁO CÁO\n=======\n\n1. TỔNG HỢP\n\nTháng 9 có 1.234 cảnh báo.\n\nBảng 1: Theo đơn vị\n" \
           "+------+-----+\n| Đơn vị | Số |\n+======+=====+\n| Khối A | 12 |\n+------+-----+\n"
    p = tmp_path / "a.txt"
    p.write_bytes(encodeCp1258(text))
    assert decodeBytes(p.read_bytes())[1] == "cp1258"
    doc = Document(docId="d", fileName="a.txt", fileHash="x", sourceFormat="txt")
    TxtParser().parse(p, doc)
    assert doc.title == "BÁO CÁO"
    t = next(e for e in doc.elements if e.elementType.value == "table")
    assert t.caption == "Bảng 1: Theo đơn vị" and "Khối A / Số = 12" in t.text
    assert doc.elements[0].elementType.value == "heading"

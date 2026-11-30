import json, re
import pymupdf

def txt(f, pages):
    d = pymupdf.open(f"pdfView/{f[:-4]}.pdf")
    out = []
    for p in pages:
        words = d[p - 1].get_text().split()
        if words and words[0] == str(p):
            words = words[1:]
        out.append(" ".join(words))
    return " ".join(out)

def grid(header, rows):
    cells = [{"row": 0, "col": k, "rowSpan": 1, "colSpan": 1, "text": h, "isHeader": True} for k, h in enumerate(header)]
    for i, r in enumerate(rows, 1):
        cells += [{"row": i, "col": k, "rowSpan": 1, "colSpan": 1, "text": v, "isHeader": False} for k, v in enumerate(r)]
    return cells

F = "BHXH_QN_BC_KyThuat_ATTT_T01_2022.pdf"
specs = [
 ("PL1", [7, 8], "Phụ lục 1", ["Số TT", "Mã tỉnh", "Tên đơn vị", "Số lượng IP LAN kết nối", "Số lượng IP CnC kết nối", "Số lượt kết nối CnC"]),
 ("PL2", [9, 10], "Phụ lục 2", ["Số TT", "Mã tỉnh", "Tên đơn vị", "Số lượng IP LAN kết nối spyware", "Số lượt kết nối spyware", "Số lượng IP LAN kết nối virus", "Số lượt kết nối virus"]),
 ("PL3", [11, 12, 13], "Phụ lục 3", ["Số TT", "Mã tỉnh", "Tên đơn vị", "Tổng số bản quyền", "Số lượng máy tính bị mất kết nối", "Số lượng máy đã bật tính năng bảo vệ thời gian thực", "Số lượng máy tính phát hiện mã độc", "Số lượng mã độc đã phát hiện"]),
 ("PL4", [14, 15, 16], "Phụ lục 4", ["Số TT", "Mã tỉnh", "Tên đơn vị", "Số máy tính bị mất kết nối", "Số lượng máy tính có cảnh báo tiến trình mã độc (MD5/SHA256)", "Số tiến trình nghi ngờ là mã độc (MD5/SHA256)", "Số lượt cảnh báo", "Số lượng máy tính có kết nối domain độc hại/lừa đảo", "Số lượng domain độc hại/lừa đảo", "Số lượt cảnh báo"]),
]
out = []
for tid, pages, start, header in specs:
    t = txt(F, pages)
    nNum = len(header) - 3
    t = t[t.index(header[-1], t.index(start)) + len(header[-1]):]
    pat = re.compile(r"(\d{1,2}) (G24\.\d{3}) (.+?) " + " ".join([r"([\d.]+)"] * nNum) + r"(?= \d{1,2} G24\.| [A-ZĐ]|$)")
    rows = [list(m.groups()) for m in pat.finditer(t)]
    rows = [r for r in rows if r[0].isdigit()]
    seq = [int(r[0]) for r in rows]
    assert seq == list(range(1, len(rows) + 1)), (tid, seq[:5], len(rows))
    assert not any(any(ch.isdigit() for ch in r[2]) for r in rows), (tid, [r[2] for r in rows if any(ch.isdigit() for ch in r[2])])
    print(tid, len(rows), rows[0], rows[-1])
    out.append({"tableId": f"BHXH_T01_2022#{tid}", "file": F, "caption": f"{start}", "nRows": len(rows) + 1,
                "nCols": len(header), "nHeaderRows": 1, "pages": pages, "repeatHeader": False,
                "cases": ["realDocument", "numeric", "provinceList"] + (["multiPage"] if len(pages) > 1 else []),
                "cells": grid(header, rows)})
F2 = "DongNai_SCT_BC08_2024.pdf"
t = txt(F2, [14])
t = t[t.index("Ghi chú") + 7:]
rows = []
for m in re.finditer(r"(\d{1,2}) (CVE-\d{4}-\d+) (\d+) (https://\S+ CVE-? ?\d{4}-\d+)", t):
    rows.append([m.group(1), m.group(2), m.group(3), m.group(4)])
assert len(rows) == 10, len(rows)
print("PLII", rows[0], rows[-1])
out.append({"tableId": "DongNai_BC08_2024#PLII", "file": F2, "caption": "Phụ lục II", "nRows": 11, "nCols": 4,
            "nHeaderRows": 1, "pages": [14], "repeatHeader": False, "cases": ["realDocument", "cve", "url"],
            "cells": grid(["TT", "Mã điểm yếu/ lỗ hổng", "SL máy bị ảnh hưởng", "Ghi chú"], rows)})
json.dump(out, open("gold/tables.json", "w"), ensure_ascii=False, indent=1)

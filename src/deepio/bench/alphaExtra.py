from __future__ import annotations

import json
from pathlib import Path

from .corpus import PageFinder

OWASP_ROWS = [
    ("A1:2017-Injection", "EASY: 3", "COMMON: 2", "EASY: 3", "SEVERE: 3", "8.0"),
    ("A2:2017-Authentication", "EASY: 3", "COMMON: 2", "AVERAGE: 2", "SEVERE: 3", "7.0"),
    ("A3:2017-Sens. Data Exposure", "AVERAGE: 2", "WIDESPREAD: 3", "AVERAGE: 2", "SEVERE: 3", "7.0"),
    ("A4:2017-XML External Entities (XXE)", "AVERAGE: 2", "COMMON: 2", "EASY: 3", "SEVERE: 3", "7.0"),
    ("A5:2017-Broken Access Control", "AVERAGE: 2", "COMMON: 2", "AVERAGE: 2", "SEVERE: 3", "6.0"),
    ("A6:2017-Security Misconfiguration", "EASY: 3", "WIDESPREAD: 3", "EASY: 3", "MODERATE: 2", "6.0"),
    ("A7:2017-Cross-Site Scripting (XSS)", "EASY: 3", "WIDESPREAD: 3", "EASY: 3", "MODERATE: 2", "6.0"),
    ("A8:2017-Insecure Deserialization", "DIFFICULT: 1", "COMMON: 2", "AVERAGE: 2", "SEVERE: 3", "5.0"),
    ("A9:2017-Vulnerable Components", "AVERAGE: 2", "WIDESPREAD: 3", "AVERAGE: 2", "MODERATE: 2", "4.7"),
    ("A10:2017-Insufficient Logging&Monitoring", "AVERAGE: 2", "WIDESPREAD: 3", "DIFFICULT: 1", "MODERATE: 2", "4.0"),
]

TT12_ROWS = [
    ("1.1", "Thiết lập chính sách an toàn thông tin", "Mục 5.1.1"),
    ("1.1.1", "Chính sách an toàn thông tin", "Mục 5.1.1.1"),
    ("1.1.2", "Xây dựng và công bố", "Mục 5.1.1.2"),
    ("1.1.3", "Rà soát, sửa đổi", "Mục 5.1.1.3"),
    ("1.2", "Tổ chức bảo đảm an toàn thông tin", "Mục 5.1.2"),
    ("1.2.1", "Đơn vị chuyên trách về an toàn thông tin", "Mục 5.1.2.1"),
    ("1.2.2", "Phối hợp với cơ quan/tổ chức có thẩm quyền", "Mục 5.1.2.2"),
    ("1.3", "Bảo đảm nguồn nhân lực", "Mục 5.1.3"),
    ("1.3.1", "Tuyển dụng", "Mục 5.1.3.1"),
    ("1.3.2", "Trong quá trình làm việc", "Mục 5.1.3.2"),
    ("1.3.3", "Chấm dứt hoặc thay đổi công việc", "Mục 5.1.3.3"),
    ("1.4", "Quản lý thiết kế, xây dựng hệ thống", "Mục 5.1.4"),
    ("1.4.1", "Thiết kế an toàn hệ thống thông tin", "Mục 5.1.4.1"),
    ("1.4.2", "Thử nghiệm và nghiệm thu hệ thống", "Mục 5.1.4.2"),
    ("1.5", "Quản lý vận hành hệ thống", "Mục 5.1.5"),
    ("1.5.1", "Quản lý an toàn mạng", "Mục 5.1.5.1"),
    ("1.5.2", "Quản lý an toàn máy chủ và ứng dụng", "Mục 5.1.5.2"),
    ("1.5.3", "Quản lý an toàn dữ liệu", "Mục 5.1.5.3"),
    ("1.6", "Phương án Quản lý rủi ro an toàn thông tin", None),
    ("1.7", "Phương án Kết thúc vận hành, khai thác, thanh lý, hủy bỏ", None),
]

DONGNAI_IOC = ["harthat-api-v1.3.1.zip", "harthat-hash-v1.3.3.zip", "142.111.77[.]196", "d2a74db6b9c900ad29a81432af72eee8ed4e22bf61055e7e8f7a5f1a33778277", "spamicrosoft[.]com", "37.221.126[.]202", "91.196.70[.]160", "halagifts[.]com", "217.15.175[.]191", "preservedmoment[.]com", "45.155.249[.]97", "77.238.224[.]56", "77.238.229[.]63", "77.238.250[.]123", "77.238.245[.]233", "91.142.74[.]28", "191.142.74[.]28", "195.2.70[.]38", "falseaudiencekd[.]shop", "feighminoritsjda[.]shop", "justifycanddidatewd[.]shop", "marathonbeedksow[.]shop", "pleasurenarrowsdla[.]shop", "raiseboltskdlwpow[.]shop", "richardflorespoew[.]shop", "strwawrunnygjwu[.]shop", "167[.]88[.]173[.]173", "80[.]71[.]157[.]55", "45[.]87[.]153[.]79", "104[.]194[.]152[.]251", "pumaria[.]store", "212[.]224[.]107[.]244", "nmailhostserver[.]store", "91[.]194[.]161[.]109", "95[.]164[.]86[.]148", "84[.]247[.]179[.]77", "45[.]95[.]11[.]52", "yoiroyse[.]store", "27[.]255[.]81[.]118", "27[.]255[.]80[.]162", "210[.]92[.]18[.]169", "nsonlines[.]store", "msn-microsoft[.] org", "s3bucket-azure[.] online", "s3-microsoft[.] com", "visualstudio-microsoft[.] com", "krislab[.] site", "s2cloud-amazon[.] com", "s3cloud-azure[.] com", "trendmicrotech[.] com", "xtools[.] lol", "45[.]66[.]217[.]106", "45[.]77[.]12[.]212", "207[.]148[.]97[.]235", "64[.]176[.]214[.]51", "45[.]76[.]222[.]130", "207[.]148[.]90[.]45", "103[.]143[.]208[.]115", "103[.]143[.]209[.]36", "91[.]245[.]255[.]30", "www[.]lookpumrron[.]com", "minggamevies[.]com", "89[.]233[.]109[.]69", "108[.]160[.]130[.]45", "95[.]85[.]91[.]15", "168[.]100[.]8[.]103", "45[.]77[.]183[.]161", "207[.]148[.]103[.]42", "103[.]143[.]208[.]29", "146[.]70[.]79[.]68", "91[.]245[.]255[.]79", "www[.]morrowadded[.]com", "2001:19f0:7001:2ae2:5400:4ff:fe0a:5566"]

DONGNAI_GROUPS = [(1, 4, "Nhóm APT Moonstone Sleet"), (5, 26, "Nhóm APT Black Basta"), (27, 42, "Mã độc Trojan MoonPeak"),
                  (43, 51, "Nhóm APT41; mã độc CobaltStrike"), (52, 66, "Nhóm APT MirrorFace"),
                  (67, 73, "Nhóm APT MirrorFace")]


def cell(row, col, text, rowSpan=1, colSpan=1, header=False):
    return {"row": row, "col": col, "rowSpan": rowSpan, "colSpan": colSpan, "text": text, "isHeader": header}


def goldTables() -> list[dict]:
    owasp = [cell(0, 0, "RISK", 2, 1, True), cell(0, 1, "Threat Agents", 2, 1, True), cell(0, 2, "Attack Vectors", header=True),
             cell(0, 3, "Security Weakness", 1, 2, True), cell(0, 5, "Impacts", 1, 2, True), cell(0, 7, "Score", 2, 1, True)]
    owasp += [cell(1, k, t, header=True) for k, t in
              [(2, "Exploitability"), (3, "Prevalence"), (4, "Detectability"), (5, "Technical"), (6, "Business")]]
    for i, (name, ex, pr, de, te, sc) in enumerate(OWASP_ROWS, 2):
        owasp += [cell(i, k, v) for k, v in enumerate([name, "App Specific", ex, pr, de, te, "App Specific", sc])]
    tt12 = [cell(0, k, t, header=True) for k, t in enumerate(["STT", "Yêu cầu", "TCVN 11930:2017"])]
    for i, (no, req, ref) in enumerate(TT12_ROWS, 1):
        tt12 += [cell(i, 0, no), cell(i, 1, req, 1, 2)] if ref is None else [cell(i, 0, no), cell(i, 1, req), cell(i, 2, ref)]
    dn = [cell(0, k, t, header=True) for k, t in enumerate(["STT", "Indicators of compromise", "Ghi chú"])]
    for i, v in enumerate(DONGNAI_IOC, 1):
        dn += [cell(i, 0, str(i)), cell(i, 1, v)]
    dn += [cell(a, 2, label, b - a + 1, 1) for a, b, label in DONGNAI_GROUPS]
    return [
        {"tableId": "OWASP_2017#riskSummary", "file": "OWASP_Top10_2017.pdf", "caption": "Top 10 Risk Factor Summary",
         "nRows": 12, "nCols": 8, "nHeaderRows": 2, "pages": [23], "repeatHeader": False,
         "cases": ["realDocument", "mergedCells", "multiLevelHeader"], "cells": owasp},
        {"tableId": "TT12_2022#PL1-I", "file": "TT12_2022_BTTTT.pdf", "caption": "Phụ lục I. I. Yêu cầu quản lý",
         "nRows": 21, "nCols": 3, "nHeaderRows": 1, "pages": [13], "repeatHeader": False,
         "cases": ["realDocument", "mergedCells", "groupRows"], "cells": tt12},
        {"tableId": "DongNai_08_2024#PL3", "file": "DongNai_SCT_BC08_2024.pdf",
         "caption": "Phụ lục III. Thống kê các thông tin chỉ báo (Indicators of compromise)", "nRows": 74, "nCols": 3,
         "nHeaderRows": 1, "pages": [15, 16, 17, 18], "repeatHeader": False,
         "cases": ["realDocument", "mergedCells", "multiPage", "ioc", "defangedUrl", "hash"], "cells": dn},
    ]


def goldCharts() -> list[dict]:
    e = "ENISA_ThreatLandscape_2024_tr1-60.pdf"
    months = ["2023/07", "2023/08", "2023/09", "2023/10", "2023/11", "2023/12", "2024/01", "2024/02", "2024/03",
              "2024/04", "2024/05", "2024/06"]
    return [
        {"chartId": "ENISA_2024#fig27", "file": e, "page": 51, "caption": "Figure 27: Five Most active Ransomware groups on "
         "the EU Landscape", "title": None, "chartType": "bar", "branch": "raster", "hasDataLabels": True, "unit": "%",
         "embed": "image", "categories": ["LockBit3", "8base", "CL0P", "ransomhub", "cactus"],
         "series": [{"name": "Incident", "values": [46.24, 20.19, 12.91, 11.27, 9.39]}]},
        {"chartId": "ENISA_2024#fig32", "file": e, "page": 59, "caption": "Figure 32: Most active 10 malware strains",
         "title": None, "chartType": "pie", "branch": "raster", "hasDataLabels": True, "unit": "%", "embed": "image",
         "categories": ["Agent Tesla", "Formbook", "Vidar", "Lumma", "RedLine", "Remcos RAT", "capraRAT", "DArkGate",
                        "GuLoader", "Metaencryptor", "Qakbot"],
         "series": [{"name": "Malware", "values": [21.74, 13.04, 10.87, 9.78, 9.78, 7.61, 5.43, 5.43, 5.43, 5.43, 5.43]}]},
        {"chartId": "ENISA_2024#fig30", "file": e, "page": 57, "caption": "Figure 30: Time series of major incidents "
         "observed by ENISA (July 2023-June 2024)", "title": None, "chartType": "line", "branch": "raster",
         "hasDataLabels": False, "unit": None, "embed": "image", "categories": months,
         "series": [{"name": "MALWARE", "values": [25, 16, 42, 33, 25, 15, 25, 27, 7, 36, 18, 39]}]},
        {"chartId": "BoTNMT_2024#gci", "file": "ATTT_BoTNMT_2024.pdf", "page": 3,
         "caption": "Kết quả xếp hạng trong tương lai, được hình thành từ hành động hiện tại", "title": "Chỉ số an toàn "
         "thông tin mạng toàn cầu GCI 2024", "chartType": "line", "branch": "vector", "hasDataLabels": True, "unit": None,
         "embed": "native", "categories": ["2017", "2018", "2020", "2024"],
         "series": [{"name": "Xếp hạng Việt Nam", "values": [100, 50, 25, 17]}]},
    ]


def newQuestions(v1: dict) -> list[dict]:
    qs: list[dict] = []

    def q(skill, kind, question, file, must, pages=None, anchor=None, **extra):
        qs.append({"skill": skill, "type": kind, "question": question, "file": file, "mustContain": must,
                   "pages": pages, "anchor": anchor, **extra})

    def src(i):
        g = v1[i]
        return {"file": g["file"], "pages": g.get("pages") or ([g["page"]] if g.get("page") else [])}

    e = "ENISA_ThreatLandscape_2024_tr1-60.pdf"
    q("chartCompare", "chart", "Theo ENISA Threat Landscape 2024, nhóm ransomware nào hoạt động mạnh nhất trên EU và chiếm "
      "bao nhiêu phần trăm số sự cố?", e, [["LockBit3", "LockBit 3"], ["46.24", "46,24"]], [51], case="realChart")
    q("chartRead", "chart", "Theo ENISA Threat Landscape 2024, Agent Tesla chiếm bao nhiêu phần trăm trong 10 chủng mã độc "
      "hoạt động mạnh nhất?", e, [["21.74", "21,74"]], [59], case="realChart")
    q("chartCompare", "chart", "Theo biểu đồ chuỗi thời gian sự cố lớn liên quan tới mã độc của ENISA (7/2023–6/2024), "
      "tháng nào có ít sự cố nhất?", e, [["2024/03", "3/2024", "tháng 3 năm 2024", "03/2024"]], [57],
      case="realChartNoLabels")
    q("chartRead", "chart", "Năm 2018 Việt Nam xếp hạng bao nhiêu trong Chỉ số an toàn thông tin mạng toàn cầu GCI?",
      "ATTT_BoTNMT_2024.pdf", [["50"]], [3], case="realChart")
    q("tableLookup", "table", "Theo bảng tóm tắt yếu tố rủi ro của OWASP Top 10 2017, rủi ro A8 Insecure Deserialization "
      "có mức Exploitability nào và điểm tổng bao nhiêu?", "OWASP_Top10_2017.pdf",
      [["DIFFICULT"], ["5.0", "5,0"]], [23], case="realTable")
    q("tableCalc", "table", "Trong bảng tóm tắt yếu tố rủi ro của OWASP Top 10 2017, rủi ro nào có điểm thấp nhất và là "
      "bao nhiêu?", "OWASP_Top10_2017.pdf", [["A10", "Insufficient Logging"], ["4.0", "4,0"]], [23], case="realTable")
    q("tableLookup", "table", "Theo Phụ lục I Thông tư 12/2022/TT-BTTTT, yêu cầu bảo đảm nguồn nhân lực đối với hệ thống "
      "cấp độ 1 tương ứng mục nào của TCVN 11930:2017?", "TT12_2022_BTTTT.pdf", [["5.1.3"]], [13], case="realTable")
    dn = "DongNai_SCT_BC08_2024.pdf"
    q("tableMultiPage", "table", "Theo Phụ lục III báo cáo tháng 8/2024 của Đồng Nai, địa chỉ IP 45.155.249[.]97 thuộc "
      "nhóm nào?", dn, [["Black Basta"]], [15], case="realTable")
    q("tableMultiPage", "table", "Theo Phụ lục III báo cáo tháng 8/2024 của Đồng Nai, tên miền pumaria[.]store gắn với mã "
      "độc nào?", dn, [["MoonPeak"]], [16], case="realTable")
    q("tableMultiPage", "table", "Theo Phụ lục III báo cáo tháng 8/2024 của Đồng Nai, chỉ dấu số 60 có giá trị gì và thuộc "
      "nhóm nào?", dn, [["91[.]245[.]255[.]30", "91.245.255.30"], ["MirrorFace"]], [18, 17], case="realTable")
    q("entityExact", "table", "Theo Phụ lục III báo cáo tháng 8/2024 của Đồng Nai, tên miền msn-microsoft[.]org liên quan "
      "tới nhóm nào?", dn, [["APT41"]], [17], case="realTable", entityKind="domain")

    q("textFact", "text", "Theo phụ lục mô hình tham chiếu an toàn thông tin mạng của Cam Thanh, SRM là viết tắt của cụm từ "
      "tiếng Anh nào?", "CamThanh_VEGAF_PhuLuc_VSRM.docx", [["Security Reference Model"]], [], case="docxNoRender")
    q("textFact", "text", "Mô hình tham chiếu an toàn thông tin mạng SRM gồm những thành phần nào?",
      "CamThanh_VEGAF_PhuLuc_VSRM.docx", [["Mục tiêu"], ["Rủi ro"], ["Kiểm soát"]], [], case="docxNoRender")
    q("textFact", "text", "Theo tham luận của An Giang, bao nhiêu phần trăm cơ quan, doanh nghiệp cho biết đã từng bị tấn "
      "công mạng ít nhất 1 lần trong năm qua?", "AnGiang_ThamLuan_ATTT_2024.docx", [["46,15", "46.15"]], anchor="46,15%")
    q("textFact", "text", "Theo tài liệu giới thiệu Luật An ninh mạng của Đắk Lắk, luật có bao nhiêu chương và bao nhiêu "
      "điều?", "DakLak_DeCuong_LuatANM.docx", [["7"], ["43"]], anchor="7 chương, 43 điều")
    q("textFact", "text", "Theo KPMG, bên kiểm soát và xử lý dữ liệu phải thông báo cho Bộ Công an về hành vi vi phạm dữ "
      "liệu cá nhân trong vòng bao lâu?", "KPMG_PDPD_vi.pdf", [["72 giờ", "72 hours"]], anchor="72 giờ")
    q("textFact", "text", "Theo RFC 3227, không được làm gì với hệ thống cho tới khi hoàn tất thu thập chứng cứ?",
      "RFC3227_EvidenceCollection.txt", [["shutdown", "tắt máy", "shut down"]], [])
    q("textFact", "text", "RFC 2350 thuộc loại tài liệu (Category) nào?", "RFC2350_CSIRT.txt",
      [["Best Current Practice"]], [])

    md = [
        (("Theo báo cáo NCSC tháng 3/2024 và báo cáo tháng 8/2024 của Sở Công Thương Đồng Nai, số website giả mạo được ghi "
         "nhận lần lượt là bao nhiêu?"), ["a001", "a006"], [["124.579", "124579"], ["55"]]),
        ("Luật An ninh mạng được Quốc hội thông qua ngày nào và có hiệu lực thi hành từ ngày nào?", ["a029", "a030"],
         [["12/6/2018", "12 tháng 6 năm 2018"], ["01/01/2019", "1/1/2019", "01 tháng 01 năm 2019", "1 tháng 1 năm 2019"]]),
        (("Kế hoạch ứng phó sự cố ATTT tỉnh Khánh Hòa năm 2026 và kế hoạch năm 2025 của Sở Công Thương Khánh Hòa lần lượt "
         "gắn với văn bản số nào?"), ["a039", "a041"], [["3095"], ["5479"]]),
        (("Theo tài liệu của CyStack và Tech for Good, Nghị định 13/2023/NĐ-CP gồm bao nhiêu điều và quy định bao nhiêu quyền "
         "của chủ thể dữ liệu?"), ["a027", "a052"], [["44"], ["11"]]),
        ("Điểm CVSS của CVE-2024-1709 và CVE-2025-21298 lần lượt là bao nhiêu?", ["a003", "a025"],
         [["10.0", "10,0", "10"], ["9.8", "9,8"]]),
        ("CVE-2024-6387 và CVE-2024-20767 lần lượt ảnh hưởng tới phần mềm nào?", ["a008", "a026"],
         [["OpenSSH"], ["ColdFusion"]]),
        (("Tỷ lệ phê duyệt hồ sơ đề xuất cấp độ của các hệ thống thông tin Bộ Tài nguyên và Môi trường và của các địa phương "
         "(theo tài liệu giới thiệu Thông tư 12/2022) lần lượt là bao nhiêu?"), ["a016", "a018"],
         [["39"], ["65,7", "65.7"]]),
        ("Theo RFC 9116, tệp security.txt đặt ở đường dẫn nào, và RFC 2350 được công bố năm nào?", ["a062", "a065"],
         [["/.well-known/security.txt", ".well-known"], ["1998"]]),
        ("Theo kế hoạch của Bộ GD&ĐT và tham luận của An Giang, diễn tập ứng cứu sự cố cần tổ chức với tần suất nào?",
         ["a020", "a054"], [["1 năm", "một năm", "hằng năm", "hàng năm"], ["01 lần", "1 lần", "một lần"]]),
        ("Ai ký kế hoạch ứng phó sự cố năm 2025 của Sở Công Thương Khánh Hòa, và Quyết định 742/QĐ-BTTTT do ai ký?",
         ["a042", "a046"], [["Huỳnh Tấn Hải"], ["Nguyễn Huy Dũng"]]),
    ]
    for question, ids, must in md:
        srcs = [src(i) for i in ids]
        q("multiDoc", "text", question, srcs[0]["file"], must, srcs[0]["pages"], sources=srcs)

    conv = [
        ("a003", "CVE-2024-1709 có điểm CVSS 10.0 và ảnh hưởng ConnectWise ScreenConnect.",
         "Còn CVE-2024-27198 trong cùng báo cáo đó ảnh hưởng sản phẩm nào?", "a004"),
        ("a041", "Kế hoạch năm 2025 của Sở Công Thương Khánh Hòa triển khai Kế hoạch số 5479 của UBND tỉnh.",
         "Ai ký kế hoạch đó?", "a042"),
        ("a005", "Đến tháng 8/2024 có 87 đơn vị kết nối chia sẻ dữ liệu giám sát với NCSC.",
         "Trong tháng đó, NCSC phát hiện bao nhiêu website giả mạo thương hiệu nhằm lừa đảo?", "a006"),
        ("a062", "Tệp security.txt phải đặt tại đường dẫn /.well-known/security.txt.",
         "Ngoài Contact thì trường bắt buộc còn lại trong tệp đó là gì?", "a063"),
        ("a022", "Đội ứng cứu sự cố an toàn thông tin mạng ngành BHXH được thành lập theo Quyết định số 987.",
         "Ai là Thường trực Ban Chỉ đạo ứng cứu khẩn cấp sự cố của ngành đó?", "a023"),
        ("a060", "Trong OWASP Top 10 năm 2017, rủi ro A4 là XML External Entities (XXE).",
         "Còn rủi ro đứng đầu danh sách đó là gì?", "a061"),
    ]
    for hid, hans, follow, gid in conv:
        g = v1[gid]
        s = src(gid)
        q("conversation", g["type"], follow, s["file"], g["mustContain"], s["pages"],
          history=[{"question": v1[hid]["question"], "answer": hans}])

    for text in [
        "Trong tháng 4/2024, NCSC ghi nhận bao nhiêu địa chỉ website giả mạo cơ quan, tổ chức?",
        "Đến tháng 9/2024 có bao nhiêu đơn vị kết nối chia sẻ dữ liệu giám sát với NCSC?",
        "Tháng 02/2022, hệ thống giám sát ngành BHXH ghi nhận bao nhiêu IP của các đơn vị kết nối tới máy chủ CnC?",
        "Theo OWASP Top 10 năm 2021, rủi ro xếp hạng A04 là gì?",
        "Thông tư 12/2022/TT-BTTTT hết hiệu lực từ ngày nào?",
        "Theo RFC 9116, tệp security.txt được phép có dung lượng tối đa bao nhiêu kilobyte?",
        "Kế hoạch ứng phó sự cố ATTT tỉnh Khánh Hòa năm 2027 được ban hành theo văn bản số nào?",
        ("Tháng 3/2025, hệ thống giám sát kỹ thuật của NCSC ghi nhận bao nhiêu điểm yếu, lỗ hổng tại các hệ thống của cơ "
        "quan nhà nước?"),
        "Theo phụ lục 1, BHXH tỉnh Lạng Sơn có bao nhiêu lượt kết nối tới máy chủ CnC trong tháng 02/2022?",
        "Kế hoạch an ninh mạng năm 2025 của Bộ GD&ĐT bố trí tổng kinh phí bao nhiêu tỷ đồng?",
        "Kế hoạch ứng phó sự cố ATTT mạng năm 2026 của xã Thạch Quảng được ban hành ngày nào?",
        "Theo NIST SP 800-61 Revision 3, thời hạn tối đa để báo cáo sự cố cho cơ quan quản lý Việt Nam là bao nhiêu giờ?",
    ]:
        q("unanswerable", "none", text, None, [], case="nearMiss")
    return qs


def extendAlpha(corpusDir: Path) -> dict:
    v1 = {g["id"]: g for g in json.loads((corpusDir / "questionsV1.json").read_text(encoding="utf-8"))}
    pages = PageFinder(corpusDir / "docs")
    start = max(int(k[1:]) for k in v1) + 1
    out = []
    for i, q in enumerate(newQuestions(v1)):
        g = {"id": f"a{start + i:03d}", "type": q["type"], "skill": q["skill"], "question": q["question"],
             "file": q["file"], "page": None, "mustContain": q["mustContain"], "split": "v2"}
        if q["pages"]:
            g["pages"], g["page"] = list(q["pages"]), q["pages"][0]
        elif q["anchor"]:
            g["page"] = pages.find(q["file"], q["anchor"])
            g["pages"] = [g["page"]]
        elif q["file"]:
            g["pages"] = []
        if q["pages"] == [] and q["file"]:
            g["pages"], g["page"] = [], None
        for k in ("sources", "history", "case", "entityKind"):
            if k in q:
                g[k] = q[k]
        out.append(g)
    gold = corpusDir / "gold"
    for fname, items, key in [("tables.json", goldTables(), "tableId"), ("charts.json", goldCharts(), "chartId")]:
        old = json.loads((gold / fname).read_text(encoding="utf-8"))
        ids = {x[key] for x in items}
        (gold / fname).write_text(json.dumps([x for x in old if x[key] not in ids] + items, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    v2 = list(v1.values()) + out
    (corpusDir / "questionsV2.json").write_text(json.dumps(v2, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"newQuestions": len(out), "questionsV2": len(v2), "goldTables": 5 + 3, "goldCharts": 4 + 4}

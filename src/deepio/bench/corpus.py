from __future__ import annotations

import csv
import json
import random
import shutil
import subprocess
import tempfile
from itertools import pairwise
from pathlib import Path

import pymupdf
from matplotlib.patches import Rectangle

from ..ingest.layout.docxRender import sofficeBin
from .docBuild import DocBuilder, vn

INCIDENTS = ["Mã độc", "Lừa đảo phishing", "Dò quét cổng", "Tấn công DDoS", "Truy cập trái phép",
             "Khai thác lỗ hổng web", "Rò rỉ dữ liệu"]
SYSTEMS = ["Cổng thanh toán", "Máy chủ email", "VPN SSL", "Hệ thống HR", "Web nội bộ", "Máy chủ AD", "CRM", "ERP",
           "Kho dữ liệu", "Cổng API", "Ứng dụng di động", "Hệ thống kế toán"]
STATUS = ["Đã vá", "Đang xử lý", "Chờ bản vá", "Chấp nhận rủi ro"]
PEOPLE = ["Lê Thu Hà", "Phạm Quốc Bảo", "Nguyễn Hoàng Long", "Đỗ Thanh Tâm", "Vũ Minh Anh", "Trần Minh Khoa",
          "Hoàng Gia Huy", "Bùi Ngọc Lan", "Đặng Quang Vinh", "Ngô Thảo My", "Phan Đức Trí", "Lý Hải Yến"]
SOURCES = ["SIEM", "EDR", "Người dùng báo cáo", "Đối tác", "Tường lửa"]
ALERT_SOURCES = ["Firewall", "Proxy web", "EDR", "Active Directory", "Email gateway", "WAF"]
MONTH_NAMES = {i: f"Tháng {i}" for i in range(1, 13)}
DEV_SPLIT = {"text": 9, "table": 15, "chart": 12, "none": 4}


class Corpus:
    def __init__(self, outDir: Path, seed: int = 20261118):
        self.outDir = outDir
        self.docsDir = outDir / "docs"
        self.rnd = random.Random(seed)
        self.manifest: list[dict] = []
        self.tables: list[dict] = []
        self.charts: list[dict] = []
        self.figures: list[dict] = []
        self.questions: list[dict] = []

    def ask(self, kind: str, question: str, fileName: str | None, anchor: str | None, must: list[list[str]],
            extra: bool = False):
        self.questions.append({"type": kind, "question": question, "file": fileName, "anchor": anchor,
                               "mustContain": must, "extra": extra})

    def finish(self, b: DocBuilder, fmt: str, cases: list[str]) -> str:
        path = b.save(self.docsDir, fmt)
        for i, t in enumerate(b.tables, 1):
            self.tables.append({"tableId": f"{b.fileStem}#t{i}", "file": path.name, **t})
        for i, c in enumerate(b.charts, 1):
            branch = "chartXml" if (c["embed"] == "native" and fmt == "docx") else (
                "vector" if c["embed"] == "native" else "raster")
            self.charts.append({"chartId": f"{b.fileStem}#c{i}", "file": path.name, "branch": branch, **c})
        for i, f in enumerate(b.figures, 1):
            self.figures.append({"figureId": f"{b.fileStem}#f{i}", "file": path.name, **f})
        self.manifest.append({"fileName": path.name, "format": fmt.upper(), "docType": b.docType,
                              "title": b.title, "cases": "; ".join(cases)})
        return path.name

    def incidentMonthly(self, month: int, fmt: str, embed: str, labels: bool):
        rnd = self.rnd
        stem = f"BaoCao_SuCo_T{month:02d}_2026"
        b = DocBuilder(stem, f"BÁO CÁO SỰ CỐ AN NINH MẠNG THÁNG {month}/2026", "incidentReport")
        types = rnd.sample(INCIDENTS, 5)
        levels = ["Cao", "Trung bình", "Thấp"]
        data = {t: [(d := rnd.randint(2, 30), max(0, d - rnd.randint(0, 3))) for _ in levels] for t in types}
        alerts = rnd.randint(900, 2400)
        confirmed = sum(d for v in data.values() for d, _ in v)
        fp = round(100 * (1 - confirmed / alerts), 1)
        mttr = rnd.randint(25, 70)
        b.heading("1. Tổng quan")
        overview = (f"Trong tháng {month}/2026, Trung tâm giám sát an ninh ghi nhận {vn(alerts)} cảnh báo, trong đó "
                    f"{confirmed} cảnh báo được xác nhận là sự cố. Tỷ lệ cảnh báo giả là {vn(fp, 1)}%.")
        b.para(overview)
        b.para(f"Thời gian xử lý trung bình một sự cố trong tháng là {mttr} phút.")
        b.heading("2. Thống kê sự cố theo loại và mức độ")
        grid = [["Loại sự cố", "Mức Cao", None, "Mức Trung bình", None, "Mức Thấp", None, "Tổng phát hiện"],
                [None, "Phát hiện", "Đã xử lý", "Phát hiện", "Đã xử lý", "Phát hiện", "Đã xử lý", None]]
        for t in types:
            grid.append([t] + [str(x) for pair in data[t] for x in pair] + [str(sum(d for d, _ in data[t]))])
        tot = [sum(data[t][li][k] for t in types) for li in range(3) for k in range(2)]
        grid.append(["Tổng"] + [str(x) for x in tot] + [str(sum(tot[0::2]))])
        cap = f"Bảng 1. Số vụ phát hiện và đã xử lý theo loại sự cố và mức độ, tháng {month}/2026."
        b.table(cap, grid, merges=[(0, 0, 1, 0), (0, 1, 0, 2), (0, 3, 0, 4), (0, 5, 0, 6), (0, 7, 1, 7)],
                headerRows=2, widths=[3.6, 1.6, 1.6, 1.6, 1.6, 1.6, 1.6, 2.0],
                cases=["mergedCells", "multiLevelHeader", "totalRow"])
        b.para("Các vụ chưa xử lý xong được chuyển sang theo dõi ở tháng kế tiếp.")
        b.pageBreak()
        b.heading("3. Biểu đồ")
        totals = [sum(d for d, _ in data[t]) for t in types]
        add = b.nativeChart if embed == "native" else b.imageChart
        add(f"Hình 1. Số vụ phát hiện theo loại sự cố, tháng {month}/2026.", "bar", types, [("Số vụ", totals)],
            "Số vụ phát hiện theo loại sự cố", labels=labels)
        pct = self._pct(3)
        add(f"Hình 2. Tỷ lệ sự cố theo nguồn phát hiện, tháng {month}/2026.", "pie", SOURCES[:4],
            [("Tỷ lệ", pct)], "Tỷ lệ sự cố theo nguồn phát hiện (%)", labels=True, unit="%")
        name = self.finish(b, fmt, ["bảng tiêu đề hai tầng có ô gộp", "hàng tổng",
                                    (f"biểu đồ cột {'Word gốc' if embed == 'native' else 'ảnh'}"
                                    f"{' có nhãn' if labels else ' không nhãn'}"), "biểu đồ tròn"])
        top = types[totals.index(max(totals))]
        t0 = types[0]
        self.ask("text", f"Tháng {month}/2026 trung tâm giám sát ghi nhận bao nhiêu cảnh báo?", name, overview[:60],
                 [[vn(alerts), str(alerts)]])
        self.ask("table", f"Trong tháng {month}/2026 có bao nhiêu vụ {t0.lower()} mức Cao được phát hiện?", name, cap[:40],
                 [[str(data[t0][0][0])]])
        if labels:
            self.ask("chart", f"Theo biểu đồ tháng {month}/2026, loại sự cố nào được phát hiện nhiều nhất?", name,
                     "Hình 1.", [[top]])
        self.ask("chart", f"Tháng {month}/2026, SIEM phát hiện bao nhiêu phần trăm số sự cố?", name, "Hình 2.",
                 [[vn(pct[0], 0), str(pct[0])]])

    def _pct(self, n: int) -> list[float]:
        cuts = sorted(self.rnd.sample(range(5, 95), n))
        parts = [b - a for a, b in zip([0] + cuts, cuts + [100])]
        return [float(p) for p in sorted(parts, reverse=True)]

    def vulnList(self, month: int, fmt: str, nRows: int, repeat: bool):
        rnd = self.rnd
        stem = f"DanhMuc_LoHong_T{month:02d}_2026"
        b = DocBuilder(stem, f"DANH MỤC LỖ HỔNG CẦN XỬ LÝ THÁNG {month}/2026", "periodicReport")
        b.para(f"Danh mục tổng hợp lỗ hổng phát hiện qua đợt quét định kỳ tháng {month}/2026 trên các hệ thống "
               "đang vận hành. Mã CVE là giả lập, không ứng với lỗ hổng thật.")
        cves = []
        for i in range(1, nRows + 1):
            score = round(rnd.uniform(4.0, 9.9), 1)
            level = "Nghiêm trọng" if score >= 9 else "Cao" if score >= 7 else "Trung bình"
            cves.append({"id": f"CVE-2026-{month * 1000 + 100 + i:05d}", "sys": rnd.choice(SYSTEMS), "cvss": score,
                         "level": level, "status": rnd.choice(STATUS),
                         "due": f"{rnd.randint(1, 28):02d}/{min(12, month + rnd.randint(1, 2))}/2026"})
        b.heading("1. Tóm tắt theo mức độ")
        byLevel = {lv: sum(1 for c in cves if c["level"] == lv) for lv in ("Nghiêm trọng", "Cao", "Trung bình")}
        patched = {lv: sum(1 for c in cves if c["level"] == lv and c["status"] == "Đã vá") for lv in byLevel}
        grid = [["Mức độ", "Số lỗ hổng", "Đã vá", "Tỷ lệ đã vá (%)"]]
        for lv, n in byLevel.items():
            grid.append([lv, str(n), str(patched[lv]), vn(100 * patched[lv] / n, 1) if n else "0"])
        grid.append(["Tổng", str(nRows), str(sum(patched.values())), vn(100 * sum(patched.values()) / nRows, 1)])
        cap1 = f"Bảng 1. Số lỗ hổng theo mức độ, tháng {month}/2026."
        b.table(cap1, grid, widths=[4, 3, 3, 4], cases=["totalRow", "vnDecimal"])
        b.heading("2. Danh sách chi tiết")
        grid = [["STT", "Mã CVE", "Hệ thống", "CVSS", "Mức độ", "Trạng thái", "Hạn xử lý"]]
        for i, c in enumerate(cves, 1):
            grid.append([str(i), c["id"], c["sys"], vn(c["cvss"], 1), c["level"], c["status"], c["due"]])
        cap2 = f"Bảng 2. Danh sách lỗ hổng phát hiện tháng {month}/2026."
        b.table(cap2, grid, widths=[1.0, 3.4, 3.2, 1.3, 2.5, 2.8, 2.2], repeatHeader=repeat,
                cases=["multiPage", "repeatedHeader" if repeat else "noRepeatedHeader", "cve", "vnDecimal"])
        b.para("Ghi chú: lỗ hổng mức Nghiêm trọng phải được vá trong 7 ngày kể từ khi phát hiện.", anchor="note")
        name = self.finish(b, fmt, [f"bảng {nRows} dòng trải nhiều trang",
                                    "lặp hàng tiêu đề" if repeat else "không lặp hàng tiêu đề", "mã CVE",
                                    "số thập phân kiểu Việt Nam"])
        pick = cves[rnd.randint(nRows // 2, nRows - 1)]
        pick2 = cves[rnd.randint(1, nRows // 3)]
        self.ask("table", f"{pick['id']} ảnh hưởng hệ thống nào và có điểm CVSS bao nhiêu?", name, pick["id"],
                 [[pick["sys"]], [vn(pick["cvss"], 1), f"{pick['cvss']:.1f}"]])
        self.ask("table", f"Hạn xử lý của {pick2['id']} là ngày nào?", name, pick2["id"], [[pick2["due"]]])
        self.ask("table", f"Tháng {month}/2026 có bao nhiêu lỗ hổng mức Nghiêm trọng?", name, cap1[:30],
                 [[str(byLevel["Nghiêm trọng"])]])

    def alertQuarter(self, q: int, year: int, fmt: str, embed: str, labels: bool):
        rnd = self.rnd
        stem = f"ThongKe_CanhBao_Q{q}_{year}"
        b = DocBuilder(stem, f"THỐNG KÊ CẢNH BÁO SIEM QUÝ {q}/{year}", "alertStats")
        months = [MONTH_NAMES[3 * (q - 1) + i] for i in (1, 2, 3)]
        srcs = rnd.sample(ALERT_SOURCES, 5)
        data = {}
        for s in srcs:
            row = []
            for _ in months:
                tot = rnd.randint(800, 18000)
                row.append((tot, int(tot * rnd.uniform(0.02, 0.18))))
            data[s] = row
        b.heading("1. Khối lượng cảnh báo theo nguồn")
        b.para(f"Bảng dưới đây thống kê số cảnh báo do SIEM sinh ra và số cảnh báo được chuyên viên xác nhận trong "
               f"quý {q}/{year}.")
        grid = [["Nguồn", f"Quý {q}/{year}", None, None, None, None, None, "Tỷ lệ xác nhận (%)"],
                [None, months[0], None, months[1], None, months[2], None, None],
                [None, "Tổng", "Xác nhận", "Tổng", "Xác nhận", "Tổng", "Xác nhận", None]]
        rates = {}
        for s in srcs:
            tot = sum(a for a, _ in data[s])
            conf = sum(c for _, c in data[s])
            rates[s] = round(100 * conf / tot, 1)
            grid.append([s] + [vn(x) for pair in data[s] for x in pair] + [vn(rates[s], 1)])
        sums = [sum(data[s][m][k] for s in srcs) for m in range(3) for k in range(2)]
        grid.append(["Tổng"] + [vn(x) for x in sums] + [vn(100 * sum(sums[1::2]) / sum(sums[0::2]), 1)])
        cap = f"Bảng 1. Số cảnh báo theo nguồn và tháng, quý {q}/{year}."
        b.table(cap, grid, merges=[(0, 0, 2, 0), (0, 1, 0, 6), (1, 1, 1, 2), (1, 3, 1, 4), (1, 5, 1, 6), (0, 7, 2, 7)],
                headerRows=3, widths=[3.0, 1.75, 1.75, 1.75, 1.75, 1.75, 1.75, 2.4], fontSize=9.5,
                cases=["mergedCells", "multiLevelHeader3", "totalRow", "thousandSep", "vnDecimal"])
        b.pageBreak()
        b.heading("2. Phân bố theo mức độ và tỷ lệ cảnh báo giả")
        sev = {lv: [rnd.randint(40, 400) for _ in months] for lv in ("Cao", "Trung bình", "Thấp")}
        add = b.nativeChart if embed == "native" else b.imageChart
        add(f"Hình 1. Cảnh báo xác nhận theo mức độ, quý {q}/{year}.", "stackedBar", months,
            list(sev.items()), "Cảnh báo xác nhận theo mức độ", labels=labels)
        fpr = [round(rnd.uniform(60, 90), 1) for _ in months]
        add(f"Hình 2. Tỷ lệ cảnh báo giả theo tháng, quý {q}/{year}.", "line", months, [("Tỷ lệ cảnh báo giả", fpr)],
            "Tỷ lệ cảnh báo giả (%)", labels=labels, unit="%")
        name = self.finish(b, fmt, ["bảng tiêu đề ba tầng có ô gộp", "hàng tổng", "dấu phân cách hàng nghìn",
                                    (f"biểu đồ cột chồng và đường {'Word gốc' if embed == 'native' else 'ảnh'}"
                                    f"{' có nhãn' if labels else ' không nhãn'}")])
        s0 = srcs[1]
        self.ask("table", f"{months[1]} quý {q}/{year}, nguồn {s0} sinh ra tổng cộng bao nhiêu cảnh báo?", name, cap[:30],
                 [[vn(data[s0][1][0]), str(data[s0][1][0])]])
        self.ask("table", f"Tỷ lệ xác nhận cảnh báo của nguồn {srcs[0]} trong quý {q}/{year} là bao nhiêu?", name,
                 cap[:30], [[vn(rates[srcs[0]], 1), f"{rates[srcs[0]]:.1f}"]])
        if labels:
            self.ask("chart", f"{months[0]} quý {q}/{year} có bao nhiêu cảnh báo mức Cao được xác nhận?", name, "Hình 1.",
                     [[str(sev['Cao'][0])]])

    def kpiReport(self, idx: int, fmt: str, embed: str, labels: bool):
        rnd = self.rnd
        quarter = [(3, 2026), (2, 2026), (1, 2026)][idx]
        q, year = quarter
        stem = f"BaoCao_HieuQua_SOC_Q{q}_{year}"
        b = DocBuilder(stem, f"BÁO CÁO HIỆU QUẢ VẬN HÀNH SOC QUÝ {q}/{year}", "periodicReport")
        months = [MONTH_NAMES[3 * (q - 1) + i] for i in (1, 2, 3)]
        b.heading("1. Chỉ số vận hành")
        kpis = [("MTTD (phút)", 15), ("MTTR (phút)", 60), ("Tỷ lệ sự cố xử lý đúng hạn (%)", 95),
                ("Số ca vi phạm SLA", 5), ("Độ phủ giám sát (%)", 98)]
        grid = [["Chỉ số", "Mục tiêu"] + months + ["Đánh giá"]]
        vals = {}
        for k, target in kpis:
            if "%" in k:
                v = [round(rnd.uniform(target - 6, 100), 1) for _ in months]
                cells = [vn(x, 1) for x in v]
            else:
                v = [rnd.randint(max(1, target // 2), target * 2) for _ in months]
                cells = [str(x) for x in v]
            vals[k] = v
            good = (v[-1] >= target) if "%" in k else (v[-1] <= target)
            grid.append([k, vn(target)] + cells + ["Đạt" if good else "Chưa đạt"])
        cap1 = f"Bảng 1. Chỉ số vận hành theo tháng, quý {q}/{year}."
        b.table(cap1, grid, widths=[5.0, 2.0, 2.0, 2.0, 2.0, 2.4], cases=["vnDecimal"])
        b.para(f"MTTR tháng cuối quý là {vals['MTTR (phút)'][-1]} phút.", anchor="mttr")
        add = b.nativeChart if embed == "native" else b.imageChart
        add(f"Hình 1. MTTD và MTTR theo tháng, quý {q}/{year}.", "line", months,
            [("MTTD", [float(x) for x in vals["MTTD (phút)"]]), ("MTTR", [float(x) for x in vals["MTTR (phút)"]])],
            "MTTD và MTTR (phút)", labels=labels, unit="phút")
        b.pageBreak()
        b.heading("2. Phân công trực ca")
        groups = ["Cấp 1", "Cấp 2", "Săn tìm", "Pháp chứng"]
        tickets = [rnd.randint(80, 900) for _ in groups]
        add(f"Hình 2. Số phiếu xử lý theo nhóm, quý {q}/{year}.", "bar", groups, [("Số phiếu", [float(t) for t in tickets])],
            "Số phiếu xử lý theo nhóm", labels=labels)
        grid = [["Ngày", "Ca", "Trưởng ca", "Số cảnh báo", "Số sự cố", "Ghi chú"]]
        shifts = []
        for d in range(1, 31):
            for ca in ("Ngày", "Đêm"):
                if len(shifts) >= 44:
                    break
                row = [f"{d:02d}/{3 * (q - 1) + 3:02d}/{year}", ca, rnd.choice(PEOPLE), vn(rnd.randint(300, 2600)),
                       str(rnd.randint(0, 9)), rnd.choice(["", "", "Bảo trì SIEM", "Diễn tập", "Mất kết nối EDR"])]
                shifts.append(row)
        grid += shifts
        cap2 = f"Bảng 2. Nhật ký trực ca {months[2].lower()}, quý {q}/{year}."
        b.table(cap2, grid, widths=[2.6, 1.4, 3.8, 2.2, 1.8, 3.6], repeatHeader=False, fontSize=10,
                cases=["multiPage", "noRepeatedHeader", "thousandSep"])
        name = self.finish(b, fmt, ["bảng 44 dòng trải trang không lặp tiêu đề",
                                    (f"biểu đồ đường và cột {'Word gốc' if embed == 'native' else 'ảnh'}"
                                    f"{' có nhãn' if labels else ' không nhãn'}")])
        pick = shifts[30]
        self.ask("table", f"Ai là trưởng ca {pick[1].lower()} ngày {pick[0]}?", name, pick[0], [[pick[2]]])
        self.ask("table", f"Độ phủ giám sát {months[1].lower()} quý {q}/{year} là bao nhiêu phần trăm?", name, cap1[:30],
                 [[vn(vals['Độ phủ giám sát (%)'][1], 1), f"{vals['Độ phủ giám sát (%)'][1]:.1f}"]])
        if labels:
            self.ask("chart", f"Nhóm nào xử lý nhiều phiếu nhất trong quý {q}/{year}?", name, "Hình 2.",
                     [[groups[tickets.index(max(tickets))]]])

    def playbook(self, topic: str, stem: str, fmt: str, steps: list[str]):
        rnd = self.rnd
        b = DocBuilder(stem, f"PLAYBOOK ỨNG CỨU: {topic.upper()}", "playbook")
        b.heading("1. Mục đích")
        b.para(f"Playbook hướng dẫn các bước ứng cứu khi phát hiện sự cố {topic.lower()} trên hệ thống do Trung tâm vận hành.")
        b.heading("2. Các bước xử lý")
        for s in steps:
            b.bullet(s)
        b.heading("3. Vai trò")
        ppl = rnd.sample(PEOPLE, 5)
        grid = [["Nhóm", "Vai trò", "Người phụ trách", "Liên hệ"],
                ["Phân tích cấp 1", "Tiếp nhận và phân loại", ppl[0], f"máy lẻ {rnd.randint(2100, 2199)}"],
                [None, "Thu thập chứng cứ ban đầu", ppl[1], f"máy lẻ {rnd.randint(2100, 2199)}"],
                ["Phân tích cấp 2", "Điều tra chuyên sâu", ppl[2], f"máy lẻ {rnd.randint(2200, 2299)}"],
                [None, "Loại bỏ và khôi phục", ppl[3], f"máy lẻ {rnd.randint(2200, 2299)}"],
                ["Quản lý sự cố", "Điều phối và báo cáo lãnh đạo", ppl[4], f"máy lẻ {rnd.randint(2300, 2399)}"]]
        grid[2][0] = "Phân tích cấp 1"
        grid[4][0] = "Phân tích cấp 2"
        cap1 = "Bảng 1. Vai trò và người phụ trách."
        b.table(cap1, grid, merges=[(1, 0, 2, 0), (3, 0, 4, 0)], widths=[3.4, 5.2, 3.8, 3.0],
                cases=["mergedCells", "rowGroup"])
        b.heading("4. Mức ưu tiên và thời hạn")
        sla = {"P1": (15, 30, 4), "P2": (30, 60, 8), "P3": (120, 240, 24), "P4": (480, 960, 72)}
        grid = [["Mức ưu tiên", "Thời gian phản hồi (phút)", None, "Thời gian khắc phục (giờ)"],
                [None, "Giờ hành chính", "Ngoài giờ", None]]
        jitter = rnd.choice([0, 5])
        for k, (a, c, d) in sla.items():
            grid.append([k, str(a + jitter), str(c + jitter), str(d)])
        cap2 = "Bảng 2. Thời hạn phản hồi và khắc phục theo mức ưu tiên."
        b.table(cap2, grid, merges=[(0, 0, 1, 0), (0, 1, 0, 2), (0, 3, 1, 3)], headerRows=2, widths=[3.0, 4.0, 3.5, 4.5],
                cases=["mergedCells", "multiLevelHeader"])
        name = self.finish(b, fmt, ["bảng ô gộp theo nhóm", "bảng tiêu đề hai tầng", "danh sách bước"])
        self.ask("table", f"Trong playbook {topic.lower()}, ai phụ trách điều tra chuyên sâu?", name, cap1[:20], [[ppl[2]]])
        self.ask("table", f"Theo playbook {topic.lower()}, sự cố mức P2 ngoài giờ phải phản hồi trong bao nhiêu phút?",
                 name, cap2[:20], [[str(60 + jitter)]])
        self.ask("text", f"Bước đầu tiên khi xử lý sự cố {topic.lower()} là gì?", name, steps[0][:30],
                 [[" ".join(steps[0].split()[2:4])]])

    def threatIntel(self, idx: int, fmt: str, embed: str):
        rnd = self.rnd
        stem = f"BanTin_TinhBao_DeDoa_So{idx + 1:02d}_2026"
        b = DocBuilder(stem, f"BẢN TIN TÌNH BÁO MỐI ĐE DOẠ SỐ {idx + 1}/2026", "threatIntel")
        actor = ["APT-Mây Đen", "Nhóm Sói Xám", "Chiến dịch Bão Tuyết", "Nhóm Rắn Lục"][idx]
        b.heading("1. Tóm tắt")
        summary = (f"Bản tin ghi nhận hoạt động của {actor} nhắm vào khối tài chính, sử dụng email lừa đảo đính kèm "
                   f"tệp nén chứa mã độc đánh cắp thông tin.")
        b.para(summary)
        b.heading("2. Chỉ dấu xâm phạm")
        ips = [f"203.0.113.{rnd.randint(2, 250)}", f"198.51.100.{rnd.randint(2, 250)}", f"192.0.2.{rnd.randint(2, 250)}"]
        domains = [f"cap-nhat-{rnd.randint(10, 99)}.example.net", f"login-secure{rnd.randint(1, 9)}.example.org"]
        h = "".join(rnd.choice("0123456789abcdef") for _ in range(64))
        grid = [["Loại", "Giá trị", "Mô tả", "Độ tin cậy"]]
        for ip in ips:
            grid.append(["IPv4", ip, "Máy chủ điều khiển", rnd.choice(["Cao", "Trung bình"])])
        for dm in domains:
            grid.append(["Tên miền", dm, "Trang giả mạo đăng nhập", "Cao"])
        grid.append(["SHA-256", h, "Tệp mã độc đính kèm", "Cao"])
        cap1 = "Bảng 1. Danh sách chỉ dấu xâm phạm."
        b.table(cap1, grid, widths=[2.2, 7.4, 4.6, 2.4], fontSize=9, cases=["ioc"])
        b.heading("3. Kỹ thuật theo MITRE ATT&CK")
        techs = [("Initial Access", "T1566.001", "Spearphishing Attachment"), ("Execution", "T1204.002", "Malicious File"),
                 ("Credential Access", "T1555", "Credentials from Password Stores"),
                 ("Exfiltration", "T1041", "Exfiltration Over C2 Channel")]
        grid = [["Chiến thuật", "Mã kỹ thuật", "Tên kỹ thuật"]] + [list(t) for t in techs]
        cap2 = "Bảng 2. Kỹ thuật tấn công quan sát được."
        b.table(cap2, grid, widths=[4.0, 3.0, 8.0], cases=["mitre"])
        sectors = ["Tài chính", "Bán lẻ", "Sản xuất", "Khác"]
        pct = self._pct(3)
        add = b.nativeChart if embed == "native" else b.imageChart
        add(f"Hình 1. Tỷ lệ mục tiêu theo ngành của {actor}.", "pie", sectors, [("Tỷ lệ", pct)],
            "Tỷ lệ mục tiêu theo ngành (%)", labels=True, unit="%")
        name = self.finish(b, fmt, ["bảng IOC có IP, tên miền, mã băm", "bảng MITRE",
                                    f"biểu đồ tròn {'Word gốc' if embed == 'native' else 'ảnh'}"])
        self.ask("table", f"Địa chỉ IP nào được {actor} dùng làm máy chủ điều khiển?", name, ips[0], [[ips[0], ips[1], ips[2]]])
        self.ask("table", f"{actor} dùng kỹ thuật MITRE nào cho bước Credential Access?", name, "T1555", [["T1555"]])
        self.ask("chart", f"Ngành tài chính chiếm bao nhiêu phần trăm mục tiêu của {actor}?", name, "Hình 1.",
                 [[vn(pct[0]), str(int(pct[0]))]])

    def opsLog(self, week: int):
        rnd = self.rnd
        name = f"NhatKy_VanHanh_SIEM_Tuan{week}_2026.txt"
        rows = [(s, round(rnd.uniform(5, 220), 1)) for s in rnd.sample(ALERT_SOURCES, 5)]
        rows = [(s, a, round(a * rnd.uniform(1.05, 1.3), 1)) for s, a in rows]
        ip = f"10.20.{rnd.randint(30, 60)}.{rnd.randint(2, 250)}"
        mins = rnd.randint(12, 90)
        lines = [f"NHẬT KÝ VẬN HÀNH SIEM - TUẦN {week}/2026", "",
                 "Dữ liệu mẫu phục vụ thử nghiệm hệ thống deep.io. Mọi số liệu là giả lập.", "",
                 "1. LƯU LƯỢNG NHẬT KÝ", "", "Bảng: lượng nhật ký thu nhận theo nguồn (GB/ngày)", "",
                 "+--------------------+-------------+-------------+",
                 "| Nguồn              | Trung bình  | Cao nhất    |",
                 "+--------------------+-------------+-------------+"]
        for s, a, m in rows:
            lines.append(f"| {s:<18} | {vn(a, 1):>11} | {vn(m, 1):>11} |")
        lines += ["+--------------------+-------------+-------------+", "", "2. SỰ CỐ VẬN HÀNH", "",
                  f"Collector {ip} mất kết nối {mins} phút do đầy ổ đĩa; đã mở rộng dung lượng.",
                  f"Cập nhật bộ phân tích cú pháp cho firewall, tỷ lệ sự kiện lỗi giảm còn {vn(rnd.uniform(0.1, 0.9), 1)}%.",
                  ""]
        self.docsDir.mkdir(parents=True, exist_ok=True)
        (self.docsDir / name).write_text("\n".join(lines), encoding="utf-8")
        self.tables.append({"tableId": f"{name}#t1", "file": name, "caption": "Bảng: lượng nhật ký thu nhận theo nguồn (GB/ngày)",
                            "nRows": 6, "nCols": 3, "nHeaderRows": 1, "repeatHeader": False, "cases": ["asciiTable"],
                            "cells": [{"row": 0, "col": k, "rowSpan": 1, "colSpan": 1, "text": t, "isHeader": True}
                                      for k, t in enumerate(["Nguồn", "Trung bình", "Cao nhất"])]
                            + [{"row": i, "col": k, "rowSpan": 1, "colSpan": 1, "text": t, "isHeader": False}
                               for i, r in enumerate(rows, 1) for k, t in enumerate([r[0], vn(r[1], 1), vn(r[2], 1)])]})
        self.manifest.append({"fileName": name, "format": "TXT", "docType": "other",
                              "title": f"NHẬT KÝ VẬN HÀNH SIEM - TUẦN {week}/2026",
                              "cases": "bảng ASCII; số thập phân kiểu Việt Nam; địa chỉ IP"})
        self.ask("table", f"Tuần {week}/2026, lượng nhật ký trung bình mỗi ngày từ {rows[0][0]} là bao nhiêu GB?", name,
                 None, [[vn(rows[0][1], 1), f"{rows[0][1]:.1f}"]])
        self.ask("text", f"Tuần {week}/2026, collector nào bị mất kết nối?", name, None, [[ip]])

    def meeting(self, day: str):
        rnd = self.rnd
        b = DocBuilder(f"BienBan_GiaoBan_{day.replace('/', '-')}", "BIÊN BẢN HỌP GIAO BAN TRUNG TÂM GIÁM SÁT", "other")
        chair = rnd.choice(PEOPLE)
        b.para(f"Thời gian: 9 giờ, ngày {day}. Chủ trì: {chair}.")
        b.heading("Nội dung đã thống nhất")
        tasks = rnd.sample(["Rà soát quy tắc tương quan trên SIEM", "Nâng cấp agent EDR trên máy trạm",
                            "Diễn tập ứng cứu sự cố ransomware", "Kiểm tra sao lưu ngoại tuyến",
                            "Cập nhật danh sách chặn IOC", "Đào tạo nhận diện email lừa đảo"], 4)
        grid = [["Việc", "Người phụ trách", "Hạn hoàn tất"]]
        owners = {}
        for t in tasks:
            owners[t] = (rnd.choice(PEOPLE), f"{rnd.randint(1, 28):02d}/12/2026")
            grid.append([t, *owners[t]])
        b.table("Bảng 1. Danh sách việc cần làm.", grid, widths=[8.0, 4.0, 3.5], cases=["simple"])
        b.para("Cuộc họp kết thúc lúc 10 giờ 15 phút.")
        name = self.finish(b, "docx", ["DOCX có bảng việc, người phụ trách, hạn"])
        t = tasks[1]
        self.ask("table", f"Theo biên bản họp ngày {day}, ai phụ trách việc {t.lower()}?", name, t[:20], [[owners[t][0]]])
        self.ask("text", f"Ai chủ trì cuộc họp giao ban ngày {day}?", name, "Chủ trì", [[chair]])

    def policy(self, stem: str, title: str, articles: list[tuple[str, str]], figure=None):
        b = DocBuilder(stem, title, "procedure")
        for h, body in articles:
            b.heading(h)
            b.para(body)
        if figure:
            b.imageFigure(*figure)
        name = self.finish(b, "pdf", ["PDF chỉ có văn bản"] + (["hình không phải biểu đồ"] if figure else []))
        return name

    def hardCases(self):
        rnd = self.rnd
        b = DocBuilder("DoiSoat_SoLieu_SuCo_Q3_2026", "BIÊN BẢN ĐỐI SOÁT SỐ LIỆU SỰ CỐ QUÝ 3/2026", "incidentReport")
        b.para("Biên bản đối chiếu số liệu sự cố do các chi nhánh tự báo cáo. Bảng giữ nguyên số liệu chi nhánh gửi lên, "
               "kể cả các chỗ cộng sai, để phục vụ đối soát.")
        units = ["Chi nhánh Hà Nội", "Chi nhánh Đà Nẵng", "Chi nhánh Cần Thơ", "Chi nhánh Hải Phòng"]
        vals = [[rnd.randint(5, 40) for _ in range(3)] for _ in units]
        grid = [["Đơn vị", "Tháng 7", "Tháng 8", "Tháng 9", "Tổng quý"]]
        for u, v in zip(units, vals):
            grid.append([u] + [str(x) for x in v] + [str(sum(v))])
        wrongUnit = 1
        grid[1 + wrongUnit][4] = str(sum(vals[wrongUnit]) + 3)
        col = [sum(v[m] for v in vals) for m in range(3)]
        reported = col[1] + 5
        grid.append(["Tổng", str(col[0]), str(reported), str(col[2]), str(sum(col) + 3)])
        cap = "Bảng 1. Số sự cố chi nhánh tự báo cáo, quý 3/2026."
        b.table(cap, grid, widths=[4.5, 2.4, 2.4, 2.4, 2.6], cases=["totalRow", "wrongTotal"])
        b.tables[-1]["expectFlags"] = ["totalMismatch", "totalColMismatch"]
        name = self.finish(b, "pdf", ["bảng có hàng Tổng và cột Tổng bị cộng sai"])
        self.ask("table", "Theo biên bản đối soát quý 3/2026, tổng số sự cố tháng 8 được báo cáo là bao nhiêu?", name,
                 cap[:30], [[str(reported)]], extra=True)

        b = DocBuilder("BaoCao_DoiTac_QuocTe_2026", "BÁO CÁO SỐ LIỆU TỪ ĐỐI TÁC QUỐC TẾ NĂM 2026", "threatIntel")
        b.para("Số liệu do đối tác nước ngoài cung cấp, giữ nguyên định dạng số quốc tế: dấu phẩy phân cách hàng nghìn, "
               "dấu chấm thập phân.")
        regions = ["Đông Nam Á", "Đông Á", "Nam Á", "Châu Đại Dương"]
        attacks = [rnd.randint(12000, 98000) for _ in regions]
        rate = [round(rnd.uniform(1, 30), 2) for _ in regions]
        grid = [["Khu vực", "Số cuộc tấn công", "Tăng trưởng (%)"]]
        for r, a, g in zip(regions, attacks, rate):
            grid.append([r, f"{a:,}", f"{g:.2f}"])
        cap = "Bảng 1. Số cuộc tấn công theo khu vực năm 2026 (định dạng số quốc tế)."
        b.table(cap, grid, widths=[5, 4, 4], cases=["enNumberFormat"])
        b.tables[-1]["expectFlags"] = ["numberFormat:en"]
        name = self.finish(b, "pdf", ["bảng dùng định dạng số quốc tế"])
        self.ask("table", "Theo báo cáo của đối tác quốc tế năm 2026, khu vực Đông Á ghi nhận bao nhiêu cuộc tấn công?",
                 name, cap[:30], [[f"{attacks[1]:,}", f"{attacks[1]}", vn(attacks[1])]], extra=True)

        b = DocBuilder("DanhSach_IOC_ChienDich_2026", "DANH SÁCH CHỈ DẤU XÂM PHẠM CHIẾN DỊCH MÙA THU 2026", "threatIntel")
        b.para("Các URL và tên miền được vô hiệu hoá theo quy ước [.] để tránh bấm nhầm.")
        rows = []
        for i in range(1, 51):
            kind = rnd.choice(["URL", "Tên miền", "IPv4"])
            if kind == "URL":
                v = f"hxxps://dang-nhap-{rnd.randint(100, 999)}[.]example[.]net/xac-thuc"
            elif kind == "Tên miền":
                v = f"cap-nhat-{rnd.randint(100, 999)}[.]example[.]org"
            else:
                v = f"203.0.113[.]{rnd.randint(2, 250)}"
            rows.append([str(i), kind, v, rnd.choice(["Cao", "Trung bình"])])
        head = ["STT", "Loại", "Giá trị (đã vô hiệu hoá)", "Độ tin cậy"]
        cap = "Bảng 1. Chỉ dấu xâm phạm của chiến dịch."
        b.table(cap, [head] + rows[:30], widths=[1.2, 2.5, 9.5, 2.8], repeatHeader=True, cases=["multiPage", "ioc"])
        b.pageBreak()
        b.table("Bảng 1 (tiếp theo).", [head] + rows[30:], widths=[1.2, 2.5, 9.5, 2.8], cases=["continuationCaption"])
        part2 = b.tables.pop()
        whole = b.tables[-1]
        whole["nRows"] = 51
        whole["cases"] = ["multiPage", "continuationCaption", "ioc", "defanged"]
        whole["cells"] = [c for c in whole["cells"]] + [
            {**c, "row": c["row"] + 30} for c in part2["cells"] if not c["isHeader"]]
        name = self.finish(b, "pdf", ["bảng IOC 50 dòng trải 2 trang, có chú thích (tiếp theo)", "URL vô hiệu hoá"])
        pick = rows[40]
        self.ask("table", f"Trong danh sách IOC chiến dịch mùa thu 2026, chỉ dấu số {pick[0]} có giá trị là gì?", name,
                 pick[2].split("[")[0], [[pick[2], pick[2].replace("[.]", ".")]], extra=True)

        b = DocBuilder("BangAnh_ThongKe_CanhBao_2026", "THỐNG KÊ CẢNH BÁO DẠNG ẢNH CHỤP", "alertStats")
        b.para("Bảng dưới đây là ảnh chụp màn hình từ hệ thống cũ, không có lớp chữ.")
        data = [["Nguồn", "Cảnh báo", "Xác nhận"]] + [[s, str(rnd.randint(100, 900)), str(rnd.randint(5, 90))]
                                                       for s in ALERT_SOURCES[:4]]

        def drawTable(ax):
            tb = ax.table(cellText=data[1:], colLabels=data[0], loc="center", cellLoc="center")
            tb.scale(1, 1.6)
            tb.set_fontsize(11)

        b.imageFigure("Hình 1. Ảnh chụp bảng thống kê cảnh báo.", drawTable)
        b.figures.pop()
        b.tables.append({"caption": "Hình 1. Ảnh chụp bảng thống kê cảnh báo.", "nRows": len(data), "nCols": 3,
                         "nHeaderRows": 1, "repeatHeader": False, "cases": ["imageTable", "needsOcr"],
                         "cells": [{"row": i, "col": k, "rowSpan": 1, "colSpan": 1, "text": v, "isHeader": i == 0}
                                   for i, r in enumerate(data) for k, v in enumerate(r)]})
        self.finish(b, "pdf", ["bảng chỉ có dạng ảnh, cần OCR"])

    def build(self) -> dict:
        for m, (fmt, embed, lab) in zip(range(5, 11), [("pdf", "native", True), ("docx", "native", True),
                                                      ("pdf", "image", True), ("pdf", "native", False),
                                                      ("docx", "native", False), ("pdf", "image", False)]):
            self.incidentMonthly(m, fmt, embed, lab)
        for m, (fmt, n, rep) in zip(range(6, 11), [("pdf", 48, True), ("pdf", 62, False), ("docx", 40, True),
                                                  ("pdf", 75, True), ("pdf", 55, False)]):
            self.vulnList(m, fmt, n, rep)
        for (q, y), (fmt, embed, lab) in zip([(4, 2025), (1, 2026), (2, 2026), (3, 2026)],
                                             [("pdf", "native", True), ("docx", "native", True),
                                              ("pdf", "image", True), ("pdf", "image", False)]):
            self.alertQuarter(q, y, fmt, embed, lab)
        for i, (fmt, embed, lab) in enumerate([("pdf", "native", True), ("docx", "image", True), ("pdf", "image", False)]):
            self.kpiReport(i, fmt, embed, lab)
        books = [("Lừa đảo phishing", "Playbook_Phishing", "docx",
                  ["Bước 1. Cô lập hộp thư nhận email lừa đảo và thu hồi email trên toàn hệ thống.",
                   "Bước 2. Chặn tên miền và địa chỉ gửi trên cổng email.", "Bước 3. Đặt lại mật khẩu tài khoản đã nhập thông tin.",
                   "Bước 4. Rà soát nhật ký đăng nhập bất thường trong 72 giờ."]),
                 ("Mã độc tống tiền", "Playbook_Ransomware", "pdf",
                  ["Bước 1. Ngắt kết nối mạng máy bị mã hoá ngay khi phát hiện.", "Bước 2. Xác định chủng mã độc và phạm vi lây lan.",
                   "Bước 3. Khôi phục dữ liệu từ bản sao lưu ngoại tuyến.", "Bước 4. Báo cáo cơ quan chức năng trong 24 giờ."]),
                 ("Tấn công DDoS", "Playbook_DDoS", "docx",
                  ["Bước 1. Kích hoạt dịch vụ chống DDoS của nhà cung cấp đường truyền.", "Bước 2. Lọc lưu lượng theo vùng địa lý.",
                   "Bước 3. Mở rộng tài nguyên cho dịch vụ trọng yếu.", "Bước 4. Theo dõi lưu lượng 48 giờ sau sự cố."]),
                 ("Rò rỉ dữ liệu", "Playbook_RoRiDuLieu", "pdf",
                  ["Bước 1. Khoanh vùng nguồn rò rỉ và thu hồi quyền truy cập liên quan.", "Bước 2. Đánh giá loại dữ liệu bị lộ.",
                   "Bước 3. Thông báo cho chủ thể dữ liệu theo quy định.", "Bước 4. Bổ sung kiểm soát DLP."]),
                 ("Tài khoản bị chiếm quyền", "Playbook_TaiKhoan", "docx",
                  ["Bước 1. Vô hiệu hoá tài khoản và thu hồi mọi phiên đăng nhập.", "Bước 2. Kiểm tra quy tắc chuyển tiếp email.",
                   "Bước 3. Bật lại MFA và đặt lại mật khẩu.", "Bước 4. Rà soát quyền được cấp trong 30 ngày."])]
        for topic, stem, fmt, steps in books:
            self.playbook(topic, stem, fmt, steps)
        for i, (fmt, embed) in enumerate([("pdf", "native"), ("docx", "native"), ("pdf", "image"), ("docx", "image")]):
            self.threatIntel(i, fmt, embed)
        for w in (43, 44, 45, 46, 47):
            self.opsLog(w)
        for d in ("29/10/2026", "05/11/2026", "12/11/2026"):
            self.meeting(d)
        self._policies()
        self.hardCases()
        self.ask("none", "Ngân sách an ninh mạng năm 2027 là bao nhiêu?", None, None, [])
        self.ask("none", "Trung tâm có bao nhiêu nhân sự trực ca đêm cố định?", None, None, [])
        self.ask("none", "CVE-2026-99999 có điểm CVSS bao nhiêu?", None, None, [])
        self.ask("none", "Chính sách quy định độ dài tối thiểu của mã PIN thẻ từ là bao nhiêu?", None, None, [])
        self.ask("none", "Tháng 12/2026 có bao nhiêu vụ tấn công DDoS?", None, None, [])
        self.ask("none", "Nhà cung cấp dịch vụ SIEM của trung tâm là hãng nào?", None, None, [])
        return self.write()

    def _policies(self):
        def network(ax):
            boxes = [("Internet", 0.1), ("Tường lửa", 0.35), ("DMZ", 0.6), ("Mạng nội bộ", 0.85)]
            for t, x in boxes:
                ax.add_patch(Rectangle((x - 0.09, 0.4), 0.18, 0.2, fill=False, linewidth=1.5))
                ax.text(x, 0.5, t, ha="center", va="center", fontsize=9)
            for (_, xa), (_, xb) in pairwise(boxes):
                ax.annotate("", (xb - 0.09, 0.5), (xa + 0.09, 0.5), arrowprops={"arrowstyle": "->"})
            ax.set_xlim(0, 1)
            ax.set_ylim(0.2, 0.8)

        def flow(ax):
            for i, t in enumerate(["Yêu cầu", "Phê duyệt", "Cấp quyền", "Rà soát"]):
                ax.text(0.12 + i * 0.25, 0.5, t, ha="center", va="center", fontsize=9,
                        bbox={"boxstyle": "square", "fill": False})
                if i:
                    ax.annotate("", (0.12 + i * 0.25 - 0.08, 0.5), (0.12 + (i - 1) * 0.25 + 0.08, 0.5),
                                arrowprops={"arrowstyle": "->"})
            ax.set_xlim(0, 1)

        def backup(ax):
            import numpy as np

            th = np.linspace(0, 2 * np.pi, 200)
            ax.plot(np.cos(th), np.sin(th), color="#2E548A")
            for i, t in enumerate(["Bản chính", "Bản sao tại chỗ", "Bản sao ngoại tuyến"]):
                a = 2 * np.pi * i / 3 + 0.5
                ax.text(1.35 * np.cos(a), 1.35 * np.sin(a), t, ha="center", fontsize=9)
            ax.set_aspect("equal")
            ax.set_xlim(-2, 2)

        n1 = self.policy("ChinhSach_MatKhau", "CHÍNH SÁCH MẬT KHẨU VÀ XÁC THỰC", [
            ("Điều 1. Độ phức tạp", ("Mật khẩu phải có độ dài tối thiểu 14 ký tự, gồm chữ hoa, chữ thường, chữ số và ký tự "
                                    "đặc biệt. Không dùng lại 10 mật khẩu gần nhất.")),
            ("Điều 2. Thời hạn", ("Mật khẩu tài khoản thường phải được thay đổi sau mỗi 180 ngày. Tài khoản quản trị thay đổi "
                                 "sau mỗi 90 ngày.")),
            ("Điều 3. Khoá tài khoản", "Tài khoản bị khoá tạm thời 30 phút sau 5 lần đăng nhập sai liên tiếp trong vòng 15 phút."),
            ("Điều 4. Xác thực đa yếu tố", ("Bắt buộc bật xác thực đa yếu tố (MFA) khi truy cập VPN, email từ bên ngoài và "
                                           "các hệ thống quản trị."))],
            figure=("Hình 1. Sơ đồ vùng mạng áp dụng chính sách.", network))
        self.ask("text", "Mật khẩu phải có độ dài tối thiểu bao nhiêu ký tự?", n1, "tối thiểu 14", [["14"]])
        self.ask("text", "Mật khẩu tài khoản quản trị phải đổi sau bao nhiêu ngày?", n1, "sau mỗi 90", [["90"]])
        n2 = self.policy("QuyDinh_KiemSoat_TruyCap", "QUY ĐỊNH KIỂM SOÁT TRUY CẬP", [
            ("Điều 1. Nguyên tắc", ("Quyền truy cập được cấp theo nguyên tắc tối thiểu cần thiết và phải được trưởng đơn vị "
                                   "phê duyệt bằng văn bản.")),
            ("Điều 2. Rà soát", "Danh sách quyền truy cập hệ thống trọng yếu được rà soát định kỳ 90 ngày một lần."),
            ("Điều 3. Thu hồi", "Quyền truy cập của nhân sự nghỉ việc phải được thu hồi trong vòng 4 giờ làm việc.")],
            figure=("Hình 1. Quy trình cấp quyền truy cập.", flow))
        self.ask("text", "Quyền truy cập của nhân sự nghỉ việc phải được thu hồi trong bao lâu?", n2, "trong vòng 4",
                 [["4 giờ"]])
        n3 = self.policy("QuyDinh_SaoLuu", "QUY ĐỊNH SAO LƯU VÀ PHỤC HỒI DỮ LIỆU", [
            ("Điều 1. Tần suất", "Dữ liệu hệ thống trọng yếu được sao lưu đầy đủ hằng tuần và sao lưu gia tăng hằng ngày."),
            ("Điều 2. Lưu trữ", ("Áp dụng quy tắc 3-2-1: ba bản sao, trên hai loại phương tiện, một bản đặt ngoài trụ sở. "
                                "Bản sao ngoại tuyến được giữ 35 ngày.")),
            ("Điều 3. Kiểm thử", "Việc phục hồi thử được thực hiện mỗi quý một lần và lập biên bản.")],
            figure=("Hình 1. Mô hình lưu giữ bản sao.", backup))
        self.ask("text", "Bản sao lưu ngoại tuyến được giữ bao nhiêu ngày?", n3, "giữ 35", [["35"]])

    def write(self) -> dict:
        pages = PageFinder(self.docsDir)
        for m in self.manifest:
            pages.pdf(m["fileName"])
        gold = []
        for i, q in enumerate(self.questions, 1):
            page = pages.find(q["file"], q["anchor"]) if q["file"] and q["anchor"] else None
            gold.append({"id": f"q{i:03d}", "type": q["type"], "question": q["question"], "file": q["file"],
                         "page": page, "mustContain": q["mustContain"], "split": "heldOut"})
        pick = random.Random(7)
        for g, q in zip(gold, self.questions):
            if q["extra"]:
                g["split"] = "dev"
        for kind, n in DEV_SPLIT.items():
            pool = [g for g, q in zip(gold, self.questions) if g["type"] == kind and not q["extra"]]
            for g in pick.sample(pool, min(n, len(pool))):
                g["split"] = "dev"
        for t in self.tables:
            t["pages"] = pages.tablePages(t)
        goldDir = self.outDir / "gold"
        goldDir.mkdir(parents=True, exist_ok=True)
        (self.outDir / "questions.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1), encoding="utf-8")
        dev = [g for g in gold if g["split"] == "dev"]
        (self.outDir / "questionsV0.json").write_text(json.dumps(dev, ensure_ascii=False, indent=1), encoding="utf-8")
        (goldDir / "tables.json").write_text(json.dumps(self.tables, ensure_ascii=False, indent=1), encoding="utf-8")
        (goldDir / "charts.json").write_text(json.dumps(self.charts, ensure_ascii=False, indent=1), encoding="utf-8")
        (goldDir / "figures.json").write_text(json.dumps(self.figures, ensure_ascii=False, indent=1), encoding="utf-8")
        with (self.outDir / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["fileName", "format", "docType", "title", "cases"])
            w.writeheader()
            w.writerows(self.manifest)
        return {"docs": len(self.manifest), "tables": len(self.tables), "charts": len(self.charts),
                "figures": len(self.figures), "questions": len(gold), "questionsV0": len(dev)}


class PageFinder:
    def __init__(self, docsDir: Path):
        self.docsDir = docsDir
        self.cache: dict[str, pymupdf.Document] = {}
        self.tmp = Path(tempfile.mkdtemp())
        self.view = docsDir.parent / "pdfView"
        self.view.mkdir(parents=True, exist_ok=True)

    def pdf(self, fileName: str) -> pymupdf.Document | None:
        if fileName in self.cache:
            return self.cache[fileName]
        path = self.docsDir / fileName
        if path.suffix == ".txt":
            return None
        if path.suffix == ".docx":
            subprocess.run([sofficeBin(), f"-env:UserInstallation=file://{self.tmp}/lo", "--headless", "--convert-to",
                            "pdf", "--outdir", str(self.view), str(path)], check=True, capture_output=True, timeout=240)
        else:
            shutil.copy(path, self.view / path.name)
        self.cache[fileName] = pymupdf.open(self.view / f"{path.stem}.pdf")
        return self.cache[fileName]

    def find(self, fileName: str, anchor: str) -> int | None:
        doc = self.pdf(fileName)
        if doc is None:
            return None
        for i, pg in enumerate(doc):
            if pg.search_for(anchor):
                return i + 1
        raise RuntimeError(f"Không tìm thấy mốc '{anchor}' trong {fileName}")

    def tablePages(self, t: dict) -> list[int]:
        doc = self.pdf(t["file"])
        if doc is None:
            return []
        start = self.find(t["file"], t["caption"][:30]) if t["caption"] else 1
        data = [c for c in t["cells"] if not c["isHeader"]]
        counts: dict[str, int] = {}
        for c in data:
            counts[c["text"]] = counts.get(c["text"], 0) + 1
        found = {start}
        rowsIdx = sorted({c["row"] for c in data})
        for r in (rowsIdx[:1] + rowsIdx[-1:]) if rowsIdx else []:
            hits = []
            for c in data:
                if c["row"] == r and len(c["text"]) >= 3 and counts[c["text"]] == 1:
                    pages = [i + 1 for i in range(start - 1, len(doc)) if doc[i].search_for(c["text"])]
                    if pages:
                        hits.append(pages[0])
            if hits:
                found.add(max(hits) if r == rowsIdx[-1] else min(hits))
        return list(range(min(found), max(found) + 1))


def makeCorpus(outDir: Path, seed: int = 20261118) -> dict:
    return Corpus(outDir, seed).build()

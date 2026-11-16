from __future__ import annotations

from ...schema import Chart
from ..enrich.numbers import fmtMachine


def validateChart(ch: Chart) -> list[str]:
    flags = []
    if not ch.series or not any(s.points for s in ch.series):
        return ["empty"]
    if ch.chartType.value == "pie":
        vals = [p.value for p in ch.series[0].points if p.value is not None]
        tot = sum(vals)
        if 95 <= tot <= 105 or (ch.unit == "%"):
            if not 99 <= tot <= 101:
                flags.append(f"pieSum{tot:.1f}")
    if any(p.isEstimate for s in ch.series for p in s.points):
        flags.append("hasEstimates")
    return flags


def chartSummary(ch: Chart) -> str:
    parts = [ch.caption or ch.title or "Biểu đồ", f"Loại: {ch.chartType.value}."]
    for s in ch.series:
        pts = [p for p in s.points if p.value is not None]
        if not pts:
            continue
        hi = max(pts, key=lambda p: p.value)
        lo = min(pts, key=lambda p: p.value)
        trend = ""
        if ch.chartType.value in ("line", "bar", "stackedBar") and len(pts) >= 3:
            trend = " xu hướng tăng" if pts[-1].value > pts[0].value else " xu hướng giảm"
        parts.append(f"Chuỗi {s.name}: cao nhất {hi.category} ({fmtMachine(hi.value)}), thấp nhất {lo.category} "
                     f"({fmtMachine(lo.value)}),{trend} từ {pts[0].category} đến {pts[-1].category}.")
    if any(p.isEstimate for s in ch.series for p in s.points):
        parts.append("Một số giá trị là ước lượng từ hình vẽ.")
    return " ".join(parts)


def chartLines(ch: Chart) -> str:
    lines = [ch.caption or ch.title or "Biểu đồ"]
    if ch.title and ch.title != ch.caption:
        lines.append(f"Tiêu đề: {ch.title}")
    for s in ch.series:
        for p in s.points:
            if p.value is None:
                continue
            est = " (ước lượng)" if p.isEstimate else ""
            lines.append(f"{s.name} / {p.category} = {fmtMachine(p.value)}{est}")
    return "\n".join(lines)

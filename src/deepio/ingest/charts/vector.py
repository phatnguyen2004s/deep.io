from __future__ import annotations

import math
from collections import Counter
from itertools import pairwise

import pymupdf

from ..enrich.normalize import normalizeText
from ..enrich.numbers import parseNumber
from ..layout.pdfText import visualText


def _num(text: str) -> float | None:
    t = text.strip().rstrip("%").strip()
    return parseNumber(t) if t else None


def _gray(c) -> bool:
    return c is None or max(c) - min(c) < 0.06


def _key(c) -> tuple:
    return tuple(round(x, 2) for x in c)


def _center(r) -> tuple[float, float]:
    return (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2


def _chars(page, rect) -> list[tuple[float, float, float, float, str]]:
    out = []
    for block in page.get_text("rawdict", clip=rect)["blocks"]:
        for line in block.get("lines", []):
            y0, y1 = line["bbox"][1], line["bbox"][3]
            for span in line["spans"]:
                for c in span["chars"]:
                    x0, _, x1, _ = c["bbox"]
                    if rect.x0 - 1 <= (x0 + x1) / 2 <= rect.x1 + 1 and rect.y0 - 1 <= (y0 + y1) / 2 <= rect.y1 + 1:
                        out.append((x0, x1, y0, y1, c["c"]))
    return out


def _tokens(chars, gapFactor: float = 0.3) -> list[dict]:
    lines: list[dict] = []
    for ch in sorted(chars, key=lambda c: ((c[2] + c[3]) / 2, c[0])):
        cy = (ch[2] + ch[3]) / 2
        for ln in lines:
            if abs(ln["cy"] - cy) <= 0.35 * max(ln["h"], ch[3] - ch[2]):
                ln["chars"].append(ch)
                break
        else:
            lines.append({"cy": cy, "h": ch[3] - ch[2], "chars": [ch]})
    toks = []
    for ln in lines:
        cs = sorted(ln["chars"], key=lambda c: c[0])
        groups: list[list] = []
        for c in cs:
            solid = [p for p in groups[-1] if not p[4].isspace()] if groups else []
            if c[4].isspace():
                if groups:
                    groups[-1].append(c)
                continue
            if not solid or c[0] - max(p[1] for p in solid) > gapFactor * ln["h"]:
                groups.append([c])
            else:
                groups[-1].append(c)
        for g in groups:
            g = [c for c in g if not c[4].isspace()] + [c for c in g if c[4].isspace() and c[0] < max(p[1] for p in g if not p[4].isspace())]
            x0, x1 = min(c[0] for c in g), max(c[1] for c in g)
            y0, y1 = min(c[2] for c in g), max(c[3] for c in g)
            toks.append({"x0": x0, "x1": x1, "y0": y0, "y1": y1, "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2,
                         "text": normalizeText(visualText(g))})
    return toks


def _columns(toks: list[dict]) -> list[dict]:
    cols: list[dict] = []
    for t in sorted(toks, key=lambda t: (t["y0"], t["x0"])):
        h = t["y1"] - t["y0"]
        for c in cols:
            if t["x0"] <= c["x1"] + 2 and t["x1"] >= c["x0"] - 2 and t["y0"] - c["y1"] <= 0.6 * h:
                c["parts"].append(t)
                c.update(x0=min(c["x0"], t["x0"]), x1=max(c["x1"], t["x1"]), y1=max(c["y1"], t["y1"]))
                break
        else:
            cols.append({"x0": t["x0"], "x1": t["x1"], "y0": t["y0"], "y1": t["y1"], "parts": [t]})
    out = []
    for c in cols:
        parts = sorted(c["parts"], key=lambda p: (round(p["cy"]), p["x0"]))
        out.append({"text": normalizeText(" ".join(p["text"] for p in parts)), "cx": (c["x0"] + c["x1"]) / 2,
                    "y0": c["y0"]})
    return sorted(out, key=lambda c: c["cx"])


def chartFrame(page, bbox: pymupdf.Rect) -> pymupdf.Rect:
    cx, cy = _center(bbox)
    best = None
    for d in page.get_drawings():
        r = d["rect"]
        if (d.get("fill") and _gray(d["fill"]) and min(d["fill"]) > 0.95 and r.contains(pymupdf.Point(cx, cy))
                and r.width * r.height >= 0.4 * bbox.width * bbox.height and r.width < page.rect.width * 0.98
                and (best is None or r.width * r.height > best.width * best.height)):
            best = r
    return pymupdf.Rect(best) | bbox if best is not None else pymupdf.Rect(bbox)


def isVectorChart(page, rect: pymupdf.Rect) -> bool:
    colored = 0
    for d in page.get_drawings():
        if not rect.contains(d["rect"]):
            continue
        if (d.get("fill") and not _gray(d["fill"])) or (d.get("color") and not _gray(d["color"]) and d["rect"].height > 2):
            colored += 1
    images = [i for i in page.get_image_info() if rect.intersects(pymupdf.Rect(i["bbox"]))]
    return colored >= 2 and not images


def _fit(ticks: list[tuple[float, float]]) -> tuple[float, float] | None:
    ys = {round(y, 1) for y, _ in ticks}
    if len(ys) < 2:
        return None
    n = len(ticks)
    my = sum(y for y, _ in ticks) / n
    mv = sum(v for _, v in ticks) / n
    var = sum((y - my) ** 2 for y, _ in ticks)
    if var == 0:
        return None
    a = sum((y - my) * (v - mv) for y, v in ticks) / var
    return a, mv - a * my


def _sweep(points: list[tuple[float, float]], c: tuple[float, float]) -> float:
    total = 0.0
    prev = None
    for p in points:
        if math.dist(p, c) < 1.0:
            continue
        ang = math.atan2(p[1] - c[1], p[0] - c[0])
        if prev is not None:
            d = ang - prev
            while d > math.pi:
                d -= 2 * math.pi
            while d < -math.pi:
                d += 2 * math.pi
            total += d
        prev = ang
    return abs(math.degrees(total))


def _itemPoints(d) -> list[tuple[float, float]]:
    pts = []
    for it in d["items"]:
        if it[0] == "l":
            pts += [(it[1].x, it[1].y), (it[2].x, it[2].y)]
        elif it[0] == "c":
            pts += [(it[1].x, it[1].y), (it[4].x, it[4].y)]
        elif it[0] == "re":
            r = it[1]
            pts += [(r.x0, r.y0), (r.x1, r.y1)]
    return pts


def readVectorChart(page, bbox: pymupdf.Rect) -> dict | None:
    rect = chartFrame(page, bbox)
    draws = [d for d in page.get_drawings() if rect.contains(pymupdf.Point(*_center(d["rect"])))]
    toks = _tokens(_chars(page, rect))
    grid = [d for d in draws if d.get("type") == "s" and _gray(d.get("color")) and d["rect"].height < 1
            and d["rect"].width >= 0.4 * rect.width]
    swatches, bars, markers, wedges, lines = [], [], [], [], []
    for d in draws:
        r = d["rect"]
        fill, col = d.get("fill"), d.get("color")
        kinds = {it[0] for it in d["items"]}
        if fill and not _gray(fill):
            if "c" in kinds:
                wedges.append(d)
            elif r.width <= 12 and r.height <= 12 and abs(r.width - r.height) < 2.5:
                swatches.append(d)
            elif r.width <= 8 and r.height <= 8:
                markers.append(d)
            else:
                bars.append(d)
        elif d.get("type") == "s" and col and not _gray(col) and kinds <= {"l"} and (r.height > 1 or r.width > 1):
            lines.append(d)
    plot = None
    if grid:
        ys = [g["rect"].y0 for g in grid]
        plot = pymupdf.Rect(min(g["rect"].x0 for g in grid), min(ys), max(g["rect"].x1 for g in grid), max(ys))
        inPlot = [s for s in swatches if plot.contains(pymupdf.Point(*_center(s["rect"])))]
        markers += [s for s in inPlot if s["rect"].width <= 8]
        bars += [s for s in inPlot if s["rect"].width > 8]
        swatches = [s for s in swatches if s not in inPlot]
    legend: dict[tuple, str] = {}
    legendToks: set[int] = set()
    ordered = sorted(swatches, key=lambda d: (round(d["rect"].y0), d["rect"].x0))
    for j, s in enumerate(ordered):
        r = s["rect"]
        cy = (r.y0 + r.y1) / 2
        nxt = next((o["rect"].x0 for o in ordered[j + 1:] if abs((o["rect"].y0 + o["rect"].y1) / 2 - cy) <= 4), rect.x1)
        cands = [(i, t) for i, t in enumerate(toks) if abs(t["cy"] - cy) <= 6 and r.x1 - 1 <= t["x0"] < nxt]
        cands.sort(key=lambda it: it[1]["x0"])
        if cands and cands[0][1]["x0"] - r.x1 <= 15:
            legend[_key(s["fill"])] = normalizeText(" ".join(t["text"] for _, t in cands))
            legendToks.update(i for i, _ in cands)
    if wedges and not bars and not lines:
        return _pie(wedges, toks, legend, legendToks, rect)
    if plot is None or (not bars and not lines and not markers):
        return None
    ticks, tickToks = [], set()
    for i, t in enumerate(toks):
        v = _num(t["text"])
        if v is not None and t["x1"] <= plot.x0 + 3 and plot.y0 - 8 <= t["cy"] <= plot.y1 + 8:
            ticks.append((t["cy"], v))
            tickToks.add(i)
    fit = _fit(ticks)
    cats = _columns([t for i, t in enumerate(toks) if i not in legendToks and i not in tickToks
                     and plot.y1 - 1 <= t["y0"] <= plot.y1 + 60])
    needsCategories = False
    if not cats:
        xt = sorted({round(d["rect"].x0, 1) for d in draws if d.get("type") == "s" and _gray(d.get("color"))
                     and d["rect"].width < 1 and 1 < d["rect"].height < 9 and abs(d["rect"].y0 - plot.y1) < 2})
        if len(xt) < 2:
            return None
        cats = [{"text": f"#{i + 1}", "cx": (a + b) / 2} for i, (a, b) in enumerate(pairwise(xt))]
        needsCategories = True
    labels = [(i, t, v) for i, t in enumerate(toks) if i not in tickToks and i not in legendToks
              and plot.y0 - 12 <= t["cy"] <= plot.y1 and plot.x0 <= t["cx"] <= plot.x1 and (v := _num(t["text"])) is not None]
    above = [t for i, t in enumerate(toks) if i not in legendToks and t["y1"] <= plot.y0 - 4 and _num(t["text"]) is None]
    title = normalizeText(" ".join(t["text"] for t in sorted(above, key=lambda t: (round(t["cy"]), t["x0"])))) or None
    rng = (max(v for _, v in ticks) - min(v for _, v in ticks)) if ticks else 0

    def value(y: float) -> float | None:
        return fit[0] * y + fit[1] if fit else None

    def nearestCat(x: float) -> str:
        return min(cats, key=lambda t: abs(t["cx"] - x))["text"]

    used: set[int] = set()

    def snap(v: float | None, x: float, y: float) -> tuple[float | None, bool]:
        best, bestD = None, None
        for i, t, lv in labels:
            if i in used:
                continue
            tol = max(0.06 * abs(lv), 0.03 * rng, 0.5)
            if v is not None and abs(lv - v) > tol:
                continue
            dist = math.dist((t["cx"], t["cy"]), (x, y))
            if dist > 40:
                continue
            if bestD is None or dist < bestD:
                best, bestD = (i, lv), dist
        if best is None:
            return v, False
        used.add(best[0])
        return best[1], True

    series: dict[tuple, list[dict]] = {}
    stacked = False
    if bars:
        rects = [(b["rect"], _key(b["fill"])) for b in bars]
        for r, k in rects:
            for r2, k2 in rects:
                if k2 != k and abs(r.x0 - r2.x0) < 1 and abs(r.x1 - r2.x1) < 1 and abs(r.y0 - r2.y1) < 1.5:
                    stacked = True
        for r, k in sorted(rects, key=lambda it: (it[0].x0, -it[0].y1)):
            if stacked:
                v = None if fit is None else value(r.y0) - value(r.y1)
                lx, ly = _center(r)
            else:
                v = value(r.y0) if abs(r.y1 - plot.y1) < 2 else value(r.y1)
                lx, ly = (r.x0 + r.x1) / 2, r.y0
            v, ok = snap(v, lx, ly)
            series.setdefault(k, []).append({"category": nearestCat((r.x0 + r.x1) / 2), "value": v, "snapped": ok})
        kind = "stackedBar" if stacked else "bar"
    else:
        kind = "line"
        pts: dict[tuple, list[tuple[float, float]]] = {}
        for m in markers:
            pts.setdefault(_key(m["fill"]), []).append(_center(m["rect"]))
        if not pts:
            for ln in lines:
                pts.setdefault(_key(ln["color"]), []).extend(dict.fromkeys(_itemPoints(ln)))
        for k, ps in pts.items():
            for x, y in sorted({(round(px, 1), round(py, 1)) for px, py in ps}):
                v, ok = snap(value(y), x, y)
                series.setdefault(k, []).append({"category": nearestCat(x), "value": v, "snapped": ok})
    out = []
    for i, (k, points) in enumerate(series.items()):
        if any(p["value"] is None for p in points):
            return None
        name = legend.get(k) or (title if len(series) == 1 and title else f"Chuỗi {i + 1}")
        out.append({"name": name, "points": points})
    if not out:
        return None
    unit = "%" if (title and "%" in title) or any("%" in t["text"] for _, t, _ in labels) else None
    return {"chartType": kind, "title": title, "series": out, "hasDataLabels": bool(labels), "unit": unit,
            "calibrated": fit is not None, "nTicks": len(ticks), "needsCategories": needsCategories}


def _pie(wedges, toks, legend, legendToks, rect) -> dict | None:
    allPts = [tuple(round(c, 0) for c in p) for w in wedges for p in _itemPoints(w)]
    common = Counter(allPts).most_common(1)
    if not common or common[0][1] < len(wedges):
        return None
    c = common[0][0]
    angles = []
    for w in wedges:
        pts = []
        for it in w["items"]:
            if it[0] == "c":
                pts += [(it[1].x, it[1].y), (it[2].x, it[2].y), (it[3].x, it[3].y), (it[4].x, it[4].y)]
        angles.append(_sweep(pts, c))
    total = sum(angles)
    if total < 300:
        return None
    labels = [(i, t, v) for i, t in enumerate(toks) if i not in legendToks and (v := _num(t["text"])) is not None]
    used: set[int] = set()
    points = []
    for w, a in zip(wedges, angles):
        pct = 100 * a / total
        best = None
        for i, t, lv in labels:
            if i not in used and abs(lv - pct) <= 2.5 and (best is None or abs(lv - pct) < abs(best[1] - pct)):
                best = (i, lv)
        if best:
            used.add(best[0])
        k = _key(w["fill"])
        points.append({"category": legend.get(k, f"Lát {len(points) + 1}"), "value": best[1] if best else round(pct, 1),
                       "snapped": best is not None})
    top = min(w["rect"].y0 for w in wedges)
    above = [t for i, t in enumerate(toks) if i not in legendToks and t["y1"] <= top - 2 and _num(t["text"]) is None]
    title = normalizeText(" ".join(t["text"] for t in sorted(above, key=lambda t: (round(t["cy"]), t["x0"])))) or None
    return {"chartType": "pie", "title": title, "series": [{"name": "Tỷ lệ", "points": points}],
            "hasDataLabels": bool(labels), "unit": "%", "calibrated": True, "nTicks": 0,
            "needsCategories": any(p["category"].startswith("Lát ") for p in points)}

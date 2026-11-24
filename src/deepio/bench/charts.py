from __future__ import annotations

import csv
import json
import re
import unicodedata
from pathlib import Path

from ..schema import Chart, Document, Figure

TOL = 0.05


def _n(s: str | None) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", s or "")).lower()


def loadParsed(parsedDir: Path) -> dict[str, Document]:
    docs = {}
    for p in sorted(parsedDir.glob("*.json")):
        d = Document.model_validate_json(p.read_text(encoding="utf-8"))
        docs[d.fileName] = d
    return docs


def _capKey(caption: str | None) -> str:
    m = re.match(r"\s*(Hình|Biểu đồ)\s*(\d+)", caption or "", re.IGNORECASE)
    return f"h{m.group(2)}" if m else _n(caption)[:20]


def _find(doc: Document, caption: str):
    key = _capKey(caption)
    for e in doc.elements:
        if isinstance(e, (Chart, Figure)) and _capKey(e.caption) == key:
            return e
    return None


def _findByPage(doc: Document, g: dict):
    cats = {_n(c) for c in g["categories"]}
    best, bestScore = None, 0
    for e in doc.elements:
        if not isinstance(e, Chart):
            continue
        pages = {loc.page for loc in e.provenance.locations if loc.page}
        if g["page"] not in pages:
            continue
        score = sum(1 for s in e.series for p in s.points if _n(p.category) in cats) + 1
        if score > bestScore:
            best, bestScore = e, score
    return best


def _pairSeries(gold: dict, pred: Chart) -> list[tuple[dict, list]]:
    preds = list(pred.series)
    if len(gold["series"]) == 1 and len(preds) == 1:
        return [(gold["series"][0], preds[0].points)]
    if gold["chartType"] == "pie" and preds:
        return [(gold["series"][0], preds[0].points)]
    out = []
    for gs in gold["series"]:
        m = next((s for s in preds if _n(s.name) == _n(gs["name"])), None)
        if m is None:
            m = next((s for s in preds if _n(gs["name"]) in _n(s.name) or _n(s.name) in _n(gs["name"])), None)
        out.append((gs, m.points if m else []))
    return out


def _ok(pred: float | None, gold: float, scale: float) -> bool:
    if pred is None:
        return False
    if gold == 0:
        return abs(pred) <= TOL * scale
    return abs(pred - gold) <= TOL * abs(gold)


def scoreChart(gold: dict, pred: Chart | None) -> dict:
    nPts = sum(len(s["values"]) for s in gold["series"])
    base = {"detected": pred is not None, "typeOk": False, "points": nPts, "correct": 0, "estimates": 0,
            "allCorrect": False, "pieSumOk": None, "valueSource": None, "predType": None}
    if pred is None:
        return base
    base["typeOk"] = pred.chartType.value == gold["chartType"]
    base["predType"] = pred.chartType.value
    base["valueSource"] = pred.valueSource.value if pred.valueSource else None
    scale = max(abs(v) for s in gold["series"] for v in s["values"]) or 1.0
    correct = est = 0
    for gs, pts in _pairSeries(gold, pred):
        byCat = {_n(p.category): p for p in pts}
        for i, (cat, gv) in enumerate(zip(gold["categories"], gs["values"])):
            p = byCat.get(_n(cat))
            if p is None and len(pts) == len(gold["categories"]):
                p = pts[i]
            if p is None:
                continue
            correct += _ok(p.value, gv, scale)
            est += bool(p.isEstimate)
    base.update(correct=correct, estimates=est, allCorrect=correct == nPts)
    if gold["chartType"] == "pie" and pred.series:
        tot = sum(p.value or 0 for p in pred.series[0].points)
        base["pieSumOk"] = 99 <= tot <= 101
    return base


def branchOf(g: dict) -> str:
    if g["branch"] == "raster":
        return "rasterLabeled" if g["hasDataLabels"] else "rasterUnlabeled"
    return g["branch"]


def runCharts(corpusDir: Path, parsedDir: Path, outDir: Path) -> dict:
    gold = json.loads((corpusDir / "gold/charts.json").read_text(encoding="utf-8"))
    figs = json.loads((corpusDir / "gold/figures.json").read_text(encoding="utf-8"))
    docs = loadParsed(parsedDir)
    rows = []
    for g in gold:
        doc = docs.get(g["file"])
        if doc and g.get("caption"):
            el = _find(doc, g["caption"])
        else:
            el = _findByPage(doc, g) if doc else None
        pred = el if isinstance(el, Chart) else None
        s = scoreChart(g, pred)
        rows.append({"chartId": g["chartId"], "file": g["file"], "branch": branchOf(g), "goldType": g["chartType"],
                     "hasDataLabels": g["hasDataLabels"], "flags": ",".join(pred.flags) if pred else "", **s})
    figRows = []
    for f in figs:
        doc = docs.get(f["file"])
        el = _find(doc, f["caption"]) if doc else None
        figRows.append({"figureId": f["figureId"], "file": f["file"],
                        "predicted": "chart" if isinstance(el, Chart) else ("figure" if isinstance(el, Figure) else "missing")})
    outDir.mkdir(parents=True, exist_ok=True)
    with (outDir / "charts.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    def agg(rs: list[dict]) -> dict:
        if not rs:
            return {"n": 0}
        pts = sum(r["points"] for r in rs)
        return {"n": len(rs), "detected": sum(r["detected"] for r in rs), "typeOk": sum(r["typeOk"] for r in rs),
                "relaxedAccuracy": round(sum(r["correct"] for r in rs) / pts, 6) if pts else None,
                "chartsAllCorrect": sum(r["allCorrect"] for r in rs), "points": pts,
                "estimateShare": round(sum(r["estimates"] for r in rs) / pts, 4) if pts else None}

    branches = ("chartXml", "vector", "rasterLabeled", "rasterUnlabeled")
    confusion: dict[str, dict[str, int]] = {}
    for r in rows:
        confusion.setdefault(r["goldType"], {}).setdefault(r["predType"] or "none", 0)
        confusion[r["goldType"]][r["predType"] or "none"] += 1
    pies = [r for r in rows if r["goldType"] == "pie" and r["pieSumOk"] is not None]
    summary = {"all": agg(rows), "byBranch": {b: agg([r for r in rows if r["branch"] == b]) for b in branches},
               "byType": {t: agg([r for r in rows if r["goldType"] == t]) for t in ("bar", "stackedBar", "line", "pie")},
               "confusion": confusion, "pieSumOk": {"ok": sum(r["pieSumOk"] for r in pies), "n": len(pies)},
               "nonChartFigures": {"n": len(figRows), "rejected": sum(r["predicted"] == "figure" for r in figRows),
                                   "rows": figRows}}
    (outDir / "charts.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary

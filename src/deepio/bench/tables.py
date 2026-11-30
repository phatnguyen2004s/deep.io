from __future__ import annotations

import csv
import json
import statistics
import time
from functools import lru_cache
from pathlib import Path

from ..schema import Document, SourceFormat, Table
from .tableMetrics import cellScores, fillGrid, gridFromHtml, shape, teds

TOOLS = ("docling", "deepio", "mineru")


def _cellsOf(t: Table) -> list[dict]:
    return [{"row": c.row, "col": c.col, "rowSpan": c.rowSpan, "colSpan": c.colSpan, "text": c.text} for c in t.cells]


def _pagesOf(t: Table) -> list[int]:
    pages = {c.page for c in t.cells if c.page} | {loc.page for loc in t.provenance.locations if loc.page}
    return sorted(pages)


def predDocling(pdf: Path) -> list[dict]:
    from docling_core.types.doc import TableItem

    from ..ingest.parsers.pdfParser import _converter

    ddoc = _converter().convert(str(pdf)).document
    out = []
    for item, _ in ddoc.iterate_items():
        if not isinstance(item, TableItem):
            continue
        cells, seen = [], set()
        for c in item.data.table_cells:
            r, k = c.start_row_offset_idx, c.start_col_offset_idx
            if (r, k) in seen:
                continue
            rs = max(1, c.end_row_offset_idx - r)
            cs = max(1, c.end_col_offset_idx - k)
            for i in range(r, r + rs):
                for j in range(k, k + cs):
                    seen.add((i, j))
            cells.append({"row": r, "col": k, "rowSpan": rs, "colSpan": cs, "text": c.text or ""})
        out.append({"pages": [item.prov[0].page_no] if item.prov else [], "cells": cells})
    return out


def _doc(path: Path, fmt: str) -> Document:
    return Document(docId="dbench" + path.stem[:20], fileName=path.name, fileHash="-", sourceFormat=SourceFormat(fmt))


@lru_cache(maxsize=1)
def _vlm():
    from ..models.registry import getVlm
    from ..settings import loadSettings

    return getVlm(loadSettings()) if loadSettings().get("ingest.useVlm", True) else None


def predDeepio(path: Path) -> list[dict]:
    fmt = path.suffix[1:].lower()
    doc = _doc(path, fmt)
    if fmt == "pdf":
        from ..ingest.parsers.pdfParser import PdfParser

        PdfParser(vlm=_vlm()).parse(path, doc)
    elif fmt == "docx":
        from ..ingest.parsers.docxParser import DocxParser

        DocxParser(vlm=_vlm()).parse(path, doc)
    else:
        from ..ingest.parsers.txtParser import TxtParser

        TxtParser().parse(path, doc)
    return [{"pages": _pagesOf(e), "cells": _cellsOf(e), "flags": e.flags, "caption": e.caption}
            for e in doc.elements if isinstance(e, Table)]


def predMineru(jsonPath: Path) -> list[dict]:
    if not jsonPath.exists():
        return []
    data = json.loads(jsonPath.read_text(encoding="utf-8"))
    out = []

    def walk(o, page):
        if isinstance(o, dict):
            for v in o.values():
                if isinstance(v, str) and v.lstrip().startswith("<table"):
                    out.append({"pages": [page], "cells": gridFromHtml(v)})
                else:
                    walk(v, page)
        elif isinstance(o, list):
            for v in o:
                walk(v, page)

    for i, pg in enumerate(data.get("pages", []), 1):
        walk(pg, i)
    return out


def _match(golds: list[dict], preds: list[dict]) -> list[tuple[dict, dict | None, float]]:
    preds = [{**p, "cells": fillGrid(p["cells"])} for p in preds]
    golds = [{**g, "cells": fillGrid(g["cells"])} for g in golds]
    used: set[int] = set()
    res = []
    for g in golds:
        gp = set(g["pages"])
        best, bestS = None, -1.0
        for i, p in enumerate(preds):
            if i in used or (gp and p["pages"] and not gp & set(p["pages"])):
                continue
            s = teds(p["cells"], g["cells"], structureOnly=True)
            if s > bestS:
                best, bestS = i, s
        if best is not None:
            used.add(best)
        res.append((g, preds[best] if best is not None else None, bestS))
    return res


def _score(g: dict, p: dict | None) -> dict:
    if p is None:
        return {"teds": 0.0, "tedsStruct": 0.0, "adjF1": 0.0, "contentF1": 0.0, "shapeOk": False, "found": False}
    sc = cellScores(p["cells"], g["cells"])
    return {"teds": teds(p["cells"], g["cells"]), "tedsStruct": teds(p["cells"], g["cells"], structureOnly=True),
            "adjF1": sc["adjF1"], "contentF1": sc["contentF1"],
            "shapeOk": shape(p["cells"]) == (g["nRows"], g["nCols"]), "found": True}


def runTables(corpusDir: Path, outDir: Path, mineruDir: Path | None = None) -> dict:
    gold = json.loads((corpusDir / "gold/tables.json").read_text(encoding="utf-8"))
    pdfView = corpusDir / "pdfView"
    viewPages = _viewPages(corpusDir, gold)
    rows, timing = [], dict.fromkeys(TOOLS, 0.0)
    byFile: dict[str, list[dict]] = {}
    for g in gold:
        byFile.setdefault(g["file"], []).append(g)
    native = []
    for fileName, golds in byFile.items():
        stem = Path(fileName).stem
        fmt = Path(fileName).suffix[1:]
        if fmt in ("docx", "txt"):
            preds = predDeepio(corpusDir / "docs" / fileName)
            for g, p, _ in _match([{**x, "pages": []} for x in golds], preds):
                native.append({"tableId": g["tableId"], "format": fmt, **_score(g, p)})
        if fmt == "txt":
            continue
        pdf = pdfView / f"{stem}.pdf"
        view = [{**g, "pages": viewPages[g["tableId"]]} for g in golds]
        preds = {}
        for tool in TOOLS:
            t0 = time.perf_counter()
            if tool == "docling":
                preds[tool] = predDocling(pdf)
            elif tool == "deepio":
                preds[tool] = predDeepio(pdf)
            else:
                preds[tool] = predMineru((mineruDir or outDir / "mineru") / f"{stem}.json")
            timing[tool] += time.perf_counter() - t0
        for tool in TOOLS:
            for g, p, _ in _match(view, preds[tool]):
                s = _score(g, p)
                exp = g.get("expectFlags") or []
                s["expectOk"] = all(any(f.startswith(e) for f in (p or {}).get("flags", [])) for e in exp) if exp else None
                rows.append({"tool": tool, "tableId": g["tableId"], "file": fileName, "sourceFormat": fmt,
                             "multiPage": len(g["pages"]) > 1 or "multiPage" in g["cases"],
                             "cases": ",".join(g["cases"]), "goldRows": g["nRows"],
                             "predRows": shape(p["cells"])[0] if p else 0,
                             "flags": ",".join(p.get("flags", [])) if p else "", **s})
    outDir.mkdir(parents=True, exist_ok=True)
    with (outDir / "tables.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    summary = {"nGold": len(gold), "nPdfView": len({r["tableId"] for r in rows}), "tools": {}, "native": _agg(native),
               "nativeByFormat": {fmt: _agg([r for r in native if r["format"] == fmt]) for fmt in ("docx", "txt")},
               "seconds": {k: round(v, 1) for k, v in timing.items()}}
    for tool in TOOLS:
        rs = [r for r in rows if r["tool"] == tool]
        summary["tools"][tool] = {"all": _agg(rs), "multiPage": _agg([r for r in rs if r["multiPage"]]),
                                  "singlePage": _agg([r for r in rs if not r["multiPage"]]),
                                  "mergedCells": _agg([r for r in rs if "mergedCells" in r["cases"]]),
                                  "stitchRate": _rate([r for r in rs if r["multiPage"]])}
    flagRows = [r for r in rows if r["tool"] == "deepio"]
    summary["deepioChecks"] = {
        "totalsOk": sum("totalsOk" in r["flags"] for r in flagRows),
        "totalMismatch": sum("totalMismatch" in r["flags"] or "totalColMismatch" in r["flags"] for r in flagRows),
        "withTotals": sum("totalRow" in r["cases"] for r in flagRows),
        "numberFormatVi": sum("numberFormat:vi" in r["flags"] for r in flagRows),
        "numberFormatMixed": sum("numberFormat:mixed" in r["flags"] for r in flagRows),
        "unparsedNumber": sum("unparsedNumber" in r["flags"] for r in flagRows),
        "rowSequenceGap": sum("rowSequenceGap" in r["flags"] for r in flagRows),
    }
    exp = [r for r in rows if r["tool"] == "deepio" and r.get("expectOk") is not None]
    summary["expectFlags"] = {"n": len(exp), "ok": sum(1 for r in exp if r["expectOk"]),
                              "rows": [{"tableId": r["tableId"], "ok": r["expectOk"], "flags": r["flags"]} for r in exp]}
    summary["imageTables"] = {t: _agg([r for r in rows if r["tool"] == t and "imageTable" in r["cases"]]) for t in TOOLS}
    summary["native"]["rows"] = native
    (outDir / "tables.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def _agg(rs: list[dict]) -> dict:
    if not rs:
        return {"n": 0}
    def m(k: str) -> float:
        return round(statistics.mean(r[k] for r in rs), 4)

    return {"n": len(rs), "teds": m("teds"), "tedsStruct": m("tedsStruct"), "adjF1": m("adjF1"),
            "contentF1": m("contentF1"), "shapeOk": sum(r["shapeOk"] for r in rs), "found": sum(r["found"] for r in rs)}


def _rate(rs: list[dict]) -> dict:
    ok = sum(1 for r in rs if r["shapeOk"])
    return {"ok": ok, "n": len(rs), "rate": round(ok / len(rs), 4) if rs else None}


def _viewPages(corpusDir: Path, gold: list[dict]) -> dict[str, list[int]]:
    import pymupdf

    out = {}
    cache: dict[str, pymupdf.Document] = {}
    for g in gold:
        if g["file"].endswith(".txt"):
            continue
        stem = Path(g["file"]).stem
        doc = cache.setdefault(stem, pymupdf.open(corpusDir / "pdfView" / f"{stem}.pdf"))
        if g["file"].endswith(".pdf"):
            out[g["tableId"]] = g["pages"]
            continue
        body = [c["text"] for c in g["cells"] if not c["isHeader"] and len(c["text"]) > 3]
        found: set[int] = set()
        start = 0
        for probe in [g["caption"][:30]] + (body[:1] + body[-1:]):
            for i in range(start, len(doc)):
                if doc[i].search_for(probe):
                    found.add(i + 1)
                    start = start or i
                    break
        out[g["tableId"]] = list(range(min(found), max(found) + 1)) if found else []
    return out

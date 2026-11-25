from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .qa import _norm, contains

_WS = re.compile(r"\s+")
_NONW = re.compile(r"[^\w%]+")
CELL = re.compile(r"^\s*[^=\n]*?=\s*(.+)$", re.MULTILINE)

STAGES = {
    "pageSpan": ("Gắn trích dẫn", "Đoạn trải nhiều trang; trích dẫn lấy trang đầu, câu trích nằm ở trang khác"),
    "laterElement": ("Gắn trích dẫn", "Nguồn gồm nhiều phần tử; trích dẫn lấy phần tử đầu, câu trích nằm ở phần tử sau"),
    "tableCell": ("Gắn trích dẫn", "Câu trích là ô bảng; trang lấy theo ô khớp đầu tiên, không phải ô chứa đáp án"),
    "otherPassage": ("Truy hồi và sinh", "Câu trích có thật nhưng nằm ở trang khác, không chứa đáp án"),
    "goldIncomplete": ("Gold", "Trang được trích cũng chứa đáp án; gold chỉ ghi một trang"),
    "paraphrase": ("Sinh", "Câu trích không khớp nguyên văn với tài liệu"),
    "noPdf": ("Định dạng", "Tài liệu không phải PDF; trang lấy từ bản dựng PDF của DOCX"),
}


def _key(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").lower().replace("­", "")
    s = re.sub(r"-\s*\n\s*", "", s)
    return _NONW.sub(" ", s).strip()


def _pieces(quote: str) -> list[str]:
    vals = [m.group(1) for m in CELL.finditer(quote)] if "=" in quote else []
    parts = vals or [quote]
    out = []
    for p in parts:
        k = _key(p)
        if len(k) >= 6:
            out.append(k)
    return out


def _windows(k: str, size: int = 40) -> list[str]:
    if len(k) <= size:
        return [k]
    step = max(10, size // 2)
    return [k[i : i + size] for i in range(0, len(k) - size + 1, step)]


def pageTexts(pdfPath: Path) -> list[str]:
    import fitz

    with fitz.open(pdfPath) as doc:
        return [_key(p.get_text()) for p in doc]


def locateQuote(quote: str, pages: list[str]) -> list[int]:
    pieces = _pieces(quote)
    if not pieces:
        return []
    scores = []
    for i, txt in enumerate(pages):
        hit = tot = 0
        for p in pieces:
            for w in _windows(p):
                tot += 1
                hit += w in txt
        scores.append(hit / tot if tot else 0)
    best = max(scores) if scores else 0
    if best < 0.5:
        return []
    return [i + 1 for i, s in enumerate(scores) if s >= best - 1e-9]


def _goldPages(row: dict, gold: dict) -> list[int]:
    g = gold.get(row["id"], {})
    return g.get("pages") or ([row["goldPage"]] if row.get("goldPage") else [])


def _answerOnPage(g: dict, text: str) -> bool:
    groups = g.get("mustContain") or []
    return bool(groups) and all(any(len(v) >= 3 and contains(text, _norm(v)) for v in grp) for grp in groups)


def classify(cit: dict, row: dict, g: dict, pages: list[str] | None, rawPages: list[str] | None) -> tuple[str, list[int]]:
    if pages is None:
        return "noPdf", []
    found = locateQuote(cit["quote"], pages)
    gp = set(_goldPages(row, {row["id"]: g}))
    if not found:
        return "paraphrase", []
    onCited = cit["page"] in found
    if gp & set(found) and not onCited:
        if "=" in cit["quote"]:
            return "tableCell", found
        near = any(abs(p - (cit["page"] or 0)) == 1 for p in gp & set(found))
        return ("pageSpan" if near else "laterElement"), found
    if rawPages and cit["page"] and 0 < cit["page"] <= len(rawPages) and _answerOnPage(g, rawPages[cit["page"] - 1]):
        return "goldIncomplete", found
    return "otherPassage", found


def runCiteDiag(qaPath: Path, questionsPath: Path, docsDir: Path, outDir: Path) -> dict:
    import fitz

    data = json.loads(qaPath.read_text(encoding="utf-8"))
    gold = {g["id"]: g for g in json.loads(questionsPath.read_text(encoding="utf-8"))}
    cache: dict[str, tuple[list[str] | None, list[str] | None]] = {}

    def load(fileName: str):
        if fileName not in cache:
            p = docsDir / fileName
            if p.suffix.lower() != ".pdf" or not p.exists():
                cache[fileName] = (None, None)
            else:
                with fitz.open(p) as doc:
                    raw = [_norm(_WS.sub(" ", pg.get_text())) for pg in doc]
                cache[fileName] = (pageTexts(p), raw)
        return cache[fileName]

    rows = []
    total = good = goodDoc = 0
    for r in data["rows"]:
        if r["type"] == "none":
            continue
        g = gold.get(r["id"], {})
        gp = _goldPages(r, gold)
        for c in r["citations"]:
            total += 1
            if c["file"] != r["goldFile"]:
                continue
            goodDoc += 1
            if not gp or c["page"] in gp:
                good += 1
                continue
            pages, raw = load(c["file"])
            cat, found = classify(c, r, g, pages, raw)
            rows.append({"id": r["id"], "type": r["type"], "file": c["file"], "goldPages": gp, "citedPage": c["page"],
                         "quotePages": found, "category": cat, "stage": STAGES[cat][0], "why": STAGES[cat][1],
                         "quote": c["quote"][:160]})
    byCat = Counter(x["category"] for x in rows)
    byStage = Counter(x["stage"] for x in rows)
    summary = {"citations": total, "goodDoc": goodDoc, "goodPage": good, "wrongPage": len(rows),
               "byCategory": dict(byCat.most_common()), "byStage": dict(byStage.most_common())}
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "citeDiag.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    with (outDir / "citeDiag.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "loai", "tai_lieu", "trang_chuan", "trang_trich", "trang_co_cau_trich", "nhom", "khau", "ly_do",
                    "cau_trich"])
        for x in rows:
            w.writerow([x["id"], x["type"], x["file"], x["goldPages"], x["citedPage"], x["quotePages"], x["category"],
                        x["stage"], x["why"], x["quote"]])
    return summary

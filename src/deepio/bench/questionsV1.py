from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from ..ingest.enrich.entities import entityKeys, extractEntities

SKILLS = {
    "textFact": "Tra cứu văn bản",
    "tableLookup": "Tra một ô bảng",
    "tableCalc": "Tính toán trên bảng (tổng, chênh lệch, lớn nhất)",
    "tableMultiPage": "Bảng trải nhiều trang",
    "chartRead": "Đọc giá trị biểu đồ",
    "chartCompare": "So sánh, xu hướng trên biểu đồ",
    "entityExact": "Mã định danh (CVE, IP, hash, tên miền)",
    "unanswerable": "Không có đáp án trong kho",
}
CALC = re.compile(r"tổng|cộng lại|chênh lệch|trung bình|nhiều nhất|ít nhất|cao nhất|thấp nhất|lớn nhất|nhỏ nhất|"
                  r"tăng bao nhiêu|giảm bao nhiêu|gấp|hơn bao nhiêu|kém bao nhiêu", re.IGNORECASE)
COMPARE = re.compile(r"nhiều nhất|ít nhất|cao nhất|thấp nhất|lớn nhất|nhỏ nhất|xu hướng|tăng|giảm|so với|chênh",
                     re.IGNORECASE)
ENTITY_KINDS = ("cve", "ipv4", "ipv6", "md5", "sha1", "sha256", "domain")


def _multiPageTables(goldTables: list[dict]) -> dict[str, list[tuple[int, int]]]:
    out: dict[str, list[tuple[int, int]]] = {}
    for t in goldTables:
        pages = t.get("pages") or []
        if "multiPage" in (t.get("cases") or []) or len(set(pages)) > 1:
            out.setdefault(t["file"], []).append((min(pages) if pages else 1, max(pages) if pages else 99))
    return out


def skillOf(g: dict, multi: dict[str, list[tuple[int, int]]]) -> str:
    if g.get("skill"):
        return g["skill"]
    if g["type"] == "none":
        return "unanswerable"
    keys = [k for k in entityKeys(extractEntities(g["question"], withPeriods=False)) if k.split(":")[0] in ENTITY_KINDS]
    if keys:
        return "entityExact"
    if g["type"] == "chart":
        return "chartCompare" if COMPARE.search(g["question"]) else "chartRead"
    if g["type"] == "table":
        if CALC.search(g["question"]):
            return "tableCalc"
        pages = g.get("pages") or [g.get("page")]
        for lo, hi in multi.get(g["file"], []):
            if any(p and lo < p <= hi for p in pages) or len([p for p in pages if p]) > 1:
                return "tableMultiPage"
        return "tableLookup"
    return "textFact"


def label(questions: list[dict], goldTables: list[dict]) -> list[dict]:
    multi = _multiPageTables(goldTables)
    return [{**g, "skill": skillOf(g, multi)} for g in questions]


def build(corpus: Path, extra: Path | None, out: Path) -> dict:
    qs = json.loads((corpus / "questions.json").read_text(encoding="utf-8"))
    tg = corpus / "gold" / "tables.json"
    gold = json.loads(tg.read_text(encoding="utf-8")) if tg.exists() else []
    if extra and extra.exists():
        qs += json.loads(extra.read_text(encoding="utf-8"))
    rows = label(qs, gold)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"questions": len(rows), "bySkill": dict(Counter(r["skill"] for r in rows)),
            "byType": dict(Counter(r["type"] for r in rows)), "bySplit": dict(Counter(r.get("split") for r in rows))}

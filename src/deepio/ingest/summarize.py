from __future__ import annotations

import json

from ..schema import Table
from ..settings import loadSettings
from ..utils.hashing import sha256Text


def deterministicSummary(t: Table) -> str:
    cols = list(dict.fromkeys(" / ".join(c.colPath) for c in t.cells if not c.isHeader and c.colPath))
    rows = list(dict.fromkeys(" / ".join(c.rowPath) for c in t.cells if not c.isHeader and c.rowPath))
    parts = [t.caption or "Bảng"]
    if cols:
        parts.append("Các cột: " + "; ".join(cols[:20]) + ".")
    if rows:
        more = f" và {len(rows) - 15} hàng khác" if len(rows) > 15 else ""
        parts.append("Các hàng: " + "; ".join(rows[:15]) + more + ".")
    return " ".join(parts)


def llmSummary(t: Table, llm) -> tuple[str, str]:
    cacheDir = loadSettings().path("paths.cacheDir") / "tableSummary"
    cacheDir.mkdir(parents=True, exist_ok=True)
    key = sha256Text("tableSummary.v1|" + (t.contentHtml or ""))
    f = cacheDir / f"{key}.json"
    rel = f"tableSummary/{key}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))["summary"], rel
    tpl = (loadSettings().path("paths.promptsDir") / "tableSummary.v1.j2").read_text(encoding="utf-8")
    resp = llm.chat([{"role": "user", "content": tpl.replace("{{ caption }}", t.caption or "")
                      .replace("{{ table }}", t.text[:6000])}], maxTokens=300)
    summary = resp.text.strip()
    f.write_text(json.dumps({"summary": summary}, ensure_ascii=False), encoding="utf-8")
    return summary, rel


def summarizeTables(tables: list[Table], llm=None) -> list[str]:
    cacheFiles = []
    for t in tables:
        base = deterministicSummary(t)
        if llm is None:
            t.summaryText = base
            continue
        summary, rel = llmSummary(t, llm)
        t.summaryText = base + " " + summary
        cacheFiles.append(rel)
    return cacheFiles

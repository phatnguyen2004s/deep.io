from __future__ import annotations

import json
from pathlib import Path

from .qa import _citeOk, summarize


def replayTableCitations(qaPath: Path, questionsPath: Path) -> dict:
    from ..query.cite import _cellByText
    from ..schema import Table
    from ..store.db import Store

    store = Store()
    gold = {g["id"]: g for g in json.loads(questionsPath.read_text(encoding="utf-8"))}
    data = json.loads(qaPath.read_text(encoding="utf-8"))
    changed = []
    for r in data["rows"]:
        g = gold.get(r["id"], {})
        for c in r.get("citations", []):
            if not c.get("elementId") or "=" in c["quote"]:
                continue
            el = store.getElement(c["elementId"])
            if not isinstance(el, Table):
                continue
            cell = _cellByText(c["quote"], el)
            if cell is None or not cell.page or cell.page == c["page"]:
                continue
            changed.append({"id": r["id"], "from": c["page"], "to": cell.page})
            c["pageBeforeReplay"], c["page"] = c["page"], cell.page
        if r["type"] != "none" and r.get("citations") is not None and "citeGood" in r:
            r["citeGood"] = sum(1 for c in r["citations"] if _citeOk(type("C", (), {"fileName": c["file"], "page": c["page"]})(), g or {"file": r["goldFile"], "page": r["goldPage"]}))
    data["summary"] = summarize(data["rows"])
    data["citationReplay"] = {"rule": "query/cite.py _cellByText", "changed": changed}
    qaPath.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"changed": changed, "citationPrecision": data["summary"]["citationPrecision"]}

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ..schema import Document


def exportCorpus(parsedDir: Path, outDir: Path) -> dict:
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "documentSchema.json").write_text(json.dumps(Document.model_json_schema(), ensure_ascii=False, indent=1),
                                                encoding="utf-8")
    rows, bad = [], []
    for p in sorted(parsedDir.glob("*.json")):
        raw = p.read_text(encoding="utf-8")
        try:
            doc = Document.model_validate_json(raw)
        except ValidationError as e:
            bad.append({"file": p.name, "error": str(e)[:300]})
            continue
        stem = Path(doc.fileName).stem
        (outDir / f"{stem}.json").write_text(json.dumps(doc.toJsonDict(), ensure_ascii=False, indent=1), encoding="utf-8")
        kinds = Counter(e.elementType.value for e in doc.elements)
        noProv = sum(1 for e in doc.elements if not e.provenance.locations)
        located = sum(1 for e in doc.elements if e.provenance.shownPageStart is not None
                      or any(loc.lineStart for loc in e.provenance.locations))
        rows.append({"fileName": doc.fileName, "docId": doc.docId, "format": doc.sourceFormat.value,
                     "schemaVersion": doc.schemaVersion, "pages": len(doc.pages), "elements": len(doc.elements),
                     **{k: kinds.get(k, 0) for k in ("heading", "paragraph", "listItem", "table", "chart", "figure")},
                     "located": located, "withoutProvenance": noProv})
    summary = {"documents": len(rows), "invalid": bad, "elements": sum(r["elements"] for r in rows),
               "located": sum(r["located"] for r in rows), "rows": rows}
    (outDir / "index.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary

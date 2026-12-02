from __future__ import annotations

import re

from ..ingest.enrich.numbers import numbersInText
from ..ingest.tables.build import cellLine
from ..ingest.tables.label import fold, labelKeys, tableLabels
from ..schema import Table
from .context import Source, _loc, _tableMarkdown

QUOTED = re.compile(r"[\"“”']([^\"“”']{3,80})[\"“”']")
ROW_NO = re.compile(r"\b(?:stt|so thu tu|chi dau so|dong so|hang so|muc so)\s*(\d{1,4})\b")
MAX_ROWS = 6
PREVIEW_ROWS = 5


def _rowKeys(t: Table, row: int) -> list[str]:
    out = []
    for c in t.cells:
        if c.row != row or c.isHeader or not c.text:
            continue
        k = fold(c.text)
        if len(k) >= 4 and any(ch.isalpha() for ch in k) and (not any(ch.isdigit() for ch in k) or len(k) >= 8):
            out.append(k)
    return out


def _hit(key: str, fq: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(key)}(?!\w)", fq) is not None


def matchRows(t: Table, question: str) -> list[int]:
    fq = fold(question)
    rows = sorted({c.row for c in t.cells if not c.isHeader})
    scored = []
    for r in rows:
        keys = [k for k in _rowKeys(t, r) if _hit(k, fq)]
        if keys:
            scored.append((-max(len(k) for k in keys), r))
    for n in ROW_NO.findall(fq):
        for r in rows:
            first = next((c for c in sorted(t.cells, key=lambda c: c.col) if c.row == r and c.text.strip()), None)
            if first is not None and first.text.strip() == n:
                scored.append((-100, r))
    return list(dict.fromkeys(r for _, r in sorted(scored)))[:MAX_ROWS]


def matchColumns(t: Table, question: str) -> list[int]:
    want = [fold(x) for x in QUOTED.findall(question or "")]
    if not want:
        return []
    names: dict[int, str] = {}
    for c in t.cells:
        if not c.isHeader and c.colPath:
            names.setdefault(c.col, fold(" / ".join(c.colPath)))
    out = []
    for w in want:
        exact = [col for col, n in names.items() if n == w or n.endswith("/ " + w)]
        loose = [col for col, n in names.items() if w in n or (len(n) >= 6 and n in w)]
        pick = exact or (loose if len(loose) == 1 else [])
        out += [col for col in pick if col not in out]
    return out


class TableIndex:
    def __init__(self, store):
        self.store = store
        self.cache: dict[str, tuple[list[Table], dict[str, str]]] = {}

    def tables(self, docId: str) -> tuple[list[Table], dict[str, str]]:
        if docId not in self.cache:
            doc = self.store.loadDocument(docId)
            els = doc.elements if doc else []
            self.cache[docId] = ([e for e in els if isinstance(e, Table) and e.cells], tableLabels(els))
        return self.cache[docId]

    def find(self, question: str, docIds: list[str]) -> tuple[Table, str] | None:
        want = labelKeys(question)
        if not want:
            return None
        for d in dict.fromkeys(docIds):
            tables, labels = self.tables(d)
            for t in tables:
                if labelKeys(labels.get(t.elementId, "")) & want:
                    return t, labels[t.elementId]
        return None


def lookupSource(index: TableIndex, question: str, sources: list[Source], calc: bool) -> tuple[Source, dict] | None:
    docIds = [e.docId for s in sources for e in s.elements]
    found = index.find(question, docIds)
    if found is None:
        return None
    t, label = found
    rows = matchRows(t, question)
    if not rows and not calc:
        return None
    cols = matchColumns(t, question)
    info = {"table": t.elementId, "label": label, "rows": rows, "cols": cols}
    if rows:
        sel = [c for r in rows for c in sorted(t.cells, key=lambda c: c.col) if c.row == r and not c.isHeader and c.text]
        note = "(Các hàng khớp câu hỏi, tra trực tiếp trong bảng gốc)"
    else:
        dataRows = sorted({c.row for c in t.cells if not c.isHeader})
        keep = set(dataRows[:PREVIEW_ROWS])
        sel = [c for c in sorted(t.cells, key=lambda c: (c.row, c.col)) if c.row in keep and not c.isHeader and c.text]
        note = f"(Bảng có {len(dataRows)} hàng; đây là {len(keep)} hàng đầu, phép tính dùng toàn bộ bảng)"
    body = f"{label or t.caption or 'Bảng'}\n{note}\n{_tableMarkdown(t, sel)}"
    facts = []
    if rows and cols:
        for r in rows:
            name = next((c.text for c in t.cells if c.row == r and not c.isHeader and fold(c.text) in fold(question)), "")
            for col in cols:
                cell = next((c for c in t.cells if c.row == r and c.col == col and not c.isHeader), None)
                if cell is not None and cell.text.strip():
                    facts.append(f"{name or f'hàng {r}'} · {' / '.join(cell.colPath)} = {cell.text.strip()}")
    if facts:
        body += "\nGIÁ TRỊ TRA ĐÚNG Ô (hàng × cột được nêu trong câu hỏi):\n" + "\n".join(f"- {f}" for f in facts)
    info["facts"] = facts
    loc = _loc(t)
    header = f"[S0] {t.provenance.fileName}" + (f" | {loc}" if loc else "") + f" | Bảng: {label or t.caption or ''}"
    src = Source(sid="S0", elementIds=[t.elementId], elements=[t], chunkIds=[], fileName=t.provenance.fileName,
                 header=header, body=body, display=body, cells={cellLine(c): c for c in sel},
                 numbers=numbersInText(body))
    return src, info


def withLookup(src: Source, sources: list[Source]) -> list[Source]:
    out = [src] + sources
    for i, s in enumerate(out, 1):
        s.sid = f"S{i}"
        s.header = re.sub(r"^\[S\d+\]", f"[S{i}]", s.header)
    return out

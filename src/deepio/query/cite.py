from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

from ..schema import Citation, Table
from .context import Source
from .locate import QuoteLocator, overlap

_WS = re.compile(r"\s+")
PAIR = re.compile(r"\s*([^=\n]+?)\s*=\s*(\S+)")


def _n(s: str) -> str:
    return _WS.sub(" ", s.lower()).strip()


def _cellFor(key: str, cells: dict) -> object | None:
    exact = None
    suffix = None
    for line, cell in cells.items():
        lk = _n(line.rpartition("=")[0])
        if lk == key:
            exact = cell
            break
        if suffix is None and key and lk.endswith(" / " + key):
            suffix = cell
    return exact or suffix


def _cellByText(quote: str, table: Table):
    best, score = None, 0.0
    for c in table.cells:
        if c.isHeader or not c.text or len(c.text) < 4:
            continue
        sc = overlap(quote, c.text) if len(quote) <= len(c.text) * 1.5 else overlap(c.text, quote)
        if sc > score:
            best, score = c, sc
    return best if score >= 0.6 else None


def _rowByMarkdown(quote: str, table: Table):
    parts = {_n(x) for x in quote.split("|") if _n(x)}
    if len(parts) < 2:
        return None
    rows: dict[int, list] = {}
    for c in table.cells:
        if not c.isHeader and c.text:
            rows.setdefault(c.row, []).append(c)
    best, score = None, 0
    for cells in rows.values():
        hit = sum(1 for c in cells if _n(c.text) in parts)
        if hit > score:
            best, score = cells, hit
    return best if score >= max(2, len(parts) // 2) else None


def attach(rawCitations: list[dict], sources: dict[str, Source], locator: QuoteLocator | None = None) -> list[Citation]:
    locator = locator or QuoteLocator()
    out = []
    for c in rawCitations:
        src = sources.get(c["sourceId"])
        if src is None:
            continue
        quote = c.get("quote", "")
        el = locator.bestElement(src.elements, quote)
        page, bbox = locator.place(el, quote) if not isinstance(el, Table) else \
            (el.provenance.shownPageStart, el.provenance.shownBbox)
        cit = Citation(sourceId=c["sourceId"], quote=quote, elementId=el.elementId, docId=el.docId,
                       fileName=el.provenance.fileName, page=page, bbox=bbox)
        row = _rowByMarkdown(quote, el) if isinstance(el, Table) and quote.count("|") >= 2 else None
        if row:
            cit.cellIds = [c.cellId for c in row]
            page = next((c.page for c in row if c.page), None)
            cit.page = page or cit.page
            cit.bbox = next((c.bbox for c in row if c.bbox), None) or cit.bbox
        elif isinstance(el, Table) and "=" not in cit.quote:
            cell = _cellByText(quote, el)
            if cell is not None:
                cit.cellIds = [cell.cellId]
                cit.page = cell.page or cit.page
                cit.bbox = cell.bbox or cit.bbox
        if isinstance(el, Table) and "=" in cit.quote:
            for m in PAIR.finditer(cit.quote):
                cell = _cellFor(_n(m.group(1)), src.cells)
                if cell is None:
                    continue
                if cell.cellId not in cit.cellIds:
                    cit.cellIds.append(cell.cellId)
                if len(cit.cellIds) == 1 and cell.page is not None:
                    cit.page = cell.page
                    cit.bbox = cell.bbox or cit.bbox
        out.append(cit)
    return out


_TOKEN = re.compile(r"[\w./:@\-\[\]]+", re.UNICODE)
_KEY = re.compile(r"\d|[A-Z]{2,}|\[\.\]|@")
_STOP = {"của", "và", "các", "là", "có", "được", "trong", "cho", "theo", "với", "này", "đó", "một", "những", "từ", "tại",
         "về", "khi", "để", "the", "of", "and", "to", "in", "a", "is", "for"}


def _tokens(text: str) -> list[str]:
    return [t.strip(".,:;") for t in _TOKEN.findall(unicodedata.normalize("NFC", text or "")) if t.strip(".,:;")]


def _keys(text: str) -> set[str]:
    return {t.lower().rstrip(".") for t in _tokens(text) if _KEY.search(t) and len(t) >= 2}


def _shingles(text: str) -> set[str]:
    ws = [t.lower() for t in _tokens(text)]
    return {f"{a} {b}" for a, b in pairwise(ws) if not (a in _STOP and b in _STOP)}


def pruneCitations(raw: list[dict], answer: str, order: list[str]) -> list[dict]:
    if len(raw) <= 1:
        return raw
    rank = {sid: i for i, sid in enumerate(order)}
    ranked = sorted(enumerate(raw), key=lambda x: (rank.get(x[1].get("sourceId"), 99), x[0]))
    ansKeys, ansSh = _keys(answer), _shingles(answer)
    keptKeys: set[str] = set()
    keptSh: set[str] = set()
    keptSids: set[str] = set()
    keep: list[int] = []
    for i, c in ranked:
        q = c.get("quote", "")
        ks = _keys(q) & ansKeys
        sh = _shingles(q) & ansSh
        newKeys = ks - keptKeys
        newSh = sh - keptSh
        sameSrc = c.get("sourceId") in keptSids and (ks or len(sh) >= 2)
        if newKeys or sameSrc or (not ks and len(newSh) >= 3) or not keep and (ks or sh):
            keep.append(i)
            keptKeys |= ks
            keptSh |= sh
            keptSids.add(c.get("sourceId"))
    if not keep:
        return raw
    return [raw[i] for i in sorted(keep)]


def dropMarkers(answer: str, keptSids: set[str]) -> str:
    out = re.sub(r"\[(S\d+)\]", lambda m: m.group(0) if m.group(1) in keptSids else "", answer)
    return re.sub(r"[ \t]+([.,;:])", r"\1", out)

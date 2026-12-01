from __future__ import annotations

import re
import unicodedata

from ..schema import Chunk, ChunkPayload, Document, Table
from .chunking import _prefix
from .enrich.entities import entityKeys, extractEntities

ROLE = re.compile(r"^(?:(?:KT|TM|TL|Q|TUQ)\.\s*)?(?:[A-ZĐÀ-Ỹ ]+\s)?(BỘ TRƯỞNG|THỨ TRƯỞNG|CHỦ TỊCH|PHÓ CHỦ TỊCH|GIÁM ĐỐC|PHÓ GIÁM ĐỐC|"
                  r"THỐNG ĐỐC|PHÓ THỐNG ĐỐC|CỤC TRƯỞNG|PHÓ CỤC TRƯỞNG|TỔNG GIÁM ĐỐC|CHÁNH VĂN PHÒNG|TRƯỞNG BAN|TRƯỞNG PHÒNG)\b")
NAME = re.compile(r"^[A-ZĐÀ-Ỹ][a-zđà-ỹ]+(?:\s[A-ZĐÀ-Ỹ][a-zđà-ỹ]+){1,4}$")
DATE = re.compile(r",\s*ngày\s+(?:\d{1,2}\s+)?tháng\s+\d{1,2}\s+năm\s+\d{4}")
NUMBER = re.compile(r"^Số:\s*\S")
HEAD_SPAN = 12


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "").strip()


def _text(el) -> str:
    if isinstance(el, Table):
        return " | ".join(_nfc(c.text) for c in el.cells if c.text)
    return _nfc(getattr(el, "text", "") or getattr(el, "caption", "") or "")


def _lines(el) -> list[str]:
    if isinstance(el, Table):
        return [x.strip() for c in el.cells if c.text for x in _nfc(c.text).replace(" - ", "\n").splitlines() if x.strip()]
    return [x.strip() for x in _text(el).splitlines() if x.strip()] or [_text(el)]


def infoElements(doc: Document) -> list:
    els = doc.elements
    picked = []
    for el in els[:HEAD_SPAN]:
        t = _text(el)
        if NUMBER.search(t) or DATE.search(t) or any(NUMBER.search(x) for x in _lines(el)):
            picked.append(el)
    for i, el in enumerate(els):
        lines = _lines(el)
        if any(x.startswith("Nơi nhận") for x in lines):
            block = [el]
            for nxt in els[i + 1:i + 10]:
                t = _text(nxt)
                if t.upper().startswith("PHỤ LỤC") or len(t) > 160:
                    break
                block.append(nxt)
            if any(ROLE.match(x) or NAME.match(x) for e in block for x in _lines(e)):
                picked += block
            continue
        if not any(ROLE.match(x) for x in lines):
            continue
        block = [el]
        if not any(NAME.match(x) for x in lines):
            for nxt in els[i + 1:i + 3]:
                block.append(nxt)
                if any(NAME.match(x) for x in _lines(nxt)):
                    break
            else:
                continue
        if any(NAME.match(x) for e in block for x in _lines(e)):
            picked += block
    seen, out = set(), []
    for el in picked:
        if el.elementId not in seen:
            seen.add(el.elementId)
            out.append(el)
    return out


def docInfoChunk(doc: Document) -> Chunk | None:
    els = infoElements(doc)
    if not els or not any(any(NAME.match(x) for x in _lines(e)) or DATE.search(_text(e)) for e in els):
        return None
    body = "\n".join(_text(e) for e in els)
    docEnts = extractEntities(f"{doc.title or ''} {doc.fileName.replace('_', ' ')}")
    head = _prefix(doc, [], ", ".join(p.label for p in docEnts.periods))
    pages = sorted({p for e in els for p in (e.provenance.shownPageStart, e.provenance.shownPageEnd) if p})
    ents = extractEntities(body)
    payload = ChunkPayload(docId=doc.docId, fileName=doc.fileName, docType=doc.docType, elementType=els[0].elementType,
                           pageStart=pages[0] if pages else None, pageEnd=pages[-1] if pages else None,
                           entityKeys=entityKeys(ents), chunker="docInfo")
    return Chunk(chunkId=f"{doc.docId}_info", elementIds=[e.elementId for e in els],
                 embedText=f"{head}\nThông tin văn bản: số hiệu, ngày ban hành, người ký, chức vụ người ký\n{body}",
                 displayText=f"Thông tin văn bản {doc.title or doc.fileName}\n{body}", payload=payload, entities=ents)

from __future__ import annotations

import json
import re
from bisect import bisect_right
from dataclasses import dataclass
from itertools import pairwise

import numpy as np

from ..schema import Chart, Chunk, ChunkPayload, Document, Figure, Heading, ListItem, Table
from .chunking import TABLE_CHARS, _prefix, chunkDocument
from .enrich.entities import entityKeys, extractEntities
from .tables.build import toMarkdown

METHODS = ["fixed", "recursive", "docBased", "semantic", "llm"]
TAG = {"fixed": "fx", "recursive": "rc", "semantic": "se", "llm": "lm"}
SIZE, OVERLAP = 900, 100
MAX_SPAN = 1500
SEPS = ["\n\n", "\n", ". ", " ", ""]
SENT = re.compile(r"(?<=[.!?;])\s+(?=\S)")
PERCENTILE = 95


@dataclass
class Seg:
    start: int
    end: int
    pages: list[int]
    kind: str
    block: int
    elementId: str
    row: int | None = None


def _pages(el) -> list[int]:
    a, b = el.provenance.shownPageStart, el.provenance.shownPageEnd
    return list(range(a, (b or a) + 1)) if a else []


def _blocks(doc: Document) -> list[list[tuple[str, list[int], str, str, int | None]]]:
    out = []
    for el in doc.elements:
        pg = _pages(el)
        if isinstance(el, Table):
            rowPage = {}
            for c in el.cells:
                if c.page:
                    rowPage[c.row] = min(rowPage.get(c.row, c.page), c.page)
            segs = [(el.caption, pg[:1], "table", el.elementId, None)] if el.caption else []
            for i, line in enumerate(toMarkdown(el.cells, el.nRows, el.nCols).split("\n")):
                row = None if i == 1 else (0 if i == 0 else i - 1)
                p = rowPage.get(row) if row is not None else None
                segs.append((line, [p] if p else pg, "table", el.elementId, row))
            out.append(segs)
        elif isinstance(el, Chart):
            out.append([(((el.summaryText or "") + "\n" + el.text).strip(), pg, "chart", el.elementId, None)])
        elif isinstance(el, Figure):
            if el.caption:
                out.append([(el.caption, pg, "figure", el.elementId, None)])
        elif isinstance(el, Heading):
            out.append([(el.text, pg, "heading", el.elementId, None)])
        elif el.text:
            out.append([(("- " if isinstance(el, ListItem) else "") + el.text, pg, "text", el.elementId, None)])
    return out


class Stream:
    def __init__(self, doc: Document):
        self.doc = doc
        parts, self.segs, pos = [], [], 0
        for bi, block in enumerate(_blocks(doc)):
            if bi:
                parts.append("\n\n")
                pos += 2
            for si, (t, pg, kind, eid, row) in enumerate(block):
                if si:
                    parts.append("\n")
                    pos += 1
                self.segs.append(Seg(pos, pos + len(t), pg, kind, bi, eid, row))
                parts.append(t)
                pos += len(t)
        self.text = "".join(parts)
        self.starts = [s.start for s in self.segs] or [0]

    def covered(self, s: int, e: int) -> list[Seg]:
        i = max(0, bisect_right(self.starts, s) - 1)
        out = []
        while i < len(self.segs) and self.segs[i].start < e:
            if self.segs[i].end > s:
                out.append(self.segs[i])
            i += 1
        return out

    def trim(self, s: int, e: int) -> tuple[int, int]:
        while s < e and self.text[s].isspace():
            s += 1
        while e > s and self.text[e - 1].isspace():
            e -= 1
        return s, e

    def units(self) -> list[tuple[int, int]]:
        out = []
        for g in self.segs:
            if g.kind == "table":
                if out and out[-1][2] == ("t", g.block) and g.end - out[-1][0] <= 400:
                    out[-1] = (out[-1][0], g.end, ("t", g.block))
                else:
                    out.append((g.start, g.end, ("t", g.block)))
                continue
            t = self.text[g.start:g.end]
            if len(t) <= 600:
                out.append((g.start, g.end, g.kind))
                continue
            cur = g.start
            for m in SENT.finditer(t):
                cut = g.start + m.start()
                if cut - cur >= 80:
                    out.append((cur, cut, g.kind))
                    cur = g.start + m.end()
            out.append((cur, g.end, g.kind))
        return [(a, b) for a, b, _ in out if b > a]


def _cap(spans: list[tuple[int, int]], us: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = []
    for a, b in spans:
        inner = [u for u in us if u[0] >= a and u[1] <= b]
        cur = None
        for u in inner:
            if cur and u[1] - cur[0] > MAX_SPAN:
                out.append(cur)
                cur = None
            cur = (cur[0], u[1]) if cur else u
        if cur:
            out.append(cur)
    return out


def fixedSpans(st: Stream) -> list[tuple[int, int]]:
    out, n = [], len(st.text)
    for s in range(0, max(n, 1), SIZE - OVERLAP):
        out.append((s, min(s + SIZE, n)))
        if s + SIZE >= n:
            break
    return out


def _split(text: str, s: int, e: int, seps: list[str]) -> list[tuple[int, int]]:
    if e - s <= SIZE:
        return [(s, e)]
    sep = next((x for x in seps if x == "" or x in text[s:e]), "")
    if sep == "":
        return [(i, min(i + SIZE, e)) for i in range(s, e, SIZE)]
    rest = seps[seps.index(sep) + 1:]
    pieces, cur = [], s
    while True:
        j = text.find(sep, cur, e)
        if j < 0:
            pieces.append((cur, e))
            break
        pieces.append((cur, j + len(sep)))
        cur = j + len(sep)
    out = []
    for a, b in pieces:
        out += _split(text, a, b, rest) if b - a > SIZE else [(a, b)]
    return out


def recursiveSpans(st: Stream) -> list[tuple[int, int]]:
    spans, cur = [], []
    for p in _split(st.text, 0, len(st.text), SEPS):
        if cur and p[1] - cur[0][0] > SIZE:
            spans.append((cur[0][0], cur[-1][1]))
            keep = []
            for q in reversed(cur):
                if cur[-1][1] - q[0] > OVERLAP or p[1] - q[0] > SIZE:
                    break
                keep.insert(0, q)
            cur = keep
        cur.append(p)
    if cur:
        spans.append((cur[0][0], cur[-1][1]))
    return spans


def semanticSpans(st: Stream, embedder) -> list[tuple[int, int]]:
    us = st.units()
    if len(us) < 3:
        return _cap([(0, len(st.text))], us)
    win = [" ".join(st.text[a:b][:600] for a, b in us[max(0, i - 1):i + 2]) for i in range(len(us))]
    v = np.array(embedder.embedDense(win), dtype=np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
    d = 1 - np.sum(v[:-1] * v[1:], axis=1)
    thr = np.percentile(d, PERCENTILE)
    spans, start = [], 0
    for i, x in enumerate(d):
        if x > thr:
            spans.append((us[start][0], us[i][1]))
            start = i + 1
    spans.append((us[start][0], us[-1][1]))
    return _cap(spans, us)


LLM_SCHEMA = {"type": "object", "properties": {"starts": {"type": "array", "items": {"type": "integer"}}},
              "required": ["starts"]}
LLM_PROMPT = """Bạn đang chia một tài liệu thành các đoạn (chunk) để tra cứu sau này. Dưới đây là các khối văn bản liên tiếp của tài liệu “{file}”, mỗi khối có số thứ tự trong ngoặc vuông.

Hãy gom các khối liền nhau thành nhóm sao cho mỗi nhóm nói trọn một ý: một mục, một điều khoản, một đoạn số liệu, hoặc một nhóm hàng của cùng một bảng. Tiêu đề đi cùng nội dung ngay sau nó. Mỗi nhóm nên dài khoảng 300 đến 1.500 ký tự; không gộp hai chủ đề khác nhau vào một nhóm.

Trả về JSON {{"starts": [...]}}: số thứ tự của khối mở đầu mỗi nhóm, tăng dần, phần tử đầu tiên là {first}.

{blocks}"""


def _starts(raw: str) -> list[int]:
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL)
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        return [int(x) for x in json.loads(m.group(0))["starts"]] if m else []
    except (ValueError, KeyError, TypeError):
        return []


def llmSpans(st: Stream, llm) -> tuple[list[tuple[int, int]], int]:
    us = st.units()
    if not us:
        return [], 0
    starts, i, calls = [], 0, 0
    while i < len(us):
        j, size = i, 0
        while j < len(us) and (j == i or (size + min(400, us[j][1] - us[j][0]) <= 4000 and j - i < 45)):
            size += min(400, us[j][1] - us[j][0])
            j += 1
        blocks = "\n".join(f"[{k}] {st.text[us[k][0]:us[k][1]][:400]}" for k in range(i, j))
        resp = llm.chat([{"role": "user", "content": LLM_PROMPT.format(file=st.doc.fileName, first=i, blocks=blocks)}],
                        jsonSchema=LLM_SCHEMA, temperature=0.0, maxTokens=400)
        calls += 1
        got = sorted({x for x in _starts(resp.text) if i < x < j})
        starts.append(i)
        if j >= len(us):
            starts += got
            break
        if got:
            starts += got[:-1]
            i = got[-1]
        else:
            i = j
    bounds = sorted(set(starts)) + [len(us)]
    spans = [(us[a][0], us[b - 1][1]) for a, b in pairwise(bounds) if b > a]
    return _cap(spans, us), calls


def _tableHead(t: Table) -> str:
    lines = toMarkdown(t.cells, t.nRows, t.nCols).split("\n")[:max(1, t.nHeaderRows) + 1] if t.nHeaderRows else []
    cap = (t.caption or "").strip()
    return "\n".join(([cap + " (tiếp)"] if cap else []) + lines)


def spanChunks(doc: Document, st: Stream, spans: list[tuple[int, int]], method: str) -> list[Chunk]:
    docEnts = extractEntities(f"{doc.title or ''} {doc.fileName.replace('_', ' ')}")
    docPeriods = docEnts.periods
    head = _prefix(doc, [], ", ".join(p.label for p in docPeriods))
    els = {e.elementId: e for e in doc.elements}
    heads: dict[str, str] = {}
    out = []
    for s, e in spans:
        s, e = st.trim(s, e)
        if e <= s:
            continue
        text = st.text[s:e]
        segs = st.covered(s, e)
        lead = []
        for tid in dict.fromkeys(g.elementId for g in segs if g.kind == "table" and g.row):
            if any(g.elementId == tid and g.row == 0 for g in segs):
                continue
            if tid not in heads:
                heads[tid] = _tableHead(els[tid])
            if heads[tid]:
                lead.append(heads[tid])
        if lead:
            text = "\n".join(lead) + "\n" + text
        ids = list(dict.fromkeys(g.elementId for g in segs))
        first = els[ids[0]]
        pages = sorted({p for g in segs for p in g.pages})
        rows = [g.row for g in segs if g.kind == "table" and g.row]
        ents = extractEntities(text)
        periods = ents.periods or docPeriods
        payload = ChunkPayload(
            docId=doc.docId, fileName=doc.fileName, docType=doc.docType, elementType=first.elementType,
            pageStart=pages[0] if pages else None, pageEnd=pages[-1] if pages else None,
            periodStart=min(p.start for p in periods).isoformat() if periods else None,
            periodEnd=max(p.end for p in periods).isoformat() if periods else None,
            entityKeys=entityKeys(ents), rowStart=min(rows) if rows else None, rowEnd=max(rows) if rows else None,
            chunker=method,
        )
        out.append(Chunk(chunkId=f"{doc.docId}_{TAG[method]}{len(out) + 1}", elementIds=ids,
                         embedText=head + "\n" + text, displayText=text, payload=payload, entities=ents))
    return out


def chunkWith(doc: Document, method: str = "docBased", embedder=None, llm=None, minChars: int = 0,
              docInfo: bool = False, restitch: bool = False, tableChars: int = TABLE_CHARS) -> tuple[list[Chunk], int]:
    if restitch:
        from .tables.restitch import prepareTables

        prepareTables(doc)
    chunks, calls = _chunkWith(doc, method, embedder, llm, minChars, tableChars)
    if docInfo:
        from .docInfo import docInfoChunk

        info = docInfoChunk(doc)
        if info is not None:
            chunks.append(info)
    return chunks, calls


def _chunkWith(doc: Document, method: str, embedder, llm, minChars: int, tableChars: int = TABLE_CHARS) -> tuple[list[Chunk], int]:
    if method == "docBased":
        return chunkDocument(doc, minChars, tableChars), 0
    st = Stream(doc)
    calls = 0
    if method == "fixed":
        spans = fixedSpans(st)
    elif method == "recursive":
        spans = recursiveSpans(st)
    elif method == "semantic":
        spans = semanticSpans(st, embedder)
    elif method == "llm":
        spans, calls = llmSpans(st, llm)
    else:
        raise ValueError(f"Cách chia đoạn không hỗ trợ: {method}")
    return spanChunks(doc, st, spans, method), calls

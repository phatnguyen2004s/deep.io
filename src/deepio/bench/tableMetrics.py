from __future__ import annotations

import re
import unicodedata
from collections import Counter

from apted import APTED, Config
from lxml import html as lhtml


def normCell(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text or "")).lower()


def gridFromHtml(htmlText: str) -> list[dict]:
    root = lhtml.fromstring(htmlText)
    table = root if root.tag == "table" else root.find(".//table")
    if table is None:
        return []
    cells, taken = [], set()
    for r, tr in enumerate(table.iter("tr")):
        col = 0
        for td in tr:
            if td.tag not in ("td", "th"):
                continue
            while (r, col) in taken:
                col += 1
            rs, cs = int(td.get("rowspan", 1) or 1), int(td.get("colspan", 1) or 1)
            cells.append({"row": r, "col": col, "rowSpan": rs, "colSpan": cs, "text": td.text_content().strip()})
            for i in range(r, r + rs):
                for k in range(col, col + cs):
                    taken.add((i, k))
            col += cs
    return cells


class Node:
    def __init__(self, tag: str, rowSpan: int = 1, colSpan: int = 1, content: str = "", children=None):
        self.tag = tag
        self.rowSpan = rowSpan
        self.colSpan = colSpan
        self.content = content
        self.children = children or []

    def size(self) -> int:
        return 1 + sum(c.size() for c in self.children)


def _lev(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a or not b:
        return max(len(a), len(b))
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


class _Cfg(Config):
    def __init__(self, structureOnly: bool):
        self.structureOnly = structureOnly

    def rename(self, a: Node, b: Node) -> float:
        if a.tag != b.tag or a.rowSpan != b.rowSpan or a.colSpan != b.colSpan:
            return 1.0
        if a.tag == "td" and not self.structureOnly and (a.content or b.content):
            return _lev(a.content, b.content) / max(len(a.content), len(b.content))
        return 0.0

    def children(self, node: Node):
        return node.children


def _tree(cells: list[dict]) -> Node:
    rows: dict[int, list[dict]] = {}
    for c in cells:
        rows.setdefault(c["row"], []).append(c)
    trs = []
    for r in sorted(rows):
        tds = [Node("td", c.get("rowSpan", 1), c.get("colSpan", 1), normCell(c["text"]))
               for c in sorted(rows[r], key=lambda x: x["col"])]
        trs.append(Node("tr", children=tds))
    return Node("table", children=trs)


def teds(pred: list[dict], gold: list[dict], structureOnly: bool = False) -> float:
    a, b = _tree(pred), _tree(gold)
    n = max(a.size(), b.size())
    if n == 0:
        return 1.0
    d = APTED(a, b, _Cfg(structureOnly)).compute_edit_distance()
    return max(0.0, 1.0 - d / n)


def _f1(p: Counter, g: Counter) -> tuple[float, float, float]:
    hit = sum((p & g).values())
    prec = hit / sum(p.values()) if p else 0.0
    rec = hit / sum(g.values()) if g else 0.0
    f = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return prec, rec, f


def _owner(cells: list[dict]) -> dict[tuple[int, int], dict]:
    own = {}
    for c in cells:
        for r in range(c["row"], c["row"] + c.get("rowSpan", 1)):
            for k in range(c["col"], c["col"] + c.get("colSpan", 1)):
                own[(r, k)] = c
    return own


def adjacency(cells: list[dict]) -> Counter:
    own = _owner(cells)
    if not own:
        return Counter()
    nR = max(r for r, _ in own) + 1
    nC = max(k for _, k in own) + 1
    rel: Counter = Counter()
    for c in cells:
        t = normCell(c["text"])
        if not t:
            continue
        for direction, (dr, dk) in (("h", (0, 1)), ("v", (1, 0))):
            r, k = (c["row"], c["col"] + c.get("colSpan", 1)) if direction == "h" else (c["row"] + c.get("rowSpan", 1), c["col"])
            while 0 <= r < nR and 0 <= k < nC:
                nb = own.get((r, k))
                if nb is not None and normCell(nb["text"]):
                    rel[(t, normCell(nb["text"]), direction)] += 1
                    break
                r, k = r + dr, k + dk
    return rel


def cellScores(pred: list[dict], gold: list[dict]) -> dict:
    pa, ra, fa = _f1(adjacency(pred), adjacency(gold))
    _, _, fc = _f1(Counter(normCell(c["text"]) for c in pred if normCell(c["text"])),
                     Counter(normCell(c["text"]) for c in gold if normCell(c["text"])))
    return {"adjP": pa, "adjR": ra, "adjF1": fa, "contentF1": fc}


def fillGrid(cells: list[dict]) -> list[dict]:
    own = _owner(cells)
    if not own:
        return cells
    nR = max(r for r, _ in own) + 1
    nC = max(k for _, k in own) + 1
    extra = [{"row": r, "col": k, "rowSpan": 1, "colSpan": 1, "text": ""}
             for r in range(nR) for k in range(nC) if (r, k) not in own]
    return cells + extra


def shape(cells: list[dict]) -> tuple[int, int]:
    own = _owner(cells)
    if not own:
        return 0, 0
    return max(r for r, _ in own) + 1, max(k for _, k in own) + 1

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ...schema import Document, Location
from ..enrich.normalize import normalizeText
from ..tables.build import RawCell
from .base import CAPTION_RE, HEADING_NUM_RE, ElementSink, headingLevelFromText

LIST_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
UNDERLINE_RE = re.compile(r"^\s*[=\-~]{3,}\s*$")


def decodeBytes(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1258"), "cp1258"
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def _isUpperHeading(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters) and len(s) < 100


def _asciiTable(lines: list[tuple[int, str]]) -> list[RawCell]:
    cells, r, headerRows = [], 0, None
    for _, line in lines:
        s = line.strip()
        if s.startswith("+"):
            if "=" in s and headerRows is None:
                headerRows = r
            continue
        parts = [p.strip() for p in s.strip("|").split("|")]
        for c, p in enumerate(parts):
            cells.append(RawCell(row=r, col=c, text=p))
        r += 1
    hr = headerRows if headerRows is not None else 1
    for c in cells:
        c.isHeader = c.row < hr
    return cells


def _csvTable(lines: list[tuple[int, str]], delim: str) -> list[RawCell]:
    rows = list(csv.reader(io.StringIO("\n".join(l for _, l in lines)), delimiter=delim))
    return [RawCell(row=r, col=c, text=v.strip(), isHeader=True if r == 0 else None)
            for r, row in enumerate(rows) for c, v in enumerate(row)]


def _csvDelim(block: list[str]) -> str | None:
    for d in (";", "\t", ","):
        counts = [len(next(csv.reader([l], delimiter=d))) for l in block]
        if counts[0] >= 2 and all(c == counts[0] for c in counts) and len(block) >= 3:
            if d == "," and any(l.rstrip().endswith(".") for l in block):
                continue
            return d
    return None


class TxtParser:
    name = "txt-heuristic"

    def parse(self, path: Path, doc: Document) -> Document:
        text, enc = decodeBytes(path.read_bytes())
        doc.metadata["encoding"] = enc
        lines = [normalizeText(l) if l.strip() else "" for l in text.splitlines()]
        sink = ElementSink(doc, self.name)
        i, n = 0, len(lines)
        pendingCaption: tuple[int, str] | None = None
        while i < n:
            line = lines[i]
            ln = i + 1
            if not line:
                i += 1
                continue
            if i + 1 < n and UNDERLINE_RE.match(lines[i + 1]) and not doc.title:
                doc.title = line
                i += 2
                continue
            if line.startswith("+") and line.endswith("+"):
                j = i
                block = []
                while j < n and lines[j] and lines[j][0] in "+|":
                    block.append((j + 1, lines[j]))
                    j += 1
                cells = _asciiTable(block)
                cap = pendingCaption[1] if pendingCaption else None
                start = pendingCaption[0] if pendingCaption else ln
                sink.table(cells, [Location(lineStart=start, lineEnd=j)], cap)
                pendingCaption = None
                i = j
                continue
            if CAPTION_RE.match(line):
                if pendingCaption:
                    sink.paragraph(pendingCaption[1], [Location(lineStart=pendingCaption[0], lineEnd=pendingCaption[0])])
                pendingCaption = (ln, line)
                j = i + 1
                block = []
                while j < n and lines[j]:
                    block.append(lines[j])
                    j += 1
                if block and (d := _csvDelim(block)):
                    cells = _csvTable([(k + 1, lines[k]) for k in range(i + 1, j)], d)
                    sink.table(cells, [Location(lineStart=ln, lineEnd=j)], line)
                    pendingCaption = None
                    i = j
                else:
                    i += 1
                continue
            if pendingCaption:
                sink.paragraph(pendingCaption[1], [Location(lineStart=pendingCaption[0], lineEnd=pendingCaption[0])])
                pendingCaption = None
            isNumHeading = bool(HEADING_NUM_RE.match(line)) and len(line) < 90 and not line.endswith((".", ":", ";"))
            if _isUpperHeading(line) or isNumHeading:
                sink.heading(line, headingLevelFromText(line), [Location(lineStart=ln, lineEnd=ln)])
                i += 1
                continue
            if LIST_RE.match(line):
                sink.listItem(LIST_RE.sub("", line), [Location(lineStart=ln, lineEnd=ln)])
                i += 1
                continue
            j = i
            para = []
            while j < n and lines[j] and not LIST_RE.match(lines[j]) and not lines[j].startswith("+"):
                para.append(lines[j])
                j += 1
            sink.paragraph(" ".join(para), [Location(lineStart=ln, lineEnd=j)])
            i = max(j, i + 1)
        return doc

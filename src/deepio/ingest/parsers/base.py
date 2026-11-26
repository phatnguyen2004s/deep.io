from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from ...schema import (
    Chart,
    Document,
    Element,
    Figure,
    Heading,
    ListItem,
    Location,
    Paragraph,
    Provenance,
    SourceFormat,
    Table,
)
from ...utils.ids import elementId
from ..enrich.entities import extractEntities
from ..enrich.normalize import normalizeText
from ..tables.build import RawCell, buildTable

FIGURE_CAPTION_RE = re.compile(r"^\s*(Hình|Biểu đồ|Figure)\s*\d+", re.IGNORECASE)
CAPTION_RE = re.compile(r"^\s*(Bảng|Hình|Biểu đồ|Table|Figure)\s*\d+(\s*\(tiếp theo\))?\s*[:.\-–]?", re.IGNORECASE)
HEADING_NUM_RE = re.compile(r"^\s*((?:\d+\.)+\d*|[IVX]+\.)\s+\S")


def headingLevelFromText(text: str, default: int = 1) -> int:
    m = HEADING_NUM_RE.match(text)
    if not m:
        return default
    num = m.group(1).rstrip(".")
    return num.count(".") + 1 if num[0].isdigit() else 1


class Parser(Protocol):
    def parse(self, path: Path, doc: Document) -> Document: ...


class ElementSink:
    def __init__(self, doc: Document, parserName: str):
        self.doc = doc
        self.parser = parserName
        self.path: list[tuple[int, str, str]] = []
        self.order = 0
        self.counters: dict[str, int] = {}

    def _id(self, etype: str, loc: Location | None) -> str:
        self.counters[etype] = self.counters.get(etype, 0) + 1
        n = self.counters[etype]
        if loc is None:
            return elementId(self.doc.docId, etype, n)
        return elementId(self.doc.docId, etype, n, page=loc.page, block=loc.blockIndex, line=loc.lineStart)

    def prov(self, locs: list[Location]) -> Provenance:
        return Provenance(docId=self.doc.docId, fileName=self.doc.fileName,
                          sourceFormat=SourceFormat(self.doc.sourceFormat), locations=locs, parser=self.parser)

    @property
    def headingPath(self) -> list[str]:
        return [t for _, t, _ in self.path]

    @property
    def parentId(self) -> str | None:
        return self.path[-1][2] if self.path else None

    def _common(self, etype: str, locs: list[Location]) -> dict:
        self.order += 1
        return {"elementId": self._id(etype, locs[0] if locs else None), "docId": self.doc.docId,
                "headingPath": self.headingPath, "parentId": self.parentId, "order": self.order,
                "provenance": self.prov(locs)}

    def _add(self, el: Element) -> Element:
        self.doc.elements.append(el)
        return el

    def heading(self, text: str, level: int, locs: list[Location]) -> Heading | None:
        text = normalizeText(text)
        if not text:
            return None
        while self.path and self.path[-1][0] >= level:
            self.path.pop()
        kw = self._common("heading", locs)
        kw["headingPath"] = self.headingPath
        el = Heading(**kw, level=level, text=text, entities=extractEntities(text))
        self.path.append((level, text, el.elementId))
        return self._add(el)

    def paragraph(self, text: str, locs: list[Location]) -> Paragraph | None:
        text = normalizeText(text)
        if not text:
            return None
        return self._add(Paragraph(**self._common("paragraph", locs), text=text, entities=extractEntities(text)))

    def listItem(self, text: str, locs: list[Location], level: int = 0) -> ListItem | None:
        text = normalizeText(text)
        if not text:
            return None
        return self._add(ListItem(**self._common("listItem", locs), text=text, listLevel=level,
                                  entities=extractEntities(text)))

    def table(self, cells: list[RawCell], locs: list[Location], caption: str | None, rowHeaderCols: int = 1):
        kw = self._common("table", locs)
        t = buildTable(elementId=kw["elementId"], docId=self.doc.docId, cells=cells, provenance=kw["provenance"],
                        caption=normalizeText(caption) if caption else None, headingPath=kw["headingPath"],
                        order=kw["order"], parentId=kw["parentId"], rowHeaderCols=rowHeaderCols)
        t.entities = extractEntities(t.text + " " + " ".join(kw["headingPath"]))
        return self._add(t)

    def chart(self, locs: list[Location], **fields) -> Chart:
        el = Chart(**self._common("chart", locs), **fields)
        el.entities = extractEntities(" ".join(filter(None, [el.title, el.caption, *el.headingPath])))
        return self._add(el)

    def attachCaption(self, text: str) -> bool:
        if not FIGURE_CAPTION_RE.match(text) or not self.doc.elements:
            return False
        last = self.doc.elements[-1]
        ocrTable = isinstance(last, Table) and "imageTable" in last.flags
        if not (isinstance(last, (Chart, Figure)) or ocrTable) or last.caption:
            return False
        if ocrTable:
            last.caption = normalizeText(text)
            return True
        last.caption = normalizeText(text)
        if isinstance(last, Chart):
            from ..charts.validate import chartLines, chartSummary

            last.summaryText = chartSummary(last)
            last.text = chartLines(last)
            last.entities = extractEntities(" ".join(filter(None, [last.title, last.caption, *last.headingPath])))
        else:
            last.text = last.caption
        return True

    def figure(self, locs: list[Location], caption: str | None, imagePath: str | None) -> Figure:
        return self._add(Figure(**self._common("figure", locs), caption=caption, imagePath=imagePath,
                                text=caption or ""))

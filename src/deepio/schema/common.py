from __future__ import annotations

import datetime as dt

from pydantic import Field

from .base import SchemaModel
from .enums import SourceFormat


class BBox(SchemaModel):

    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def fromList(cls, v: list[float] | tuple[float, ...]) -> BBox:
        return cls(x0=v[0], y0=v[1], x1=v[2], y1=v[3])

    def asList(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]

    @property
    def area(self) -> float:
        return max(0.0, self.x1 - self.x0) * max(0.0, self.y1 - self.y0)

    def intersection(self, other: BBox) -> float:
        w = min(self.x1, other.x1) - max(self.x0, other.x0)
        h = min(self.y1, other.y1) - max(self.y0, other.y0)
        return max(0.0, w) * max(0.0, h)

    def iou(self, other: BBox) -> float:
        inter = self.intersection(other)
        union = self.area + other.area - inter
        return inter / union if union > 0 else 0.0


class Location(SchemaModel):

    page: int | None = None
    bbox: BBox | None = None
    blockIndex: int | None = None
    lineStart: int | None = None
    lineEnd: int | None = None
    renderPage: int | None = None
    renderBbox: BBox | None = None


class Provenance(SchemaModel):
    docId: str
    fileName: str
    sourceFormat: SourceFormat
    locations: list[Location] = Field(default_factory=list)
    parser: str = ""

    @property
    def pageStart(self) -> int | None:
        pages = [loc.page for loc in self.locations if loc.page is not None]
        return min(pages) if pages else None

    @property
    def pageEnd(self) -> int | None:
        pages = [loc.page for loc in self.locations if loc.page is not None]
        return max(pages) if pages else None

    @property
    def shownPageStart(self) -> int | None:
        pages = [loc.page if loc.page is not None else loc.renderPage for loc in self.locations]
        pages = [p for p in pages if p is not None]
        return min(pages) if pages else None

    @property
    def shownPageEnd(self) -> int | None:
        pages = [loc.page if loc.page is not None else loc.renderPage for loc in self.locations]
        pages = [p for p in pages if p is not None]
        return max(pages) if pages else None

    @property
    def shownBbox(self) -> BBox | None:
        loc = self.locations[0] if self.locations else None
        if loc is None:
            return None
        return loc.bbox if loc.page is not None else loc.renderBbox


class Quantity(SchemaModel):

    raw: str
    value: float | None = None
    unit: str | None = None
    scale: float = 1.0


class Period(SchemaModel):
    label: str
    start: dt.date
    end: dt.date


class Entities(SchemaModel):
    cve: list[str] = Field(default_factory=list)
    ipv4: list[str] = Field(default_factory=list)
    ipv6: list[str] = Field(default_factory=list)
    domain: list[str] = Field(default_factory=list)
    url: list[str] = Field(default_factory=list)
    md5: list[str] = Field(default_factory=list)
    sha1: list[str] = Field(default_factory=list)
    sha256: list[str] = Field(default_factory=list)
    mitre: list[str] = Field(default_factory=list)
    threatActor: list[str] = Field(default_factory=list)
    periods: list[Period] = Field(default_factory=list)

    def isEmpty(self) -> bool:
        return not any(getattr(self, f) for f in type(self).model_fields)

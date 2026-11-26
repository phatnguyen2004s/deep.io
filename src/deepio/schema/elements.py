from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from .base import SchemaModel
from .common import BBox, Entities, Provenance, Quantity
from .enums import ChartType, ElementType, ValueSource


class ElementBase(SchemaModel):
    elementId: str
    docId: str
    headingPath: list[str] = Field(default_factory=list)
    parentId: str | None = None
    order: int = 0
    text: str = ""
    provenance: Provenance
    entities: Entities = Field(default_factory=Entities)
    flags: list[str] = Field(default_factory=list)


class Heading(ElementBase):
    elementType: Literal[ElementType.HEADING] = ElementType.HEADING
    level: int = 1


class Paragraph(ElementBase):
    elementType: Literal[ElementType.PARAGRAPH] = ElementType.PARAGRAPH


class ListItem(ElementBase):
    elementType: Literal[ElementType.LIST_ITEM] = ElementType.LIST_ITEM
    listLevel: int = 0


class Cell(SchemaModel):
    cellId: str
    row: int
    col: int
    rowSpan: int = 1
    colSpan: int = 1
    isHeader: bool = False
    text: str = ""
    quantity: Quantity | None = None
    colPath: list[str] = Field(default_factory=list)
    rowPath: list[str] = Field(default_factory=list)
    page: int | None = None
    bbox: BBox | None = None


class Table(ElementBase):
    elementType: Literal[ElementType.TABLE] = ElementType.TABLE
    caption: str | None = None
    nRows: int = 0
    nCols: int = 0
    nHeaderRows: int = 0
    cells: list[Cell] = Field(default_factory=list)
    contentHtml: str | None = None
    contentRecords: list[dict[str, Any]] = Field(default_factory=list)
    summaryText: str | None = None
    mergedFrom: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


class DataPoint(SchemaModel):
    category: str
    value: float | None = None
    raw: str | None = None
    isEstimate: bool = False
    valueSource: ValueSource | None = None


class Series(SchemaModel):
    name: str
    points: list[DataPoint] = Field(default_factory=list)


class Chart(ElementBase):
    elementType: Literal[ElementType.CHART] = ElementType.CHART
    chartType: ChartType = ChartType.OTHER
    title: str | None = None
    caption: str | None = None
    xAxis: str | None = None
    yAxis: str | None = None
    unit: str | None = None
    series: list[Series] = Field(default_factory=list)
    valueSource: ValueSource | None = None
    hasDataLabels: bool | None = None
    imagePath: str | None = None
    summaryText: str | None = None
    flags: list[str] = Field(default_factory=list)


class Figure(ElementBase):
    elementType: Literal[ElementType.FIGURE] = ElementType.FIGURE
    caption: str | None = None
    imagePath: str | None = None


Element = Annotated[
    Heading | Paragraph | ListItem | Table | Chart | Figure,
    Field(discriminator="elementType"),
]

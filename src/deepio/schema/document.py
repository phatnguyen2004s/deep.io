from __future__ import annotations

import datetime as dt

from pydantic import Field

from .base import SchemaModel
from .elements import Element
from .enums import DocType, SourceFormat


class Page(SchemaModel):
    number: int
    width: float
    height: float
    imagePath: str | None = None


class Document(SchemaModel):
    docId: str
    fileName: str
    fileHash: str
    sourceFormat: SourceFormat
    docType: DocType = DocType.OTHER
    title: str | None = None
    language: str = "vi"
    pages: list[Page] = Field(default_factory=list)
    elements: list[Element] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)
    cacheFiles: list[str] = Field(default_factory=list)
    ingestedAt: dt.datetime | None = None
    schemaVersion: str = "1.0.0"

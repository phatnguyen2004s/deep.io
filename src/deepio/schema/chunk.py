from __future__ import annotations

from pydantic import Field

from .base import SchemaModel
from .common import Entities
from .enums import DocType, ElementType


class ChunkPayload(SchemaModel):

    docId: str
    fileName: str
    docType: DocType = DocType.OTHER
    elementType: ElementType
    headingPath: list[str] = Field(default_factory=list)
    pageStart: int | None = None
    pageEnd: int | None = None
    periodStart: str | None = None
    periodEnd: str | None = None
    entityKeys: list[str] = Field(default_factory=list)
    rowStart: int | None = None
    rowEnd: int | None = None
    representation: str = "main"
    parentChunkId: str | None = None
    chunker: str = "docBased"


class Chunk(SchemaModel):
    chunkId: str
    elementIds: list[str]
    embedText: str
    displayText: str
    payload: ChunkPayload
    entities: Entities = Field(default_factory=Entities)

from __future__ import annotations

from typing import ClassVar

from pydantic import Field

from .base import SchemaModel
from .common import BBox
from .enums import AnswerStatus


class Citation(SchemaModel):
    sourceId: str
    quote: str
    elementId: str | None = None
    docId: str | None = None
    fileName: str | None = None
    page: int | None = None
    bbox: BBox | None = None
    cellIds: list[str] = Field(default_factory=list)


class Computation(SchemaModel):
    value: float
    formula: str
    operands: list[str] = Field(default_factory=list)


class CheckResult(SchemaModel):
    level: str
    passed: bool
    detail: str = ""


class Answer(SchemaModel):
    status: AnswerStatus
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    numbers: list[Computation] = Field(default_factory=list)
    checks: list[CheckResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    traceId: str | None = None
    clarify: dict | None = None

    REFUSAL_TEXT: ClassVar[str] = "Không tìm thấy thông tin trong tài liệu."

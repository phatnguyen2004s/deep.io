from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import Field

from .answer import Answer
from .base import SchemaModel


class StageTiming(SchemaModel):
    name: str
    ms: float
    info: dict[str, Any] = Field(default_factory=dict)


class RetrievedItem(SchemaModel):
    chunkId: str
    elementIds: list[str]
    rank: int
    scoreDense: float | None = None
    scoreSparse: float | None = None
    scoreRrf: float | None = None
    scoreBm25: float | None = None
    scoreRerank: float | None = None
    via: list[str] = Field(default_factory=list)


class Trace(SchemaModel):
    traceId: str
    question: str
    startedAt: dt.datetime
    profile: str = ""
    models: dict[str, str] = Field(default_factory=dict)
    stages: list[StageTiming] = Field(default_factory=list)
    retrieved: list[RetrievedItem] = Field(default_factory=list)
    answer: Answer | None = None

    @property
    def totalMs(self) -> float:
        return sum(s.ms for s in self.stages)

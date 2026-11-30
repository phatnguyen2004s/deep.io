from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@dataclass
class LlmResponse:
    text: str
    model: str
    ms: float
    promptTokens: int | None = None
    completionTokens: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


Message = dict[str, Any]


@runtime_checkable
class LlmClient(Protocol):
    name: str

    def chat(
        self,
        messages: list[Message],
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 1024,
    ) -> LlmResponse: ...


@runtime_checkable
class VlmClient(Protocol):
    name: str

    def readImage(
        self,
        image: Path | bytes,
        prompt: str,
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 2048,
    ) -> LlmResponse: ...


SparseVector = dict[int, float]


@runtime_checkable
class Embedder(Protocol):
    name: str
    supportsSparse: bool

    def embedDense(self, texts: list[str]) -> list[list[float]]: ...

    def embedSparse(self, texts: list[str]) -> list[SparseVector]: ...


@runtime_checkable
class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str], maxLength: int = 512) -> list[float]: ...

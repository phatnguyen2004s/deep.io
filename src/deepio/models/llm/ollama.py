from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .._ollama import OllamaHttp
from ..base import LlmResponse, Message


class OllamaLlm:
    def __init__(self, http: OllamaHttp, model: str, think: bool | None = False):
        self.http = http
        self.model = model
        self.think = think
        self.name = f"ollama:{model}"

    def withThink(self, think: bool | None) -> OllamaLlm:
        return self if think == self.think else OllamaLlm(self.http, self.model, think)

    def chat(
        self,
        messages: list[Message],
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 1024,
        onThinking: Callable[[str], None] | None = None,
        onContent: Callable[[str], None] | None = None,
    ) -> LlmResponse:
        return self.http.chat(
            self.model, messages, jsonSchema=jsonSchema, temperature=temperature,
            maxTokens=maxTokens, think=self.think, onThinking=onThinking, onContent=onContent,
        )

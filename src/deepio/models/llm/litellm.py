from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .._litellm import LitellmHttp
from ..base import LlmResponse, Message


class LitellmLlm:
    def __init__(self, api: LitellmHttp, model: str, think: bool | None = False,
                 thinkParams: dict[str, Any] | None = None):
        self.api = api
        self.model = model
        self.think = think
        self.thinkParams = thinkParams or {}
        self.name = f"litellm:{model}"

    def withThink(self, think: bool | None) -> LitellmLlm:
        return self if think == self.think else LitellmLlm(self.api, self.model, think, self.thinkParams)

    def ping(self) -> None:
        self.api.ping()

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
        return self.api.chat(
            self.model, messages, jsonSchema=jsonSchema, temperature=temperature, maxTokens=maxTokens,
            extra=self.thinkParams if self.think else None, onThinking=onThinking, onContent=onContent,
        )

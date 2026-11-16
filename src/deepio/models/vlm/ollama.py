from __future__ import annotations

from pathlib import Path
from typing import Any

from .._ollama import OllamaHttp
from ..base import LlmResponse


class OllamaVlm:
    def __init__(self, http: OllamaHttp, model: str, think: bool | None = False):
        self.http = http
        self.model = model
        self.think = think
        self.name = f"ollama:{model}"

    def readImage(
        self,
        image: Path | bytes,
        prompt: str,
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 2048,
    ) -> LlmResponse:
        messages = [{"role": "user", "content": prompt, "images": [OllamaHttp.encodeImage(image)]}]
        return self.http.chat(
            self.model, messages, jsonSchema=jsonSchema, temperature=temperature,
            maxTokens=maxTokens, think=self.think,
        )

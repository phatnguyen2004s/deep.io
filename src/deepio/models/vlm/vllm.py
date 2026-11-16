from __future__ import annotations

from pathlib import Path
from typing import Any

from .._ollama import OllamaHttp
from ..base import LlmResponse
from ..llm.vllm import VllmLlm


class VllmVlm:
    def __init__(self, baseUrl: str, model: str):
        self._llm = VllmLlm(baseUrl, model)
        self.name = self._llm.name

    def readImage(
        self,
        image: Path | bytes,
        prompt: str,
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 2048,
    ) -> LlmResponse:
        b64 = OllamaHttp.encodeImage(image)
        content = [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            {"type": "text", "text": prompt},
        ]
        return self._llm.chat(
            [{"role": "user", "content": content}], jsonSchema=jsonSchema,
            temperature=temperature, maxTokens=maxTokens,
        )

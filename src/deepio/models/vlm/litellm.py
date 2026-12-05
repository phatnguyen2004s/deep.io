from __future__ import annotations

from pathlib import Path
from typing import Any

from .._litellm import LitellmHttp, imageDataUrl
from ..base import LlmResponse


class LitellmVlm:
    def __init__(self, api: LitellmHttp, model: str, think: bool | None = False,
                 thinkParams: dict[str, Any] | None = None):
        self.api = api
        self.model = model
        self.think = think
        self.thinkParams = thinkParams or {}
        self.name = f"litellm:{model}"

    def readImage(
        self,
        image: Path | bytes,
        prompt: str,
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 2048,
    ) -> LlmResponse:
        content = [
            {"type": "image_url", "image_url": {"url": imageDataUrl(image)}},
            {"type": "text", "text": prompt},
        ]
        return self.api.chat(
            self.model, [{"role": "user", "content": content}], jsonSchema=jsonSchema,
            temperature=temperature, maxTokens=maxTokens, extra=self.thinkParams if self.think else None,
        )

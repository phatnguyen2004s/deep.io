from __future__ import annotations

import time
from typing import Any

import httpx

from ..base import LlmResponse, Message


class VllmLlm:
    def __init__(self, baseUrl: str, model: str, timeout: float = 600.0):
        self.baseUrl = baseUrl.rstrip("/")
        self.model = model
        self.name = f"vllm:{model}"
        self.client = httpx.Client(timeout=timeout)

    def chat(
        self,
        messages: list[Message],
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 1024,
    ) -> LlmResponse:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": maxTokens,
        }
        if jsonSchema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": jsonSchema},
            }
        t0 = time.perf_counter()
        r = self.client.post(f"{self.baseUrl}/chat/completions", json=body)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        return LlmResponse(
            text=data["choices"][0]["message"]["content"],
            model=self.model,
            ms=(time.perf_counter() - t0) * 1000,
            promptTokens=usage.get("prompt_tokens"),
            completionTokens=usage.get("completion_tokens"),
        )

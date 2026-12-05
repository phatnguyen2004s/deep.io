from __future__ import annotations

import base64
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from .base import LlmResponse, Message

RETRY_STATUS = (408, 409, 429, 500, 502, 503, 504)


def resolveBaseUrl(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/v1") else f"{url}/v1"


def imageDataUrl(image: Path | bytes) -> str:
    data = image if isinstance(image, bytes) else Path(image).read_bytes()
    if data[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def toOpenAiMessages(messages: list[Message]) -> list[Message]:
    out = []
    for m in messages:
        images = m.get("images")
        if not images:
            out.append(m)
            continue
        parts: list[dict[str, Any]] = [{"type": "image_url", "image_url": {"url": imageDataUrl(
            base64.b64decode(img) if isinstance(img, str) else img)}} for img in images]
        if m.get("content"):
            parts.append({"type": "text", "text": m["content"]})
        out.append({k: v for k, v in m.items() if k != "images"} | {"content": parts})
    return out


class LitellmHttp:
    RETRIES = 2

    def __init__(self, baseUrl: str, keyEnv: str = "LITELLM_KEY", tokenFile: str | None = None,
                 timeout: float = 600.0, jsonMode: str = "schema"):
        self.baseUrl = resolveBaseUrl(baseUrl)
        self.keyEnv = keyEnv
        self.tokenFile = tokenFile
        self.jsonMode = jsonMode
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)

    def _token(self) -> str:
        key = os.environ.get(self.keyEnv, "").strip()
        if key:
            return key
        if self.tokenFile and Path(self.tokenFile).expanduser().exists():
            token = Path(self.tokenFile).expanduser().read_text(encoding="utf-8").strip()
            if token:
                return token
        where = f" hoặc tệp {self.tokenFile}" if self.tokenFile else ""
        raise RuntimeError(f"Chưa có khoá API: đặt biến môi trường {self.keyEnv}{where}")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json"}

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(self.RETRIES + 1):
            try:
                r = self.client.post(f"{self.baseUrl}{path}", json=body, headers=self._headers())
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in RETRY_STATUS or attempt == self.RETRIES:
                    raise RuntimeError(f"LiteLLM {e.response.status_code}: {e.response.text[:500]}") from e
            except httpx.TransportError:
                if attempt == self.RETRIES:
                    raise
            time.sleep(3 * (attempt + 1))
        raise RuntimeError("LiteLLM không phản hồi")

    def _responseFormat(self, jsonSchema: dict[str, Any]) -> dict[str, Any] | None:
        if self.jsonMode == "schema":
            return {"type": "json_schema", "json_schema": {"name": "output", "schema": jsonSchema}}
        if self.jsonMode == "object":
            return {"type": "json_object"}
        return None

    def chat(
        self,
        model: str,
        messages: list[Message],
        *,
        jsonSchema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        maxTokens: int = 1024,
        extra: dict[str, Any] | None = None,
        onThinking: Callable[[str], None] | None = None,
        onContent: Callable[[str], None] | None = None,
    ) -> LlmResponse:
        body: dict[str, Any] = {
            "model": model,
            "messages": toOpenAiMessages(messages),
            "temperature": temperature,
            "max_tokens": maxTokens,
            **(extra or {}),
        }
        if jsonSchema is not None and (fmt := self._responseFormat(jsonSchema)):
            body["response_format"] = fmt
        t0 = time.perf_counter()
        if onThinking is None and onContent is None:
            data = self._post("/chat/completions", body)
            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            text, finish, usage = msg.get("content") or "", choice.get("finish_reason"), data.get("usage") or {}
        else:
            text, finish, usage = self._stream(body, onThinking, onContent)
        return LlmResponse(
            text=text,
            model=model,
            ms=(time.perf_counter() - t0) * 1000,
            promptTokens=usage.get("prompt_tokens"),
            completionTokens=usage.get("completion_tokens"),
            raw={"done_reason": finish, "provider": "litellm"},
        )

    def _stream(self, body: dict[str, Any], onThinking, onContent) -> tuple[str, str | None, dict]:
        for attempt in range(self.RETRIES + 1):
            parts: list[str] = []
            finish, usage = None, {}
            try:
                with self.client.stream("POST", f"{self.baseUrl}/chat/completions",
                                        json={**body, "stream": True}, headers=self._headers()) as r:
                    if r.status_code >= 400:
                        r.read()
                        r.raise_for_status()
                    for line in r.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        chunk = json.loads(payload)
                        if chunk.get("error"):
                            raise RuntimeError(f"LiteLLM: {chunk['error']}")
                        usage = chunk.get("usage") or usage
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            thinking = delta.get("reasoning_content") or delta.get("reasoning")
                            if thinking and onThinking:
                                onThinking(thinking)
                            piece = delta.get("content") or ""
                            if piece:
                                parts.append(piece)
                                if onContent:
                                    onContent(piece)
                            finish = choice.get("finish_reason") or finish
                return "".join(parts), finish, usage
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in RETRY_STATUS or attempt == self.RETRIES or parts:
                    raise RuntimeError(f"LiteLLM {e.response.status_code}: {e.response.text[:500]}") from e
            except httpx.TransportError:
                if attempt == self.RETRIES or parts:
                    raise
            time.sleep(3 * (attempt + 1))
        raise RuntimeError("LiteLLM không phản hồi")

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        data = self._post("/embeddings", {"model": model, "input": texts})
        return [d["embedding"] for d in sorted(data["data"], key=lambda d: d.get("index", 0))]

    def rerank(self, model: str, query: str, documents: list[str]) -> list[float]:
        data = self._post("/rerank", {"model": model, "query": query, "documents": documents,
                                      "top_n": len(documents)})
        scores = [0.0] * len(documents)
        for item in data.get("results") or data.get("data") or []:
            scores[item["index"]] = float(item.get("relevance_score", item.get("score", 0.0)))
        return scores

    def ping(self) -> None:
        try:
            r = self.client.get(f"{self.baseUrl}/models", headers=self._headers(), timeout=10)
        except httpx.TransportError as e:
            raise RuntimeError(f"Không kết nối được LiteLLM tại {self.baseUrl}: {e}") from e
        if r.status_code in (401, 403):
            raise RuntimeError(f"LiteLLM từ chối khoá API ({r.status_code})")

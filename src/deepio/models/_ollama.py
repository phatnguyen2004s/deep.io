from __future__ import annotations

import base64
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .base import LlmResponse, Message

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class OllamaHttp:
    RUNAWAY_WS = 200
    STALL_S = 15.0
    THINK_TOKENS = 4096

    def __init__(self, baseUrl: str, keepAlive: str = "10m", timeout: float = 600.0, numCtx: int = 8192):
        self.baseUrl = baseUrl.rstrip("/")
        self.numCtx = numCtx
        self.keepAlive = keepAlive
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout)

    RETRIES = 2

    def chat(self, model: str, messages: list[Message], **kw) -> LlmResponse:
        resp = self._chatRetrying(model, messages, **kw)
        if not kw.get("think") or resp.raw.get("done_reason") != "length":
            return resp
        out = self._chatRetrying(model, messages, **{**kw, "think": False})
        out.ms += resp.ms
        out.raw = {**out.raw, "thinkFallback": True, "thinkMs": round(resp.ms)}
        return out

    def _chatRetrying(self, model: str, messages: list[Message], **kw) -> LlmResponse:
        for attempt in range(self.RETRIES + 1):
            try:
                return self._chat(model, messages, **kw)
            except httpx.HTTPStatusError as e:
                if e.response.status_code < 500 or attempt == self.RETRIES:
                    raise
            except httpx.TransportError:
                if attempt == self.RETRIES:
                    raise
            time.sleep(5 * (attempt + 1))
        raise RuntimeError("Ollama không phản hồi")

    def _chat(
        self,
        model: str,
        messages: list[Message],
        *,
        jsonSchema: dict[str, Any] | None,
        temperature: float,
        maxTokens: int,
        think: bool | None,
        onThinking: Callable[[str], None] | None = None,
        onContent: Callable[[str], None] | None = None,
    ) -> LlmResponse:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.keepAlive,
            "options": {"temperature": temperature, "num_predict": maxTokens + (self.THINK_TOKENS if think else 0), "num_ctx": self.numCtx},
        }
        if jsonSchema is not None:
            body["format"] = jsonSchema
        if think is not None:
            body["think"] = think
        t0 = time.perf_counter()
        if onThinking is None and onContent is None and jsonSchema is None:
            r = self.client.post(f"{self.baseUrl}/api/chat", json=body)
            r.raise_for_status()
            data = r.json()
            content = data.get("message", {}).get("content", "")
        else:
            data, parts, wsRun, started = {}, [], 0, False
            lines: queue.Queue = queue.Queue()
            with self.client.stream("POST", f"{self.baseUrl}/api/chat", json={**body, "stream": True}) as r:
                r.raise_for_status()

                def pump():
                    try:
                        for ln in r.iter_lines():
                            lines.put(ln)
                    except Exception as e:
                        lines.put(e)
                    lines.put(None)

                threading.Thread(target=pump, daemon=True).start()
                while True:
                    wait = self.STALL_S if (started and jsonSchema is not None) else self.timeout
                    try:
                        line = lines.get(timeout=wait)
                    except queue.Empty:
                        if not started:
                            raise TimeoutError(f"Ollama không phản hồi sau {wait:.0f} giây") from None
                        data = {**data, "done": True, "done_reason": "runaway"}
                        break
                    if line is None:
                        break
                    if isinstance(line, Exception):
                        raise line
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("error"):
                        raise RuntimeError(f"Ollama: {data['error']}")
                    started = True
                    msg = data.get("message", {})
                    if msg.get("thinking") and onThinking:
                        onThinking(msg["thinking"])
                    piece = msg.get("content", "")
                    parts.append(piece)
                    if piece and onContent:
                        onContent(piece)
                    if piece:
                        stripped = piece.rstrip()
                        wsRun = wsRun + len(piece) if not stripped else len(piece) - len(stripped)
                    if jsonSchema is not None and wsRun >= self.RUNAWAY_WS:
                        data = {**data, "done": True, "done_reason": "runaway"}
                        break
            content = "".join(parts)
        ms = (time.perf_counter() - t0) * 1000
        return LlmResponse(
            text=content,
            model=model,
            ms=ms,
            promptTokens=data.get("prompt_eval_count"),
            completionTokens=data.get("eval_count"),
            raw={k: v for k, v in data.items() if k != "message"},
        )

    def isLoaded(self, model: str) -> bool:
        try:
            r = self.client.get(f"{self.baseUrl}/api/ps", timeout=5)
            r.raise_for_status()
        except httpx.HTTPError:
            return True
        want = model if ":" in model else f"{model}:latest"
        return any(m.get("name") in (model, want) or m.get("model") in (model, want)
                   for m in r.json().get("models", [])
                   if m.get("context_length") in (None, self.numCtx))

    def isUp(self) -> bool:
        try:
            self.client.get(f"{self.baseUrl}/api/version", timeout=2).raise_for_status()
        except httpx.HTTPError:
            return False
        return True

    def ensureServer(self, waitS: float = 30.0) -> bool:
        if self.isUp():
            return False
        url = urlparse(self.baseUrl)
        exe = shutil.which("ollama")
        if url.hostname not in LOCAL_HOSTS or exe is None:
            raise RuntimeError(f"Không kết nối được Ollama tại {self.baseUrl}")
        env = {**os.environ, "OLLAMA_HOST": f"{url.hostname}:{url.port or 11434}"}
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True, env=env)
        deadline = time.monotonic() + waitS
        while time.monotonic() < deadline:
            if self.isUp():
                return True
            time.sleep(0.25)
        raise TimeoutError(f"Ollama chưa sẵn sàng sau {waitS:.0f} giây")

    def load(self, model: str) -> None:
        r = self.client.post(f"{self.baseUrl}/api/chat", json={
            "model": model, "messages": [], "keep_alive": self.keepAlive, "options": {"num_ctx": self.numCtx}})
        r.raise_for_status()

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        r = self.client.post(
            f"{self.baseUrl}/api/embed",
            json={"model": model, "input": texts, "keep_alive": self.keepAlive},
        )
        r.raise_for_status()
        return r.json()["embeddings"]

    @staticmethod
    def encodeImage(image: Path | bytes) -> str:
        data = image if isinstance(image, bytes) else Path(image).read_bytes()
        return base64.b64encode(data).decode("ascii")

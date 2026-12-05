from __future__ import annotations

import os
from functools import lru_cache

from ..settings import Settings, loadSettings
from ._ollama import OllamaHttp
from .base import Embedder, LlmClient, Reranker, VlmClient


@lru_cache(maxsize=2)
def _ollama(baseUrl: str, keepAlive: str, numCtx: int) -> OllamaHttp:
    return OllamaHttp(baseUrl, keepAlive, numCtx=numCtx)


def _http(s: Settings) -> OllamaHttp:
    return _ollama(s.get("ollama.baseUrl", "http://localhost:11434"), s.get("ollama.keepAlive", "10m"),
                   s.get("ollama.numCtx", 8192))


@lru_cache(maxsize=4)
def _litellmApi(baseUrl: str, keyEnv: str, tokenFile: str | None, jsonMode: str, timeout: float):
    from ._litellm import LitellmHttp

    return LitellmHttp(baseUrl, keyEnv=keyEnv, tokenFile=tokenFile, jsonMode=jsonMode, timeout=timeout)


def _litellm(s: Settings):
    urlEnv = s.get("litellm.urlEnv", "LITELLM_URL")
    baseUrl = os.environ.get(urlEnv, "").strip() or s.get("litellm.baseUrl")
    if not baseUrl:
        raise RuntimeError(f"Chưa có địa chỉ LiteLLM: đặt biến môi trường {urlEnv}")
    return _litellmApi(baseUrl, s.get("litellm.keyEnv", "LITELLM_KEY"), s.get("litellm.tokenFile"),
                       s.get("litellm.jsonMode", "schema"), float(s.get("litellm.timeout", 600)))


def getLlm(s: Settings | None = None, model: str | None = None, think: bool | None = None) -> LlmClient:
    s = s or loadSettings()
    cfg = s.get("models.llm")
    name = model or cfg["model"]
    if cfg["provider"] == "ollama":
        from .llm.ollama import OllamaLlm

        return OllamaLlm(_http(s), name, think=cfg.get("think", False) if think is None else think)
    if cfg["provider"] == "vllm":
        from .llm.vllm import VllmLlm

        return VllmLlm(s.get("vllm.baseUrl"), name)
    if cfg["provider"] == "litellm":
        from .llm.litellm import LitellmLlm

        return LitellmLlm(_litellm(s), name, think=cfg.get("think", False) if think is None else think,
                          thinkParams=cfg.get("thinkParams"))
    raise ValueError(f"LLM provider không hỗ trợ: {cfg['provider']}")


def llmLabel(s: Settings | None = None) -> str:
    s = s or loadSettings()
    cfg = s.get("models.llm")
    return cfg.get("label") or cfg["model"]


def llmHost(s: Settings | None = None) -> str:
    s = s or loadSettings()
    return {"ollama": "Ollama", "vllm": "vLLM", "litellm": "LiteLLM"}.get(s.get("models.llm.provider"), "")


def getVlm(s: Settings | None = None, model: str | None = None, think: bool | None = None) -> VlmClient:
    s = s or loadSettings()
    cfg = s.get("models.vlm")
    name = model or cfg["model"]
    if cfg["provider"] == "ollama":
        from .vlm.ollama import OllamaVlm

        return OllamaVlm(_http(s), name, think=cfg.get("think", False) if think is None else think)
    if cfg["provider"] == "vllm":
        from .vlm.vllm import VllmVlm

        return VllmVlm(s.get("vllm.baseUrl"), name)
    if cfg["provider"] == "litellm":
        from .vlm.litellm import LitellmVlm

        return LitellmVlm(_litellm(s), name, think=cfg.get("think", False) if think is None else think,
                          thinkParams=cfg.get("thinkParams"))
    raise ValueError(f"VLM provider không hỗ trợ: {cfg['provider']}")


_INSTANCES: dict[tuple, object] = {}


def _cached(key: tuple, factory):
    if key not in _INSTANCES:
        _INSTANCES[key] = factory()
    return _INSTANCES[key]


def getEmbedder(s: Settings | None = None) -> Embedder:
    s = s or loadSettings()
    cfg = s.get("models.embedder")
    if cfg["provider"] == "flag":
        from .embedder.bgeM3 import BgeM3Embedder

        return _cached(("embedder", cfg["model"], cfg.get("device", "mps")),
                       lambda: BgeM3Embedder(cfg["model"], device=cfg.get("device", "mps")))
    if cfg["provider"] == "ollama":
        from .embedder.ollamaEmbed import OllamaEmbedder

        return OllamaEmbedder(_http(s), cfg["model"])
    raise ValueError(f"Embedder provider không hỗ trợ: {cfg['provider']}")


def getReranker(s: Settings | None = None) -> Reranker:
    s = s or loadSettings()
    cfg = s.get("models.reranker")
    if cfg["provider"] == "flag":
        from .reranker.bgeReranker import BgeReranker

        return _cached(("reranker", cfg["model"], cfg.get("device", "mps")),
                       lambda: BgeReranker(cfg["model"], device=cfg.get("device", "mps")))
    if cfg["provider"] == "litellm":
        from .reranker.litellmRerank import LitellmReranker

        return LitellmReranker(_litellm(s), cfg["model"])
    raise ValueError(f"Reranker provider không hỗ trợ: {cfg['provider']}")

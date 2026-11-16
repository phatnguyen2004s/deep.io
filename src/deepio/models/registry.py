from __future__ import annotations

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


def getLlm(s: Settings | None = None, model: str | None = None) -> LlmClient:
    s = s or loadSettings()
    cfg = s.get("models.llm")
    name = model or cfg["model"]
    if cfg["provider"] == "ollama":
        from .llm.ollama import OllamaLlm

        return OllamaLlm(_http(s), name, think=cfg.get("think", False))
    if cfg["provider"] == "vllm":
        from .llm.vllm import VllmLlm

        return VllmLlm(s.get("vllm.baseUrl"), name)
    raise ValueError(f"LLM provider không hỗ trợ: {cfg['provider']}")


def llmChoices(s: Settings | None = None) -> tuple[list[dict], str | None]:
    s = s or loadSettings()
    cfg = s.get("models.llmChoices") or {}
    return cfg.get("options", []), cfg.get("default")


def getLlmChoice(choiceId: str, s: Settings | None = None) -> tuple[LlmClient, dict]:
    s = s or loadSettings()
    opts, _ = llmChoices(s)
    opt = next((o for o in opts if o["id"] == choiceId), None)
    if opt is None:
        raise ValueError(f"Không có mô hình '{choiceId}'")

    def make():
        from .llm.ollama import OllamaLlm

        return OllamaLlm(_http(s), opt["model"], think=opt.get("think", False))

    return _cached(("llm", opt["model"]), make), opt


def getVlm(s: Settings | None = None, model: str | None = None) -> VlmClient:
    s = s or loadSettings()
    cfg = s.get("models.vlm")
    name = model or cfg["model"]
    if cfg["provider"] == "ollama":
        from .vlm.ollama import OllamaVlm

        return OllamaVlm(_http(s), name, think=cfg.get("think", False))
    if cfg["provider"] == "vllm":
        from .vlm.vllm import VllmVlm

        return VllmVlm(s.get("vllm.baseUrl"), name)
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
    raise ValueError(f"Reranker provider không hỗ trợ: {cfg['provider']}")

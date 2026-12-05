from __future__ import annotations

import json

import httpx
import pytest

from deepio.models._litellm import LitellmHttp, resolveBaseUrl
from deepio.models.llm.litellm import LitellmLlm
from deepio.models.reranker.litellmRerank import LitellmReranker
from deepio.models.vlm.litellm import LitellmVlm

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16
JPG = b"\xff\xd8\xff\xe0" + b"0" * 16


def _api(handler, monkeypatch, key="sk-test", **kw) -> LitellmHttp:
    monkeypatch.setenv("TEST_LITELLM_KEY", key)
    api = LitellmHttp("https://llm.example", keyEnv="TEST_LITELLM_KEY", **kw)
    api.client = httpx.Client(transport=httpx.MockTransport(handler))
    return api


def _reply(text, finish="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": finish}],
                                     "usage": {"prompt_tokens": 7, "completion_tokens": 3}})


def testBaseUrl():
    assert resolveBaseUrl("https://a.b/") == "https://a.b/v1"
    assert resolveBaseUrl("https://a.b/vinsoc/v1") == "https://a.b/vinsoc/v1"


def testChatSendsSchemaAndKey(monkeypatch):
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], json.loads(req.content)
        return _reply('{"answer": "ok"}', "length")

    llm = LitellmLlm(_api(handler, monkeypatch), "v-llm")
    out = llm.chat([{"role": "user", "content": "hi"}], jsonSchema={"type": "object"}, maxTokens=50)
    assert seen["url"] == "https://llm.example/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert seen["body"]["max_tokens"] == 50
    assert out.text == '{"answer": "ok"}' and out.raw["done_reason"] == "length" and out.promptTokens == 7


def testJsonModeObject(monkeypatch):
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return _reply("{}")

    LitellmLlm(_api(handler, monkeypatch, jsonMode="object"), "m").chat([], jsonSchema={"type": "object"})
    assert seen["body"]["response_format"] == {"type": "json_object"}


def testThinkParamsOnlyWhenThinking(monkeypatch):
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return _reply("x")

    llm = LitellmLlm(_api(handler, monkeypatch), "m", thinkParams={"reasoning_effort": "high"})
    llm.chat([])
    llm.withThink(True).chat([])
    assert "reasoning_effort" not in bodies[0] and bodies[1]["reasoning_effort"] == "high"


def testStreamCallbacks(monkeypatch):
    sse = "".join(f"data: {json.dumps(c)}\n\n" for c in [
        {"choices": [{"delta": {"reasoning_content": "nghĩ"}}]},
        {"choices": [{"delta": {"content": "Xin "}}]},
        {"choices": [{"delta": {"content": "chào"}, "finish_reason": "stop"}]},
    ]) + "data: [DONE]\n\n"

    def handler(req):
        assert json.loads(req.content)["stream"] is True
        return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})

    thoughts, pieces = [], []
    out = LitellmLlm(_api(handler, monkeypatch), "m").chat([], onThinking=thoughts.append, onContent=pieces.append)
    assert out.text == "Xin chào" and pieces == ["Xin ", "chào"] and thoughts == ["nghĩ"]
    assert out.raw["done_reason"] == "stop"


def testVlmSendsImageParts(monkeypatch):
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return _reply("{}")

    LitellmVlm(_api(handler, monkeypatch), "m").readImage(JPG, "đọc bảng")
    content = seen["body"]["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert content[1] == {"type": "text", "text": "đọc bảng"}


def testOllamaStyleImagesConverted(monkeypatch):
    import base64

    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return _reply("{}")

    msg = {"role": "user", "content": "xem", "images": [base64.b64encode(PNG).decode()]}
    LitellmLlm(_api(handler, monkeypatch), "m").chat([msg])
    content = seen["body"]["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/png;base64,") and content[1]["text"] == "xem"


def testRetryOn503(monkeypatch):
    calls = []
    monkeypatch.setattr("deepio.models._litellm.time.sleep", lambda s: None)

    def handler(req):
        calls.append(1)
        return httpx.Response(503, text="busy") if len(calls) == 1 else _reply("ok")

    assert LitellmLlm(_api(handler, monkeypatch), "m").chat([]).text == "ok" and len(calls) == 2


def testMissingKey(monkeypatch):
    api = _api(lambda req: _reply("x"), monkeypatch, key="")
    with pytest.raises(RuntimeError, match="TEST_LITELLM_KEY"):
        LitellmLlm(api, "m").chat([])


def testTokenFile(monkeypatch, tmp_path):
    token = tmp_path / "token.txt"
    token.write_text("tok-123\n")
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        return _reply("x")

    LitellmLlm(_api(handler, monkeypatch, key="", tokenFile=str(token)), "m").chat([])
    assert seen["auth"] == "Bearer tok-123"


def testRerankKeepsOrder(monkeypatch):
    def handler(req):
        body = json.loads(req.content)
        assert req.url.path == "/v1/rerank" and body["top_n"] == 3
        return httpx.Response(200, json={"results": [{"index": 2, "relevance_score": 0.9},
                                                     {"index": 0, "relevance_score": 0.5},
                                                     {"index": 1, "relevance_score": 0.1}]})

    scores = LitellmReranker(_api(handler, monkeypatch), "r").score("q", ["a", "b", "c"])
    assert scores == [0.5, 0.1, 0.9]


def testRegistryProfile(monkeypatch):
    from deepio.models import registry
    from deepio.settings import loadSettings

    loadSettings.cache_clear()
    registry._litellmApi.cache_clear()
    monkeypatch.setenv("DEEPIO_PROFILE", "vinsoc")
    monkeypatch.setenv("LITELLM_URL", "https://proxy.example")
    s = loadSettings()
    llm, vlm = registry.getLlm(s), registry.getVlm(s, think=True)
    assert llm.name == "litellm:v-llm-v1-medium-moe-aide-cmc" and llm.api.baseUrl == "https://proxy.example/v1"
    assert vlm.think is True and vlm.api is llm.api
    assert registry.llmHost(s) == "LiteLLM"
    loadSettings.cache_clear()

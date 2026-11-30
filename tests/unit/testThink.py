from deepio.models._ollama import OllamaHttp
from deepio.models.llm.ollama import OllamaLlm


class FakeResp:
    def __init__(self, reason="stop", content="ok"):
        self.status_code = 200
        self.reason, self.content = reason, content

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self.content}, "done_reason": self.reason}


class FakeClient:
    def __init__(self, thinkReason="stop"):
        self.bodies = []
        self.thinkReason = thinkReason

    def post(self, url, json):
        self.bodies.append(json)
        if json.get("think"):
            return FakeResp(self.thinkReason, "" if self.thinkReason == "length" else "ok")
        return FakeResp()


def makeHttp(thinkReason="stop"):
    http = OllamaHttp("http://localhost:11434")
    http.client = FakeClient(thinkReason)
    return http


def testWithThinkSharesHttpAndKeepsOriginal():
    http = makeHttp()
    base = OllamaLlm(http, "qwen3.5:9b", think=False)
    on = base.withThink(True)
    assert on is not base and on.think is True and on.http is http
    assert base.think is False
    assert base.withThink(False) is base


def testThinkAddsTokenBudget():
    http = makeHttp()
    OllamaLlm(http, "m", think=False).chat([{"role": "user", "content": "x"}], maxTokens=100)
    OllamaLlm(http, "m", think=True).chat([{"role": "user", "content": "x"}], maxTokens=100)
    off, on = http.client.bodies
    assert off["think"] is False and off["options"]["num_predict"] == 100
    assert on["think"] is True and on["options"]["num_predict"] == 100 + OllamaHttp.THINK_TOKENS


def testThinkOutOfBudgetFallsBackToNoThink():
    http = makeHttp("length")
    resp = OllamaLlm(http, "m", think=True).chat([{"role": "user", "content": "x"}], maxTokens=100)
    first, second = http.client.bodies
    assert first["think"] is True and second["think"] is False
    assert resp.text == "ok" and resp.raw["thinkFallback"] is True


def testThinkWithinBudgetNoFallback():
    http = makeHttp("stop")
    resp = OllamaLlm(http, "m", think=True).chat([{"role": "user", "content": "x"}], maxTokens=100)
    assert len(http.client.bodies) == 1 and "thinkFallback" not in resp.raw

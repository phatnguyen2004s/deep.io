import json

import pytest

from deepio.models.base import LlmResponse
from deepio.query.greeting import classify, hasGreeting


class FakeLlm:
    name = "fake"

    def __init__(self, out):
        self.out = out
        self.calls = 0

    def chat(self, messages, **kw):
        self.calls += 1
        if isinstance(self.out, Exception):
            raise self.out
        text = self.out if isinstance(self.out, str) else json.dumps(self.out, ensure_ascii=False)
        return LlmResponse(text=text, model="fake", ms=1.0)


@pytest.mark.parametrize("text", [
    "xin chào", "Chào bạn nha", "chao ban", "hé lu", "Helloooo", "hi deep.io", "alo alo", "cảm ơn nhiều",
    "cam on", "tạm biệt", "bye", "bạn là ai", "bạn dùng mô hình gì vậy", "Chào bạn, cho mình hỏi số cảnh báo tháng 6",
])
def testKeywordHit(text):
    assert hasGreeting(text)


@pytest.mark.parametrize("text", [
    "Có bao nhiêu cảnh báo trong tháng 6/2026?", "CVE-2024-3400 ảnh hưởng thiết bị nào?", "Nhóm APT29 dùng kỹ thuật nào",
    "thiết bị chính trong hệ thống", "phishing là gì", "chaos engineering", "his",
])
def testKeywordMiss(text):
    assert not hasGreeting(text)


def testNoKeywordSkipsLlm():
    llm = FakeLlm({"social": "x", "task": "", "reply": "x"})
    g = classify(llm, "Có bao nhiêu cảnh báo tháng 6?")
    assert (g.kind, g.task, g.called, llm.calls) == ("task", "Có bao nhiêu cảnh báo tháng 6?", False, 0)


def testGreetingOnly():
    g = classify(FakeLlm({"social": "xin chào", "task": "", "reply": "Xin chào!"}), "xin chào")
    assert (g.kind, g.reply, g.task, g.called) == ("greeting", "Xin chào!", "", True)


def testMixedUsesTask():
    g = classify(FakeLlm({"social": "Chào bạn", "task": "Số cảnh báo tháng 6?", "reply": "Chào bạn, mình tra ngay."}),
                 "Chào bạn, số cảnh báo tháng 6?")
    assert (g.kind, g.reply, g.task) == ("mixed", "Chào bạn, mình tra ngay.", "Số cảnh báo tháng 6?")


def testShortTaskBecomesGreeting():
    g = classify(FakeLlm({"social": "chào bạn", "task": "nha", "reply": "Chào bạn!"}), "chào bạn nha")
    assert (g.kind, g.task) == ("greeting", "")


def testNoSocialKeepsOriginalQuestion():
    q = "Bảng chào giá dịch vụ SOC gồm những mục nào?"
    g = classify(FakeLlm({"social": "", "task": "chào giá dịch vụ SOC", "reply": ""}), q)
    assert (g.kind, g.reply, g.task) == ("task", "", q)


@pytest.mark.parametrize("out", [RuntimeError("down"), "không phải json", {"social": "xin chào", "task": "", "reply": ""},
                                 {"social": "", "task": "", "reply": "Xin chào!"}])
def testFallbackToTask(out):
    g = classify(FakeLlm(out), "xin chào, CVE-2024-3400 là gì")
    assert (g.kind, g.reply, g.task) == ("task", "", "xin chào, CVE-2024-3400 là gì")


def testCleansLeadAndBrand():
    g = classify(FakeLlm({"social": "Xin chào nha", "task": "cho mình hỏi: Số cảnh báo tháng 6?",
                          "reply": "Chào bạn! Deep.io tra cứu ngay."}), "Xin chào nha, cho mình hỏi: Số cảnh báo tháng 6?")
    assert (g.task, g.reply) == ("Số cảnh báo tháng 6?", "Chào bạn! deep.io tra cứu ngay.")


def testModelQuestionNamesLabel():
    g = classify(FakeLlm({"social": "bạn dùng mô hình gì", "task": "", "reply": "Mình là deep.io."}),
                 "bạn dùng mô hình gì", "Qwen 3.5")
    assert g.kind == "greeting" and "Qwen 3.5" in g.reply

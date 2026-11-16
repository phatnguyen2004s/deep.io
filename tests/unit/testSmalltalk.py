import pytest

from deepio.query.smalltalk import REPLIES, detectSmalltalk


@pytest.mark.parametrize("text,kind", [
    ("Xin chào!", "greet"),
    ("chào bạn", "greet"),
    ("Chào deep.io 👋", "greet"),
    ("hello", "greet"),
    ("Hi there", "greet"),
    ("Cảm ơn bạn nhiều nhé!", "thanks"),
    ("cám ơn", "thanks"),
    ("Thank you very much", "thanks"),
    ("Tạm biệt", "bye"),
    ("ok", "ack"),
    ("Vâng ạ", "ack"),
    ("Bạn là ai?", "who"),
    ("Xin chào, cảm ơn bạn", "greet"),
])
def testSmalltalkDetected(text, kind):
    assert detectSmalltalk(text) == REPLIES[kind]


@pytest.mark.parametrize("text", [
    "Tổng số cảnh báo tháng 8/2026 là bao nhiêu?",
    "Chào bạn, tháng 8 có bao nhiêu cảnh báo?",
    "Cảm ơn, còn tháng 7 thì sao?",
    "APT28 dùng kỹ thuật nào?",
    "ok vậy CVE-2026-21345 là gì",
    "Bạn là ai trong báo cáo sự cố SC-2026-096?",
    "",
    "   ",
])
def testNotSmalltalk(text):
    assert detectSmalltalk(text) is None


@pytest.mark.parametrize("text", [
    "Bạn là mô hình AI gì vậy?",
    "bạn dùng model nào",
    "Bạn đang chạy LLM gì thế?",
    "Mô hình gì vậy?",
    "Bạn là AI gì?",
    "Ai tạo ra bạn?",
    "deep.io được phát triển bởi ai?",
    "Bạn có phải là ChatGPT không?",
    "What model are you",
    "Vậy bạn sử dụng deepseek hay qwen?",
    "Bạn đang chạy Qwen 3.5 hay DeepSeek-R1?",
    "Cho mình hỏi bạn là AI gì",
])
def testModelQuestion(text):
    reply = detectSmalltalk(text, "DeepSeek R1")
    assert reply is not None and "DeepSeek R1" in reply


@pytest.mark.parametrize("text", [
    "AI là gì?",
    "LLM là gì?",
    "Transformer là mô hình gì?",
    "Mô hình nào thắng cờ vây năm 2016?",
    "ChatGPT ra mắt năm nào?",
    "Ai là người đặt ra thuật ngữ trí tuệ nhân tạo?",
    "Qwen hay DeepSeek tốt hơn cho tiếng Việt?",
    "Vậy tháng 8 có bao nhiêu cảnh báo?",
])
def testAiQuestionsGoToRag(text):
    assert detectSmalltalk(text, "DeepSeek R1") is None


def testModelReplyWithoutLabel():
    assert "một mô hình ngôn ngữ" in detectSmalltalk("bạn là mô hình gì")

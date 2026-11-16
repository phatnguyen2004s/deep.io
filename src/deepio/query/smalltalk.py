from __future__ import annotations

import re
import unicodedata

_PHRASES: dict[str, tuple[str, ...]] = {
    "greet": ("xin chào", "chào", "hello", "hi", "hey", "alo", "a lô", "good morning", "chào buổi sáng",
              "chào buổi chiều", "chào buổi tối"),
    "thanks": ("cảm ơn", "cám ơn", "cảm ơn nhiều", "cám ơn nhiều", "thanks", "thank you", "thank", "tks", "thx"),
    "bye": ("tạm biệt", "bye", "bye bye", "goodbye", "hẹn gặp lại"),
    "ack": ("ok", "oke", "okay", "okie", "được rồi", "vâng", "dạ", "ừ", "ừm", "tốt", "tuyệt", "hay quá"),
    "who": ("bạn là ai", "bạn là gì", "bạn làm được gì", "bạn giúp được gì", "giới thiệu bản thân"),
}
_FILLER = {"bạn", "nhé", "nhá", "nha", "ạ", "à", "nhiều", "lắm", "deepio", "deep", "io", "bot", "em", "anh", "chị", "mình",
           "nhe", "rất", "very", "much", "so", "there", "all", "mọi", "người", "you", "hen", "nhen"}

REPLIES = {
    "greet": "Xin chào! Bạn muốn tra cứu thông tin gì trong kho tài liệu?",
    "thanks": "Rất vui được giúp bạn. Nếu cần tra cứu thêm, cứ đặt câu hỏi nhé.",
    "bye": "Tạm biệt! Hẹn gặp lại bạn.",
    "ack": "Vâng. Bạn cứ đặt câu hỏi về tài liệu khi cần nhé.",
    "who": ("Tôi là deep.io, trợ lý tra cứu tài liệu. Tôi trả lời câu hỏi dựa trên các tài liệu PDF, DOCX, TXT "
            "trong kho, kèm trích dẫn để bạn mở đúng chỗ trong tài liệu gốc."),
}

_TAIL = r"(?:\s+(?:vậy|thế|đấy|đó|ạ|à|hả|nhỉ|nhé|nha|thế nhỉ|vậy ạ))*"
_SUBJ = r"(?:(?:bạn|deep\s*io|bot|em|hệ thống này|hệ thống)\s+)"
_NAME = r"(?:deepseek(?:\s*r1)?|qwen(?:\s*3)?(?:\s*5)?|chatgpt|gpt(?:\s*\d+)?|gemini|claude|llama)"
_LEAD = re.compile(r"^(?:(?:vậy|thế|còn|vậy thì|thế thì|rốt cuộc|cho (?:mình|tôi|em) hỏi|cho hỏi|xin hỏi)\s+)+")
_MODEL_RE = [re.compile(x) for x in (
    (rf"^{_SUBJ}?(?:(?:là|dùng|sử dụng|chạy|đang dùng|đang chạy|đang sử dụng|dựa trên|được xây dựng trên)\s+)?"
     rf"(?:mô hình|model|llm)(?:\s+(?:ai|ngôn ngữ|ngôn ngữ lớn))?\s+(?:gì|nào){_TAIL}$"),
    rf"^{_SUBJ}là\s+ai\s+(?:gì|nào){_TAIL}$",
    rf"^ai\s+(?:đã\s+)?(?:tạo ra|làm ra|phát triển|xây dựng|huấn luyện)\s+(?:bạn|deep\s*io|em){_TAIL}$",
    rf"^{_SUBJ}(?:được\s+)?(?:tạo ra|làm ra|phát triển|xây dựng|huấn luyện)\s+bởi\s+ai{_TAIL}$",
    (rf"^{_SUBJ}(?:có\s+)?phải\s+(?:là\s+)?(?:chatgpt|gpt|gemini|claude|deepseek|qwen|llama|copilot)"
     rf"(?:\s+\w+)?(?:\s+(?:không|ko|hả|à|chứ))?{_TAIL}$"),
    (rf"^{_SUBJ}?(?:(?:đang\s+)?(?:dùng|sử dụng|chạy|là)\s+)?(?:(?:mô hình|model)\s+)?{_NAME}"
     rf"(?:\s+hay\s+(?:là\s+)?{_NAME})+{_TAIL}$"),
    r"^(?:what|which)\s+(?:ai\s+)?(?:model|llm)\s+(?:are you|do you use|is this|powers you)$",
    r"^are you (?:chatgpt|gpt|gemini|claude|deepseek|qwen|llama)$",
)]


def modelReply(modelLabel: str | None) -> str:
    llm = f"mô hình {modelLabel}" if modelLabel else "một mô hình ngôn ngữ"
    return (f"Tôi là deep.io, trợ lý tra cứu tài liệu. Câu trả lời hiện được tạo bởi {llm}, chạy cục bộ trên máy "
            "này qua Ollama; bạn có thể đổi mô hình ở góc dưới ô chat. Tôi chỉ trả lời dựa trên tài liệu trong kho, "
            "kèm trích dẫn để bạn kiểm chứng.")


_MAX_WORDS = 8


def _norm(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", text).lower()
    t = re.sub(r"[^\w\s]", " ", t)
    return t.split()


def _match(words: list[str]) -> str | None:
    phrases = sorted(((kind, p.split()) for kind, ps in _PHRASES.items() for p in ps), key=lambda x: -len(x[1]))
    i, first = 0, None
    while i < len(words):
        for kind, toks in phrases:
            if words[i:i + len(toks)] == toks:
                first = first or kind
                i += len(toks)
                break
        else:
            if words[i] not in _FILLER:
                return None
            i += 1
    return first


def detectSmalltalk(text: str, modelLabel: str | None = None) -> str | None:
    words = _norm(text)
    joined = _LEAD.sub("", " ".join(words))
    if words and len(words) <= 14 and any(r.match(joined) for r in _MODEL_RE):
        return modelReply(modelLabel)
    if not words or len(words) > _MAX_WORDS:
        return None
    kind = _match(words)
    return REPLIES[kind] if kind else None

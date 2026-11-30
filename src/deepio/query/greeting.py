from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import dataclass

from ..models.base import LlmClient

KEYWORDS = (
    "xin chao", "chao", "hello", "helo", "hi", "hey", "alo", "a lo", "he lu", "he lo", "hallo", "good morning",
    "cam on", "thanks", "thank", "tks", "thx", "tam biet", "bye", "goodbye",
    "ban la ai", "ban la gi", "mo hinh gi", "model gi", "mo hinh nao",
)
_PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k).replace(r"\ ", r"\s+") for k in
                                                sorted(KEYWORDS, key=len, reverse=True)) + r")(?!\w)")

SCHEMA = {
    "type": "object",
    "properties": {
        "social": {"type": "string"},
        "task": {"type": "string"},
        "reply": {"type": "string"},
    },
    "required": ["social", "task", "reply"],
}

PROMPT = """Bạn là deep.io, trợ lý tra cứu tài liệu an ninh mạng. Bạn chỉ trả lời dựa trên tài liệu PDF, DOCX, TXT trong kho, kèm trích dẫn để người dùng mở đúng chỗ trong tài liệu gốc. Câu trả lời được tạo bởi mô hình {label} chạy cục bộ trên máy này.

Tách tin nhắn của người dùng thành hai phần và trả về JSON:
- social: chép nguyên văn mọi lời xã giao trong tin nhắn (chào hỏi như "chào bạn", "hello", "hé lu", "alo"; cảm ơn; tạm biệt; câu hỏi về bạn như "bạn là ai", "bạn dùng mô hình gì"), kể cả lời dẫn như "cho mình hỏi". Không có thì để rỗng.
- task: chép nguyên văn phần câu hỏi hoặc yêu cầu tra cứu tài liệu còn lại sau khi bỏ lời xã giao. Không có thì để rỗng.
- reply: nếu social không rỗng, một câu đáp ngắn, thân thiện bằng tiếng Việt (tối đa 2 câu), đáp đúng loại xã giao: chào thì chào lại, cảm ơn thì đáp "không có gì", tạm biệt thì chào tạm biệt, hỏi về bạn thì giới thiệu bạn là deep.io và mô hình {label}. Nếu task không rỗng, thêm ý bạn sẽ tra cứu ngay, không trả lời câu hỏi. Không nêu số liệu, tên tài liệu hay nội dung tài liệu. Nếu social rỗng thì để reply rỗng.

Chữ như "chào", "cảm ơn", "hello", "mô hình" nằm trong nội dung câu hỏi (tên sản phẩm, tên chiến dịch, thuật ngữ như "chào hàng") thì thuộc task, không phải lời xã giao.

Ví dụ:
"xin chào" -> social "xin chào", task "", reply "Xin chào! Bạn muốn tra cứu gì trong kho tài liệu?"
"cảm ơn nhé" -> social "cảm ơn nhé", task "", reply "Không có gì, rất vui được giúp bạn."
"Chào bạn, CVE-2024-3400 ảnh hưởng thiết bị nào?" -> social "Chào bạn", task "CVE-2024-3400 ảnh hưởng thiết bị nào?", reply "Chào bạn! Mình tra cứu ngay đây."
"Năm 2024 có bao nhiêu sự cố? Thanks nha" -> social "Thanks nha", task "Năm 2024 có bao nhiêu sự cố?", reply "Không có gì! Mình tra cứu ngay cho bạn."
"Email chào hàng giả mạo có đặc điểm gì?" -> social "", task "Email chào hàng giả mạo có đặc điểm gì?", reply ""

TIN NHẮN: {text}"""

MAX_REPLY = 400
_ASKS_MODEL = re.compile(r"(?<!\w)(?:mo\s+hinh|model|llm)(?!\w)")
_LEAD = re.compile(r"^(?:(?:giờ|vậy|thế|rồi)\s+)?(?:cho\s+(?:mình|tôi|em|anh|chị)\s+hỏi|cho\s+hỏi|xin\s+hỏi)\s*[:,]?\s*",
                   re.IGNORECASE)


@dataclass
class GreetingResult:
    kind: str
    reply: str
    task: str
    ms: float = 0.0
    called: bool = False


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"(\w)\1{2,}", r"\1", t)
    return re.sub(r"[^\w\s]", " ", t)


def hasGreeting(text: str) -> bool:
    return bool(_PATTERN.search(_plain(text)))


def _parse(raw: str) -> dict | None:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    try:
        data = json.loads(m.group(0) if m else raw)
    except (json.JSONDecodeError, AttributeError):
        return None
    return data if isinstance(data, dict) else None


def classify(llm: LlmClient, text: str, label: str | None = None) -> GreetingResult:
    question = text.strip()
    if not hasGreeting(question):
        return GreetingResult("task", "", question)
    t0 = time.perf_counter()
    try:
        resp = llm.chat([{"role": "user", "content": PROMPT.format(label=label or "ngôn ngữ", text=question)}],
                        jsonSchema=SCHEMA, temperature=0.0, maxTokens=300)
        data = _parse(resp.text) or {}
    except Exception:
        data = {}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    social = str(data.get("social") or "").strip()
    task = _LEAD.sub("", str(data.get("task") or "").strip())
    reply = re.sub(r"\bDeep\.io\b", "deep.io", str(data.get("reply") or "").strip()[:MAX_REPLY])
    if not data or not social or not reply:
        return GreetingResult("task", "", question, ms, True)
    if len(task) < 4:
        if label and _ASKS_MODEL.search(_plain(question)) and label.lower() not in reply.lower():
            reply = f"{reply} Câu trả lời của mình được tạo bởi mô hình {label}, chạy cục bộ trên máy này."
        return GreetingResult("greeting", reply, "", ms, True)
    return GreetingResult("mixed", reply, task, ms, True)

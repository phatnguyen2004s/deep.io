from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field

from ..models.base import LlmClient

MAX_PARTS = 4
MAX_REPLY = 400
FIELDS = ("target", "period", "document", "need")
_SID = re.compile(r"\[S\d+\]")

SCHEMA = {
    "type": "object",
    "properties": {
        "social": {"type": "string"},
        "reply": {"type": "string"},
        "question": {"type": "string"},
        "parts": {"type": "array", "items": {"type": "string"}},
        "target": {"type": "string"},
        "period": {"type": "string"},
        "document": {"type": "string"},
        "need": {"type": "string"},
    },
    "required": ["social", "reply", "question", "parts", "target", "period", "document", "need"],
}

PROMPT = """Bạn là deep.io, trợ lý tra cứu tài liệu an ninh mạng. Bạn chỉ trả lời dựa trên tài liệu PDF, DOCX, TXT trong kho, kèm trích dẫn. Câu trả lời được tạo bởi mô hình {label} chạy cục bộ trên máy này.

Đọc tin nhắn mới của người dùng (và hội thoại trước nếu có), tách và phân tích, trả về JSON:
- social: chép nguyên văn mọi lời xã giao trong tin nhắn (chào hỏi như "chào bạn", "hello", "hé lu", "alo"; cảm ơn; tạm biệt; câu hỏi về bạn như "bạn là ai", "bạn dùng mô hình gì"), kể cả lời dẫn như "cho mình hỏi". Không có thì để rỗng.
- question: phần câu hỏi hoặc yêu cầu tra cứu, phân tích tài liệu còn lại sau khi bỏ lời xã giao, viết thành MỘT câu hỏi độc lập. Nếu có hội thoại trước, thay từ chỉ trỏ ("đó", "này", "tháng đó", "còn ... thì sao") bằng đối tượng, thời gian, tài liệu cụ thể trong hội thoại. Giữ nguyên ý và cách gọi tên của người dùng, không thêm thông tin, không trả lời. Không có thì để rỗng.
- reply: nếu social không rỗng, một câu đáp ngắn, thân thiện bằng tiếng Việt (tối đa 2 câu), đáp đúng loại xã giao: chào thì chào lại, cảm ơn thì đáp "không có gì", tạm biệt thì chào tạm biệt, hỏi về bạn thì giới thiệu bạn là deep.io và mô hình {label}. Nếu question không rỗng, thêm ý bạn sẽ tra cứu ngay; không trả lời câu hỏi, không nêu số liệu hay nội dung tài liệu. Nếu social rỗng thì để reply rỗng.
- parts: chỉ khi question hỏi từ HAI thông tin độc lập trở lên (nhiều kỳ, nhiều đơn vị, nhiều mã, nhiều văn bản, hoặc nhiều vế hỏi khác nhau), tách thành các câu hỏi con, mỗi câu tự đủ nghĩa (lặp lại đối tượng, kỳ, văn bản cần thiết), tối đa 4. Câu hỏi một ý để [].
- target: đối tượng chính được hỏi (đơn vị, tổ chức, hệ thống, sản phẩm, mã CVE, chỉ số...), viết ngắn. Không có thì rỗng.
- period: kỳ hoặc thời điểm được hỏi đúng như người dùng nêu (ví dụ "tháng 02/2022", "năm 2024", "quý 3/2023"). Không có thì rỗng.
- document: văn bản hoặc tài liệu được nhắc tới (ví dụ "Thông tư 12/2022/TT-BTTTT", "RFC 9116", "phụ lục 1"). Không có thì rỗng.
- need: thông tin cụ thể cần tìm, viết ngắn (ví dụ "ngày hết hiệu lực", "số lượt kết nối CnC", "người ký"). Không có thì rỗng.
Chữ như "chào", "cảm ơn", "hello", "mô hình" nằm trong nội dung cần tra cứu (tên chiến dịch, thuật ngữ như "chào hàng", "mô hình tham chiếu") thuộc question, không phải lời xã giao. Chỉ lấy từ tin nhắn và hội thoại; không đoán, không bổ sung kiến thức ngoài.

Ví dụ:
"xin chào" -> social "xin chào", question "", reply "Xin chào! Bạn muốn tra cứu gì trong kho tài liệu?"
"cảm ơn nhé" -> social "cảm ơn nhé", question "", reply "Không có gì, rất vui được giúp bạn."
"Chào bạn, CVE-2024-3400 ảnh hưởng thiết bị nào?" -> social "Chào bạn", question "CVE-2024-3400 ảnh hưởng thiết bị nào?", reply "Chào bạn! Mình tra cứu ngay đây.", target "CVE-2024-3400", need "thiết bị bị ảnh hưởng"
"Năm 2024 có bao nhiêu sự cố? Thanks nha" -> social "Thanks nha", question "Năm 2024 có bao nhiêu sự cố?", reply "Không có gì! Mình tra cứu ngay cho bạn.", period "năm 2024", need "số sự cố"
"Thông tư 12/2022/TT-BTTTT hết hiệu lực từ ngày nào?" -> social "", question giữ nguyên, reply "", target "Thông tư 12/2022/TT-BTTTT", document "Thông tư 12/2022/TT-BTTTT", need "ngày hết hiệu lực"
"Số cảnh báo tháng 3 và tháng 4/2024 là bao nhiêu?" -> social "", parts ["Số cảnh báo tháng 3/2024 là bao nhiêu?", "Số cảnh báo tháng 4/2024 là bao nhiêu?"], period "tháng 3 và tháng 4/2024", need "số cảnh báo"
"Email chào hàng giả mạo có đặc điểm gì?" -> social "", question giữ nguyên, reply "", need "đặc điểm email chào hàng giả mạo"
{history}
TIN NHẮN: {text}"""


@dataclass
class Understanding:
    kind: str
    reply: str
    question: str
    parts: list[str] = field(default_factory=list)
    target: str = ""
    period: str = ""
    document: str = ""
    need: str = ""
    ms: float = 0.0
    ok: bool = True

    def toDict(self) -> dict:
        return asdict(self)

    def focusNote(self) -> str:
        labels = {"target": "Đối tượng", "period": "Kỳ, thời điểm", "document": "Văn bản, tài liệu", "need": "Thông tin cần"}
        lines = [f"- {labels[k]}: {getattr(self, k)}" for k in FIELDS if getattr(self, k)]
        if not lines:
            return ""
        return ("\n\nYÊU CẦU CỦA CÂU HỎI (đọc từ câu hỏi):\n" + "\n".join(lines) +
                "\nChỉ trả lời bằng nguồn nói đúng đối tượng, kỳ và văn bản trên. Nguồn chỉ có thông tin của đối tượng, "
                "kỳ hoặc văn bản khác, hoặc không có đúng thông tin cần, thì không dùng để trả lời.")


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _parse(raw: str) -> dict | None:
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    try:
        data = json.loads(m.group(0) if m else raw)
    except (json.JSONDecodeError, AttributeError):
        return None
    return data if isinstance(data, dict) else None


def _history(history: list[dict] | None, turns: int = 3) -> str:
    if not history:
        return ""
    lines = []
    for h in history[-turns:]:
        lines.append(f"Người dùng: {_clean(h.get('question'))}")
        if h.get("answer"):
            ans = _SID.sub("", _clean(h["answer"]))[:600]
            lines.append(f"Trợ lý: {ans}")
    return "\nHỘI THOẠI TRƯỚC:\n" + "\n".join(lines) + "\n"


_LEAD = re.compile(r"^(?:(?:giờ|vậy|thế|rồi)\s+)?(?:cho\s+(?:mình|tôi|em|anh|chị)\s+hỏi|cho\s+hỏi|xin\s+hỏi)\s*[:,]?\s*",
                   re.IGNORECASE)


def fromData(data: dict | None, text: str, ms: float = 0.0) -> Understanding:
    original = text.strip()
    if not data:
        return Understanding("task", "", original, ms=ms, ok=False)
    social = _clean(data.get("social"))
    reply = re.sub(r"\bDeep\.io\b", "deep.io", _clean(data.get("reply"))[:MAX_REPLY])
    question = _LEAD.sub("", _clean(data.get("question")))
    extra = {k: _clean(data.get(k))[:160] for k in FIELDS}
    parts = [p for p in (_clean(x) for x in (data.get("parts") or []) if isinstance(x, str)) if len(p) >= 8]
    parts = list(dict.fromkeys(parts))[:MAX_PARTS]
    if len(parts) < 2:
        parts = []
    if social and reply and len(question) < 4:
        return Understanding("social", reply, "", ms=ms)
    if len(question) < 4:
        question = original
    kind = "mixed" if social and reply else "task"
    return Understanding(kind, reply if kind == "mixed" else "", question, parts, ms=ms, **extra)


def understand(llm: LlmClient, text: str, history: list[dict] | None = None, label: str | None = None) -> Understanding:
    t0 = time.perf_counter()
    prompt = PROMPT.replace("{label}", label or "ngôn ngữ").replace("{history}", _history(history)) \
        .replace("{text}", text.strip())
    try:
        resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=SCHEMA, temperature=0.0, maxTokens=600)
        data = _parse(resp.text)
    except Exception:
        data = None
    u = fromData(data, text, round((time.perf_counter() - t0) * 1000, 1))
    if u.kind == "task" and not history:
        u.question = text.strip()
    return u

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field

from ..models.base import LlmClient

MAX_PARTS = 4
MAX_REPLY = 400
FIELDS = ("target", "period", "document", "need")
SCOPES = ("traCuu", "soSanh", "tinhToan", "lietKe", "tomTat")
SCOPE_LABEL = {"traCuu": "tra cứu", "soSanh": "so sánh", "tinhToan": "tính toán", "lietKe": "liệt kê", "tomTat": "tóm tắt"}
_SID = re.compile(r"\[S\d+\]")
_MANY = re.compile(r",|;| và | với | hoặc ")

SCHEMA = {
    "type": "object",
    "properties": {
        "social": {"type": "string"},
        "reply": {"type": "string"},
        "question": {"type": "string"},
        "scope": {"type": "string", "enum": list(SCOPES)},
        "parts": {"type": "array", "items": {"type": "string"}},
        "target": {"type": "string"},
        "period": {"type": "string"},
        "document": {"type": "string"},
        "need": {"type": "string"},
    },
    "required": ["social", "reply", "question", "scope", "parts", "target", "period", "document", "need"],
}

SCHEMA_NOQ = {"type": "object", "properties": {k: v for k, v in SCHEMA["properties"].items() if k != "question"},
              "required": [k for k in SCHEMA["required"] if k != "question"]}

PROMPT = """Bạn là deep.io, trợ lý tra cứu tài liệu an ninh mạng, chạy mô hình {label} cục bộ. Đọc tin nhắn (và hội thoại trước nếu có), trả JSON:
- social: chép nguyên văn lời xã giao (chào, hello, hé lu, alo, cảm ơn, tạm biệt, hỏi bạn là ai hay dùng mô hình gì). Lời dẫn "cho mình hỏi", "xin hỏi" không phải xã giao. Chữ "chào", "mô hình"... nằm trong nội dung cần tra cứu (như "chào hàng", "mô hình tham chiếu") không phải xã giao. Không có thì "".
- reply: nếu có social, câu đáp ngắn tiếng Việt (tối đa 2 câu) đúng loại xã giao; hỏi về bạn thì nói bạn là deep.io dùng mô hình {label}; nếu còn câu hỏi thì thêm ý sẽ tra cứu ngay, không trả lời nội dung. Không có social thì "".
- question: câu hỏi tra cứu độc lập sau khi bỏ xã giao và lời dẫn. Có hội thoại trước thì thay từ chỉ trỏ ("đó", "này", "cùng báo cáo", "tháng đó") bằng tên đối tượng, văn bản, báo cáo, kỳ cụ thể; hội thoại không nêu tên thì mô tả bằng nội dung đã hỏi (ví dụ "báo cáo nêu CVE-2024-1709"). Giữ nguyên cách gọi, không thêm, không trả lời. Để "" nếu câu hỏi giống hệt tin nhắn hoặc không có câu hỏi.
- scope: loại yêu cầu: "traCuu" (hỏi một thông tin), "soSanh" (so sánh hai hay nhiều đối tượng, kỳ), "tinhToan" (tổng, chênh lệch, lớn nhất, tỷ lệ), "lietKe" (liệt kê nhiều mục), "tomTat" (tóm tắt, giải thích nội dung một văn bản). Chỉ xã giao thì "traCuu".
- parts: tách thành câu hỏi con tự đủ nghĩa (tối đa 4) chỉ khi các ý thuộc ĐỐI TƯỢNG KHÁC NHAU (khác kỳ, đơn vị, văn bản, mã CVE/IP/hash), kể cả khi cần cộng hay so sánh chúng. Hỏi nhiều thông tin của CÙNG một đối tượng thì không tách. Còn lại [].
- target, period, document, need: đối tượng chính, kỳ như người dùng nêu, văn bản được nhắc, thông tin cần tìm; ngắn gọn, chỉ lấy từ tin nhắn và hội thoại; không có thì "".
Ví dụ:
"xin chào" -> {"social":"xin chào","reply":"Xin chào! Bạn muốn tra cứu gì trong kho tài liệu?","question":"","parts":[],"target":"","period":"","document":"","need":""}
"Chào bạn, CVE-2024-3400 ảnh hưởng thiết bị nào?" -> social "Chào bạn", reply "Chào bạn! Mình tra cứu ngay đây.", question "CVE-2024-3400 ảnh hưởng thiết bị nào?", target "CVE-2024-3400", need "thiết bị bị ảnh hưởng"
"Cho mình hỏi Quyết định 742 do ai ký?" -> social "", question "Quyết định 742 do ai ký?", document "Quyết định 742", need "người ký"
"Số cảnh báo tháng 3 và tháng 4/2024?" -> question "", parts ["Số cảnh báo tháng 3/2024?","Số cảnh báo tháng 4/2024?"], period "tháng 3 và tháng 4/2024", need "số cảnh báo"
"Rủi ro A8 có mức khai thác nào và điểm tổng bao nhiêu?" -> question "", scope "traCuu", parts [], target "A8", need "mức khai thác, điểm tổng"
"Tổng kết nối CnC của BHXH Hà Nội và BHXH Quảng Ninh?" -> scope "tinhToan", parts ["Số kết nối CnC của BHXH Hà Nội?","Số kết nối CnC của BHXH Quảng Ninh?"], target "BHXH Hà Nội, BHXH Quảng Ninh", need "tổng số kết nối CnC"
"Thông tư 12/2022 quy định những gì?" -> scope "tomTat", document "Thông tư 12/2022", need "nội dung chính"
{history}
TIN NHẮN: {text}"""


@dataclass
class Understanding:
    kind: str
    reply: str
    question: str
    parts: list[str] = field(default_factory=list)
    scope: str = "traCuu"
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
    if not re.sub(r"[\W_]+", "", _LEAD.sub("", social)):
        social = ""
    reply = re.sub(r"\bDeep\.io\b", "deep.io", _clean(data.get("reply"))[:MAX_REPLY])
    question = _LEAD.sub("", _clean(data.get("question")))
    if "question" not in data:
        rest = original.replace(social, " ", 1) if social and social in original else original
        question = _LEAD.sub("", _clean(rest).lstrip(" ,.;:!?-–—").rstrip(" ,;:-–—"))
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
    scope = data.get("scope") if data.get("scope") in SCOPES else "traCuu"
    return Understanding(kind, reply if kind == "mixed" else "", question, parts, scope, ms=ms, **extra)


def _fold(t: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFD", (t or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


def needSplit(u: Understanding) -> bool:
    from .analyze import analyze

    infos = [analyze(p) for p in u.parts]
    periods = {tuple(sorted(p.label for p in x.periods)) for x in infos}
    codes = {tuple(sorted(x.entityKeys)) for x in infos}
    return len(periods) > 1 or len(codes) > 1 or bool(_MANY.search(u.target)) or bool(_MANY.search(u.document))


def understand(llm: LlmClient, text: str, history: list[dict] | None = None, label: str | None = None) -> Understanding:
    t0 = time.perf_counter()
    prompt = PROMPT.replace("{label}", label or "ngôn ngữ").replace("{history}", _history(history)) \
        .replace("{text}", text.strip())
    try:
        resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=SCHEMA if history else SCHEMA_NOQ,
                        temperature=0.0, maxTokens=400)
        data = _parse(resp.text)
    except Exception:
        data = None
    u = fromData(data, text, round((time.perf_counter() - t0) * 1000, 1))
    if u.kind == "task" and not history:
        u.question = text.strip()
    if history and u.kind != "social":
        grounded = _fold(u.question + " " + text)
        for k in FIELDS[:3]:
            if getattr(u, k) and _fold(getattr(u, k)) not in grounded:
                setattr(u, k, "")
    if u.parts and not needSplit(u):
        u.parts = []
    return u


def composeClarified(question: str, choice: str, options: list[str] | None = None) -> str:
    q = question.strip()
    c = _clean(choice)
    if c.lower() in ("tất cả", "tat ca", "all") and options:
        return f"{q} (trả lời đủ cho từng trường hợp: {'; '.join(_clean(o) for o in options)})"
    return f"{q} ({c})" if c else q

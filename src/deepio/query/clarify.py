from __future__ import annotations

import json
import re

from ..models.base import LlmClient

SCHEMA = {
    "type": "object",
    "properties": {
        "ambiguous": {"type": "boolean"},
        "dimension": {"type": "string", "enum": ["ky", "donVi", "vanBan", "ma", ""]},
        "question": {"type": "string"},
        "options": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "properties": {"label": {"type": "string"}, "sourceId": {"type": "string"}},
            "required": ["label", "sourceId"]}},
    },
    "required": ["ambiguous", "dimension", "question", "options"],
}

PROMPT = """Bạn kiểm tra một câu trả lời nháp của trợ lý tra cứu tài liệu.

CÂU HỎI: {question}

CÂU TRẢ LỜI NHÁP:
{answer}

TRÍCH DẪN:
{quotes}

Xét hai điều:
1. Câu hỏi có THIẾU kỳ (tháng, năm), đơn vị, văn bản hoặc mã cần thiết để chỉ ra MỘT đáp án không?
2. Câu trả lời nháp có đưa ra từ HAI đáp án khác nhau trở lên cho cùng điều được hỏi, do lấy từ các kỳ, đơn vị hoặc văn bản khác nhau không?
Đúng cả hai thì "ambiguous" = true: "dimension" là chiều đang thiếu ("ky", "donVi", "vanBan" hoặc "ma"); "question" là MỘT câu hỏi lại ngắn bằng tiếng Việt để người dùng chọn; "options" là 2 đến 4 lựa chọn, mỗi lựa chọn có "label" ngắn (giá trị của chiều đó kèm tên tài liệu ngắn, ví dụ "Tháng 3/2024 · NCSC") và "sourceId" của trích dẫn chứa đáp án đó.
Nếu chỉ có một đáp án, các trích dẫn cùng nói một đáp án, hoặc bổ sung cho nhau thành một câu trả lời, thì "ambiguous" = false, "dimension" = "", "question" = "", "options" = []."""


def judge(llm: LlmClient, question: str, raw: dict, smap: dict) -> dict | None:
    quotes = []
    for c in raw.get("citations", [])[:6]:
        sid = c.get("sourceId", "")
        src = smap.get(sid)
        if src is not None:
            quotes.append(f"[{sid}] {src.fileName}: {str(c.get('quote', ''))[:200]}")
    prompt = PROMPT.format(question=question, answer=str(raw.get("answer", ""))[:1500], quotes="\n".join(quotes))
    try:
        resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=SCHEMA, temperature=0.0, maxTokens=300)
        text = re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip()
        data = json.loads(re.search(r"\{.*\}", text, flags=re.DOTALL).group(0))
    except Exception:
        return None
    if not data.get("ambiguous"):
        return None
    return {"status": "clarify", "answer": data.get("question") or "", "clarify": {
        "dimension": data.get("dimension"), "options": data.get("options") or []}}

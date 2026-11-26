from __future__ import annotations

import re

from ..models.base import LlmClient

_SID = re.compile(r"\[S\d+\]")
PROMPT = """Bạn viết lại câu hỏi tiếp nối trong một cuộc hội thoại thành MỘT câu hỏi độc lập, đầy đủ nghĩa.
- Thay các từ chỉ trỏ như "đó", "này", "nhóm đó", "tháng đó", "còn ... thì sao" bằng đối tượng, thời gian, tài liệu cụ thể lấy từ hội thoại.
- Giữ nguyên ý định và phạm vi của câu hỏi mới, không thêm thông tin khác, không trả lời.
- Không chép lại nội dung câu trả lời trước vào câu hỏi; chỉ lấy tên đối tượng, thời gian hoặc tài liệu cần thay thế.
- Ví dụ: hỏi trước "Địa chỉ IP nào được nhóm X dùng?", câu tiếp nối "Nhóm đó dùng kỹ thuật nào?" thì viết lại "Nhóm X dùng kỹ thuật nào?".
- Chỉ trả về đúng một câu hỏi bằng tiếng Việt, không giải thích.

HỘI THOẠI TRƯỚC
{history}

CÂU HỎI TIẾP NỐI: {question}
CÂU HỎI ĐỘC LẬP:"""


def standalone(llm: LlmClient, history: list[dict], question: str, turns: int = 3) -> str:
    if not history:
        return question
    lines = []
    for h in history[-turns:]:
        lines.append(f"Người dùng: {h.get('question', '').strip()}")
        if h.get("answer"):
            ans = _SID.sub("", h["answer"]).strip()[:600]
            lines.append(f"Trợ lý: {ans}")
    resp = llm.chat([{"role": "user", "content": PROMPT.format(history="\n".join(lines), question=question.strip())}],
                    temperature=0.0, maxTokens=160)
    text = re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip().splitlines()
    out = next((t.strip().strip('"“”') for t in text if t.strip()), "")
    out = re.sub(r"^(câu hỏi độc lập|câu hỏi)\s*:\s*", "", out, flags=re.IGNORECASE)
    return out if 8 <= len(out) <= 400 else question

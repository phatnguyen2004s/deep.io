from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable

from jinja2 import Template

from ..models.base import LlmClient
from ..settings import loadSettings

DIMENSIONS = ("ky", "donVi", "vanBan", "ma")


def answerSchema(sids: list[str] | None = None, allowClarify: bool = False) -> dict:
    sid = {"type": "string", "enum": sids} if sids else {"type": "string"}
    out = {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "citations": {"type": "array", "maxItems": 6, "items": {
                "type": "object",
                "properties": {"sourceId": sid, "quote": {"type": "string"}},
                "required": ["sourceId", "quote"]}},
            "numbers": {"type": "array", "items": {
                "type": "object",
                "properties": {"value": {"type": "number"}, "formula": {"type": "string"},
                               "operands": {"type": "array", "items": sid}},
                "required": ["value", "formula", "operands"]}},
            "status": {"type": "string", "enum": ["answered", "refused"]},
        },
        "required": ["answer", "citations", "numbers", "status"],
    }
    if allowClarify:
        out["properties"]["status"]["enum"] = ["answered", "refused", "clarify"]
        out["properties"]["clarify"] = {"type": "object", "properties": {
            "dimension": {"type": "string", "enum": list(DIMENSIONS)},
            "options": {"type": "array", "maxItems": 4, "items": {
                "type": "object", "properties": {"label": {"type": "string"}, "sourceId": sid},
                "required": ["label", "sourceId"]}}},
            "required": ["dimension", "options"]}
    return out


def _template() -> Template:
    s = loadSettings()
    name = s.get("generation.answerPrompt", "answer.v1.j2")
    return Template((s.path("paths.promptsDir") / name).read_text(encoding="utf-8"))


def normSid(sid: str) -> str:
    m = re.search(r"S\d+", sid or "")
    return m.group() if m else (sid or "").strip()


_TAIL_CODES = re.compile(r"(\s*\[?S\d+\]?)+\s*$")


def looksCut(answer: str) -> bool:
    t = _TAIL_CODES.sub("", answer or "").rstrip()
    return bool(t) and (t[-1] in "(“\":[" or (t.endswith("*") and not t.endswith("**") and t[-2:-1].isspace()))


def generate(llm: LlmClient, question: str, context: str, feedback: str | None = None,
             maxTokens: int | None = None, onThinking: Callable[[str], None] | None = None,
             onContent: Callable[[str], None] | None = None, sids: list[str] | None = None,
             allowClarify: bool = False) -> tuple[dict, float]:
    prompt = _template().render(question=question, context=context, feedback=feedback, allowClarify=allowClarify)
    s = loadSettings()
    params = inspect.signature(llm.chat).parameters
    extra = {k: f for k, f in (("onThinking", onThinking), ("onContent", onContent)) if f and k in params}
    resp = llm.chat([{"role": "user", "content": prompt}], jsonSchema=answerSchema(sids, allowClarify),
                    temperature=s.get("generation.temperature", 0.0), maxTokens=maxTokens or s.get("generation.maxTokens", 1024),
                    **extra)
    text = re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip()
    reason = (resp.raw or {}).get("done_reason")
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        try:
            if m:
                out = json.loads(m.group())
            elif text.startswith("{") or reason in ("length", "runaway"):
                raise json.JSONDecodeError("JSON dở dang", text, 0)
            else:
                out = {"answer": text, "citations": [], "numbers": []}
        except json.JSONDecodeError:
            out = {"answer": "", "citations": [], "numbers": [], "_error": {
                "runaway": 'Đầu ra JSON bị hỏng vì có dấu ngoặc kép (") chưa thoát trong chuỗi. Trong "answer" '
                           'không dùng dấu " để nêu tên bài báo hay thuật ngữ: dùng “ ” hoặc *in nghiêng*; '
                           'trong "quote" viết dấu " của nguồn thành \\".',
                "length": "Đầu ra JSON bị cắt ngang do quá dài.",
            }.get(reason, "Đầu ra không phải JSON hợp lệ.")}
    if not out.get("_error") and looksCut(out.get("answer", "")):
        out = {**out, "_error": 'Câu trả lời bị cụt giữa chừng, thường do dấu ngoặc kép (") chưa thoát làm chuỗi '
                                '"answer" kết thúc sớm. Không dùng dấu " trong "answer": dùng “ ” hoặc *in nghiêng*.'}
    for c in out.get("citations", []):
        c["sourceId"] = normSid(c.get("sourceId", ""))
    for n in out.get("numbers", []):
        n["operands"] = [normSid(o) for o in n.get("operands", [])]
    if (resp.raw or {}).get("thinkFallback"):
        out["_thinkFallback"] = resp.raw.get("thinkMs")
    return out, resp.ms

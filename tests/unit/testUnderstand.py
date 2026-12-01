import json

from deepio.models.base import LlmResponse
from deepio.query.orchestrator import llmPlan
from deepio.query.understand import fromData, needSplit, understand


class FakeLlm:
    name = "fake"

    def __init__(self, out):
        self.out = out
        self.prompts = []

    def chat(self, messages, **kw):
        self.prompts.append(messages[0]["content"])
        if isinstance(self.out, Exception):
            raise self.out
        text = self.out if isinstance(self.out, str) else json.dumps(self.out, ensure_ascii=False)
        return LlmResponse(text=text, model="fake", ms=1.0)


def data(**kw):
    base = {"social": "", "reply": "", "question": "", "parts": [], "target": "", "period": "", "document": "", "need": ""}
    kind = kw.pop("kind", "task")
    if kind != "task":
        base["social"] = "xã giao"
    return {**base, **kw}


def testSocialOnly():
    u = understand(FakeLlm(data(kind="social", reply="Xin chào! Bạn muốn tra cứu gì?")), "xin chào")
    assert u.kind == "social" and u.reply.startswith("Xin chào") and u.question == ""


def testMixedKeepsTask():
    llm = FakeLlm(data(kind="mixed", reply="Chào bạn! Mình tra cứu ngay.", question="CVE-2024-3400 ảnh hưởng thiết bị nào?",
                       target="CVE-2024-3400"))
    u = understand(llm, "Chào bạn, CVE-2024-3400 ảnh hưởng thiết bị nào?")
    assert u.kind == "mixed" and u.question.startswith("CVE-2024-3400") and u.target == "CVE-2024-3400"


def testTaskHasNoReply():
    u = fromData(data(kind="task", reply="lạc đề", question="Ai ký quyết định 742?"), "Ai ký quyết định 742?")
    assert u.kind == "task" and u.reply == ""


def testMixedWithoutTaskBecomesSocial():
    u = fromData(data(kind="mixed", reply="Cảm ơn bạn!", question=""), "cảm ơn")
    assert u.kind == "social"


def testSocialWithoutReplyFallsBackToTask():
    u = fromData(data(kind="social", reply=""), "chào")
    assert u.kind == "task" and u.question == "chào"


def testBadJsonFallsBack():
    u = understand(FakeLlm("không phải JSON"), "Số cảnh báo tháng 3?")
    assert u.kind == "task" and u.question == "Số cảnh báo tháng 3?" and not u.ok


def testLlmErrorFallsBack():
    u = understand(FakeLlm(RuntimeError("down")), "Số cảnh báo tháng 3?")
    assert u.kind == "task" and not u.ok


def testSinglePartIsDropped():
    u = fromData(data(question="Số cảnh báo tháng 3/2024?", parts=["Số cảnh báo tháng 3/2024?"]), "x")
    assert u.parts == [] and llmPlan(u) is None


def testPartsBecomePlan():
    parts = ["Số cảnh báo tháng 3/2024 là bao nhiêu?", "Số cảnh báo tháng 4/2024 là bao nhiêu?"]
    u = fromData(data(question="Số cảnh báo tháng 3 và 4/2024?", parts=parts + [parts[0]]), "x")
    assert needSplit(u)
    plan = llmPlan(u)
    assert plan.kind == "llm" and [p.text for p in plan.parts] == parts
    assert [p.periods[0].label for p in plan.parts] == ["03/2024", "04/2024"]


def testHistoryInPrompt():
    llm = FakeLlm(data(question="Ai ký kế hoạch 39/KH-SCT?"))
    understand(llm, "Ai ký kế hoạch đó?", history=[{"question": "Kế hoạch 39/KH-SCT ban hành ngày nào?", "answer": "22/5/2025 [S1]"}])
    assert "HỘI THOẠI TRƯỚC" in llm.prompts[0] and "[S1]" not in llm.prompts[0]


def testFocusNote():
    u = fromData(data(question="Thông tư 12/2022 hết hiệu lực khi nào?", document="Thông tư 12/2022/TT-BTTTT",
                      need="ngày hết hiệu lực"), "x")
    note = u.focusNote()
    assert "Thông tư 12/2022/TT-BTTTT" in note and "ngày hết hiệu lực" in note and "Kỳ" not in note


def testTaskWithoutHistoryKeepsOriginal():
    u = understand(FakeLlm(data(question="Nghị định 13 gồm bao nhiêu điều?")), "Theo CyStack, Nghị định 13 gồm bao nhiêu điều?")
    assert u.question == "Theo CyStack, Nghị định 13 gồm bao nhiêu điều?"


def testLeadPhraseIsNotSocial():
    u = fromData(data(social="Cho mình hỏi", reply="Chào bạn! Mình tra cứu ngay.", question="Quyết định 742 do ai ký?"),
                 "Cho mình hỏi Quyết định 742 do ai ký?")
    assert u.kind == "task" and u.reply == ""


def testGreetingWithLeadStaysMixed():
    u = fromData(data(social="Chào bạn, cho mình hỏi", reply="Chào bạn! Mình tra cứu ngay.", question="Quyết định 742 do ai ký?"),
                 "Chào bạn, cho mình hỏi Quyết định 742 do ai ký?")
    assert u.kind == "mixed"


def testQuestionDerivedWithoutHistory():
    d = data(social="Chào bạn", reply="Chào bạn! Mình tra cứu ngay.")
    d.pop("question")
    u = fromData(d, "Chào bạn, CVE-2024-3400 ảnh hưởng thiết bị nào?")
    assert u.kind == "mixed" and u.question == "CVE-2024-3400 ảnh hưởng thiết bị nào?"


def testSocialOnlyWithoutQuestionField():
    d = data(social="xin chào", reply="Xin chào!")
    d.pop("question")
    assert fromData(d, "xin chào").kind == "social"


def testSameObjectIsNotSplit():
    parts = ["Rủi ro A8 có mức khai thác nào?", "Rủi ro A8 có điểm tổng bao nhiêu?"]
    u = understand(FakeLlm(data(parts=parts, target="A8")), "Rủi ro A8 có mức khai thác nào và điểm tổng bao nhiêu?")
    assert u.parts == []


def testDifferentUnitsAreSplit():
    parts = ["Số lượt kết nối CnC của BHXH Hà Nội?", "Số lượt kết nối CnC của BHXH Quảng Ninh?"]
    u = understand(FakeLlm(data(parts=parts, target="BHXH Hà Nội, BHXH Quảng Ninh")), "Tổng kết nối CnC của BHXH Hà Nội và Quảng Ninh?")
    assert len(u.parts) == 2

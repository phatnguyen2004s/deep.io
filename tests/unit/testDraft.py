import json
import random

from deepio.query.draft import DraftTracker

OBJ = {"answer": "**Quy trình**\n\n- Bước \"một\" [S1].\n- Bước hai 😀 é [S2].",
       "citations": [{"sourceId": "S1", "quote": "a \"b\" c"}, {"sourceId": "S2", "quote": "x\\y"}],
       "numbers": [{"value": 365, "formula": "150 + 98 + 117", "operands": ["S1"]}]}


def _replay(s: str, rng: random.Random):
    t, i, text, cites, nums, early = DraftTracker(), 0, "", {}, [], 0
    while i < len(s):
        k = rng.randint(1, 5)
        for e in t.feed(s[i:i + k]):
            if e["type"] == "draft":
                text += e["text"]
            elif e["type"] == "draftCite":
                sid, q = cites.get(e["i"], ("", ""))
                cites[e["i"]] = (e["sid"] or sid, q + e["text"])
                early += not e["done"]
            else:
                nums.append(e["formula"])
        i += k
    return text, [cites[k] for k in sorted(cites)], nums, early


def testDraftTrackerAnySplit():
    rng = random.Random(3)
    for asciiOnly in (False, True):
        s = json.dumps(OBJ, ensure_ascii=asciiOnly, indent=1)
        for _ in range(100):
            text, cites, nums, early = _replay(s, rng)
            assert text == OBJ["answer"]
            assert early > 0
            assert cites == [("S1", 'a "b" c'), ("S2", "x\\y")]
            assert nums == ["150 + 98 + 117"]


def testDraftCiteStreamsBeforeComplete():
    quote = "Doanh thu thuần quý 3 năm 2025 đạt 1.250 tỷ đồng, so với 1.110 tỷ đồng cùng kỳ năm trước."
    s = json.dumps({"answer": "A [S1].", "citations": [{"sourceId": "S1", "quote": quote}]}, ensure_ascii=False)
    t, got, sids, dones = DraftTracker(), "", set(), []
    for i in range(0, len(s), 3):
        for e in t.feed(s[i:i + 3]):
            if e["type"] == "draftCite":
                got += e["text"]
                sids.add(e["sid"])
                dones.append(e["done"])
    assert got == quote
    assert sids == {"S1"}
    assert dones.count(True) == 1 and dones[-1] is True and len(dones) > 10

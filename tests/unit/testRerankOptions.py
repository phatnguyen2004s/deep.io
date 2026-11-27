from deepio.query.retrieve.hybrid import Candidate
from deepio.query.retrieve.rerank import RerankOptions, boosted, rerank, rerankText
from deepio.schema import Chunk


class FakeReranker:
    name = "fake"

    def __init__(self):
        self.seen = []

    def score(self, query, passages, maxLength=512):
        self.seen.append((passages, maxLength))
        return [0.1 + 0.1 * i for i in range(len(passages))]


def chunk(cid, text, docId="d1"):
    return Chunk.model_validate({"chunkId": cid, "elementIds": [cid], "embedText": text, "displayText": text,
                                 "payload": {"docId": docId, "fileName": "a.pdf", "elementType": "table", "pageStart": 1, "pageEnd": 1}})


def testRerankTextInsertsContextAfterHeader():
    out = rerankText(chunk("d1_c3", "Bảng IOC\n1.2.3.4 | C2"), context="Nhóm Sói Xám")
    assert out.splitlines() == ["Bảng IOC", "Nội dung chính: Nhóm Sói Xám", "1.2.3.4 | C2"]


def testBoostOnlyOnEntityMatch():
    assert boosted(0.2, {"entityKeys": ["ipv4:1.2.3.4"]}, ["ipv4:1.2.3.4"], 0.6) == 0.2 + 0.8 * 0.6
    assert boosted(0.2, {"entityKeys": ["ipv4:9.9.9.9"]}, ["ipv4:1.2.3.4"], 0.6) == 0.2
    assert boosted(0.2, {"entityKeys": ["ipv4:1.2.3.4"]}, ["ipv4:1.2.3.4"], 0.0) == 0.2


def testRerankPassesOptionsAndContext():
    chs = {"d1_c3": chunk("d1_c3", "Bảng\nhàng"), "d1_c4": chunk("d1_c4", "Đoạn\nchữ")}
    cands = [Candidate(chunkId=k, elementIds=[k], payload={"docId": "d1", "entityKeys": ["md5:ab"] if k == "d1_c3" else []}, rrf=0.1)
             for k in chs]
    rr = FakeReranker()
    opts = RerankOptions(maxLength=1024, docContext=True, entityBoost=0.6, entityKeys=["md5:ab"])
    top = rerank("q", cands, chs, rr, opts=opts, context=lambda d: "ngữ cảnh")
    assert rr.seen[0][1] == 1024
    assert all("Nội dung chính: ngữ cảnh" in p for p in rr.seen[0][0])
    assert top[0].chunkId == "d1_c3" and top[0].extras["entityBoost"]

from deepio.query.retrieve.hybrid import Candidate
from deepio.query.trail import candidateRows, rerankRows, vn


def cand(cid, rrf, rerank=None, **ranks):
    payload = {"fileName": f"{cid}.pdf", "elementType": "paragraph", "pageStart": 2, "pageEnd": 3}
    return Candidate(chunkId=cid, elementIds=[cid], payload=payload, rrf=rrf, rerank=rerank, **ranks)


def testVnFormat():
    assert vn(1234.5, 1) == "1.234,5"
    assert vn(0.056, 3) == "0,056"


def testCandidateRowsShowListsAndRelativeBar():
    rows = candidateRows([cand("a", 0.06, rankDense=1, rankBm25=4), cand("b", 0.03, rankSparse=2)])
    assert rows[0]["t"] == "a.pdf · tr. 2–3"
    assert "ngữ nghĩa #1" in rows[0]["m"] and "BM25 #4" in rows[0]["m"]
    assert rows[0]["w"] == 1 and rows[1]["w"] == 0.5


def testRerankRowsMarkKeptAndDropped():
    cands = [cand("a", 0.06, 0.2), cand("b", 0.05, 0.9), cand("c", 0.04, 0.5), cand("d", 0.03)]
    kept = [cands[1], cands[2]]
    rows = rerankRows(cands, kept)
    assert [r["st"] for r in rows] == ["keep", "keep", "drop"]
    assert rows[0]["m"].endswith("#1, trước đó #2")
    assert rows[2]["m"].endswith("loại, trước đó #1")

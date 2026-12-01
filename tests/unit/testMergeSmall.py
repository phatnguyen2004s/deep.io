from deepio.ingest.chunking import mergeSmall
from deepio.schema import Chunk, ChunkPayload


def _c(i, text, page, kind="paragraph"):
    return Chunk(chunkId=f"d_c{i}", elementIds=[f"e{i}"], embedText="Tài liệu: x (x.pdf)\n" + text, displayText=text,
                 payload=ChunkPayload(docId="d", fileName="x.pdf", elementType=kind, pageStart=page, pageEnd=page))


def testMergesSmallNeighbours():
    out = mergeSmall([_c(1, "Nơi nhận: Như Điều 5", 2), _c(2, "KT. BỘ TRƯỞNG Nguyễn Huy Dũng", 2), _c(3, "x" * 400, 2)], 250)
    assert len(out) == 1 and out[0].elementIds == ["e1", "e2", "e3"] and "Nguyễn Huy Dũng" in out[0].displayText


def testKeepsTablesAndFarPages():
    out = mergeSmall([_c(1, "ngắn", 1), _c(2, "bảng", 1, "table"), _c(3, "ngắn", 5), _c(4, "y" * 300, 9)], 250)
    assert [c.chunkId for c in out] == ["d_c1", "d_c2", "d_c3", "d_c4"]


def testSmallTailJoinsPreviousWithoutDuplicates():
    out = mergeSmall([_c(1, "a" * 300, 1), _c(2, "bảng", 1, "table"), _c(3, "b" * 300, 2), _c(4, "cuối", 2)], 250)
    ids = [c.chunkId for c in out]
    assert ids == ["d_c1", "d_c2", "d_c3"] and len(set(ids)) == len(ids) and out[-1].elementIds == ["e3", "e4"]

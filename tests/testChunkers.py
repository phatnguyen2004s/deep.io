from deepio.ingest import chunkers
from deepio.ingest.chunkers import MAX_SPAN, OVERLAP, SIZE, _cap, fixedSpans, recursiveSpans


class FakeStream:
    def __init__(self, text):
        self.text = text


def testFixedOverlap():
    spans = fixedSpans(FakeStream("a" * 2000))
    assert spans[0] == (0, SIZE)
    assert spans[1][0] == SIZE - OVERLAP
    assert spans[-1][1] == 2000


def testRecursiveRespectsSize():
    text = "\n\n".join(("Câu số %d nói về an ninh mạng. " % i) * 12 for i in range(20))
    spans = recursiveSpans(FakeStream(text))
    assert all(e - s <= SIZE for s, e in spans)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)


def testCapSplitsLongSpan():
    us = [(i * 100, i * 100 + 90) for i in range(40)]
    out = _cap([(0, 3990)], us)
    assert all(b - a <= MAX_SPAN for a, b in out)
    assert out[0][0] == 0 and out[-1][1] == 3990


def testMethods():
    assert chunkers.METHODS == ["fixed", "recursive", "docBased", "semantic", "llm"]

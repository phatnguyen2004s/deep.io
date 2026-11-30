from deepio.bench.qa import summarize, weighted


def row(i, kind, correct, weight, recall=True):
    r = {"id": i, "type": kind, "skill": "textFact" if kind != "none" else "unanswerable", "correct": correct,
         "weight": weight, "seconds": 1.0, "goldFile": "a.pdf"}
    if kind != "none":
        r.update(recall5=recall, rr=1.0, falseRefusal=False, citeTotal=1, citeGood=1, citePaged=1, citeGoodDoc=1)
    return r


def testWeightedUsesQuestionWeights():
    rows = [row("a", "text", True, 3.0), row("b", "text", False, 1.0), row("c", "none", True, 2.0), row("d", "none", False, 2.0)]
    w = weighted(rows)
    assert w["answerAccuracy"] == 0.75
    assert w["correctRefusal"] == 0.5
    assert summarize(rows)["weighted"] == w


def testNoWeightedBlockForFullSet():
    rows = [row("a", "text", True, 1), row("b", "none", True, 1)]
    assert "weighted" not in summarize(rows)

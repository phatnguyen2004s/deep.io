import pymupdf

from deepio.bench.tableMetrics import adjacency, cellScores, fillGrid, gridFromHtml, teds
from deepio.ingest.charts.vector import readVectorChart

GRAY = (0.53, 0.53, 0.53)
BLUE = (0.31, 0.51, 0.74)


def _barPage(withLabels: bool):
    doc = pymupdf.open()
    pg = doc.new_page(width=600, height=800)
    pg.draw_rect(pymupdf.Rect(60, 100, 500, 400), color=(0.85, 0.85, 0.85), fill=(1, 1, 1))
    for i, v in enumerate([0, 50, 100, 150, 200]):
        y = 350 - v
        pg.draw_line((100, y), (480, y), color=GRAY, width=0.5)
        pg.insert_text((70, y + 4), str(v), fontsize=9)
    for i, (cat, v) in enumerate([("A", 120), ("B", 95), ("C", 143)]):
        x = 130 + i * 120
        pg.draw_rect(pymupdf.Rect(x, 350 - v, x + 40, 350), color=None, fill=BLUE)
        pg.insert_text((x + 15, 368), cat, fontsize=9)
        if withLabels:
            pg.insert_text((x + 10, 350 - v - 4), str(v), fontsize=8)
    return doc, pg


def testVectorBarWithLabelsIsExact():
    _, pg = _barPage(True)
    out = readVectorChart(pg, pymupdf.Rect(70, 110, 490, 390))
    pts = out["series"][0]["points"]
    assert out["chartType"] == "bar" and [p["category"] for p in pts] == ["A", "B", "C"]
    assert [p["value"] for p in pts] == [120, 95, 143] and all(p["snapped"] for p in pts)


def testVectorBarWithoutLabelsUsesAxis():
    _, pg = _barPage(False)
    out = readVectorChart(pg, pymupdf.Rect(70, 110, 490, 390))
    pts = out["series"][0]["points"]
    assert all(abs(p["value"] - g) < 2 for p, g in zip(pts, [120, 95, 143]))
    assert not any(p["snapped"] for p in pts)


def testTedsAndCellScores():
    gold = gridFromHtml('<table><tr><td rowspan="2">A</td><td colspan="2">B</td></tr><tr><td>1</td><td>2</td></tr></table>')
    assert gold[0]["rowSpan"] == 2 and gold[1]["colSpan"] == 2 and gold[3]["col"] == 2
    assert teds(gold, gold) == 1.0
    flat = [{"row": 0, "col": 0, "text": "A"}, {"row": 0, "col": 1, "text": "B"}, {"row": 1, "col": 1, "text": "1"},
            {"row": 1, "col": 2, "text": "2"}]
    assert teds(fillGrid(flat), gold, structureOnly=True) < 1.0
    assert cellScores(gold, gold)["adjF1"] == 1.0 and len(adjacency(gold)) == 3

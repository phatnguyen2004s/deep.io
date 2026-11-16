from __future__ import annotations

from lxml import etree

NS = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
KIND = {"barChart": "bar", "bar3DChart": "bar", "lineChart": "line", "line3DChart": "line", "pieChart": "pie",
        "pie3DChart": "pie", "doughnutChart": "pie"}


def _pts(node) -> list[tuple[int, str]]:
    if node is None:
        return []
    out = []
    for pt in node.iter(f"{{{NS['c']}}}pt"):
        v = pt.find("c:v", NS)
        out.append((int(pt.get("idx", len(out))), v.text if v is not None else ""))
    return sorted(out)


def parseChartXml(xml: bytes) -> dict:
    root = etree.fromstring(xml)
    titleEl = root.find(".//c:chart/c:title", NS)
    title = "".join(t.text or "" for t in titleEl.iter(f"{{{NS['a']}}}t")) if titleEl is not None else None
    plot = root.find(".//c:plotArea", NS)
    chartType, series, hasLabels = "other", [], False
    for child in plot:
        tag = etree.QName(child).localname
        if tag not in KIND:
            continue
        chartType = KIND[tag]
        grouping = child.find("c:grouping", NS)
        if chartType == "bar" and grouping is not None and grouping.get("val") in ("stacked", "percentStacked"):
            chartType = "stackedBar"
        dl = child.find("c:dLbls/c:showVal", NS)
        hasLabels = hasLabels or (dl is not None and dl.get("val") in ("1", "true"))
        for ser in child.findall("c:ser", NS):
            namePts = _pts(ser.find("c:tx", NS))
            cats = [v for _, v in _pts(ser.find("c:cat", NS))]
            vals = [float(v) if v not in ("", None) else None for _, v in _pts(ser.find("c:val", NS))]
            sdl = ser.find("c:dLbls/c:showVal", NS)
            hasLabels = hasLabels or (sdl is not None and sdl.get("val") in ("1", "true"))
            series.append({"name": namePts[0][1] if namePts else f"Chuỗi {len(series) + 1}",
                           "categories": cats, "values": vals})
    return {"chartType": chartType, "title": title, "series": series, "hasDataLabels": hasLabels}

from __future__ import annotations

from ...schema import ChartType, DataPoint, Location, Series, ValueSource
from ..enrich.normalize import normalizeText
from .validate import chartLines, chartSummary, validateChart


def seriesFromXml(data: dict) -> list[Series]:
    out = []
    for s in data["series"]:
        pts = [DataPoint(category=normalizeText(str(c)), value=v, raw=None if v is None else str(v),
                         isEstimate=False, valueSource=ValueSource.CHART_XML)
               for c, v in zip(s["categories"], s["values"])]
        out.append(Series(name=normalizeText(s["name"]), points=pts))
    return out


def seriesFromVlm(data: dict, labelsUsed: bool) -> list[Series]:
    out = []
    raw = data.get("series", [])
    if data.get("chartType") == "pie" and len(raw) > 1 and all(len(s.get("points", [])) == 1 for s in raw):
        raw = [{"name": data.get("yAxis") or "Giá trị",
                "points": [{**s["points"][0], "category": s["points"][0].get("category") or s.get("name")} for s in raw]}]
    for s in raw:
        pts = []
        for p in s.get("points", []):
            snapped = bool(p.get("snapped"))
            pts.append(DataPoint(
                category=normalizeText(str(p.get("category", ""))), value=p.get("value"),
                isEstimate=not (snapped or (labelsUsed and data.get("hasDataLabels"))),
                valueSource=ValueSource.TEXT_LABEL if snapped else ValueSource.VLM,
            ))
        out.append(Series(name=normalizeText(s.get("name") or "Giá trị"), points=pts))
    return out


def addChart(sink, locs: list[Location], *, chartType: str, title: str | None, caption: str | None,
              series: list[Series], valueSource: ValueSource, hasLabels: bool | None, imagePath: str | None,
              unit: str | None = None, extraFlags: list[str] | None = None):
    try:
        ctype = ChartType(chartType)
    except ValueError:
        ctype = ChartType.OTHER
    ch = sink.chart(locs, chartType=ctype, title=normalizeText(title) if title else None,
                    caption=normalizeText(caption) if caption else None, series=series, valueSource=valueSource,
                    hasDataLabels=hasLabels, imagePath=imagePath, unit=unit)
    ch.flags = validateChart(ch) + (extraFlags or [])
    ch.summaryText = chartSummary(ch)
    ch.text = chartLines(ch)
    return ch

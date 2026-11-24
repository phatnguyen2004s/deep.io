from __future__ import annotations

import hashlib
import json
import re

from ...models.base import VlmClient
from ...settings import CONFIG_DIR, loadSettings

SCHEMA = {
    "type": "object",
    "properties": {
        "isChart": {"type": "boolean"},
        "chartType": {"type": "string", "enum": ["bar", "line", "pie", "stackedBar", "other"]},
        "title": {"type": "string"},
        "xAxis": {"type": "string"},
        "yAxis": {"type": "string"},
        "hasDataLabels": {"type": "boolean"},
        "series": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "points": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"category": {"type": "string"}, "value": {"type": "number"},
                                       "fromLabel": {"type": "boolean"}},
                        "required": ["category", "value", "fromLabel"]}},
                },
                "required": ["name", "points"],
            },
        },
    },
    "required": ["isChart", "chartType", "title", "series", "hasDataLabels"],
}


def _prompt() -> str:
    return (CONFIG_DIR / "prompts/chartVlm.v2.j2").read_text(encoding="utf-8")


def readChartImage(vlm: VlmClient, png: bytes, textHint: str = "") -> dict:
    prompt = _prompt()
    if textHint:
        prompt += f"\n\nCác chữ và số đọc được trong vùng biểu đồ (từ lớp văn bản, chính xác): {textHint}"
    cache = loadSettings().path("paths.cacheDir") / "vlm"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(vlm.name.encode() + prompt.encode() + png).hexdigest()
    hit = cache / f"{key}.json"
    if hit.exists():
        data = json.loads(hit.read_text(encoding="utf-8"))
    else:
        resp = vlm.readImage(png, prompt, jsonSchema=SCHEMA, maxTokens=2500)
        text = re.sub(r"<think>.*?</think>", "", resp.text, flags=re.DOTALL).strip()
        data = json.loads(text)
        data["_ms"] = resp.ms
        data["_model"] = vlm.name
        hit.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    data["_cacheFile"] = f"vlm/{key}.json"
    return data


def snapToLabels(series: list[dict], labels: list[float], tol: float = 0.05) -> tuple[list[dict], bool]:
    used: set[int] = set()
    anySnapped = False
    for s in series:
        for p in s["points"]:
            v = p.get("value")
            best, bestErr = None, None
            for i, lab in enumerate(labels):
                if i in used or v is None:
                    continue
                err = abs(lab - v) / max(abs(lab), 1e-9)
                if err <= tol and (bestErr is None or err < bestErr):
                    best, bestErr = i, err
            if best is not None:
                used.add(best)
                p["value"] = labels[best]
                p["snapped"] = True
                anySnapped = True
    return series, anySnapped

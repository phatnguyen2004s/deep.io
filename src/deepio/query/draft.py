from __future__ import annotations

import json
import re

_DEC = json.JSONDecoder()
_KEY = {k: re.compile(rf'"{k}"\s*:\s*') for k in ("answer", "citations", "numbers", "quote")}
_SID = re.compile(r'"sourceId"\s*:\s*"((?:[^"\\]|\\.)*)"')


def partialString(buf: str, start: int) -> tuple[str, bool]:
    i, n = start, len(buf)
    while i < n:
        ch = buf[i]
        if ch == '"':
            return json.loads('"' + buf[start:i] + '"'), True
        if ch == "\\":
            if i + 1 >= n:
                break
            if buf[i + 1] == "u":
                if i + 6 > n:
                    break
                i += 6
                continue
            i += 2
            continue
        i += 1
    text = json.loads('"' + buf[start:i] + '"')
    if text and "\ud800" <= text[-1] <= "\udbff":
        text = text[:-1]
    return text, False


def scanItems(buf: str, key: str) -> tuple[list, int | None]:
    m = _KEY[key].search(buf)
    if not m:
        return [], None
    i = m.end()
    if i >= len(buf) or buf[i] != "[":
        return [], None
    i += 1
    out = []
    while True:
        while i < len(buf) and buf[i] in " \t\r\n,":
            i += 1
        if i >= len(buf) or buf[i] == "]":
            return out, None
        try:
            obj, i2 = _DEC.raw_decode(buf, i)
        except json.JSONDecodeError:
            return out, i
        out.append(obj)
        i = i2


def completeItems(buf: str, key: str) -> list:
    return scanItems(buf, key)[0]


def partialCite(buf: str, start: int) -> tuple[str, str]:
    if buf[start] != "{":
        return "", ""
    sid = _SID.search(buf, start)
    q = _KEY["quote"].search(buf, start)
    quote = ""
    if q and q.end() < len(buf) and buf[q.end()] == '"':
        quote, _ = partialString(buf, q.end() + 1)
    return (json.loads('"' + sid.group(1) + '"') if sid else ""), quote


class DraftTracker:
    def __init__(self) -> None:
        self.buf = ""
        self.sent = 0
        self.nCites = 0
        self.qSent = 0
        self.nNums = 0

    def feed(self, piece: str) -> list[dict]:
        self.buf += piece
        evs: list[dict] = []
        m = _KEY["answer"].search(self.buf)
        if m and m.end() < len(self.buf) and self.buf[m.end()] == '"':
            text, _ = partialString(self.buf, m.end() + 1)
            if len(text) > self.sent:
                evs.append({"type": "draft", "text": text[self.sent:]})
                self.sent = len(text)
        cites, cur = scanItems(self.buf, "citations")
        for k in range(self.nCites, len(cites)):
            c = cites[k]
            if isinstance(c, dict):
                quote = str(c.get("quote", ""))
                evs.append({"type": "draftCite", "i": k, "sid": str(c.get("sourceId", "")),
                            "text": quote[self.qSent:] if k == self.nCites else quote, "done": True})
            self.qSent = 0
        self.nCites = max(self.nCites, len(cites))
        if cur is not None:
            sid, quote = partialCite(self.buf, cur)
            if len(quote) > self.qSent:
                evs.append({"type": "draftCite", "i": self.nCites, "sid": sid, "text": quote[self.qSent:], "done": False})
                self.qSent = len(quote)
        nums = completeItems(self.buf, "numbers")
        for x in nums[self.nNums:]:
            if isinstance(x, dict):
                evs.append({"type": "draftNum", "formula": str(x.get("formula", "")), "value": x.get("value")})
        self.nNums = max(self.nNums, len(nums))
        return evs

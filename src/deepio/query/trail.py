from __future__ import annotations

import re

from .context import Source, _loc
from .retrieve.hybrid import Candidate

TYPE_LABEL = {"table": "bảng", "chart": "biểu đồ", "paragraph": "đoạn văn", "listItem": "danh sách",
              "heading": "tiêu đề", "figure": "hình"}
LIST_LABEL = (("rankDense", "ngữ nghĩa"), ("rankSparse", "từ khoá"), ("rankBm25", "BM25"), ("rankEntity", "mã định danh"))
REPR_LABEL = {"summary": "qua tóm tắt", "row": "qua dòng dữ liệu"}
_WS = re.compile(r"\s+")


def vn(x: float, nd: int = 2) -> str:
    return f"{x:,.{nd}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _page(p: dict) -> str:
    a, b = p.get("pageStart"), p.get("pageEnd")
    if not a:
        return ""
    return f"tr. {a}" + (f"–{b}" if b and b != a else "")


def _title(fileName: str, where: str) -> str:
    return f"{fileName} · {where}" if where else fileName


def _typeOf(p: dict) -> str:
    t = p.get("elementType") or ""
    return TYPE_LABEL.get(getattr(t, "value", t), str(t))


def _via(c: Candidate) -> str:
    parts = [f"{label} #{getattr(c, key)}" for key, label in LIST_LABEL if getattr(c, key)]
    reprs = {v.split(":", 1)[-1] for v in c.extras.get("via", [])}
    parts += [REPR_LABEL[r] for r in ("summary", "row") if r in reprs]
    return " · ".join(parts)


def candidateRows(cands: list[Candidate], n: int = 8) -> list[dict]:
    top = cands[:n]
    if not top:
        return []
    mx = max(top[0].fused, 1e-9)
    return [{"t": _title(c.payload.get("fileName", ""), _page(c.payload)),
             "m": " · ".join(x for x in (_typeOf(c.payload), _via(c)) if x),
             "s": f"RRF {vn(c.fused, 3)}", "w": round(c.fused / mx, 3)} for c in top]


def rerankRows(cands: list[Candidate], kept: list[Candidate], extra: int = 4, keep: int | None = None) -> list[dict]:
    before = {c.chunkId: i + 1 for i, c in enumerate(cands)}
    pool = sorted((c for c in cands if c.rerank is not None), key=lambda c: -(c.rerank or 0.0))
    keepIds = {c.chunkId for c in kept}
    shown = [c for c in pool if c.chunkId in keepIds][:keep] + [c for c in pool if c.chunkId not in keepIds][:extra]
    keep = keepIds
    rows = []
    for i, c in enumerate(shown):
        was = before.get(c.chunkId)
        move = f"trước đó #{was}" if was else ""
        if c.chunkId in keep:
            note = f"#{i + 1}, {move}" if move else f"#{i + 1}"
        else:
            note = f"loại, {move}" if move else "loại"
        rows.append({"t": _title(c.payload.get("fileName", ""), _page(c.payload)),
                     "m": f"{_typeOf(c.payload)} · {note}", "s": vn(c.rerank or 0.0),
                     "w": round(max(0.0, min(1.0, c.rerank or 0.0)), 3), "st": "keep" if c.chunkId in keep else "drop"})
    return rows


def _notes(s: Source) -> list[str]:
    flags = {f for e in s.elements for f in getattr(e, "flags", [])}
    out = []
    if "unreadable" in flags:
        out.append("ảnh mờ")
    elif "lowResolution" in flags:
        out.append("ảnh độ phân giải thấp")
    if "scan" in flags:
        out.append("trang scan")
    if s.injected:
        out.append("đã lược câu lệnh chèn")
    if s.isEstimate:
        out.append("có giá trị ước lượng")
    return out


def sourceRows(sources: list[Source]) -> list[dict]:
    rows = []
    for s in sources:
        el = s.elements[0]
        kind = TYPE_LABEL.get(el.elementType.value, el.elementType.value)
        meta = [kind, f"{len(s.chunkIds)} đoạn" if len(s.chunkIds) > 1 else "", f"{vn(len(s.body), 0)} ký tự", *_notes(s)]
        rows.append({"t": f"{s.sid} · " + _title(s.fileName, _loc(el)), "m": " · ".join(x for x in meta if x),
                     "s": vn(s.rerank) if s.rerank is not None else "",
                     "w": round(max(0.0, min(1.0, s.rerank or 0.0)), 3), "st": "keep"})
    return rows


def readRows(sources: list[Source], n: int = 150) -> list[dict]:
    rows = []
    for s in sources:
        body = _WS.sub(" ", s.body).strip()
        rows.append({"t": s.sid, "q": body[:n].rstrip() + ("…" if len(body) > n else "")})
    return rows


def interleave(lists: list[tuple[str, list[Candidate]]], k: int) -> tuple[list[Candidate], dict[str, str]]:
    out: list[Candidate] = []
    origin: dict[str, str] = {}
    depth = max((len(xs) for _, xs in lists), default=0)
    for i in range(depth):
        for label, xs in lists:
            if i < len(xs) and xs[i].chunkId not in origin:
                origin[xs[i].chunkId] = label
                out.append(xs[i])
                if len(out) >= k:
                    return out, origin
    return out, origin


def mergeRows(top: list[Candidate], origin: dict[str, str]) -> list[dict]:
    return [{"t": _title(c.payload.get("fileName", ""), _page(c.payload)), "m": f"{_typeOf(c.payload)} · từ {origin.get(c.chunkId, '')}",
             "s": vn(c.rerank or 0.0), "w": round(max(0.0, min(1.0, c.rerank or 0.0)), 3), "st": "keep"} for c in top]

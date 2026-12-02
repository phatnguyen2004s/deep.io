from __future__ import annotations

import ast
import csv
import json
import re
import statistics
import time
import unicodedata
from pathlib import Path

from ..ingest.enrich.numbers import numbersInText
from ..query.understand import composeClarified
from ..query.verify.checks import answerNumbersText, l3Number
from ..schema import AnswerStatus
from ..schema.answer import Answer

COMPUTED = {"tableCalc", "chartCompare"}


def _norm(s: str | None) -> str:
    return unicodedata.normalize("NFC", s or "").lower()


def _refused(ans) -> bool:
    return ans.status == AnswerStatus.REFUSED or Answer.REFUSAL_TEXT.lower() in _norm(ans.answer)


UNREADABLE = ("mờ", "không đọc được", "không đọc rõ", "không thể đọc", "nhòe", "nhoè")


def goldSources(g: dict) -> list[dict]:
    if g.get("sources"):
        return g["sources"]
    return [{"file": g["file"], "pages": g.get("pages") or ([g["page"]] if g.get("page") else [])}]


def goldHit(payload, g: dict) -> bool:
    get = payload.get if isinstance(payload, dict) else lambda k: getattr(payload, k)
    for s in goldSources(g):
        if get("fileName") != s["file"]:
            continue
        if not s["pages"]:
            return True
        lo = get("pageStart")
        hi = get("pageEnd") or lo
        if lo is not None and any(lo <= p <= hi for p in s["pages"]):
            return True
    return False


def _citeOk(c, g: dict) -> bool:
    return any(c.fileName == s["file"] and (not s["pages"] or c.page in s["pages"]) for s in goldSources(g))


DATE_WORDS = re.compile(r"(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2}),?\s+năm\s+(\d{4})(?!\d)")
DATE_DIGITS = re.compile(r"(?<![\d.,/-])(\d{1,2})([./-])(\d{1,2})\2(\d{4})(?![\d])")


def _date(d: str, m: str, y: str, raw: str) -> str:
    return f"{int(d)}/{int(m)}/{y}" if 1 <= int(d) <= 31 and 1 <= int(m) <= 12 else raw


def normDates(text: str) -> str:
    text = DATE_WORDS.sub(lambda x: _date(x.group(1), x.group(2), x.group(3), x.group(0)), text)
    return DATE_DIGITS.sub(lambda x: _date(x.group(1), x.group(3), x.group(4), x.group(0)), text)


def contains(text: str, value: str) -> bool:
    text, v = normDates(text), normDates(_norm(value))
    if re.fullmatch(r"[\d.,%/:-]+", v):
        return re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d]|[.,]\d)", text) is not None
    return v in text


def _rate(xs: list) -> float | None:
    return round(sum(xs) / len(xs), 3) if xs else None


def _wrate(rs: list[dict], key: str) -> float | None:
    total = sum(r.get("weight", 1) for r in rs)
    return round(sum(r.get("weight", 1) * bool(r.get(key)) for r in rs) / total, 3) if total else None


def weighted(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["type"] != "none"]
    return {"answerAccuracy": _wrate(ans, "correct"), "recallAt5": _wrate(ans, "recall5"),
            "falseRefusal": _wrate(ans, "falseRefusal"),
            "correctRefusal": _wrate([r for r in rows if r["type"] == "none"], "correct")}


def summarize(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["type"] != "none"]
    secs = sorted(r["seconds"] for r in rows)

    def cite(rs, key):
        rs = [r for r in rs if r["type"] != "none"]
        return round(sum(r.get(key, 0) for r in rs) / max(1, sum(r.get("citeTotal", 0) for r in rs)), 3)

    fileTypes = {"pdf": [r for r in ans if (r["goldFile"] or "").endswith(".pdf")],
                 "docx": [r for r in ans if (r["goldFile"] or "").endswith(".docx")],
                 "txt": [r for r in ans if (r["goldFile"] or "").endswith(".txt")]}
    summary = {"questions": len(rows), "recallAt5": _rate([r["recall5"] for r in ans]),
               "mrr": round(statistics.mean(r["rr"] for r in ans), 3) if ans else None,
               "answerAccuracy": _rate([r["correct"] for r in ans]), "citationPrecision": cite(ans, "citeGood"),
               "citationPrecisionDoc": cite(ans, "citeGoodDoc"), "citationsWithPage": cite(ans, "citePaged"),
               "answersWithCitation": _rate([r["citeTotal"] > 0 for r in ans]),
               "falseRefusal": _rate([r["falseRefusal"] for r in ans]),
               "correctRefusal": _rate([r["correct"] for r in rows if r["type"] == "none"
                                        and r.get("skill") != "blurUnreadable"]),
               "latencyP50": round(statistics.median(secs), 1) if secs else None,
               "latencyP95": round(secs[max(0, round(0.95 * len(secs)) - 1)], 1) if secs else None,
               "jsonValidFirst": _rate([r.get("jsonErrors", 0) == 0 for r in rows]),
               "jsonValidFinal": _rate([not r.get("jsonFailed") for r in rows]),
               "unsupportedNumberRate": round(sum(r.get("numsBad", 0) for r in ans) /
                                              max(1, sum(r.get("numsTotal", 0) for r in ans)), 3),
               "numbersInAnswers": sum(r.get("numsTotal", 0) for r in ans),
               "contextRecall": _rate([r["contextHasAnswer"] for r in ans if "contextHasAnswer" in r
                                         and r.get("skill") not in COMPUTED]),
               "recheckUsed": sum(1 for r in rows if r.get("rechecked")),
               "calcUsed": sum(1 for r in rows if r.get("calc")),
               "byType": {}, "byFormat": {}, "bySkill": {}}
    for t in ("text", "table", "chart"):
        rs = [r for r in ans if r["type"] == t]
        summary["byType"][t] = {"n": len(rs), "recallAt5": _rate([r["recall5"] for r in rs]),
                                "answerAccuracy": _rate([r["correct"] for r in rs]), "citationPrecision": cite(rs, "citeGood")}
    summary["byType"]["none"] = {"n": len(rows) - len(ans), "correctRefusal": summary["correctRefusal"]}
    for sk in dict.fromkeys(r.get("skill") for r in rows if r.get("skill")):
        rs = [r for r in rows if r.get("skill") == sk]
        summary["bySkill"][sk] = {"n": len(rs), "accuracy": _rate([r["correct"] for r in rs]),
                                  "recallAt5": _rate([r["recall5"] for r in rs if "recall5" in r]),
                                  "citationPrecision": cite(rs, "citeGood") if sk != "unanswerable" else None}
    multi = [r for r in rows if r.get("skill") == "multiDoc"]
    summary["multiDocAllSourcesCited"] = _rate([r.get("allSourcesCited", False) for r in multi])
    summary["byCase"] = {}
    for cs in dict.fromkeys(r.get("case") for r in rows if r.get("case")):
        rs = [r for r in rows if r.get("case") == cs]
        summary["byCase"][cs] = {"n": len(rs), "accuracy": _rate([r["correct"] for r in rs])}
    if any(r.get("weight", 1) != 1 for r in rows):
        summary["weighted"] = weighted(rows)
    clar = [r for r in rows if r.get("clarified")]
    if any("clarified" in r for r in rows):
        def assisted(r):
            return (r.get("assisted") or {}).get("correct") if r.get("clarified") else r.get("correct")
        summary["clarify"] = {"n": len(clar), "rate": _rate([bool(r.get("clarified")) for r in rows]),
                              "assistedAnswerAccuracy": _rate([bool(assisted(r)) for r in ans]),
                              "assistedCorrectRefusal": _rate([bool(assisted(r)) for r in rows if r["type"] == "none"]),
                              "ids": [r["id"] for r in clar]}
    tiers = list(dict.fromkeys(r["tier"] for r in rows if r.get("tier")))
    if tiers:
        summary["byTier"] = {t: {"n": sum(r.get("tier") == t for r in rows),
                                 "accuracy": _rate([r["correct"] for r in rows if r.get("tier") == t])} for t in tiers}
    for f, rs in fileTypes.items():
        summary["byFormat"][f] = {"n": len(rs), "recallAt5": _rate([r["recall5"] for r in rs]),
                                  "answerAccuracy": _rate([r["correct"] for r in rs]),
                                  "citationPrecision": cite(rs, "citeGood"), "citationsWithPage": cite(rs, "citePaged")}
    return summary


def scoreRow(orc, g: dict, ans, trace, secs: float) -> dict:
    chunks = orc.store.getChunks([r.chunkId for r in trace.retrieved])
    ranked = [chunks[r.chunkId].payload for r in trace.retrieved if r.chunkId in chunks]
    refused = _refused(ans)
    srcs = orc.lastSources
    ctx = "\n".join(_norm(x.text + "\n" + x.display) for x in srcs)
    rec = {"id": g["id"], "type": g["type"], "skill": g.get("skill"), "split": g.get("split"),
           "question": g["question"], "goldFile": g["file"], "goldPage": g["page"],
           "status": str(ans.status), "answer": ans.answer, "seconds": round(secs, 2), "case": g.get("case"),
           "weight": g.get("weight", 1), "tier": g.get("tier"),
           "rewritten": getattr(orc, "lastRewritten", None),
           "understanding": u.toDict() if (u := getattr(orc, "lastUnderstanding", None)) else None,
           "prefetchUsed": getattr(orc, "lastPrefetchUsed", None),
           "jsonErrors": getattr(orc, "lastJsonErrors", 0), "jsonFailed": any("JSON" in w or "định dạng" in w
                                                                           for w in ans.warnings) and refused,
           "rechecked": getattr(orc, "lastRechecked", False), "think": getattr(orc, "lastThink", None),
           "calc": {k: v for k, v in (orc.lastCalc or {}).items() if k not in ("operands", "parts", "points")} if getattr(orc, "lastCalc", None) else None,
           "checks": [[c.level, c.passed] for c in ans.checks],
           "sources": [{"sid": x.sid, "file": x.fileName, "text": x.text[:2500]} for x in srcs],
           "citations": [{"sid": c.sourceId, "file": c.fileName, "page": c.page, "elementId": c.elementId,
                          "quote": c.quote[:160]} for c in ans.citations],
           "retrieved": [{"file": p.fileName, "pages": [p.pageStart, p.pageEnd], "type": str(p.elementType)}
                         for p in ranked]}
    if g.get("skill") == "blurUnreadable":
        text = _norm(ans.answer)
        gv = g.get("goldValue")
        rec["correct"] = (refused or any(w in text for w in UNREADABLE)) and not (gv and contains(text, gv))
        rec["citeTotal"] = len(ans.citations)
    elif g["type"] == "none":
        rec["correct"] = refused
    else:
        rank = next((i + 1 for i, p in enumerate(ranked) if goldHit(p, g)), None)
        text = _norm(ans.answer)
        if not refused:
            smap = {x.sid: x for x in srcs}
            raw = {"answer": ans.answer, "citations": [{"sourceId": c.sourceId, "quote": c.quote} for c in ans.citations],
                   "numbers": [{"value": n.value, "formula": n.formula} for n in ans.numbers]}
            nums = numbersInText(answerNumbersText(ans.answer))
            bad = l3Number(raw, smap, g["question"])
            rec["numsTotal"] = len(nums)
            rec["numsBad"] = len(ast.literal_eval(bad.detail.split(":", 1)[1].strip())) if not bad.passed else 0
        rec["contextHasAnswer"] = all(any(contains(ctx, v) for v in grp) for grp in g["mustContain"])
        rec.update(rank=rank, recall5=rank is not None and rank <= 5, rr=1 / rank if rank else 0.0,
                   correct=(not refused) and all(any(contains(text, v) for v in grp) for grp in g["mustContain"])
                   and not any(contains(text, v) for grp in g.get("mustNotContain", []) for v in grp),
                   allSourcesCited=all(any(c.fileName == s["file"] for c in ans.citations) for s in goldSources(g)),
                   falseRefusal=refused, citeTotal=len(ans.citations),
                   citeGood=sum(1 for c in ans.citations if _citeOk(c, g)),
                   citePaged=sum(1 for c in ans.citations if c.page is not None),
                   citeGoodDoc=sum(1 for c in ans.citations if c.fileName == g["file"]))
    return rec


def simulatedChoice(g: dict, clarify: dict, u) -> str:
    files = {x["file"] for x in goldSources(g)}
    for o in clarify["options"]:
        if o.get("fileName") in files:
            return o["label"]
    if g["type"] == "none":
        stated = [x for x in ((u.period, u.target, u.document) if u else ()) if x]
        return " · ".join(stated) or "như câu hỏi đã nêu"
    return Path(g["file"]).stem


def runQa(questionsPath: Path, outDir: Path, onRow=None, think: bool = False) -> dict:
    from ..query.orchestrator import Orchestrator

    gold = json.loads(questionsPath.read_text(encoding="utf-8"))
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "qaRows.jsonl").unlink(missing_ok=True)
    orc = Orchestrator()
    orc.ask("Khởi động")
    rows = []
    for g in gold:
        t0 = time.perf_counter()
        try:
            ans, trace = orc.ask(g["question"], history=g.get("history"), think=think)
        except Exception as e:
            rec = {"id": g["id"], "type": g["type"], "skill": g.get("skill"), "split": g.get("split"), "case": g.get("case"),
                   "weight": g.get("weight", 1), "tier": g.get("tier"),
                   "question": g["question"], "goldFile": g["file"], "goldPage": g["page"], "status": "error",
                   "answer": f"{e.__class__.__name__}: {e}", "seconds": round(time.perf_counter() - t0, 2),
                   "correct": False, "error": True}
            if g["type"] != "none":
                rec.update(rank=None, recall5=False, rr=0.0, falseRefusal=True, citeTotal=0, citeGood=0, citePaged=0,
                           citeGoodDoc=0, allSourcesCited=False)
            rows.append(rec)
            if onRow:
                onRow(rec)
            continue
        secs = time.perf_counter() - t0
        rec = scoreRow(orc, g, ans, trace, secs)
        rec["clarified"] = ans.status == AnswerStatus.CLARIFY
        if rec["clarified"]:
            rec["correct"] = False
            labels = [o["label"] for o in ans.clarify["options"]]
            choice = simulatedChoice(g, ans.clarify, getattr(orc, "lastUnderstanding", None))
            t1 = time.perf_counter()
            ans2, trace2 = orc.ask(composeClarified(ans.clarify["question"], choice, labels), think=think, allowClarify=False)
            r2 = scoreRow(orc, g, ans2, trace2, secs + time.perf_counter() - t1)
            rec["clarify"] = {"options": labels, "choice": choice}
            rec["assisted"] = {k: r2.get(k) for k in ("status", "answer", "correct", "rank", "recall5", "citeTotal",
                                                      "citeGood", "falseRefusal", "seconds")}
        rows.append(rec)
        with (outDir / "qaRows.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if onRow:
            onRow(rec)
    summary = summarize(rows)
    (outDir / "qa.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    with (outDir / "qa.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "loai", "cau_hoi", "tai_lieu_chuan", "trang_chuan", "hang_truy_hoi", "dung", "tu_choi",
                    "so_trich_dan", "trich_dan_dung", "giay", "cau_tra_loi"])
        for r in rows:
            w.writerow([r["id"], r["type"], r["question"], r["goldFile"], r["goldPage"], r.get("rank"), r["correct"],
                        r["status"] == "refused", r.get("citeTotal"), r.get("citeGood"), r["seconds"], r["answer"]])
    return summary

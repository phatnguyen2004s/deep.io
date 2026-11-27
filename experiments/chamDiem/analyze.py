import json
import statistics as st
from pathlib import Path

base = Path(__file__).resolve().parents[2] / "data" / "bench" / "chamDiem"
Q = []
for s in ("alpha", "beta"):
    Q += json.loads((base / f"{s}.json").read_text(encoding="utf-8"))["rows"]
LLM = {}
for s in ("alpha", "beta"):
    p = base / f"{s}Llm.json"
    if p.exists():
        LLM.update({x["id"]: x for x in json.loads(p.read_text(encoding="utf-8"))})
for q in Q:
    q["refuse"] = q["type"] == "none" or q["skill"] == "blurUnreadable"
    q["ioc"] = q["store"] == "beta" and q["skill"] in ("tableLookup", "entityExact") and any(
        c["gold"] and "BanTin_TinhBao" in (c["file"] or "") for c in q["pool"])
ALL = ["base", "long", "cond", "ctx", "ctxTok", "ctxCond", "ctxLong", "ctxCondLong"]
MODES = [m for m in ALL if all(m in c["s"] for q in Q for c in q["pool"])]
RANK = {"traLoi": 2, "motPhan": 1, "khong": 0}


def fused(kind, mode, a=0.5):
    def f(q, c):
        s = c["s"][mode]
        if kind == "mix":
            return a * s + (1 - a) * c["s"]["base"]
        if kind == "mixEntity":
            m = a * s + (1 - a) * c["s"]["base"]
            return m + (1 - m) * 0.6 if c["entity"] else m
        if kind == "entity":
            return s + (1 - s) * 0.6 if c["entity"] else s
        if kind == "rrf":
            return 0.8 * s + 0.2 * (1 - (c["rrfRank"] - 1) / 30)
        if kind == "en":
            e = LLM.get(q["id"], {}).get("enScores", {}).get(c["chunkId"])
            return max(s, e) if e is not None else s
        return s
    return f


def ranked(q, f):
    return sorted(q["pool"], key=lambda c: -f(q, c))


def auc(pos, neg):
    if not pos or not neg:
        return None
    w = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return w / (len(pos) * len(neg))


def metrics(f, llmOrder=False):
    ans = [q for q in Q if not q["refuse"] and any(c["gold"] for c in q["pool"])]
    r1 = r5 = mrr = low = 0
    golds, iocG = [], []
    keep = noiseCut = noise = goldIn8 = 0
    for q in ans:
        rk = ranked(q, f)
        if llmOrder and q["id"] in LLM:
            v = LLM[q["id"]]["verdict"]
            top8 = sorted(rk[:8], key=lambda c: (-RANK.get(v.get(c["chunkId"]), 0), -f(q, c)))
            rk = top8 + rk[8:]
        pos = next(i for i, c in enumerate(rk) if c["gold"]) + 1
        r1 += pos == 1
        r5 += pos <= 5
        mrr += 1 / pos
        g = max(f(q, c) for c in q["pool"] if c["gold"])
        golds.append(g)
        low += g < 0.3
        if q["ioc"]:
            iocG.append(g)
        t8 = rk[:8]
        top = f(q, t8[0])
        kept = [c for i, c in enumerate(t8) if i == 0 or f(q, c) >= 0.5 * top]
        if any(c["gold"] for c in t8):
            goldIn8 += 1
            keep += any(c["gold"] for c in kept)
        noise += sum(not c["gold"] for c in t8)
        noiseCut += sum(not c["gold"] for c in t8) - sum(not c["gold"] for c in kept)
    okTop = [f(q, ranked(q, f)[0]) for q in Q if not q["refuse"] and q["correct"]]
    refTop = [f(q, ranked(q, f)[0]) for q in Q if q["refuse"]]
    n = len(ans)
    return {"r1": r1 / n, "r5": r5 / n, "mrr": mrr / n, "lowGold": low, "goldMedian": st.median(golds),
            "iocMedian": st.median(iocG) if iocG else None, "iocMin": min(iocG) if iocG else None, "auc": auc(okTop, refTop),
            "retain": keep / goldIn8, "noiseCut": noiseCut / noise, "n": n}


rows = []
for m in MODES:
    rows.append((m, metrics(fused("none", m))))
best = max(MODES, key=lambda m: (dict(rows)[m]["mrr"]))
for m in dict.fromkeys(("ctx", best)):
    for a in (0.3, 0.5, 0.7):
        rows.append((f"{m}~base {a}", metrics(fused("mix", m, a))))
    rows.append((f"{m}~base 0.5+entity", metrics(fused("mixEntity", m, 0.5))))
for kind in ("entity", "rrf"):
    rows.append((f"base+{kind}", metrics(fused(kind, "base"))))
    for m in dict.fromkeys(("ctx", best)):
        rows.append((f"{m}+{kind}", metrics(fused(kind, m))))
if LLM:
    rows.append(("base+en", metrics(fused("en", "base"))))
    rows.append(("ctx+en", metrics(fused("en", "ctx"))))
    rows.append(("base+llmOrder", metrics(fused("none", "base"), llmOrder=True)))
    rows.append((f"{best}+llmOrder", metrics(fused("none", best), llmOrder=True)))
timing = {}
for s in ("alpha", "beta"):
    for m, v in json.loads((base / f"{s}.json").read_text(encoding="utf-8"))["timing"].items():
        timing[m] = timing.get(m, 0) + v
print("rerank seconds / question:", {m: round(v / len(Q), 2) for m, v in timing.items()})
print(f"{'variant':22} {'R@1':>6} {'R@5':>6} {'MRR':>6} {'low':>4} {'goldMed':>7} {'iocMed':>7} {'iocMin':>7} {'AUC':>6} {'retain':>6} {'cut':>5}")
for k, r in rows:
    print(f"{k:22} {r['r1']:.3f} {r['r5']:.3f} {r['mrr']:.3f} {r['lowGold']:>4} {r['goldMedian']:.3f} {r['iocMedian'] or 0:.3f} {r['iocMin'] or 0:.3f} {r['auc'] or 0:.3f} {r['retain']:.3f} {r['noiseCut']:.2f}")
over = [c["tok"]["base"] for q in Q for c in q["pool"] if c["gold"] and "base" in c["tok"]]
print("gold chunks >512 tokens (base):", sum(t > 512 for t in over), "/", len(over),
      "| after ctxCond:", sum(c["tok"].get("ctxCond", 0) > 512 for q in Q for c in q["pool"] if c["gold"]))
if LLM:
    ans = [q for q in Q if not q["refuse"] and q["id"] in LLM]
    ref = [q for q in Q if q["refuse"] and q["id"] in LLM]
    none = lambda q: not any(v in ("traLoi", "motPhan") for v in LLM[q["id"]]["verdict"].values())
    goldYes = sum(any(c["gold"] and LLM[q["id"]]["verdict"].get(c["chunkId"]) == "traLoi" for c in q["pool"]) for q in ans if any(c["gold"] for c in q["pool"]))
    lost = sum(q["correct"] and none(q) for q in ans)
    gain = sum((not q["correct"]) and none(q) for q in ref)
    accBase = (sum(bool(q["correct"]) for q in ans) + sum(bool(q["correct"]) for q in ref)) / (len(ans) + len(ref))
    accGate = (sum(bool(q["correct"]) and not none(q) for q in ans) + sum(bool(q["correct"]) or none(q) for q in ref)) / (len(ans) + len(ref))
    print(f"LLM judge: gold marked traLoi {goldYes}/{sum(any(c['gold'] for c in q['pool']) for q in ans)} | 'không đoạn nào trả lời' on should-refuse {sum(none(q) for q in ref)}/{len(ref)}, on answerable {sum(none(q) for q in ans)}/{len(ans)}")
    print(f"LLM gate: lost {lost} correct, gained {gain} refusals, acc {accBase:.3f} -> {accGate:.3f} | judge time median {st.median(LLM[q['id']]['judgeS'] for q in ans + ref):.1f}s")
    nearMiss = [q for q in ref if q["correct"] is False]
    print("near-miss failures flagged by LLM:", [(q["id"], none(q)) for q in nearMiss])
out = {"variants": dict(rows), "timing": {m: v / len(Q) for m, v in timing.items()}}
(base / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

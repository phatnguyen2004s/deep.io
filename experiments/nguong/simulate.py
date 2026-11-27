import hashlib
import json
import random
import statistics as st
from pathlib import Path

D = Path(__file__).resolve().parents[2] / "data" / "bench" / "nguong"
Q = json.loads((D / "alpha.json").read_text()) + json.loads((D / "beta.json").read_text())
for q in Q:
    q["refuse"] = q["type"] == "none" or q["skill"] == "blurUnreadable"
    q["ok"] = bool(q["correct"])
    q["top1"] = q["pool"][0]["s"] if q["pool"] else 0.0
    q["top8"] = q["pool"][:8]
    q["goldIn8"] = any(c["gold"] for c in q["top8"])
    h = int(hashlib.md5(q["id"].encode()).hexdigest(), 16) % 2
    q["tune"] = q["split"] in ("dev", "v1") or (q["split"] == "v2" and h == 0)
tune = [q for q in Q if q["tune"]]; test = [q for q in Q if not q["tune"]]

def quart(xs):
    xs = sorted(xs); n = len(xs)
    def p(f):
        i = f * (n - 1); lo = int(i); hi = min(lo + 1, n - 1); return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)
    return p(.25), p(.5), p(.75)

def kept(q, t2=0.0, r=0.0):
    return [c for i, c in enumerate(q["top8"]) if i == 0 or (c["s"] >= t2 and c["s"] >= r * q["top1"])]

def evaluate(qs, t1=0.0, t2=0.0, r=0.0):
    ans = [q for q in qs if not q["refuse"]]; ref = [q for q in qs if q["refuse"]]
    gated = lambda q: q["top1"] < t1
    ansOk = sum(q["ok"] and not gated(q) for q in ans); refOk = sum(q["ok"] or gated(q) for q in ref)
    lost = sum(q["ok"] and gated(q) for q in ans); gain = sum((not q["ok"]) and gated(q) for q in ref)
    g8 = [q for q in ans if q["goldIn8"] and not gated(q)]
    ret = sum(any(c["gold"] for c in kept(q, t2, r)) for q in g8)
    pas = [q for q in qs if not gated(q)]
    noise = sum(sum(not c["gold"] for c in q["top8"]) for q in pas)
    noiseCut = sum(sum(not c["gold"] for c in q["top8"]) - sum(not c["gold"] for c in kept(q, t2, r)) for q in pas)
    return {"n": len(qs), "ansAcc": ansOk / len(ans), "refAcc": refOk / len(ref), "acc": (ansOk + refOk) / len(qs),
            "lost": lost, "gain": gain, "nAns": len(ans), "nRef": len(ref),
            "retention": ret / len(g8) if g8 else None, "noiseCut": noiseCut / noise if noise else 0.0,
            "avgKept": st.mean(len(kept(q, t2, r)) for q in pas) if pas else 0.0, "gated": sum(gated(q) for q in qs)}

fails = [q for q in tune if (not q["refuse"] and (not q["ok"] or (q["citeTotal"] or 0) > (q["citeGood"] or 0))) or (q["refuse"] and not q["ok"])]
neg = [c["s"] for q in fails for c in q["top8"] if not c["gold"]]
q1, med0, q3 = quart(neg); iqr = q3 - q1
negIn = [x for x in neg if q1 - 1.5 * iqr <= x <= q3 + 1.5 * iqr]
userMed, userMean = st.median(negIn), st.mean(negIn)
userQ3 = quart(negIn)[2]
random.seed(7)
cands = [q for q in tune if not q["refuse"] and any(c["gold"] for c in q["pool"])]
sample = random.sample(cands, min(40, len(cands)))
cohere = st.mean(max(c["s"] for c in q["pool"] if c["gold"]) for q in sample)

grid = sorted({round(x / 1000, 3) for x in range(1001)})
ansT = [q for q in tune if not q["refuse"]]; okT = sum(q["ok"] for q in ansT)
t1 = max(t for t in grid if sum(q["ok"] and q["top1"] < t for q in ansT) <= 0.01 * okT)
g8T = [q for q in ansT if q["goldIn8"]]
ret = lambda t2=0.0, r=0.0: sum(any(c["gold"] for c in kept(q, t2, r)) for q in g8T) / len(g8T)
t2 = max(t for t in grid if ret(t2=t) >= 0.99)
rr = max(t for t in grid if ret(r=t) >= 0.99)

methods = [("Hiện tại (không ngưỡng)", 0, 0, 0), ("Bạn · trung vị", userMed, userMed, 0), ("Bạn · trung bình", userMean, userMean, 0), ("Bạn · Q3", userQ3, userQ3, 0),
           ("Cohere · trung bình 40 câu", cohere, cohere, 0), ("Gợi ý · ràng buộc", t1, t2, 0), ("Gợi ý · ngưỡng tương đối", t1, 0, rr)]

def boot(qs, a, b, n=2000):
    random.seed(1); ds = []
    for _ in range(n):
        s = [random.choice(qs) for _ in qs]
        ds.append(evaluate(s, *a)["acc"] - evaluate(s, *b)["acc"])
    ds.sort(); return ds[int(.025 * n)], ds[int(.975 * n)]

res = {"fit": {"nTune": len(tune), "nTest": len(test), "nFails": len(fails), "negN": len(neg), "negKept": len(negIn), "q1": q1, "q3": q3,
               "medianRaw": med0, "userMedian": userMed, "userMean": userMean, "userQ3": userQ3, "cohere": cohere, "t1": t1, "t2": t2, "r": rr},
       "methods": []}
for name, a, b, c in methods:
    m = {"name": name, "t1": a, "t2": b, "r": c}
    for lab, qs in (("test", test), ("all", Q), ("alphaTest", [q for q in test if q["store"] == "alpha"]), ("betaTest", [q for q in test if q["store"] == "beta"])):
        m[lab] = evaluate(qs, a, b, c)
    m["ciTest"] = boot(test, (a, b, c), (0, 0, 0)) if a or b or c else [0, 0]
    res["methods"].append(m)

goldS = [c["s"] for q in Q for c in q["top8"] if c["gold"]]
nonS = [c["s"] for q in Q for c in q["top8"] if not c["gold"]]
bins = [i / 20 for i in range(21)]
hist = lambda xs: [sum(bins[i] <= x < bins[i + 1] or (i == 19 and x == 1.0) for x in xs) for i in range(20)]
res["hist"] = {"gold": hist(goldS), "non": hist(nonS), "top1Ans": hist([q["top1"] for q in Q if not q["refuse"]]), "top1Ref": hist([q["top1"] for q in Q if q["refuse"]])}
res["counts"] = {"gold": len(goldS), "non": len(nonS), "ans": sum(not q["refuse"] for q in Q), "ref": sum(q["refuse"] for q in Q),
                 "nonAbove05": sum(x >= .5 for x in nonS), "goldBelow01": sum(x < .1 for x in goldS)}
curve = []
for t in [i / 100 for i in range(0, 101, 2)]:
    e = evaluate(Q, t, 0, 0)
    curve.append({"t": t, "ansKept": 1 - e["lost"] / max(1, sum(q["ok"] for q in Q if not q["refuse"])), "refGated": sum(q["top1"] < t for q in Q if q["refuse"]) / e["nRef"], "retention": evaluate(Q, 0, t, 0)["retention"]})
res["curve"] = curve
res["refTop1"] = sorted(round(q["top1"], 3) for q in Q if q["refuse"])
res["ansTop1Low"] = sorted(round(q["top1"], 3) for q in Q if not q["refuse"] and q["ok"])[:15]
(D / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
f = res["fit"]
print("fit", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in f.items()})
print(f"{'method':28} {'t1':>6} {'t2':>6} {'r':>5} | test acc  ans   ref  lost gain ret  noiseCut kept | CI")
for m in res["methods"]:
    e = m["test"]
    print(f"{m['name']:28} {m['t1']:.3f} {m['t2']:.3f} {m['r']:.2f} | {e['acc']:.3f} {e['ansAcc']:.3f} {e['refAcc']:.3f} {e['lost']:>3} {e['gain']:>3} {e['retention']:.3f} {e['noiseCut']:.2f} {e['avgKept']:.1f} | {m['ciTest'][0]:+.3f}..{m['ciTest'][1]:+.3f}")
print("counts", res["counts"]); print("refTop1", res["refTop1"]); print("ansTop1Low", res["ansTop1Low"])

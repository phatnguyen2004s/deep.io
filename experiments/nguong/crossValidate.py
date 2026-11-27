import json
import random
import statistics as st
from pathlib import Path

D = Path(__file__).resolve().parents[2] / "data" / "bench" / "nguong"
Q = json.loads((D / "alpha.json").read_text()) + json.loads((D / "beta.json").read_text())
cites = {}
for s in ("alpha", "beta"):
    for line in (D.parent / "v2" / f"{s}2" / "qaRows.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line); cites[r["id"]] = r.get("citations") or []
for q in Q:
    q["refuse"] = q["type"] == "none" or q["skill"] == "blurUnreadable"
    q["ok"] = bool(q["correct"])
    q["top1"] = q["pool"][0]["s"] if q["pool"] else 0.0
    q["top8"] = q["pool"][:8]
    q["goldIn8"] = any(c["gold"] for c in q["top8"])
    q["ioc"] = q["skill"] in ("tableLookup", "entityExact") and q["store"] == "beta" and q["top1"] < 0.7
    bad = []
    if not q["refuse"]:
        for c in cites[q["id"]]:
            hit = next((x for x in q["top8"] if x["file"] == c["file"] and x["p"][0] and (x["p"][0] <= (c["page"] or -1) <= (x["p"][1] or x["p"][0]))), None)
            if hit and not hit["gold"]:
                bad.append(hit["s"])
    q["badCite"] = bad

def quart(xs):
    xs = sorted(xs); n = len(xs)
    def p(f):
        i = f * (n - 1); lo = int(i); hi = min(lo + 1, n - 1); return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)
    return p(.25), p(.5), p(.75)

def kept(q, t2=0.0, r=0.0):
    return [c for i, c in enumerate(q["top8"]) if i == 0 or (c["s"] >= t2 and c["s"] >= r * q["top1"])]

def gate(qs, t1):
    ans = [q for q in qs if not q["refuse"]]; ref = [q for q in qs if q["refuse"]]
    g = lambda q: q["top1"] < t1
    return {"lost": sum(q["ok"] and g(q) for q in ans), "gain": sum((not q["ok"]) and g(q) for q in ref),
            "ansOk": sum(q["ok"] and not g(q) for q in ans), "refOk": sum(q["ok"] or g(q) for q in ref),
            "nAns": len(ans), "nRef": len(ref), "lostIoc": sum(q["ok"] and g(q) and q["ioc"] for q in ans)}

def chunk(qs, t2=0.0, r=0.0):
    ans = [q for q in qs if not q["refuse"] and q["goldIn8"]]
    ret = sum(any(c["gold"] for c in kept(q, t2, r)) for q in ans)
    non = sum(sum(not c["gold"] for c in q["top8"]) for q in qs)
    cut = sum(sum(not c["gold"] for c in q["top8"]) - sum(not c["gold"] for c in kept(q, t2, r)) for q in qs)
    bad = [s for q in qs for s in q["badCite"]]
    badCut = sum(s < t2 or s < r * 1.0 for q in qs for s in q["badCite"] if True)
    badCut = sum(1 for q in qs for s in q["badCite"] if s < t2 or s < r * q["top1"])
    return {"retN": ret, "goldN": len(ans), "lostGold": len(ans) - ret, "nonN": non, "cut": cut,
            "kept": sum(len(kept(q, t2, r)) for q in qs), "badN": len(bad), "badCut": badCut, "nQ": len(qs)}

def fit(train):
    fails = [q for q in train if (not q["refuse"] and (not q["ok"] or q["badCite"])) or (q["refuse"] and not q["ok"])]
    neg = [c["s"] for q in fails for c in q["top8"] if not c["gold"]]
    q1, _, q3 = quart(neg); iqr = q3 - q1
    negIn = [x for x in neg if q1 - 1.5 * iqr <= x <= q3 + 1.5 * iqr]
    out = {"Bạn · trung vị": st.median(negIn), "Bạn · trung bình": st.mean(negIn), "Bạn · Q3": quart(negIn)[2]}
    pos = [q for q in train if not q["refuse"] and any(c["gold"] for c in q["pool"])]
    random.seed(7); smp = random.sample(pos, min(40, len(pos)))
    out["Cohere · trung bình"] = st.mean(max(c["s"] for c in q["pool"] if c["gold"]) for q in smp)
    grid = [x / 1000 for x in range(1001)]
    ansT = [q for q in train if not q["refuse"]]; okT = sum(q["ok"] for q in ansT)
    out["Gợi ý · t1"] = max(t for t in grid if sum(q["ok"] and q["top1"] < t for q in ansT) <= 0.01 * okT)
    g8 = [q for q in ansT if q["goldIn8"]]
    ret = lambda t2=0.0, r=0.0: sum(any(c["gold"] for c in kept(q, t2, r)) for q in g8) / len(g8)
    out["Gợi ý · t2"] = max(t for t in grid if ret(t2=t) >= 0.99)
    out["Gợi ý · r"] = max(t for t in grid if ret(r=t) >= 0.99)
    return out, {"neg": len(neg), "negKept": len(negIn), "q1": q1, "q3": q3}

def add(a, b):
    return {k: a.get(k, 0) + b[k] for k in b}

random.seed(3)
strata = {}
for q in Q:
    strata.setdefault((q["store"], q["refuse"], q["ioc"]), []).append(q)
fold = {}
for xs in strata.values():
    xs = sorted(xs, key=lambda q: q["id"]); random.shuffle(xs)
    for i, q in enumerate(xs):
        fold[q["id"]] = i % 5
NAMES = ["Bạn · trung vị", "Bạn · trung bình", "Bạn · Q3", "Cohere · trung bình"]
G = {n: {} for n in ["Hiện tại"] + NAMES + ["Gợi ý"]}
C = {n: {} for n in ["Hiện tại"] + NAMES + ["Gợi ý · tuyệt đối", "Gợi ý · tương đối"]}
fits = []
for f in range(5):
    tr = [q for q in Q if fold[q["id"]] != f]; te = [q for q in Q if fold[q["id"]] == f]
    th, info = fit(tr); fits.append(th)
    G["Hiện tại"] = add(G["Hiện tại"], gate(te, 0)); C["Hiện tại"] = add(C["Hiện tại"], chunk(te))
    for n in NAMES:
        G[n] = add(G[n], gate(te, th[n])); C[n] = add(C[n], chunk(te, th[n]))
    G["Gợi ý"] = add(G["Gợi ý"], gate(te, th["Gợi ý · t1"]))
    C["Gợi ý · tuyệt đối"] = add(C["Gợi ý · tuyệt đối"], chunk(te, th["Gợi ý · t2"]))
    C["Gợi ý · tương đối"] = add(C["Gợi ý · tương đối"], chunk(te, 0, th["Gợi ý · r"]))
full, info = fit(Q)
avg = {k: (st.mean(f[k] for f in fits), min(f[k] for f in fits), max(f[k] for f in fits)) for k in fits[0]}
print("fit on all:", {k: round(v, 3) for k, v in full.items()}, info)
print("fold range:", {k: f"{v[1]:.3f}-{v[2]:.3f}" for k, v in avg.items()})
print("\nGATE (5-fold, 341 câu)")
for n, g in G.items():
    acc = (g["ansOk"] + g["refOk"]) / (g["nAns"] + g["nRef"])
    print(f"{n:22} acc {acc:.3f}  ans {g['ansOk']}/{g['nAns']}  ref {g['refOk']}/{g['nRef']}  lost {g['lost']} (ioc {g['lostIoc']})  gain {g['gain']}")
print("\nCHUNK FILTER (5-fold)")
for n, c in C.items():
    print(f"{n:22} goldKept {c['retN']}/{c['goldN']} lostGold {c['lostGold']}  nonCut {c['cut']}/{c['nonN']} ({c['cut']/c['nonN']:.0%})  avgKept {c['kept']/c['nQ']:.2f}  badCiteCut {c['badCut']}/{c['badN']}")
gB = gate(Q, 0)
safe = [t / 1000 for t in range(101)]
print("\nSAFE GATE scan (all data): t -> lost, gain")
for t in (0.005, 0.01, 0.02, 0.025, 0.03, 0.05, 0.1):
    g = gate(Q, t); print(t, g["lost"], g["gain"])
res = {"gate": G, "chunk": C, "fitAll": full, "info": info, "foldRange": avg,
       "refFail": [(q["id"], round(q["top1"], 3), q["question"][:90]) for q in Q if q["refuse"] and not q["ok"]],
       "badCites": sorted(s for q in Q for s in q["badCite"])}
(D / "results2.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
print("\nrefFail", res["refFail"])
print("badCite scores", [round(x, 2) for x in res["badCites"]])

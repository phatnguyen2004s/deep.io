import json, re, sys, unicodedata
import pymupdf
sys.path.insert(0, ".")
from goldDraft import Q

def n(s): return re.sub(r"\s+", "", unicodedata.normalize("NFC", s or "")).lower()
cache = {}
def pages(f):
    if f not in cache:
        if f.endswith(".txt"):
            cache[f] = [open("docs/" + f, encoding="utf-8", errors="ignore").read()]
        else:
            stem = f.rsplit(".", 1)[0]
            cache[f] = [p.get_text() for p in pymupdf.open(f"pdfView/{stem}.pdf")]
    return cache[f]
out, bad = [], 0
for i, (kind, f, q, anchor, must) in enumerate(Q, 1):
    rec = {"id": f"a{i:03d}", "type": kind, "question": q, "file": f, "page": None, "pages": [], "mustContain": must}
    if f:
        P = pages(f)
        if f.endswith(".txt"):
            cand = [0]
        else:
            cand = [k for k, t in enumerate(P) if n(anchor) in n(t)] if anchor else []
        ok = []
        for k in cand:
            win = n(" ".join(P[k:k + 2])) if not f.endswith(".txt") else n(P[0])
            if all(any(n(o) in win for o in grp) for grp in must):
                ok.append(k)
        if not ok:
            bad += 1
            print("FAIL", rec["id"], f, "anchorPages", [k + 1 for k in cand], q[:70])
        elif not f.endswith(".txt"):
            rec["page"] = ok[0] + 1
            rec["pages"] = sorted({k + 1 for k in ok} | {k + 2 for k in ok if k + 1 < len(P)
                                    and all(any(n(o) in n(P[k + 1]) for o in grp) for grp in must)})
    out.append(rec)
print("questions", len(out), "fail", bad)
json.dump(out, open("questionsCheck.json", "w"), ensure_ascii=False, indent=1)

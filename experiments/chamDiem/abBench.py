import json
import os
from pathlib import Path

from deepio.bench.qa import runQa
from deepio.settings import loadSettings

store = os.environ["DEEPIO_STORE"]
root = Path(__file__).resolve().parents[2] / "data"
base = root / "bench" / "chamDiem"
VARIANTS = {"ctxTok+entity": ("ctxTok", {"rerankDocContext": True, "rerankMaxLength": 1024, "rerankEntityBoost": 0.6}),
            "ctx+entity": ("ctx", {"rerankDocContext": True, "rerankEntityBoost": 0.6}),
            "ctxLong+entity": ("ctxLong", {"rerankDocContext": True, "rerankMaxLength": 1024, "rerankMaxChars": 4000, "rerankEntityBoost": 0.6})}
name = os.environ.get("VARIANT", "ctxTok+entity")
mode, flags = VARIANTS[name]
K = 8


def score(c, m, boost):
    s = c["s"][m]
    return s + (1 - s) * boost if boost and c["entity"] else s


rows = json.loads((base / f"{store}.json").read_text(encoding="utf-8"))["rows"]
pick = []
for r in rows:
    a = {c["chunkId"] for c in sorted(r["pool"], key=lambda c: -c["s"]["base"])[:K]}
    b = {c["chunkId"] for c in sorted(r["pool"], key=lambda c: -score(c, mode, flags.get("rerankEntityBoost", 0)))[:K]}
    order = [c["chunkId"] for c in sorted(r["pool"], key=lambda c: -c["s"]["base"])[:3]] != \
            [c["chunkId"] for c in sorted(r["pool"], key=lambda c: -score(c, mode, flags.get("rerankEntityBoost", 0)))[:3]]
    if a != b or order or os.environ.get("ALL"):
        pick.append(r["id"])
gold = json.loads((root / f"{store}Corpus/questionsV2.json").read_text(encoding="utf-8"))
sub = [g for g in gold if g["id"] in set(pick)]
qPath = base / f"{store}AbQuestions.json"
qPath.write_text(json.dumps(sub, ensure_ascii=False, indent=1), encoding="utf-8")
print(store, name, "changed", len(sub), "/", len(gold), flush=True)
r = loadSettings().get("retrieval")
keep = {k: r.get(k) for k in flags}
for on in (False, True):
    for k, v in flags.items():
        r[k] = v if on else keep[k]
    s = runQa(qPath, base / f"{store}Ab{'On' if on else 'Off'}")
    print(store, "on" if on else "off", json.dumps({k: v for k, v in s.items() if not isinstance(v, (dict, list))}, ensure_ascii=False), flush=True)

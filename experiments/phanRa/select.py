import json
from pathlib import Path

from deepio.query.analyze import analyze
from deepio.query.decompose import decompose

root = Path(__file__).resolve().parents[2] / "data"
out = root / "bench" / "phanRa"
out.mkdir(parents=True, exist_ok=True)
for store in ("alpha", "beta"):
    gold = json.loads((root / f"{store}Corpus/questionsV2.json").read_text(encoding="utf-8"))
    rows = {}
    for line in (root / f"bench/v2/{store}2/qaRows.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        rows[r["id"]] = r
    picked = [g for g in gold if decompose(analyze(rows.get(g["id"], {}).get("rewritten") or g["question"]))]
    (out / f"{store}Questions.json").write_text(json.dumps(picked, ensure_ascii=False), encoding="utf-8")
    print(store, len(picked))

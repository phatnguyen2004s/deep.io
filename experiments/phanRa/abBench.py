import json
import os
from pathlib import Path

from deepio.bench.qa import runQa
from deepio.settings import loadSettings

store = os.environ["DEEPIO_STORE"]
base = Path(__file__).resolve().parents[2] / "data" / "bench" / "phanRa"
for flag in (False, True):
    loadSettings().get("retrieval")["decompose"] = flag
    s = runQa(base / f"{store}Questions.json", base / f"{store}{'On' if flag else 'Off'}")
    print(store, "on" if flag else "off", json.dumps({k: v for k, v in s.items() if not isinstance(v, (dict, list))}, ensure_ascii=False))

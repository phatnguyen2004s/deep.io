from __future__ import annotations

import copy
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "configs"


def _deepMerge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deepMerge(out[k], v)
        else:
            out[k] = v
    return out


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w[:1].upper() + w[1:] for w in rest)


def _envOverrides() -> dict:
    out: dict[str, Any] = {}
    for key, val in os.environ.items():
        if not key.startswith("DEEPIO__"):
            continue
        parts = [_camel(p.lower()) for p in key[len("DEEPIO__"):].split("__")]
        node = out
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = yaml.safe_load(val)
    return out


class Settings:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def path(self, dotted: str) -> Path:
        p = Path(self.get(dotted))
        return p if p.is_absolute() else ROOT / p

    @property
    def profile(self) -> str:
        return self.get("profile", "mac")

    def asDict(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)


def _loadDotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


STORE_KEYS = ("rawDir", "parsedDir", "assetsDir", "tracesDir", "dbPath")


def _useStore(data: dict, store: str) -> None:
    root = f"data/stores/{store}"
    paths = data.setdefault("paths", {})
    for k in STORE_KEYS:
        if k in paths and str(paths[k]).startswith("data/"):
            paths[k] = root + "/" + str(paths[k])[len("data/"):]
    q = data.setdefault("qdrant", {})
    if q.get("path"):
        q["path"] = root + "/qdrant"
    data["store"] = store


@lru_cache(maxsize=4)
def loadSettings(profile: str | None = None) -> Settings:
    _loadDotenv()
    profile = profile or os.environ.get("DEEPIO_PROFILE", "mac")
    base = yaml.safe_load((CONFIG_DIR / "base.yaml").read_text(encoding="utf-8"))
    profPath = CONFIG_DIR / "profiles" / f"{profile}.yaml"
    if not profPath.exists():
        raise FileNotFoundError(f"Không có profile '{profile}' ({profPath})")
    prof = yaml.safe_load(profPath.read_text(encoding="utf-8"))
    data = _deepMerge(_deepMerge(base, prof), _envOverrides())
    store = os.environ.get("DEEPIO_STORE")
    if store:
        _useStore(data, store)
    data["profile"] = profile
    return Settings(data)

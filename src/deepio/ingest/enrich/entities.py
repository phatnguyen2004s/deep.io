from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import urlparse

import yaml

from ...schema import Entities
from ...settings import CONFIG_DIR
from .periods import findPeriods

CVE = re.compile(r"\bCVE\s?-\s?\d{4}\s?-\s?\d{4,7}\b", re.IGNORECASE)
IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
IPV6 = re.compile(r"\b(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}\b", re.IGNORECASE)
SHA256 = re.compile(r"\b[a-f0-9]{64}\b", re.IGNORECASE)
SHA1 = re.compile(r"\b[a-f0-9]{40}\b", re.IGNORECASE)
MD5 = re.compile(r"\b[a-f0-9]{32}\b", re.IGNORECASE)
MITRE = re.compile(r"\bT\d{4}(?:\.\d{3})?\b")
URL = re.compile(r"\bhttps?://[^\s<>\"')\]]+", re.IGNORECASE)
TLDS = ("com|net|org|vn|io|info|biz|ru|cn|xyz|top|online|site|club|co|me|cc|tk|shop|store|lol|app|dev|live|link|"
        "today|space|website|tech|cloud|kr|jp|uk|de|fr|us|cf|ga|ml|gq|pw|ws|ir|su|ua|by|kz")
DOMAIN = re.compile(rf"\b(?:[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?\.)+(?:{TLDS})\b", re.IGNORECASE)


def refang(text: str) -> str:
    t = re.sub(r"(?:\[\s*\.\s*\]|\(\.\)|\{\.\}|\[dot\])\s?(?=[a-z0-9])", ".", text, flags=re.IGNORECASE)
    t = re.sub(r"\[\s*\.\s*\]|\(\.\)|\{\.\}|\[dot\]", ".", t, flags=re.IGNORECASE)
    t = re.sub(r"\bhxxp(s?)", r"http\1", t, flags=re.IGNORECASE)
    return t.replace("[:]", ":").replace("[://]", "://")


@lru_cache(maxsize=1)
def _aliases() -> list[tuple[str, re.Pattern]]:
    data = yaml.safe_load((CONFIG_DIR / "dictionaries/entityAliases.yaml").read_text(encoding="utf-8"))
    out = []
    for canon, names in data.items():
        for n in [canon, *names]:
            out.append((canon, re.compile(rf"(?<![\w]){re.escape(n)}(?![\w])", re.IGNORECASE)))
    return out


def _uniq(xs) -> list[str]:
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _host(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


_HEXSPLIT = re.compile(r"\b([a-f0-9]{6,})\s+([a-f0-9]{4,})\b", re.IGNORECASE)


def joinSplitHex(text: str) -> str:
    def join(m):
        a, b = m.group(1), m.group(2)
        return a + b if len(a) + len(b) in (32, 40, 64) and len(a) not in (32, 40, 64) else m.group(0)

    return _HEXSPLIT.sub(join, text)


def extractEntities(text: str, *, withPeriods: bool = True) -> Entities:
    t = joinSplitHex(refang(text or ""))
    sha256 = _uniq(m.lower() for m in SHA256.findall(t))
    rest = SHA256.sub(" ", t)
    sha1 = _uniq(m.lower() for m in SHA1.findall(rest))
    rest = SHA1.sub(" ", rest)
    md5 = _uniq(m.lower() for m in MD5.findall(rest))
    urls = _uniq(u.rstrip(".,;:") for u in URL.findall(t))
    hosts = [_host(u) for u in urls]
    domains = _uniq(d.lower() for d in [*hosts, *DOMAIN.findall(URL.sub(" ", t))] if d and not IPV4.fullmatch(d))
    actors = _uniq(canon for canon, rx in _aliases() if rx.search(t))
    return Entities(
        cve=_uniq(re.sub(r"\s", "", m).upper() for m in CVE.findall(t)), ipv4=_uniq(IPV4.findall(t)), ipv6=_uniq(IPV6.findall(t)),
        domain=domains, url=urls, md5=md5, sha1=sha1, sha256=sha256, mitre=_uniq(MITRE.findall(t)),
        threatActor=actors, periods=findPeriods(text) if withPeriods else [],
    )


def entityKeys(e: Entities) -> list[str]:
    keys = []
    for f in ("cve", "ipv4", "ipv6", "domain", "md5", "sha1", "sha256", "mitre", "threatActor"):
        for v in getattr(e, f):
            keys.append(f"{f}:{v.lower()}")
    return keys

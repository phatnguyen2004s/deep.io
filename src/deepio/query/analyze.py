from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from ..ingest.enrich.entities import entityKeys, extractEntities
from ..ingest.enrich.normalize import normalizeText
from ..schema import Entities, Period


@dataclass
class QueryInfo:
    text: str
    entities: Entities
    entityKeys: list[str] = field(default_factory=list)
    periods: list[Period] = field(default_factory=list)
    refDate: dt.date = field(default_factory=dt.date.today)


def analyze(question: str, refDate: dt.date | None = None) -> QueryInfo:
    text = normalizeText(question)
    ents = extractEntities(text)
    keys = [k for k in entityKeys(ents) if k.split(":")[0] in ("cve", "ipv4", "ipv6", "domain", "md5", "sha1", "sha256",
                                                               "mitre", "threatActor")]
    return QueryInfo(text=text, entities=ents, entityKeys=keys, periods=ents.periods,
                     refDate=refDate or dt.date.today())

from __future__ import annotations

from .hybrid import Candidate


def passesGate(cands: list[Candidate], threshold: float | None) -> bool:
    if threshold is None:
        return bool(cands)
    return bool(cands) and (cands[0].rerank or 0.0) >= threshold

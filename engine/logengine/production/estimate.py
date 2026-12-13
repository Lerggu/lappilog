"""Työvaiheiden arvioidut kestot LUONNOSSÄÄNNÖILLÄ (simulated). Eivät perustu koneen tai valmistajan tietoihin."""
from __future__ import annotations

from typing import Optional

from ..model import Log

# minuuttia; kaikki arvot ovat keksittyjä simulaatioarvoja, kunnes valmistaja/konevalmistaja vahvistaa (OQ-V-007)
SIMULATED_RULES: dict[str, dict[str, float]] = {
    "cutting": {"per_log": 1.5},
    "planing": {"per_log_meter": 0.4},
    "machining": {"per_log": 2.0, "per_operation": 3.0},
    "quality": {"per_log": 1.0},
    "packing": {"per_log": 0.5, "per_bundle": 5.0},
    "loading": {"per_load": 10.0},
}
BASIS = "simulated"


def estimate_step_minutes(kind: str, logs: list[Log], *, bundles: int = 0, loads: int = 0) -> Optional[int]:
    r = SIMULATED_RULES.get(kind)
    if r is None:
        return None
    n = len(logs)
    if kind == "cutting":
        m = r["per_log"] * n
    elif kind == "planing":
        m = r["per_log_meter"] * sum(l.length_mm for l in logs) / 1000.0
    elif kind == "machining":
        m = r["per_log"] * n + r["per_operation"] * sum(len(l.machining) for l in logs)
    elif kind == "quality":
        m = r["per_log"] * n
    elif kind == "packing":
        m = r["per_log"] * n + r["per_bundle"] * max(bundles, 1 if n else 0)
    else:
        m = r["per_load"] * max(loads, 1 if n else 0)
    return int(-(-m // 1))       # ylös täysiin minuutteihin

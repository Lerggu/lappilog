"""Yhtenäinen pyöristys, jotta sama syöte tuottaa bitilleen saman JSONin.

- pituudet ja koordinaatit: 0,1 mm (r1)
- tilavuudet: 1e-6 m³ (r6)
Negatiivinen nolla (-0.0) muutetaan nollaksi, koska se näkyisi JSONissa eri arvona.
"""
from __future__ import annotations


def r1(x: float) -> float:
    v = round(float(x), 1)
    return 0.0 if v == 0 else v


def r6(x: float) -> float:
    v = round(float(x), 6)
    return 0.0 if v == 0 else v


def fmt_mm(x: float) -> str:
    """Mitta tekstinä (QR, viestit): kokonaisluku ilman desimaaleja, muuten yksi desimaali."""
    v = r1(x)
    return str(int(v)) if v == int(v) else f"{v:.1f}"

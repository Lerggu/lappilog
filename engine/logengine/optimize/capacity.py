"""Aihion kapasiteetti: YKSI totuuden lähde sille, mahtuuko hirsi aihioon.

Sekä hirsien jatkoslogiikka (logs/builder.py, R-09) että katkaisuoptimointi (optimize/cutting.py) käyttävät
näitä funktioita, joten "mahtuu"-päätös ei voi erota generoinnin ja katkaisun välillä (BUG-002).

    aihion käytettävä pituus   cap   = stock − 2 × end_allowance            (alas 0,01 mm:iin)
    kappaleen kulutus          w(L)  = L + kerf                             (ylös 0,01 mm:iin)
    mahtuu                            w(L) ≤ cap
    suurin kappale             Lmax  = cap − kerf  (= stock − 2 × end_allowance − kerf)

Tässä moduulissa ei ole raskaita riippuvuuksia (ei OR-Toolsia).
"""
from __future__ import annotations

import math
from typing import Optional

from ..model import CuttingParams, RawMaterialProfile as RawMaterial

SCALE = 100            # 1 mm = 100 sisäistä yksikköä (0,01 mm)
DEFAULT_CUTTING_PARAMS = CuttingParams()


def piece_units(length_mm: float, kerf_mm: float) -> int:
    """Kappaleen kuluttama pituus (pituus + terä) yksikössä 0,01 mm, pyöristetty ylös."""
    return math.ceil(round((length_mm + kerf_mm) * SCALE, 6))


def bar_capacity_units(stock_mm: float, end_allowance_mm: float) -> int:
    """Aihion käytettävä pituus (stock − 2 × päätyvara) yksikössä 0,01 mm, pyöristetty alas."""
    return math.floor(round((stock_mm - 2 * end_allowance_mm) * SCALE, 6))


def stock_length_mm(raw: RawMaterial, params: CuttingParams = DEFAULT_CUTTING_PARAMS) -> Optional[float]:
    """Käytettävä aihion vakiopituus: params.stock_length_mm tai kirjaston pisin vakiopituus."""
    if params.stock_length_mm:
        return params.stock_length_mm
    return max(raw.standard_lengths_mm) if raw.standard_lengths_mm else None


def max_piece_length_mm(raw: Optional[RawMaterial],
                        params: CuttingParams = DEFAULT_CUTTING_PARAMS) -> Optional[float]:
    """Pisin hirsikappale, joka mahtuu aihioon terineen: stock − 2 × end_allowance − kerf.
    None, jos aihiota tai sen vakiopituutta ei ole (jatkoksia ei voi määrittää)."""
    if raw is None:
        return None
    stock = stock_length_mm(raw, params)
    if not stock:
        return None
    return bar_capacity_units(stock, params.end_allowance_mm) / SCALE - params.kerf_mm


def piece_fits(length_mm: float, raw: RawMaterial, params: CuttingParams = DEFAULT_CUTTING_PARAMS) -> bool:
    """Mahtuuko kappale aihioon (sama kokonaislukuvertailu kuin optimoinnissa)."""
    stock = stock_length_mm(raw, params)
    if not stock:
        return False
    return piece_units(length_mm, params.kerf_mm) <= bar_capacity_units(stock, params.end_allowance_mm)

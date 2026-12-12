"""Hirsisääntöjen parametrit. KAIKKI ovat simuloituja / yleistä hirsirakennuskäytäntöä,
EIVÄT Vaaran vahvistamia arvoja (status "simulated"). Ks. docs/LOG_RULES.md.

Kun valmistaja vahvistaa arvon, se siirretään kirjastoon (manufacturers/vaara/technical_rules.json)
ja luetaan sieltä; tämä tiedosto on vain luonnostilan oletus.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..model import CuttingParams


@dataclass(frozen=True)
class LogRuleParams:
    # R-05 T-liitos: kuinka syvälle väliseinän hirsi menee isäntäseinään, osuutena isäntäseinän
    # paksuudesta sisäpinnasta mitattuna. 0,5 = isäntäseinän keskilinjaan asti.
    t_joint_entry_ratio: float = 0.5
    # R-06 Aukon yläpuolinen liikevara (painumaton ≠ liikkumaton, CLAUDE.md §2). Lisätään aukon
    # yläreunaan ennen hirsikertojen katkaisua.
    opening_top_allowance_mm: float = 0.0
    # R-07 Aukon reunan vähimmäisetäisyys nurkan/T-liitoksen risteävän seinän pinnasta (varoitus).
    opening_min_edge_distance_mm: float = 300.0
    # R-08 Lyhimmän hirsikappaleen raja (varoitus).
    min_log_segment_mm: float = 300.0
    # R-09 Jatkokset: aihion päätyvarat vähennetään vakiopituudesta (oletus CuttingParams:sta, 2 × 20 mm).
    stock_end_allowance_mm: float = 2 * CuttingParams().end_allowance_mm
    # R-09 Jatkosten vähimmäisporrastus vierekkäisten kertojen välillä.
    splice_min_stagger_mm: float = 1000.0
    # R-09 Jatkoksen vähimmäisetäisyys salvoksesta (varoitus).
    splice_min_dist_to_notch_mm: float = 300.0
    # R-10 Päätykolmion lyhin hirsi (alapinnan pituus); lyhyemmät jätetään pois (harjapalkki täyttää).
    gable_min_log_length_mm: float = 300.0
    # R-04 Jiirinurkan kulma.
    miter_angle_deg: float = 45.0


DEFAULT_PARAMS = LogRuleParams()

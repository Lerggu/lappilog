"""Hirsisääntöjen parametrit. KAIKKI ovat simuloituja / yleistä hirsirakennuskäytäntöä,
EIVÄT Vaaran vahvistamia arvoja (status "simulated"). Ks. docs/LOG_RULES.md.

Kun valmistaja vahvistaa arvon, se siirretään kirjastoon (manufacturers/vaara/technical_rules.json)
ja luetaan sieltä; tämä tiedosto on vain luonnostilan oletus.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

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
    # R-09 Jatkokset: hirsikappaleen enimmäispituus = aihio − 2 × päätyvara − terä. Katkaisuparametrit ovat
    # SAMAT kuin optimoinnissa (CuttingParams; kapasiteetti lasketaan optimize/capacity.py:ssä), joten
    # jatkettu hirsi mahtuu aina katkaisusuunnitelmaan (BUG-002). Oletus: 12 200 − 2 × 20 − 5 = 12 155 mm.
    cutting: CuttingParams = field(default_factory=CuttingParams)
    # R-09 Jatkosten vähimmäisporrastus vierekkäisten kertojen välillä.
    splice_min_stagger_mm: float = 1000.0
    # R-09 Jatkoksen vähimmäisetäisyys salvoksesta (varoitus).
    splice_min_dist_to_notch_mm: float = 300.0
    # R-10 Päätykolmion lyhin hirsi (alapinnan pituus); lyhyemmät jätetään pois (harjapalkki täyttää).
    gable_min_log_length_mm: float = 300.0
    # R-10b Pulpettikaton korkean seinän lisäkerrat: ylin (kattolinjaan katkaistu) hirsi jätetään pois, jos sen
    # korkeus jäisi tätä pienemmäksi (rako täytetään kattorakenteella).
    shed_min_top_log_height_mm: float = 50.0
    # R-04g Sisänurkan ulkonema: False = sisänurkissa ei ulkonemaa ristinurkassakaan (hirren pää risteävän seinän
    # sisäpintaan), jotta päät eivät työnny huonetilaan.
    inner_corner_overhang: bool = False
    # R-04 Jiirinurkan kulma.
    miter_angle_deg: float = 45.0


    def with_cutting(self, cutting: CuttingParams | None) -> "LogRuleParams":
        """Kopio annetuilla katkaisuparametreilla (None = ennallaan)."""
        return self if cutting is None else replace(self, cutting=cutting)


DEFAULT_PARAMS = LogRuleParams()

"""Nurkkatyyppien säännöt yhdessä paikassa (docs/LOG_RULES.md "Nurkkatyypit", R-04a…R-04e).

Kuvaukset perustuvat julkisiin lähteisiin (RT 103762, Puuinfo, valmistajien sivut, haettu 2026-12-12), jotka
kertovat vain nurkan ulkonäön ja periaatteen (ulkonema kyllä/ei, liitos näkyvissä/piilossa). Salvosten
mittoja (syvyys, lohenpyrstön kulma, kielen pituus) yksikään lähde ei anna → työstöparametreissa
dimensions_status = "missing" ja status = "simulated". Yksikään tyyppi ei ole Vaaran vahvistama (OQ-V-009).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..model import CornerType, JointKind, MachiningKind


@dataclass(frozen=True)
class CornerRule:
    name_fi: str
    joint_kind: JointKind
    machining_kind: MachiningKind
    overhang: bool                 # True = hirren pää jatkuu risteävän seinän ulkopinnan yli
    shape: str                     # työstön muototunniste (params.shape)
    end_grain_visible: str         # "yes" | "no" | "trim" (päätypuu peitetään listalla/laudalla)
    joint_concealed: str           # "yes" | "no"
    preliminary: bool              # CORNER_RULES_PRELIMINARY (info)
    unverified_new_type: bool      # CORNER_JOINT_UNVERIFIED (blocks_production), lisätty D-007
    courses_level_note: bool       # lähteiden mukaan kerrat tyypillisesti samassa tasossa (ei toteutettu)


CORNER_RULES: dict[CornerType, CornerRule] = {
    CornerType.cross: CornerRule("ristinurkka", JointKind.corner_cross, MachiningKind.corner_notch, True,
                                 "cross_notch", "yes", "no", False, False, False),
    CornerType.short: CornerRule("lyhytnurkka", JointKind.corner_short, MachiningKind.corner_notch, False,
                                 "short_notch", "yes", "no", True, False, False),
    CornerType.miter: CornerRule("jiirinurkka", JointKind.corner_miter, MachiningKind.corner_notch, False,
                                 "miter", "trim", "no", True, False, True),
    CornerType.dovetail: CornerRule("lohenpyrstönurkka", JointKind.corner_dovetail, MachiningKind.dovetail_notch,
                                    False, "dovetail", "yes", "no", True, True, False),
    CornerType.city: CornerRule("citynurkka", JointKind.corner_city, MachiningKind.city_notch, False,
                                "concealed_flush", "no", "yes", True, True, True),
}


def corner_rule(ct: CornerType) -> CornerRule:
    return CORNER_RULES[ct]


CORNER_NAMES_FI: dict[CornerType, str] = {k: v.name_fi for k, v in CORNER_RULES.items()}

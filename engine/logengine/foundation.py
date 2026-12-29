"""Perustusvaihtoehdot (docs/GEOMETRY_ENGINE.md "Perustukset"): määrät hinta-arviota ja havainnekuvaa varten.

LUONNOS, EI MITOITUSTA: pilarijako, korkeudet ja anturan kulku ovat nimettyjä luonnossääntöjä (vakiot alla), eivät
rakennesuunnittelijan tai pohjatutkimuksen tuloksia. Valittu perustus tuottaa aina issuen FOUNDATION_SIZING_REQUIRED.
Koordinaatisto: hirsikehikon alapinta z = 0, perustus ulottuu maanpintaan z = −height_mm."""
from __future__ import annotations

import math
from typing import Optional

from .geometry.site import building_outline
from .model import (BuildingSpec, FoundationQuantity, FoundationResult, FoundationSystem, Issue, Library, Point2,
                    Severity, WallKind)

DEFAULT_HEIGHT_MM = {"slab": 300.0, "strip": 400.0, "crawl_space": 600.0, "piers": 500.0, "screw_piles": 500.0}
PIER_SPACING_MM = 2000.0        # luonnosjako seinälinjoilla (enintään)
PIER_MERGE_MM = 600.0           # lähempänä olevat pilarit yhdistetään (nurkat, T-liitokset)
SYSTEM_NAMES_FI = {
    "slab": "Maanvarainen laatta", "strip": "Antura ja sokkeli + maanvarainen laatta",
    "crawl_space": "Ryömintätilainen perustus (antura ja sokkeli)", "piers": "Pilariperustus",
    "screw_piles": "Ruuvipaaluperustus",
}
LEGACY_TYPE = {"slab": "slab", "strip": "strip", "crawl_space": "strip", "piers": "plinth", "screw_piles": "plinth"}


def _r3(v: float) -> float:
    return round(v + 0.0, 3)


def _area(poly: list[tuple[float, float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))) / 2


def _inset(a: tuple[float, float], b: tuple[float, float], d: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Vastapäivään kiertävän ääriviivan sivu siirrettynä d verran sisään (seinän keskilinjalle), päät lyhennettynä."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L <= 2 * d:
        return a, b
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    nx, ny = -uy * d, ux * d
    return (a[0] + nx + ux * d, a[1] + ny + uy * d), (b[0] + nx - ux * d, b[1] + ny - uy * d)


def _piers(lines: list[tuple[tuple[float, float], tuple[float, float]]], extra: list[tuple[float, float]]) -> list[Point2]:
    out: list[tuple[float, float]] = []

    def put(p: tuple[float, float]) -> None:
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) >= PIER_MERGE_MM for q in out):
            out.append(p)

    for a, b in lines:                      # ensin linjojen päät, jotta nurkissa on aina pilari
        put(a)
        put(b)
    for p in extra:
        put(p)
    for a, b in lines:
        n = max(1, math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / PIER_SPACING_MM - 1e-9))
        for i in range(1, n):
            put((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n))
    return [Point2(x=round(x, 1), y=round(y, 1)) for x, y in sorted(out)]


def compute_foundation(spec: BuildingSpec, lib: Library) -> tuple[Optional[FoundationResult], list[Issue]]:
    """Valitun perustuksen määrät. Ei valintaa (foundation.system = None) tai ei seiniä → (None, [])."""
    fd = spec.foundation
    if fd.system is None:
        return None, []
    outline, approx = building_outline(spec, lib)
    if outline is None:
        return None, []
    system = fd.system.value
    h = fd.height_mm if fd.height_mm is not None else DEFAULT_HEIGHT_MM[system]
    floor = next(f for f in spec.floors if f.level == 0)
    widths = {p.id: float(p.width_mm) for p in lib.profiles}
    ext_w = min((widths.get(w.profile_id, 200.0) for w in floor.walls if w.kind == WallKind.exterior), default=200.0)
    inner = [((w.start.x, w.start.y), (w.end.x, w.end.y)) for w in floor.walls if w.kind == WallKind.interior]
    area = _area(outline) / 1e6
    edges = list(zip(outline, outline[1:] + outline[:1]))
    perimeter = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges) / 1000
    inner_m = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in inner) / 1000
    lines_m = perimeter + inner_m
    piers: list[Point2] = []
    q: list[FoundationQuantity] = []

    def add(key: str, unit: str, qty: float, desc: str) -> None:
        if qty > 0:
            q.append(FoundationQuantity(key=key, unit=unit, quantity=_r3(qty), description=desc))

    if system in ("piers", "screw_piles"):
        piers = _piers([_inset(a, b, ext_w / 2) for a, b in edges] + inner, [(c.x_mm, c.y_mm) for c in spec.columns])
        n = float(len(piers))
        if system == "piers":
            add("pier", "kpl", n, "Pilarianturat ja asennus")
            add("pier_shaft", "jm", n * h / 1000, "Pilarin näkyvä osa")
        else:
            add("screw_pile", "kpl", n, "Ruuvipaalut asennettuna")
    elif system == "slab":
        add("slab", "m2", area, "Eristetty teräsbetonilaatta")
        add("slab_edge", "jm", lines_m, "Laatan reuna- ja seinälinjavahvistukset")
        add("plinth_wall", "m2", perimeter * h / 1000, "Sokkelin näkyvä osa")
    else:
        add("footing", "jm", lines_m, "Anturat ulkoseinien ja väliseinien alla")
        add("plinth_wall", "m2", lines_m * h / 1000, "Perusmuuri / sokkeli")
        if system == "strip":
            add("slab", "m2", area, "Eristetty teräsbetonilaatta")
        else:
            add("ground_cover", "m2", area, "Ryömintätilan pohjan eristys ja sorastus")
    issues = [Issue(code="FOUNDATION_SIZING_REQUIRED", severity=Severity.blocks_production, entity_id=spec.id,
                    message=f"{SYSTEM_NAMES_FI[system]}: määrät ja pilarijako ovat luonnosarvoja. Perustustapa ja mitoitus "
                            "vaativat pohjatutkimuksen ja rakennesuunnittelijan suunnitelman.")]
    return FoundationResult(system=fd.system, name=SYSTEM_NAMES_FI[system], height_mm=h, area_m2=_r3(area),
                            perimeter_m=_r3(perimeter), outline=[Point2(x=x, y=y) for x, y in outline],
                            outline_approximate=approx, piers=piers, includes_floor=system in ("slab", "strip"),
                            quantities=q), issues


__all__ = ["compute_foundation", "DEFAULT_HEIGHT_MM", "SYSTEM_NAMES_FI", "LEGACY_TYPE", "FoundationSystem"]

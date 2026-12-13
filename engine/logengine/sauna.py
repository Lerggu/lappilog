"""Saunan muokkaus (2026-12-13): lauteiden muoto ja sijoitus huoneen seinälle (set_sauna_bench) ja ikkunan
automaattinen sijoitus (place_window, myös laudeikkuna).

Puhtaat, deterministiset apufunktiot; varsinaiset työkalut ovat ops-moduulissa. Lauteen mitat ja tasot tulevat
kirjaston laudetuotteesta (sauna_benches.json) tai luonnossäännöistä (fittings.ComponentRules, status simulated).
Turvaetäisyys kiukaaseen luetaan aina kiuastuotteesta (clearance_*); puuttuva arvo → ei tarkistusta tältä osin
(fittings raportoi COMPONENT_DATA_MISSING). Ks. docs/GEOMETRY_ENGINE.md "Saunan lauteet ja ikkunat".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .components import components_of, find_component
from .fittings import DEFAULT_RULES, ComponentRules, _expand, _local_rect_to_world, _overlap, _world_dir
from .model import BuildingSpec, Fixture, FixtureKind, Library, Room, SaunaBenchProduct, SaunaHeaterProduct

M = 5.0                       # mm, lauteen etäisyys huoneen pinnasta (kuten pohjamalleissa)
WALL_ROT = {"e": 270, "w": 90, "n": 0, "s": 180}     # lauteen etupuoli poispäin seinästä
WALL_ORDER = ("e", "w", "n", "s")
Rect = tuple[float, float, float, float]


def room_rect(room: Room) -> Optional[Rect]:
    """Akselinsuuntaisen suorakaidehuoneen (x0, y0, x1, y1); muu muoto → None."""
    pts = [(p.x, p.y) for p in room.polygon]
    if len(pts) != 4:
        return None
    xs, ys = sorted({round(x, 1) for x, _ in pts}), sorted({round(y, 1) for _, y in pts})
    if len(xs) != 2 or len(ys) != 2:
        return None
    return xs[0], ys[0], xs[1], ys[1]


def is_sauna(room: Room) -> bool:
    return "sauna" in (room.function or "").lower() or "löyly" in (room.name or "").lower() \
        or "sauna" in (room.name or "").lower()


def in_rect(x: float, y: float, r: Rect, tol: float = 1.0) -> bool:
    return r[0] - tol <= x <= r[2] + tol and r[1] - tol <= y <= r[3] + tol


def heater_zones(spec: BuildingSpec, lib: Library, room: Room, rr: Rect) -> list[Rect]:
    """Huoneen kiukaiden pohjaprojektio laajennettuna tuotteen suojaetäisyyksillä (vain tunnetut arvot)."""
    out: list[Rect] = []
    for f in spec.floors:
        for fx in f.fixtures:
            if fx.kind != FixtureKind.sauna_heater or not fx.product_ref:
                continue
            if fx.room_id not in (None, room.id) or not in_rect(fx.x_mm, fx.y_mm, rr):
                continue
            _, h = find_component(lib, fx.product_ref)
            if not isinstance(h, SaunaHeaterProduct):
                continue
            if (h.width_mm or 0) > 0 and (h.depth_mm or 0) > 0:
                w, d = float(h.width_mm), float(h.depth_mm)
            elif (h.outer_diameter_mm or 0) > 0:
                w = d = float(h.outer_diameter_mm)
            else:
                continue
            deg = int(fx.rotation_deg)
            r = _local_rect_to_world(fx.x_mm, fx.y_mm, deg, -w / 2, -d / 2, w / 2, d / 2)
            exp: dict[str, float] = {}
            for side, v in (("front", h.clearance_front_mm), ("back", h.clearance_back_mm),
                            ("left", h.clearance_side_mm), ("right", h.clearance_side_mm)):
                if v is not None:
                    exp[_world_dir(side, deg)] = float(v)
            out.append(_expand(r, exp))
    return out


@dataclass(frozen=True)
class BenchDims:
    depth: float        # ylimmän tason syvyys
    lower: float        # alempien tasojen syvyys
    tiers: int          # istuintasot (porraslauteen askelma ei sisälly)
    step_depth: float   # porraslauteen askelma (0 = ei askelmaa)

    @property
    def total(self) -> float:
        return self.depth + (self.tiers - 1) * self.lower + self.step_depth


def bench_dims(item: Optional[SaunaBenchProduct], tiers: Optional[int], shape: str,
               rules: ComponentRules = DEFAULT_RULES) -> BenchDims:
    D = float(item.depth_mm) if item is not None and (item.depth_mm or 0) > 0 else rules.bench_top_depth_mm
    n = max(1, int(tiers or (int(item.tiers) if item is not None and item.tiers else rules.bench_tiers)))
    if shape == "stepped":       # tasojen määrä sisältää askelman (kuten fittings)
        return BenchDims(D, rules.bench_lower_depth_mm, max(1, n - 1), rules.bench_footstep_depth_mm)
    return BenchDims(D, rules.bench_lower_depth_mm, n, 0.0)


@dataclass(frozen=True)
class BenchPlacement:
    wall: str
    x: float
    y: float
    rotation: int
    length: float
    wing_side: Optional[str]
    wing_length: Optional[float]


def _place(rr: Rect, wall: str, T: float) -> tuple[float, float, int, float, float]:
    """(x, y, kierto, pituus, sivuseinän sisäpituus) suoralle lauteelle seinällä `wall`."""
    x0, y0, x1, y1 = rr
    if wall in ("e", "w"):
        L = y1 - y0 - 2 * M
        x = x1 - T / 2 - M if wall == "e" else x0 + T / 2 + M
        return round(x, 1), round((y0 + y1) / 2, 1), WALL_ROT[wall], round(L, 1), x1 - x0
    L = x1 - x0 - 2 * M
    y = y1 - T / 2 - M if wall == "n" else y0 + T / 2 + M
    return round((x0 + x1) / 2, 1), round(y, 1), WALL_ROT[wall], round(L, 1), y1 - y0


def footprint_rects(x: float, y: float, rot: int, L: float, T: float, wings: tuple[str, ...], WL: float) -> list[Rect]:
    """Lauteen karkea pohjaprojektio (koko syvyys T): päälaude + siivet (vasen = paikallinen −x)."""
    back = T / 2
    out = [_local_rect_to_world(x, y, rot, -L / 2, back - T, L / 2, back)]
    for w in wings:
        lx0, lx1 = (-L / 2, -L / 2 + T) if w == "left" else (L / 2 - T, L / 2)
        out.append(_local_rect_to_world(x, y, rot, lx0, back - WL, lx1, back - T))
    return out


def _clear(rects: list[Rect], zones: list[Rect]) -> bool:
    return not any(_overlap(r, z) > 0.05 for r in rects for z in zones)


def plan_bench(rr: Rect, zones: list[Rect], shape: str, dims: BenchDims, wall: Optional[str],
               wing_side: Optional[str], wing_length: Optional[float]) -> tuple[Optional[BenchPlacement], str]:
    """Deterministinen lauteen sijoitus: seinä (annettu tai ensimmäinen järjestyksessä e, w, n, s, jolla suora laude
    pysyy kiukaan suojaetäisyyden ulkopuolella), siiven puoli (annettu tai ensimmäinen vapaa: vasen, oikea) ja siiven
    pituus (annettu tai pisin, joka mahtuu huoneeseen ja suojaetäisyyden ulkopuolelle, 50 mm askelin).
    Palauttaa (sijoitus, syy) – sijoitus None, jos muoto ei mahdu."""
    T = dims.total
    walls = (wall,) if wall else WALL_ORDER
    reasons: list[str] = []
    for wl in walls:
        x, y, rot, L, side_len = _place(rr, wl, T)
        if L < 600 or T + 2 * M > side_len:
            reasons.append(f"laude ei mahdu seinälle {wl}")
            continue
        if not _clear(footprint_rects(x, y, rot, L, T, (), 0.0), zones):
            reasons.append(f"laude seinällä {wl} olisi kiukaan suojaetäisyyden sisällä")
            continue
        if shape not in ("l_shape", "u_shape"):
            return BenchPlacement(wl, x, y, rot, L, None, None), ""
        if shape == "u_shape" and L < 2 * T + 300:
            reasons.append(f"U-laude ei mahdu seinälle {wl}: seinä on liian lyhyt kahdelle siivelle")
            continue
        sides = (("left", "right"),) if shape == "u_shape" else \
            (((wing_side,),) if wing_side else (("left",), ("right",)))
        max_wl = side_len - 2 * M
        for ws in sides:
            cand = [wing_length] if wing_length else \
                [round(max_wl - k * 50.0, 1) for k in range(int((max_wl - T - 100) // 50) + 1)]
            for WL in cand:
                if WL is None or WL < T + 100 or WL > max_wl + 0.5:
                    continue
                if _clear(footprint_rects(x, y, rot, L, T, ws, WL), zones):
                    return BenchPlacement(wl, x, y, rot, L, ws[0] if shape == "l_shape" else None, WL), ""
        reasons.append(f"{'U' if shape == 'u_shape' else 'L'}-lauteen siipi ei mahdu (seinä {wl}) kiukaan "
                       "suojaetäisyyden tai huoneen mittojen vuoksi")
    return None, "; ".join(reasons[:2]) or "lauteelle ei löytynyt paikkaa"


def generic_bench_ref(lib: Library, shape: str) -> Optional[str]:
    """Kirjaston parametrinen ohjelaude (generic-<muoto>), jos sellainen on; muuten None (parametrinen)."""
    want = f"generic-{shape}"
    return want if any(x.id == want for x in components_of(lib).sauna_benches) else None

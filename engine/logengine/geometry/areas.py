"""Huoneiden ja terassien pinta-alat sekä terassin ALUSTAVA materiaalilista (vaihe 2).

Terassin materiaalimäärät ovat luonnosarvoja yleisistä oletuksista (TerraceParams, status simulated); ne eivät ole
Vaaran tai minkään valmistajan tietoja. Hinnoittelu: costs/calc.py (kategoria "terrace").
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..model import BuildingSpec, DataStatus, Point2, RoomResult, TerraceMaterial, TerraceResult
from .footprint import polygon_area, polygon_perimeter
from .rounding import r1


@dataclass(frozen=True)
class TerraceParams:
    """SIMULOIDUT luonnosoletukset terassin määrälaskentaan (vahvistettava toimittajalta/suunnittelijalta)."""
    decking_cover_width_mm: float = 120.0   # terassilaudan peittävä leveys raon kanssa
    joist_spacing_mm: float = 400.0         # kannattimien (joist) jako
    post_spacing_mm: float = 1800.0         # perustus-/tolppaväli kumpaankin suuntaan


DEFAULT_TERRACE_PARAMS = TerraceParams()


def _r3(x: float) -> float:
    v = round(float(x), 3)
    return 0.0 if v == 0 else v


def room_results(spec: BuildingSpec) -> list[RoomResult]:
    out: list[RoomResult] = []
    for f in spec.floors:
        for r in f.rooms:
            pts = [(p.x, p.y) for p in r.polygon]
            out.append(RoomResult(room_id=r.id, floor_id=f.id, name=r.name, function=r.function,
                                  area_m2=_r3(abs(polygon_area(pts)) / 1e6), perimeter_mm=r1(polygon_perimeter(pts))))
    return out


def terrace_results(spec: BuildingSpec, params: TerraceParams = DEFAULT_TERRACE_PARAMS) -> list[TerraceResult]:
    out: list[TerraceResult] = []
    for t in spec.terraces:
        pts = [(p.x, p.y) for p in t.polygon]
        area_mm2 = abs(polygon_area(pts))
        per = polygon_perimeter(pts)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        w, d = max(xs) - min(xs), max(ys) - min(ys)
        # Laudat pidemmän sivun suuntaan, kannattimet poikittain lyhyemmän sivun suuntaan (suorakaideoletus).
        along, across = (w, d) if w >= d else (d, w)
        joists = int(math.floor(along / params.joist_spacing_mm + 1e-9)) + 1 if along > 0 else 0
        posts = ((int(math.ceil(w / params.post_spacing_mm - 1e-9)) + 1) *
                 (int(math.ceil(d / params.post_spacing_mm - 1e-9)) + 1)) if w > 0 and d > 0 else 0
        sim = DataStatus.simulated
        mats = [
            TerraceMaterial(item="decking", description="Terassilauta (peittävä pinta-ala)", quantity=_r3(area_mm2 / 1e6),
                            unit="m2", status=sim, note="Terassin pinta-ala."),
            TerraceMaterial(item="decking_length", description="Terassilauta, juoksumetrit", unit="jm", status=sim,
                            quantity=_r3(area_mm2 / params.decking_cover_width_mm / 1000.0),
                            note=f"Peittävä leveys {params.decking_cover_width_mm:g} mm (simuloitu oletus); "
                                 "ei hukkaa."),
            TerraceMaterial(item="joists", description="Kannattimet (joist), juoksumetrit", unit="jm", status=sim,
                            quantity=_r3(joists * across / 1000.0),
                            note=f"{joists} kpl k{params.joist_spacing_mm:g} (simuloitu), suorakaideoletus "
                                 "ympäröivästä suorakaiteesta."),
            TerraceMaterial(item="posts", description="Perustukset / tolpat", unit="kpl", status=sim,
                            quantity=float(posts),
                            note=f"Ruudukko {params.post_spacing_mm:g} mm (simuloitu), ympäröivästä suorakaiteesta."),
            TerraceMaterial(item="edge_boards", description="Reunalauta, juoksumetrit", unit="jm", status=sim,
                            quantity=_r3(per / 1000.0), note="Terassin piiri."),
        ]
        out.append(TerraceResult(
            terrace_id=t.id, area_m2=_r3(area_mm2 / 1e6), perimeter_mm=r1(per), level_mm=r1(t.level_mm),
            bbox=[Point2(x=r1(min(xs)), y=r1(min(ys))), Point2(x=r1(max(xs)), y=r1(max(ys)))], materials=mats))
    return out

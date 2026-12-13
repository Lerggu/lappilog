"""Pintakäsittely ja katemateriaali (schema 1.3): kuullotteiden määrät, katteen määrä, render-värit ja tarkistukset.

Kutsutaan `validate.prepare`-funktion lopussa (kuten komponentit), joten `validate_spec` ja `generate_model` näkevät
samat issuet. Speksi ilman `finish`-kenttää ei tuota mitään (1.2-/1.1-tulos bitilleen ennallaan).

Määrät ovat LUONNOSARVOJA (status simulated):
- kuullote: litrat = käsiteltävä ala × käsittelykerrat (FinishRules.coats, simuloitu) / riittoisuus (tuotteen
  coverage_m2_per_l). Ulkopinta = ulkoseinien ulkopinnat (ulkoääriviivan piiri × seinän yläpinnan korko) + päätykolmiot
  ja pulpettipäädyt − aukot. Sisäpinta = ulkoseinien sisäpinnat + väliseinien molemmat puolet − aukot (ulkoseinän aukko
  kerran, väliseinän aukko kahdesti). Nurkkaulkonemat, hirsien pyöristykset/profiilimuodot, sisäkatto ja päätykolmioiden
  sisäpinnat eivät sisälly.
- kate: m² = lappeiden pinta-ala (RoofResult.area_m2) × (1 + hukka-% / 100), hukka-% simuloitu luonnosarvo.
Ks. docs/GEOMETRY_ENGINE.md "Pintakäsittely ja katemateriaali".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from .components import find_component, find_roofing_color
from .fittings import _Issues, _missing, _unverified
from .geometry.polygons import exterior_loop
from .model import (BuildingSpec, FinishProduct, FinishResult, FinishSurface, Issue, Library,
                    RoofResult, RoofType, RoofingProduct, RoofingResult, Severity)

if TYPE_CHECKING:  # pragma: no cover
    from .validate import FloorPrep


@dataclass(frozen=True)
class FinishRules:
    """LUONNOSARVOT (simulated). Eivät valmistajan ohjeita; tarkista tuotteen käyttöohjeesta."""
    coats: int = 2                  # kuullotteen käsittelykerrat (simuloitu oletus)
    roofing_waste_pct: float = 10.0  # katteen leikkaus- ja limityshukka % lappeiden alasta (simuloitu)


DEFAULT_FINISH_RULES = FinishRules()


def uses_finish(spec: BuildingSpec) -> bool:
    """Käyttääkö speksi schema 1.3:n pintakäsittely-/katemateriaalikenttiä."""
    f = spec.finish
    return f is not None and any(v is not None for v in (f.exterior_stain_ref, f.interior_stain_ref,
                                                         f.roof_material_ref, f.roof_color_code))


@dataclass
class FinishOutput:
    result: Optional[FinishResult] = None
    issues: list[Issue] = field(default_factory=list)


# ------------------------------------------------------------------ pinta-alat

def _edge_top(fp: "FloorPrep", a: tuple[float, float], b: tuple[float, float], walls) -> float:
    """Ääriviivan särmän (a→b) seinän yläpinnan korko: sama akseli, keskilinja t/2 päässä ja limittyy."""
    horiz = abs(a[1] - b[1]) < 1.0
    lo, hi = (min(a[0], b[0]), max(a[0], b[0])) if horiz else (min(a[1], b[1]), max(a[1], b[1]))
    line = a[1] if horiz else a[0]
    best: Optional[float] = None
    for g in walls:
        if g.axis != ("x" if horiz else "y"):
            continue
        c = g.wall.start.y if horiz else g.wall.start.x
        if abs(abs(c - line) - g.thickness / 2) > 1.0:
            continue
        s0, s1 = ((min(g.wall.start.x, g.wall.end.x), max(g.wall.start.x, g.wall.end.x)) if horiz else
                  (min(g.wall.start.y, g.wall.end.y), max(g.wall.start.y, g.wall.end.y)))
        if min(hi, s1 + g.thickness) - max(lo, s0 - g.thickness) > 1.0:
            t = fp.layouts[g.id].top_z
            best = t if best is None else max(best, t)
    if best is None:
        best = max(fp.layouts[g.id].top_z for g in walls)
    return best


def _loop_face_area(fp: "FloorPrep", poly: list[tuple[float, float]], walls) -> float:
    total = 0.0
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        L = abs(b[0] - a[0]) + abs(b[1] - a[1])
        total += L * _edge_top(fp, a, b, walls)
    return total


def _region_area(reg, tan_p: float, top: float, steps: int = 400) -> float:
    """Päätykolmion / pulpettipäädyn ala seinän yläpinnan yläpuolella (mm²), keskipistesummana (deterministinen)."""
    span = reg.s_right - reg.s_left
    if span <= 0:
        return 0.0
    if not reg.slope_left and not reg.slope_right and reg.z_cap is None:
        return 0.0
    ds = span / steps
    tot = 0.0
    for k in range(steps):
        s = reg.s_left + (k + 0.5) * ds
        h = math.inf
        if reg.slope_left:
            h = min(h, (s - reg.s_left) * tan_p)
        if reg.slope_right:
            h = min(h, (reg.s_right - s) * tan_p)
        if reg.z_cap is not None:
            h = min(h, reg.z_cap - top)
        tot += max(h, 0.0) * ds
    return tot


@dataclass
class _Areas:
    ext_gross: float = 0.0      # mm²
    ext_openings: float = 0.0
    int_gross: float = 0.0
    int_openings: float = 0.0
    notes: list[str] = field(default_factory=list)


def wall_areas(spec: BuildingSpec, floors: list["FloorPrep"], roof: Optional[RoofResult]) -> _Areas:
    """Seinäpinta-alat (mm²) kaikista kerroksista; päätykolmiot ensimmäisestä kerroksesta (katto lasketaan siitä)."""
    out = _Areas()
    for fi, fp in enumerate(floors):
        ext = [g for g in fp.geoms if g.is_exterior]
        by_id = {g.id: g for g in fp.geoms}
        if ext:
            loop = exterior_loop([((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y), g.thickness)
                                  for g in ext])
            if loop is not None:
                out.ext_gross += _loop_face_area(fp, loop[0], ext)
                out.int_gross += _loop_face_area(fp, loop[1], ext)
            else:
                # avoin kehä: keskilinjan pituus × korko (karkea)
                for g in ext:
                    a = g.length * fp.layouts[g.id].top_z
                    out.ext_gross += a
                    out.int_gross += a
                out.notes.append(f"Kerroksen {fp.floor.id} ulkoseinät eivät muodosta suljettua kehää; pinta-alat "
                                 "keskilinjoista (karkea).")
        if fi == 0 and roof is not None and roof.type != RoofType.flat and fp.roof_regions:
            tan_p = math.tan(math.radians(roof.pitch_deg))
            for wid in sorted(fp.roof_regions):
                g = by_id.get(wid)
                if g is None or not g.is_exterior:
                    continue
                top = fp.layouts[wid].top_z
                for reg in fp.roof_regions[wid]:
                    out.ext_gross += _region_area(reg, tan_p, top)
        for g in fp.geoms:
            if g.is_exterior:
                continue
            top = fp.layouts[g.id].top_z
            L = g.length
            for which, e in fp.topo.ends[g.id].items():
                if e.kind in ("t_stem", "corner") and e.other_id in by_id:
                    host = by_id[e.other_id]
                    L -= host.thickness / 2
                    if e.kind == "t_stem" and host.is_exterior:
                        # väliseinän pää katkaisee ulkoseinän sisäpinnan
                        out.int_gross -= g.thickness * min(top, fp.layouts[host.id].top_z)
            out.int_gross += 2 * max(L, 0.0) * top
        for wid, ops in fp.openings.items():
            g = by_id.get(wid)
            if g is None:
                continue
            for o in ops:
                a = o.width_mm * o.height_mm
                if g.is_exterior:
                    out.ext_openings += a
                    out.int_openings += a
                else:
                    out.int_openings += 2 * a
    return out


def _packs(liters: float, sizes: Optional[list[float]]) -> list[dict[str, float]]:
    """Pakkausehdotus: suurinta pakkausta, jäännökselle pienin riittävä pakkaus (deterministinen, luonnos)."""
    if not sizes or liters <= 0:
        return []
    ss = sorted(set(float(x) for x in sizes if x > 0), reverse=True)
    big = ss[0]
    n = int(liters // big)
    rest = liters - n * big
    counts: dict[float, int] = {}
    if n:
        counts[big] = n
    if rest > 1e-9:
        fit = [x for x in reversed(ss) if x >= rest - 1e-9]
        pick = fit[0] if fit else big
        counts[pick] = counts.get(pick, 0) + 1
    return [{"size_l": s, "count": float(c)} for s, c in sorted(counts.items(), key=lambda kv: -kv[0])]


# ------------------------------------------------------------------ julkinen

def _surface(side: str, item: FinishProduct, cat: str, gross: float, openings: float, rules: FinishRules,
             issues: _Issues) -> FinishSurface:
    area = max(gross - openings, 0.0) / 1e6
    cov = item.coverage_m2_per_l
    liters: Optional[float] = None
    lrange: Optional[list[float]] = None
    notes = [f"Käsittelykerrat {rules.coats} (simuloitu luonnosarvo); pinta-ala luonnos (ei nurkkaulkonemia, "
             "profiilimuotoja eikä sisäkattoa)."]
    if cov is None or cov <= 0:
        _missing(issues, item, ["coverage_m2_per_l"], "kuullotteen litramäärää ei lasketa")
    else:
        liters = round(area * rules.coats / cov, 2)
        rng = item.coverage_range_m2_per_l
        if rng and len(rng) == 2 and rng[1] > 0:
            lrange = [round(area * rules.coats / rng[1], 2), round(area * rules.coats / rng[0], 2)]
            basis = "höylätty pinta / hirsi" if item.coverage_basis == "planed_or_log" else "koko väli"
            notes.append(f"Riittoisuus {rng[0]:g}–{rng[1]:g} m²/l ({basis}); määrä laskettu alarajalla "
                         f"{rng[0]:g} m²/l (suurin litramäärä).")
    if item.coverage_m2_per_l is not None and liters is not None and not item.pack_sizes_l:
        _missing(issues, item, ["pack_sizes_l"], "pakkausehdotusta ei muodosteta")
    return FinishSurface(
        side=side, product_ref=item.id, product_category=item.category, color_code=item.color_code,
        color_name=item.color_name, hex=item.hex, hex_status=item.hex_status, area_m2=round(area, 2),
        gross_area_m2=round(gross / 1e6, 2), openings_area_m2=round(openings / 1e6, 2), coats=rules.coats,
        coverage_m2_per_l=cov, coverage_range_m2_per_l=item.coverage_range_m2_per_l, liters=liters,
        liters_range=lrange, packs=_packs(liters or 0.0, item.pack_sizes_l), notes=notes)


def compute_finish(spec: BuildingSpec, lib: Library, floors: list["FloorPrep"], roof: Optional[RoofResult],
                   rules: FinishRules = DEFAULT_FINISH_RULES) -> FinishOutput:
    out = FinishOutput()
    if not uses_finish(spec):
        return out
    f = spec.finish
    assert f is not None
    issues = _Issues()
    res = FinishResult(render_colors={"exterior_walls": None, "interior_walls": None, "roof": None})
    areas: Optional[_Areas] = None

    for side, ref, want_sub in (("exterior", f.exterior_stain_ref, "wall_stain"),
                                ("interior", f.interior_stain_ref, "interior_stain")):
        if ref is None:
            continue
        cat, item = find_component(lib, ref)
        label = "ulkoseinien" if side == "exterior" else "sisäseinien"
        if item is None:
            issues.add("COMPONENT_UNKNOWN", Severity.blocks_production,
                       f"{label.capitalize()} pintakäsittelyä {ref} ei löydy komponenttikirjastosta.", ref)
            continue
        if cat != "finishes" or not isinstance(item, FinishProduct):
            issues.add("FINISH_REF_INVALID", Severity.warning,
                       f"{label.capitalize()} pintakäsittelyn viite {ref} on kategoriassa {cat}, ei finishes; "
                       "ohitetaan.", ref)
            continue
        _unverified(issues, item)
        if (item.category or "").lower() != want_sub:
            issues.add("FINISH_USE_MISMATCH", Severity.info,
                       f"Tuote {item.id} on luokassa '{item.category}', mutta sitä käytetään {label} "
                       f"käsittelyyn (odotettiin {want_sub}).", item.id)
        if areas is None:
            areas = wall_areas(spec, floors, roof)
        gross, opens = ((areas.ext_gross, areas.ext_openings) if side == "exterior"
                        else (areas.int_gross, areas.int_openings))
        surf = _surface(side, item, cat, gross, opens, rules, issues)
        surf.notes += areas.notes
        res.surfaces.append(surf)
        res.render_colors["exterior_walls" if side == "exterior" else "interior_walls"] = item.hex
        if item.hex is None:
            issues.add("FINISH_COLOR_HEX_MISSING", Severity.info,
                       f"Sävyn {item.color_code or item.id} RGB-arvo (hex) puuttuu; 3D-näkymä käyttää oletusväriä.",
                       item.id)

    if f.roof_material_ref is not None:
        _roofing(spec, lib, f.roof_material_ref, f.roof_color_code, roof, rules, issues, res)
    elif f.roof_color_code is not None:
        issues.add("ROOF_COLOR_WITHOUT_MATERIAL", Severity.warning,
                   f"Katteen värikoodi {f.roof_color_code} on annettu ilman katemateriaalia; ohitetaan.", spec.id)

    if res.surfaces or res.roofing is not None:
        issues.add("FINISH_QUANTITY_SIMULATED", Severity.info,
                   f"Pintakäsittelyn ja katteen määrät ovat luonnosarvoja (käsittelykerrat {rules.coats}, katteen "
                   f"hukka {rules.roofing_waste_pct:g} % – simuloituja oletuksia); tarkista tuotteen ohjeesta.",
                   spec.id)
        out.result = res
    out.issues = issues.items
    return out


def _roofing(spec: BuildingSpec, lib: Library, ref: str, code: Optional[str], roof: Optional[RoofResult],
             rules: FinishRules, issues: _Issues, res: FinishResult) -> None:
    cat, item = find_component(lib, ref)
    if item is None:
        issues.add("COMPONENT_UNKNOWN", Severity.blocks_production,
                   f"Katemateriaalia {ref} ei löydy komponenttikirjastosta.", ref)
        return
    if cat != "roofing" or not isinstance(item, RoofingProduct):
        issues.add("FINISH_REF_INVALID", Severity.warning,
                   f"Katemateriaalin viite {ref} on kategoriassa {cat}, ei roofing; ohitetaan.", ref)
        return
    _unverified(issues, item)
    color = find_roofing_color(item, code)
    if code is not None and color is None:
        issues.add("ROOF_COLOR_UNKNOWN", Severity.warning,
                   f"Katteella {item.id} ei ole värikoodia {code}; väri ohitetaan.", item.id)
    elif code is None and item.colors:
        issues.add("ROOF_COLOR_NOT_SELECTED", Severity.info,
                   f"Katteen {item.id} väriä ei ole valittu ({len(item.colors)} vaihtoehtoa).", item.id)
    if color is not None and color.hex is None:
        issues.add("FINISH_COLOR_HEX_MISSING", Severity.info,
                   f"Katteen {item.id} värin {color.code} RGB-arvo (hex) puuttuu; 3D-näkymä käyttää oletusväriä.",
                   item.id)
    rr = RoofingResult(product_ref=item.id, type=item.type, color_code=color.code if color else None,
                       color_name=color.name if color else None, hex=color.hex if color else None,
                       hex_status=color.hex_status if color else None,
                       color_family=color.color_family if color else None, waste_pct=rules.roofing_waste_pct,
                       min_pitch_deg=item.min_pitch_deg, max_pitch_deg=item.max_pitch_deg)
    if roof is None:
        issues.add("ROOF_MATERIAL_NO_ROOF", Severity.warning,
                   f"Katemateriaali {item.id} on valittu, mutta kattoa ei muodostettu; katteen määrää ei lasketa.",
                   item.id)
    else:
        pitch = 0.0 if roof.type == RoofType.flat else float(roof.pitch_deg)
        rr.pitch_deg = pitch
        rr.roof_area_m2 = round(roof.area_m2, 2)
        rr.area_m2 = round(roof.area_m2 * (1 + rules.roofing_waste_pct / 100.0), 2)
        if item.weight_kg_m2 is not None and item.weight_kg_m2 > 0:
            rr.weight_kg = round(roof.area_m2 * item.weight_kg_m2, 1)
        lo, hi = item.min_pitch_deg, item.max_pitch_deg
        if lo is None:
            _missing(issues, item, ["min_pitch_deg"], "katon vähimmäiskaltevuutta ei voi tarkistaa")
        if hi is None:
            issues.add("ROOF_MAX_PITCH_UNKNOWN", Severity.info,
                       f"Katteen {item.id} suurinta sallittua kaltevuutta ei ole kirjastossa (lähde ei ilmoita); "
                       "yläraja tarkistettava valmistajalta jyrkillä katoilla.", item.id)
        if (lo is not None and pitch < lo - 1e-9) or (hi is not None and pitch > hi + 1e-9):
            rng = f"{format(lo, 'g') if lo is not None else '?'}–{format(hi, 'g') if hi is not None else '?'}°"
            issues.add("ROOF_PITCH_MATERIAL", Severity.warning,
                       f"Katon kaltevuus {pitch:g}° on katemateriaalin {item.id} sallitun alueen {rng} ulkopuolella "
                       "(tuotteen tiedot). Vaihda kate tai kaltevuus.", item.id)
    res.roofing = rr
    res.render_colors["roof"] = rr.hex


__all__ = ["FinishRules", "DEFAULT_FINISH_RULES", "uses_finish", "compute_finish", "wall_areas", "FinishOutput"]

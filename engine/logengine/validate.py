"""Speksin validointi ja generoinnin esikäsittely.

`validate_spec(spec, library)` palauttaa listan Issue-olioita. Sama esikäsittely (`prepare`) on
`generate_model`in pohja, joten validointi ja generointi eivät voi erota toisistaan.

Virhekäytäntö (ks. docs/GEOMETRY_ENGINE.md §Virheet):
- `error`-issue: virheellinen kohde (seinä, aukko, kerros) jätetään pois, muu malli generoidaan.
  `generate_model(..., strict=True)` nostaa sen sijaan `SpecValidationError`in.
- `blocks_production`: luonnostelu sallittu, tuotanto estetty.
- `production_blocked = True`, jos yksikin error- tai blocks_production-issue.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from .geometry import (Topology, WallGeom, WallLayout, analyze_topology, build_wall_geoms, compute_layouts,
                       drop_overlapping_walls,
                       fmt_mm)
from .geometry.polygons import exterior_loop
from .geometry.roof import GableRegion, RoofComputation, compute_roof
from .fittings import FittingsResult, compute_fittings
from .finishes import FinishOutput, compute_finish
from .structure import StructureOutput, compute_structure
from .loft import LoftOutput, compute_loft, uses_loft
from .logs.corners import CORNER_RULES
from .logs.params import DEFAULT_PARAMS, LogRuleParams
from .model import (BuildingSpec, DataStatus, Floor, Issue, Library, Opening, Severity)

EPS = 0.05  # mm, vertailutoleranssi


class SpecValidationError(ValueError):
    """Nostetaan strict-tilassa, jos speksissä on error-tason virheitä."""

    def __init__(self, issues: list[Issue]):
        self.issues = issues
        errs = [i for i in issues if i.severity == Severity.error]
        super().__init__("; ".join(f"{i.code}: {i.message}" for i in errs))


@dataclass
class FloorPrep:
    floor: Floor
    geoms: list[WallGeom]
    topo: Topology
    layouts: dict[str, WallLayout]
    openings: dict[str, list[Opening]] = field(default_factory=dict)   # kelvolliset aukot seinittäin
    roof_regions: dict[str, list[GableRegion]] = field(default_factory=dict)  # päätykolmio-/pulpettialueet
    roof_tan: Optional[float] = None    # tan(kattokaltevuus), kun päätyalueet on laskettu (schema 1.6 päätyaukot)


@dataclass
class Prepared:
    floors: list[FloorPrep]
    issues: list[Issue]
    roof: Optional[RoofComputation] = None
    fittings: Optional["FittingsResult"] = None   # schema 1.2: aukkotuotteet, vuorilaudat ja kalusteet
    finish: Optional["FinishOutput"] = None       # schema 1.3: pintakäsittely ja kate
    structure: Optional["StructureOutput"] = None  # schema 1.4: kantavat rakenteet
    loft: Optional["LoftOutput"] = None           # schema 1.6: parvi ja terassikatokset


def _issue(issues: list[Issue], code: str, sev: Severity, msg: str, entity: str | None = None) -> None:
    issues.append(Issue(code=code, severity=sev, message=msg, entity_id=entity))


def joint_regions(fp: FloorPrep, g: WallGeom) -> list[tuple[float, float, str]]:
    """Seinän akselin välit, jotka risteävä seinä varaa (nurkka, T-isäntä, T-varren pää)."""
    regs: list[tuple[float, float, str]] = []
    for n in fp.topo.notches[g.id]:
        regs.append((n.s_center - n.width / 2, n.s_center + n.width / 2, n.joint_id))
    by_id = {w.id: w for w in fp.geoms}
    for which, e in fp.topo.ends[g.id].items():
        if e.kind == "t_stem":
            half = by_id[e.other_id].thickness / 2
            regs.append((-half, half, e.joint_id) if which == "start" else (g.length - half, g.length + half, e.joint_id))
    return sorted(regs)


def _gable_fit(fp: FloorPrep, g, lo: float, hi: float, top: float) -> bool:
    """Schema 1.6: mahtuuko aukko [lo, hi] × (…, top] seinän päätykolmion / pulpettipäädyn kattolinjan alle niin, että
    aukon yläpuolelle jää vähintään yksi hirsikerta molemmissa reunoissa (luonnossääntö, R-10c)."""
    lay = fp.layouts[g.id]
    for reg in fp.roof_regions.get(g.id, []):
        if lo < reg.s_left - EPS or hi > reg.s_right + EPS:
            continue
        if reg.kind == "shed_raise":
            z_lo = z_hi = float(reg.z_cap if reg.z_cap is not None else lay.top_z)
        else:
            tan_p = fp.roof_tan or 0.0

            def zl(s: float) -> float:
                d = min((s - reg.s_left) if reg.slope_left else 1e12, (reg.s_right - s) if reg.slope_right else 1e12)
                return lay.top_z + max(d, 0.0) * tan_p
            z_lo, z_hi = zl(lo), zl(hi)
        if top + lay.course_height <= min(z_lo, z_hi) + EPS:
            return True
    return False


def _validate_openings(fp: FloorPrep, issues: list[Issue], params: LogRuleParams, seen_ids: set[str],
                       gable_openings: bool = False) -> None:
    by_id = {g.id: g for g in fp.geoms}
    declared = {w.id for w in fp.floor.walls}
    for o in fp.floor.openings:
        if o.id in seen_ids:
            _issue(issues, "DUPLICATE_ID", Severity.error, f"Aukon tunniste {o.id} esiintyy useammin kuin kerran.", o.id)
            continue
        seen_ids.add(o.id)
        g = by_id.get(o.wall_id)
        if g is None:
            if o.wall_id in declared:
                _issue(issues, "OPENING_ON_INVALID_WALL", Severity.warning,
                       f"Aukko {o.id} on virheellisellä seinällä {o.wall_id}, eikä sitä käsitellä.", o.id)
            else:
                _issue(issues, "OPENING_UNKNOWN_WALL", Severity.error,
                       f"Aukon {o.id} seinää {o.wall_id} ei ole kerroksessa {fp.floor.id}.", o.id)
            continue
        lay = fp.layouts[g.id]
        lo, hi = o.offset_mm, o.offset_mm + o.width_mm
        if lo < -EPS or hi > g.length + EPS:
            _issue(issues, "OPENING_OUTSIDE_WALL", Severity.error,
                   f"Aukko {o.id} ({fmt_mm(lo)}…{fmt_mm(hi)} mm) ulottuu seinän {g.id} ulkopuolelle "
                   f"(keskilinjan pituus {fmt_mm(g.length)} mm).", o.id)
            continue
        regs = joint_regions(fp, g)
        top0 = o.sill_mm + o.height_mm + params.opening_top_allowance_mm
        if gable_openings and g.is_exterior and top0 > lay.top_z + EPS:
            # schema 1.6: päätykolmion aukko – liitokset, joiden risteävä seinä jää aukon alareunan alapuolelle
            # (esim. väliseinä alakerrassa), eivät koske aukkoa
            jtop = {j.id: max((fp.layouts[w].top_z for w in j.wall_ids if w != g.id and w in fp.layouts),
                              default=lay.top_z) for j in fp.topo.joints}
            regs = [r for r in regs if jtop.get(r[2], lay.top_z) > o.sill_mm + EPS]
        hit = [r for r in regs if min(hi, r[1]) - max(lo, r[0]) > EPS]
        if hit:
            _issue(issues, "OPENING_AT_JOINT", Severity.error,
                   f"Aukko {o.id} osuu liitokseen {hit[0][2]} (risteävän seinän kohdalle).", o.id)
            continue
        top = o.sill_mm + o.height_mm + params.opening_top_allowance_mm
        in_gable = False
        if top > lay.top_z + EPS and gable_openings and g.is_exterior and _gable_fit(fp, g, lo, hi, top):
            in_gable = True     # schema 1.6: parven / yläkerran ikkuna päätykolmiossa
        if top > lay.top_z + EPS and not in_gable:
            _issue(issues, "OPENING_ABOVE_WALL_TOP", Severity.error,
                   f"Aukon {o.id} yläreuna {fmt_mm(top)} mm on seinän {g.id} yläpinnan {fmt_mm(lay.top_z)} mm "
                   "yläpuolella.", o.id)
            continue
        clash = None
        for p in fp.openings.get(g.id, []):
            dx = min(hi, p.offset_mm + p.width_mm) - max(lo, p.offset_mm)
            dz = min(o.sill_mm + o.height_mm, p.sill_mm + p.height_mm) - max(o.sill_mm, p.sill_mm)
            if dx > EPS and dz > EPS:
                clash = p
                break
        if clash is not None:
            _issue(issues, "OPENING_OVERLAP", Severity.error,
                   f"Aukko {o.id} on päällekkäin aukon {clash.id} kanssa seinällä {g.id}.", o.id)
            continue
        fp.openings.setdefault(g.id, []).append(o)
        # Varoitukset kelvolliselle aukolle
        for r in regs:
            gap = lo - r[1] if r[1] <= lo + EPS else r[0] - hi
            if -EPS <= gap < params.opening_min_edge_distance_mm - EPS:
                _issue(issues, "OPENING_NEAR_JOINT", Severity.warning,
                       f"Aukon {o.id} reuna on {fmt_mm(max(gap, 0))} mm liitoksesta {r[2]} (simuloitu vähimmäisetäisyys "
                       f"{fmt_mm(params.opening_min_edge_distance_mm)} mm).", o.id)
                break
        if in_gable:
            _issue(issues, "OPENING_IN_GABLE", Severity.info,
                   f"Aukko {o.id} on seinän {g.id} päätykolmiossa (yläreuna {fmt_mm(top)} mm > seinän yläpinta "
                   f"{fmt_mm(lay.top_z)} mm): päätyhirret katkaistaan aukon kohdalta; aukon yläpuolelle jää vähintään "
                   "yksi kerta (luonnossääntö R-10c, simuloitu).", o.id)
        elif not any(s.z_bottom >= top - EPS for s in lay.slots):
            _issue(issues, "OPENING_NO_LOG_ABOVE", Severity.warning,
                   f"Aukon {o.id} yläpuolelle ei jää yhtään ehjää hirsikertaa seinällä {g.id}.", o.id)


def prepare(spec: BuildingSpec, lib: Library, params: LogRuleParams = DEFAULT_PARAMS) -> Prepared:
    issues: list[Issue] = []
    if spec.manufacturer != lib.manufacturer:
        _issue(issues, "MANUFACTURER_MISMATCH", Severity.error,
               f"Speksin valmistaja '{spec.manufacturer}' ei vastaa kirjastoa '{lib.manufacturer}'.", spec.id)

    floors: list[FloorPrep] = []
    early_roof: Optional[RoofComputation] = None
    floor_ids: set[str] = set()
    opening_ids: set[str] = set()
    for f in spec.floors:
        if f.id in floor_ids:
            _issue(issues, "DUPLICATE_ID", Severity.error, f"Kerroksen tunniste {f.id} esiintyy useammin kuin kerran.", f.id)
            continue
        floor_ids.add(f.id)
        if f.level != 0:
            _issue(issues, "FLOOR_LEVEL_UNSUPPORTED", Severity.error,
                   f"Kerros {f.id} (taso {f.level}): MVP generoi vain tason 0 hirsiseinät.", f.id)
            continue
        geoms, wall_issues = build_wall_geoms(f, lib)
        issues += wall_issues
        geoms, overlap_issues = drop_overlapping_walls(geoms)
        issues += overlap_issues
        topo = analyze_topology(geoms)
        issues += topo.issues
        layouts, lay_issues = compute_layouts(geoms, topo, spec)
        issues += lay_issues
        fp = FloorPrep(f, geoms, topo, layouts)
        if not floors and geoms:
            # Katto lasketaan ensimmäisestä (tason 0) kerroksesta ennen aukkojen tarkistusta, jotta päätykolmion aukot
            # (schema 1.6) voidaan tarkistaa. Katon issuet lisätään samaan kohtaan kuin ennen (järjestys ennallaan).
            early_roof = compute_roof(spec, geoms, topo, layouts)
            fp.roof_regions = early_roof.regions
            fp.roof_tan = math.tan(math.radians(spec.roof.pitch_deg))
        _validate_openings(fp, issues, params, opening_ids, gable_openings=uses_loft(spec))
        floors.append(fp)

        by_id = {g.id: g for g in geoms}
        for g in geoms:
            for which in ("start", "end"):
                if topo.end(g.id, which).kind == "free":
                    _issue(issues, "FREE_WALL_END", Severity.info,
                           f"Seinän {g.id} {'alku' if which == 'start' else 'loppu'}pää ei liity toiseen seinään "
                           "(vapaa pää, suora päätykatkaisu).", g.id)
        for j in topo.joints:
            a, b = (by_id[w] for w in j.wall_ids)
            if abs(a.course_height - b.course_height) > EPS:
                code = {"t": "T_JOINT_COURSE_MISMATCH", "x": "X_JOINT_COURSE_MISMATCH"}.get(j.kind, "CORNER_COURSE_MISMATCH")
                _issue(issues, code, Severity.warning,
                       f"Liitoksessa {j.id} seinien {a.id} ({fmt_mm(a.course_height)} mm) ja {b.id} "
                       f"({fmt_mm(b.course_height)} mm) nousukorkeudet eroavat; kerrat lasketaan erikseen. "
                       "Todellinen sovitus vaatii valmistajan liitossäännön.", j.id)

        if any(j.kind == "x" for j in topo.joints):
            _issue(issues, "X_JOINT_PRELIMINARY", Severity.info,
                   "Väliseinien ristiliitos (X): molemmat seinät jatkuvat, salvos kummassakin; liitossääntö ja salvoksen "
                   "mitat ovat simuloituja (vahvistettava valmistajalta).", f.id)
        if any(e.inner for ends in topo.ends.values() for e in ends.values()):
            _issue(issues, "INNER_CORNER_NO_OVERHANG", Severity.info,
                   "Sisänurkissa (L/T/U-muodon sisäkulma) hirret päättyvät risteävän seinän sisäpintaan ilman "
                   "nurkkaulkonemaa, jotta päät eivät työnny huonetilaan (simuloitu sääntö R-04g).", f.id)

    all_geoms = [g for fp in floors for g in fp.geoms]
    if not all_geoms:
        _issue(issues, "NO_WALLS", Severity.warning, "Speksissä ei ole yhtään kelvollista hirsiseinää.", spec.id)
        # BUG-011: tyhjä malli ei ole "tuotanto sallittu" -tilassa.
        _issue(issues, "EMPTY_MODEL", Severity.blocks_production,
               "Mallissa ei ole hirsiä; tuotantoa, tilausluonnosta tai tarjousta ei voi muodostaa.", spec.id)

    # Profiilikohtaiset tiedot (kerran per käytetty profiili, tunnistejärjestyksessä)
    raw_ids = {r.id for r in lib.raw_materials}
    for prof in sorted({g.profile.id: g.profile for g in all_geoms}.values(), key=lambda p: p.id):
        ech = prof.effective_course_height
        if ech.status != DataStatus.verified:
            _issue(issues, "EFFECTIVE_HEIGHT_SIMULATED", Severity.blocks_production,
                   f"Profiilin {prof.id} tehollinen nousukorkeus {fmt_mm(ech.value)} mm on tilassa '{ech.status.value}', "
                   "ei valmistajan vahvistama. Tuotanto estetty.", prof.id)
        if prof.status != DataStatus.verified:
            _issue(issues, "PROFILE_DATA_UNVERIFIED", Severity.blocks_production,
                   f"Profiilin {prof.id} mitat ovat tilassa '{prof.status.value}' (vahvistettava valmistajalta).", prof.id)
        if prof.density_kg_m3.value is None:
            _issue(issues, "DENSITY_MISSING", Severity.warning,
                   f"Profiilin {prof.id} tiheys puuttuu; hirsien painoa ei lasketa.", prof.id)
        if prof.raw_material_id not in raw_ids:
            _issue(issues, "RAW_MATERIAL_UNKNOWN", Severity.warning,
                   f"Profiilin {prof.id} aihiota {prof.raw_material_id} ei löydy; jatkoksia ei voi määrittää.", prof.id)

    if all_geoms:
        _issue(issues, "LOG_RULES_SIMULATED", Severity.blocks_production,
               "Hirsisäännöt (nurkkasalvokset, T-liitoksen syvyys, jatkosten porrastus, aukkojen liikevara, "
               "päätykolmion kattolinja) ovat simuloituja; vahvistettava valmistajalta (docs/LOG_RULES.md).", spec.id)
        crule = CORNER_RULES[spec.corner_type]
        if crule.preliminary:
            _issue(issues, "CORNER_RULES_PRELIMINARY", Severity.info,
                   f"Nurkkatyypin '{spec.corner_type.value}' liitossääntö on alustava yksinkertaistus "
                   "(hirsi päättyy risteävän seinän ulkopintaan).", spec.id)
        if crule.unverified_new_type:
            _issue(issues, "CORNER_JOINT_UNVERIFIED", Severity.blocks_production,
                   f"Nurkkatyyppi {crule.name_fi} ('{spec.corner_type.value}'): Vaara ei ole vahvistanut, että "
                   "liitos voidaan työstää VAARA Stabil -hirteen; salvoksen mitat puuttuvat (simuloitu, OQ-V-009).",
                   spec.id)
        if crule.courses_level_note:
            _issue(issues, "CORNER_COURSE_LEVEL_SIMPLIFIED", Severity.info,
                   f"Lähteiden (RT 103762) mukaan nurkkatyypissä {crule.name_fi} hirsikerrat ovat tyypillisesti samassa tasossa; "
                   "luonnosmoottori käyttää puolen kerran lomitusta kaikille nurkkatyypeille (yksinkertaistus).", spec.id)
    # Katto (vaihe 2): lasketaan ensimmäisestä (tason 0) kerroksesta.
    roof_comp: Optional[RoofComputation] = None
    if floors and floors[0].geoms:
        fp0 = floors[0]
        roof_comp = early_roof
        fp0.roof_regions = roof_comp.regions
        issues += roof_comp.issues
    ext0 = [g for g in floors[0].geoms if g.is_exterior] if floors else []
    if ext0:
        # BUG-017: avoin tai muu kuin yksi suljettu ulkokehä näkyy issuena (ei vain työkalun viestissä).
        loop = exterior_loop([((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y), g.thickness)
                              for g in ext0])
        if loop is None and spec.roof.wings and any(b.purpose == "open_space" for b in spec.beams):
            # Tarkoituksella avoin sivu (esim. katos): katto siipien mukaan, avoin sivu palkilla (open_space).
            _issue(issues, "OPEN_SIDES_BY_DESIGN", Severity.info,
                   "Ulkokehä on tarkoituksella avoin (katos tms.): katto lasketaan katon siipien mukaan ja avoin sivu "
                   "on tuettu palkilla (purpose open_space). Huoneiden ja terassien sijaintia ei tarkisteta; "
                   "jäykistys ja tuenta vaativat rakennesuunnittelijan mitoituksen.", spec.id)
        elif loop is None:
            _issue(issues, "EXTERIOR_PERIMETER_OPEN", Severity.warning,
                   "Ulkoseinät eivät muodosta yhtä suljettua akselinsuuntaista kehää (esim. ulkoseinä poistettu); "
                   "huoneiden, väliseinien ja terassien sijaintia rakennukseen nähden ei tarkisteta.", spec.id)
        if roof_comp is None or roof_comp.result is None:
            # BUG-017: katon puuttuminen ei saa pudottaa hintaa hiljaa.
            _issue(issues, "ROOF_NOT_GENERATED", Severity.warning,
                   f"Kattoa ({spec.roof.type.value}) ei muodostettu ulkoseinien perusteella (ks. muut katon "
                   "varoitukset); katon pinta-ala ja kustannukset puuttuvat laskelmista.", spec.id)

    # Komponentit (schema 1.2): vain jos speksi käyttää niitä (muuten ei issueita eikä tuloksia).
    fit = compute_fittings(spec, lib, floors, roof_comp.result if roof_comp is not None else None)
    issues += fit.issues
    # Pintakäsittely ja kate (schema 1.3): vain jos speksi käyttää finish-kenttää.
    fin = compute_finish(spec, lib, floors, roof_comp.result if roof_comp is not None else None)
    issues += fin.issues
    # Kantavat rakenteet (schema 1.4): vain jos speksi käyttää roof.structure-, columns- tai beams-kenttiä.
    # Parvi / 1,5-kerros ja terassikatokset (schema 1.6): tulos + kantavat osat rakenteisiin (compute_structure).
    lft = compute_loft(spec, lib, floors, roof_comp)
    issues += lft.issues
    stc = compute_structure(spec, lib, floors, roof_comp, lft)
    issues += stc.issues
    return Prepared(floors, issues, roof_comp, fit, fin, stc, lft)


def validate_spec(spec: BuildingSpec, library: Library) -> list[Issue]:
    return prepare(spec, library).issues


def has_blocking(issues: list[Issue]) -> bool:
    return any(i.severity in (Severity.error, Severity.blocks_production) for i in issues)

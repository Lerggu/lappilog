"""Komponenttien geometria ja tarkistukset (schema 1.2): aukkojen tuotteet, karmit ja vuorilaudat sekä kaluste
(savupiippu, kiuas, laude).

Kutsutaan `validate.prepare`-funktion lopussa, joten `validate_spec` ja `generate_model` näkevät samat issuet.
Kaikki tarkistukset ovat issueita (luonnostelu ei esty); virheellinen kaluste (tuntematon tuote, väärä
tuotekategoria, toistuva id) jätetään pois mallista (error). Speksi ilman komponentteja ei tuota mitään
(1.1-tulos bitilleen ennallaan).

Säännöt (`ComponentRules`) ovat luonnosarvoja: EIVÄT viranomaisvaatimuksia eivätkä valmistajan vahvistamia tietoja.
Tuotekohtaiset suojaetäisyydet ja tilavuusrajat luetaan komponenttikirjastosta; puuttuva arvo → COMPONENT_DATA_MISSING
(blocks_production), ei oletusarvoa. Ks. docs/GEOMETRY_ENGINE.md "Komponentit".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from .components import FIXTURE_CATEGORY, OPENING_CATEGORY, components_of, find_component, is_guideline, is_verified
from .geometry.footprint import polygon_area
from .geometry.polygons import exterior_loop, inside_tol, point_in_polygon, polygon_within
from .geometry.rounding import fmt_mm, r1
from .model import (Box3, BuildingSpec, ChimneyProduct, ComponentBase, DataStatus, DoorProduct, Fixture,
                    FixtureKind, FixturePart, FixtureResult, Issue, Library, Opening, OpeningDetailResult,
                    OpeningKind, OpeningTrimResult, Point2, Point3, RoofResult, Room, SaunaBenchProduct,
                    SaunaHeaterProduct, Severity, TrimPiece, TrimProduct, WindowProduct)

if TYPE_CHECKING:  # pragma: no cover
    from .validate import FloorPrep

EPS = 0.05
Rect = tuple[float, float, float, float]   # x0, y0, x1, y1


@dataclass(frozen=True)
class ComponentRules:
    """LUONNOSSÄÄNNÖT (status simulated/preliminary). Vahvistettava tuotteen asennusohjeesta ja voimassa olevista
    määräyksistä; moottori ei väitä määräystenmukaisuutta."""
    # Kiukaan mitoitustilavuus: hirsiseinäisen saunan tilavuus kerrotaan tällä (preliminary: kiuasvalmistajien
    # asennusohjeiden yleinen ohje, esim. Harvia; tarkista tuotekohtaisesti).
    log_wall_volume_factor: float = 1.5
    # Eristämätön lasipinta (ikkuna, lasiovi) lisää mitoitustilavuutta m³ / m² (preliminary, sama lähde).
    glass_m3_per_m2: float = 1.2
    # Savupiipun yläpää vähintään chimney_above_ridge_mm harjan (katon puuttuessa seinien yläpinnan) yläpuolella
    # + chimney_per_slope_m_mm jokaista lappeen metriä kohden piipun ja harjan välillä. Komponenttikirjaston
    # piipputuotteiden height_rules-lähteissä esiintyvä "0,8 m + 0,1 m/lapemetri"; moottorissa SIMULOITU
    # luonnossääntö, ei viranomaisväite.
    chimney_above_ridge_mm: float = 800.0
    chimney_per_slope_m_mm: float = 100.0
    # Puukiukaan ja savupiipun keskipisteiden suurin luonnosetäisyys ilman varoitusta (simuloitu).
    heater_chimney_max_distance_mm: float = 1500.0
    # Laude: parametriset luonnosoletukset (simuloitu; yleisiä mitoituksia, ei valmistajatietoa).
    bench_length_mm: float = 1800.0
    bench_top_depth_mm: float = 600.0
    bench_lower_depth_mm: float = 400.0
    bench_tiers: int = 2
    bench_top_height_mm: float = 1000.0
    bench_step_rise_mm: float = 400.0
    bench_platform_thickness_mm: float = 45.0   # vain 3D-esitykseen
    # Lauteen muodot (L, U, porraslaude): luonnosoletukset (simuloitu, ei valmistajatietoa eikä mitoitusohje).
    bench_wing_length_mm: float = 1500.0        # L/U-lauteen siiven pituus takaseinästä mitattuna, jos ei annettu
    bench_footstep_depth_mm: float = 300.0      # porraslauteen askelman syvyys
    bench_footstep_rise_mm: float = 300.0       # askelman nousu alimmasta tasosta, jos tuotteella ei ole tietoa
    bench_window_sill_above_top_mm: float = 200.0   # laudeikkunan alareuna ylimmän lauteen yläpuolella (luonnos)
    room_tol_mm: float = 10.0                   # laude / kaluste huoneen sisällä tällä toleranssilla
    size_tol_mm: float = 1.0                    # aukon ja tuotteen mittaero ilman varoitusta


DEFAULT_RULES = ComponentRules()

BENCH_PARAMS = ("length_mm", "depth_mm", "tiers", "top_bench_height_mm", "step_rise_mm", "lower_depth_mm",
                "ceiling_height_mm", "shape", "wing_length_mm", "wing_side", "step_depth_mm")
# Lauteen muodot (params.shape). Oletus tuotteen tyypistä (sauna_benches.json type), muuten suora.
BENCH_SHAPES = ("straight", "l_shape", "u_shape", "stepped")
BENCH_STR_PARAMS = {"shape": BENCH_SHAPES, "wing_side": ("left", "right")}
FIXTURE_PARAMS: dict[FixtureKind, tuple[str, ...]] = {
    FixtureKind.chimney: ("height_mm",),
    FixtureKind.sauna_heater: ("ceiling_height_mm",),
    FixtureKind.sauna_bench: BENCH_PARAMS,
}
_SIDE_FI = {"front": "etupuoli", "back": "takapuoli", "left": "vasen sivu", "right": "oikea sivu",
            "ceiling": "katto"}


def uses_components(spec: BuildingSpec) -> bool:
    """Käyttääkö speksi schema 1.2:n komponenttiominaisuuksia (vaikuttaa spec_hashiin ja schema_versioon)."""
    for f in spec.floors:
        if f.fixtures:
            return True
        for o in f.openings:
            if o.product_ref or o.trim_exterior_ref or o.trim_interior_ref:
                return True
    return False


@dataclass
class FittingsResult:
    fixtures: list[FixtureResult] = field(default_factory=list)
    opening_details: list[OpeningDetailResult] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


class _Issues:
    def __init__(self) -> None:
        self.items: list[Issue] = []
        self._seen: set[tuple] = set()

    def add(self, code: str, sev: Severity, msg: str, entity: Optional[str] = None) -> None:
        k = (code, sev.value, msg, entity)
        if k not in self._seen:
            self._seen.add(k)
            self.items.append(Issue(code=code, severity=sev, message=msg, entity_id=entity))


# ------------------------------------------------------------------ geometriapurit

def _rot(dx: float, dy: float, deg: int) -> tuple[float, float]:
    return {0: (dx, dy), 90: (-dy, dx), 180: (-dx, -dy), 270: (dy, -dx)}[deg % 360]


def _local_rect_to_world(cx: float, cy: float, deg: int, lx0: float, ly0: float, lx1: float, ly1: float) -> Rect:
    pts = [_rot(x, y, deg) for x, y in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1))]
    xs, ys = [cx + p[0] for p in pts], [cy + p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _box(r: Rect, z0: float, z1: float) -> Box3:
    return Box3(min=Point3(x=r1(r[0]), y=r1(r[1]), z=r1(z0)), max=Point3(x=r1(r[2]), y=r1(r[3]), z=r1(z1)))


def _rect_poly(r: Rect) -> list[Point2]:
    return [Point2(x=r1(r[0]), y=r1(r[1])), Point2(x=r1(r[2]), y=r1(r[1])), Point2(x=r1(r[2]), y=r1(r[3])),
            Point2(x=r1(r[0]), y=r1(r[3]))]


def _overlap(a: Rect, b: Rect) -> float:
    """Pienempi limitys (mm) x- ja y-suunnassa; > 0 = suorakaiteet leikkaavat."""
    return min(min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]))


def _expand(r: Rect, e: dict[str, float]) -> Rect:
    return (r[0] - e.get("-x", 0.0), r[1] - e.get("-y", 0.0), r[2] + e.get("+x", 0.0), r[3] + e.get("+y", 0.0))


def _wall_rects(fp: "FloorPrep") -> list[tuple[str, Rect]]:
    """Seinien hirsirungot pohjassa (keskilinja ± t/2, päät jatkettu t/2 nurkkien kattamiseksi)."""
    out = []
    for g in fp.geoms:
        h = g.thickness / 2
        sx, sy, ex, ey = g.wall.start.x, g.wall.start.y, g.wall.end.x, g.wall.end.y
        if g.axis == "x":
            out.append((g.id, (min(sx, ex) - h, sy - h, max(sx, ex) + h, sy + h)))
        else:
            out.append((g.id, (sx - h, min(sy, ey) - h, sx + h, max(sy, ey) + h)))
    return out


def _gaps(r: Rect, walls: list[tuple[str, Rect]]) -> tuple[dict[str, tuple[float, str]], list[str]]:
    """Vapaa etäisyys suorakaiteen sivuilta lähimpään seinäpintaan suunnittain (+x, -x, +y, -y) ja leikkaavat seinät."""
    gaps: dict[str, tuple[float, str]] = {}
    hits: list[str] = []

    def put(d: str, v: float, wid: str) -> None:
        if d not in gaps or v < gaps[d][0] - 1e-9:
            gaps[d] = (v, wid)

    for wid, w in walls:
        ox = min(r[2], w[2]) - max(r[0], w[0])
        oy = min(r[3], w[3]) - max(r[1], w[1])
        if ox > EPS and oy > EPS:
            hits.append(wid)
            continue
        if oy > EPS:
            if w[0] >= r[2] - EPS:
                put("+x", w[0] - r[2], wid)
            elif w[2] <= r[0] + EPS:
                put("-x", r[0] - w[2], wid)
        if ox > EPS:
            if w[1] >= r[3] - EPS:
                put("+y", w[1] - r[3], wid)
            elif w[3] <= r[1] + EPS:
                put("-y", r[1] - w[3], wid)
    return gaps, hits


def _world_dir(side: str, deg: int) -> str:
    v = {"front": (0, -1), "back": (0, 1), "left": (-1, 0), "right": (1, 0)}[side]
    x, y = _rot(v[0], v[1], deg)
    return ("+x" if x > 0 else "-x") if x != 0 else ("+y" if y > 0 else "-y")


def _roof_z_at(roof: Optional[RoofResult], x: float, y: float) -> Optional[float]:
    if roof is None:
        return None
    best: Optional[float] = None
    for pl in roof.planes:
        poly = [(p.x, p.y) for p in pl.polygon]
        if len(poly) < 3 or not inside_tol((x, y), poly, 0.5):
            continue
        pts = pl.polygon
        a = pts[0]
        n = None
        for i in range(1, len(pts) - 1):
            b, c = pts[i], pts[i + 1]
            ux, uy, uz = b.x - a.x, b.y - a.y, b.z - a.z
            vx, vy, vz = c.x - a.x, c.y - a.y, c.z - a.z
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            if abs(nz) > 1e-9:
                n = (nx, ny, nz)
                break
        if n is None:
            continue
        z = a.z - (n[0] * (x - a.x) + n[1] * (y - a.y)) / n[2]
        best = z if best is None else max(best, z)
    return best


def _param(fx: Fixture, key: str, issues: _Issues) -> Optional[float]:
    if key not in fx.params:
        return None
    v = fx.params[key]
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v > 0 and math.isfinite(v):
        return float(v)
    issues.add("FIXTURE_PARAM_INVALID", Severity.warning,
               f"Kalusteen {fx.id} parametri {key} = {v!r} ei ole positiivinen luku; parametri ohitetaan.", fx.id)
    return None


def _missing(issues: _Issues, item: ComponentBase, fields: list[str], what: str) -> None:
    if fields:
        # BUG-031: status (verified/verified_from_source) vahvistaa vain kirjatut arvot, ei puuttuvia kenttiä
        note = (f" Huom: tuotteen status '{item.status}' ei kata puuttuvia kenttiä (vain kirjatut arvot on vahvistettu "
                "lähteestä).") if is_verified(item) else ""
        issues.add("COMPONENT_DATA_MISSING", Severity.blocks_production,
                   f"Tuotteelta {item.id} puuttuu {', '.join(fields)} (null); {what}. Tieto hankittava "
                   f"valmistajalta (OPEN_QUESTIONS.md). Tuotanto estetty.{note}", item.id)


def _unverified(issues: _Issues, item: ComponentBase) -> None:
    """Statussanasto: verified / verified_from_source = vahvistettu (ei issueta); guideline = yleinen mitoitusohje
    (COMPONENT_DATA_GUIDELINE, info); muut (unverified, missing, tuntematon) = COMPONENT_DATA_UNVERIFIED (info)."""
    if is_verified(item):
        return
    name = f"{item.id} ({item.manufacturer or '?'} {item.model or ''}".rstrip() + ")"
    if is_guideline(item):
        issues.add("COMPONENT_DATA_GUIDELINE", Severity.info,
                   f"Tuotteen {name} tiedot ovat yleisiä mitoitusohjeita (status 'guideline'), eivät tuotekohtaisia "
                   "valmistajatietoja; mitat tarkistettava toteutettavasta tuotteesta.", item.id)
        return
    issues.add("COMPONENT_DATA_UNVERIFIED", Severity.info,
               f"Tuotteen {name} tiedot ovat tilassa '{item.status or 'missing'}' (ei lähteestä vahvistettu "
               "'verified'/'verified_from_source'-taso).", item.id)


# ------------------------------------------------------------------ aukot: tuote, karmi, vuorilaudat

def _exterior_side_sign(fp: "FloorPrep", g, s_mid: float, outer: Optional[list[tuple[float, float]]],
                        centroid: Optional[tuple[float, float]]) -> float:
    """+1, jos seinän vasen puoli (normaali (-uy, ux)) on ulkona, muuten -1."""
    nx, ny = -g.uy, g.ux
    px, py = g.point_at(s_mid)
    if outer is not None:
        q = (px + nx * (g.thickness / 2 + 10), py + ny * (g.thickness / 2 + 10))
        return -1.0 if point_in_polygon(q, outer) else 1.0
    if centroid is not None:
        return 1.0 if nx * (px - centroid[0]) + ny * (py - centroid[1]) > 0 else -1.0
    return 1.0


def _wall_box(g, s0: float, s1: float, p0: float, p1: float, z0: float, z1: float) -> Box3:
    nx, ny = -g.uy, g.ux
    xs, ys = [], []
    for s in (s0, s1):
        for p in (p0, p1):
            x, y = g.point_at(s)
            xs.append(x + nx * p)
            ys.append(y + ny * p)
    return _box((min(xs), min(ys), max(xs), max(ys)), z0, z1)


def _opening_details(spec: BuildingSpec, lib: Library, fp: "FloorPrep", rules: ComponentRules,
                     issues: _Issues) -> list[OpeningDetailResult]:
    valid = {o.id for ops in fp.openings.values() for o in ops}
    by_id = {g.id: g for g in fp.geoms}
    ext = [g for g in fp.geoms if g.is_exterior]
    loop = exterior_loop([((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y), g.thickness)
                          for g in ext]) if ext else None
    outer = loop[0] if loop else None
    centroid = None
    if ext:
        pts = [p for g in ext for p in ((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y))]
        centroid = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    out: list[OpeningDetailResult] = []
    trim_spans: dict[tuple[str, float], list[tuple[str, float, float, float, float]]] = {}
    for o in fp.floor.openings:
        if not (o.product_ref or o.trim_exterior_ref or o.trim_interior_ref) or o.id not in valid:
            continue
        g = by_id[o.wall_id]
        lay = fp.layouts[g.id]
        lo, hi = o.offset_mm, o.offset_mm + o.width_mm
        z0, z1 = o.sill_mm, o.sill_mm + o.height_mm
        det = OpeningDetailResult(opening_id=o.id, floor_id=fp.floor.id, wall_id=g.id, kind=o.kind,
                                  product_ref=o.product_ref)
        # tuote ja karmi
        if o.product_ref:
            cat, item = find_component(lib, o.product_ref)
            if item is None:
                issues.add("COMPONENT_UNKNOWN", Severity.blocks_production,
                           f"Aukon {o.id} tuotetta {o.product_ref} ei löydy komponenttikirjastosta.", o.id)
            else:
                det.product_category = cat
                _unverified(issues, item)
                want = OPENING_CATEGORY[o.kind.value]
                if cat != want:
                    issues.add("OPENING_PRODUCT_KIND_MISMATCH", Severity.warning,
                               f"Aukko {o.id} on {'ikkuna' if o.kind == OpeningKind.window else 'ovi'}, mutta tuote "
                               f"{item.id} on kategoriassa {cat}.", o.id)
                if isinstance(item, (WindowProduct, DoorProduct)):
                    _check_size(o, item, rules, issues)
                    if item.frame_depth_mm is not None and item.frame_depth_mm > 0:
                        det.frame_depth_mm = r1(item.frame_depth_mm)
                        det.frame_depth_status = DataStatus.preliminary if not is_verified(item) \
                            else DataStatus.verified
                    else:
                        _missing(issues, item, ["frame_depth_mm"], "karmi piirretään seinän paksuisena")
                        det.frame_depth_mm = r1(g.thickness)
                        det.frame_depth_status = DataStatus.simulated
                    d = det.frame_depth_mm
                    det.frame = _wall_box(g, lo, hi, -d / 2, d / 2, z0, z1)
        # vuorilaudat
        sign_ext = _exterior_side_sign(fp, g, (lo + hi) / 2, outer, centroid)
        faces: list[tuple[str, str, float]] = []
        if g.is_exterior:
            if o.trim_exterior_ref:
                faces.append(("exterior", o.trim_exterior_ref, sign_ext))
            if o.trim_interior_ref:
                faces.append(("interior", o.trim_interior_ref, -sign_ext))
        else:
            if o.trim_exterior_ref:
                issues.add("TRIM_EXTERIOR_ON_INTERIOR_WALL", Severity.info,
                           f"Aukko {o.id} on väliseinällä {g.id}: ulkovuorilautaa ei käytetä; väliseinän molemmat "
                           "puolet saavat sisävuorilaudan (trim_interior_ref).", o.id)
            if o.trim_interior_ref:
                faces.append(("interior", o.trim_interior_ref, 1.0))
                faces.append(("interior", o.trim_interior_ref, -1.0))
        for side, ref, sign in faces:
            tr = _trim(o, g, lay.top_z, side, ref, sign, lib, rules, issues, trim_spans, lo, hi, z0, z1)
            if tr is not None:
                det.trims.append(tr)
        out.append(det)
    return out


def _check_size(o: Opening, item: WindowProduct | DoorProduct, rules: ComponentRules, issues: _Issues) -> None:
    tol = rules.size_tol_mm
    if item.width_mm is not None or item.height_mm is not None:
        bad = []
        if item.width_mm is not None and abs(item.width_mm - o.width_mm) > tol:
            bad.append(f"leveys {fmt_mm(o.width_mm)} ≠ {fmt_mm(item.width_mm)}")
        if item.height_mm is not None and abs(item.height_mm - o.height_mm) > tol:
            bad.append(f"korkeus {fmt_mm(o.height_mm)} ≠ {fmt_mm(item.height_mm)}")
        if bad:
            issues.add("OPENING_PRODUCT_SIZE_MISMATCH", Severity.warning,
                       f"Aukon {o.id} koko ei vastaa tuotetta {item.id}: {', '.join(bad)} mm. Mitoita aukko tuotteen "
                       "mukaan (set_opening_product resize: true).", o.id)
        if item.width_mm is None or item.height_mm is None:
            _missing(issues, item, [k for k in ("width_mm", "height_mm") if getattr(item, k) is None],
                     "aukon kokoa ei voi tarkistaa kokonaan")
        return
    sr = item.size_range
    if sr is None or all(v is None for v in (sr.min_w, sr.max_w, sr.min_h, sr.max_h)):
        _missing(issues, item, ["width_mm/height_mm tai size_range"], "aukon kokoa ei voi tarkistaa")
        return
    bad = []
    if (sr.min_w is not None and o.width_mm < sr.min_w - tol) or (sr.max_w is not None and o.width_mm > sr.max_w + tol):
        bad.append(f"leveys {fmt_mm(o.width_mm)} (sallittu {fmt_mm(sr.min_w) if sr.min_w is not None else '?'}"
                   f"…{fmt_mm(sr.max_w) if sr.max_w is not None else '?'})")
    if (sr.min_h is not None and o.height_mm < sr.min_h - tol) or (sr.max_h is not None and o.height_mm > sr.max_h + tol):
        bad.append(f"korkeus {fmt_mm(o.height_mm)} (sallittu {fmt_mm(sr.min_h) if sr.min_h is not None else '?'}"
                   f"…{fmt_mm(sr.max_h) if sr.max_h is not None else '?'})")
    if bad:
        issues.add("OPENING_PRODUCT_SIZE_MISMATCH", Severity.warning,
                   f"Aukon {o.id} koko on tuotteen {item.id} mittasarjan ulkopuolella: {', '.join(bad)} mm.", o.id)


def _trim(o: Opening, g, wall_top: float, side: str, ref: str, sign: float, lib: Library, rules: ComponentRules,
          issues: _Issues, spans: dict, lo: float, hi: float, z0: float, z1: float) -> Optional[OpeningTrimResult]:
    cat, item = find_component(lib, ref)
    if item is None:
        issues.add("COMPONENT_UNKNOWN", Severity.blocks_production,
                   f"Aukon {o.id} vuorilautaa {ref} ei löydy komponenttikirjastosta.", o.id)
        return None
    if not isinstance(item, TrimProduct):
        issues.add("TRIM_REF_INVALID", Severity.warning,
                   f"Aukon {o.id} vuorilautaviite {ref} on kategoriassa {cat}, ei trims.", o.id)
        return None
    _unverified(issues, item)
    use = (item.use or "").lower()
    if use in ("exterior", "interior") and use != side:
        issues.add("TRIM_USE_MISMATCH", Severity.info,
                   f"Vuorilauta {item.id} on tarkoitettu käyttöön '{use}', mutta aukolla {o.id} se on "
                   f"{'ulko' if side == 'exterior' else 'sisä'}puolella.", o.id)
    nx, ny = -g.uy * sign, g.ux * sign
    res = OpeningTrimResult(side=side, trim_ref=item.id, face_normal=Point2(x=r1(nx), y=r1(ny)),
                            width_mm=item.width_mm, thickness_mm=item.thickness_mm,
                            status=DataStatus.simulated)
    if item.width_mm is None or item.width_mm <= 0:
        _missing(issues, item, ["width_mm"], "vuorilaudan geometriaa ja metrimäärää ei muodosteta")
        return res
    w = float(item.width_mm)
    th = float(item.thickness_mm) if item.thickness_mm and item.thickness_mm > 0 else 0.0
    if th == 0.0:
        _missing(issues, item, ["thickness_mm"], "vuorilauta piirretään nollapaksuisena")
    t2 = g.thickness / 2
    p0, p1 = (t2, t2 + th) if sign > 0 else (-t2 - th, -t2)
    face_key = "L" if sign > 0 else "R"
    tag = ("TE" if side == "exterior" else "TI") + ("" if g.is_exterior else face_key)
    pieces = [("head", lo - w, hi + w, z1, z1 + w)]
    if o.kind == OpeningKind.window:
        pieces.append(("sill", lo - w, hi + w, z0 - w, z0))
    pieces += [("left", lo - w, lo, z0, z1), ("right", hi, hi + w, z0, z1)]
    total = 0.0
    for pos, s0, s1, a, b in pieces:
        length = (s1 - s0) if pos in ("head", "sill") else (b - a)
        total += length
        res.pieces.append(TrimPiece(id=f"{o.id}-{tag}-{pos.upper()}", position=pos, length_mm=r1(length),
                                    box=_wall_box(g, s0, s1, p0, p1, max(a, 0.0), b)))
    res.total_length_mm = r1(total)
    s_lo, s_hi = lo - w, hi + w
    z_lo, z_hi = (z0 - w) if o.kind == OpeningKind.window else z0, z1 + w
    if s_lo < -EPS or s_hi > g.length + EPS or z_hi > wall_top + EPS or z_lo < -EPS:
        issues.add("TRIM_OUTSIDE_WALL", Severity.warning,
                   f"Aukon {o.id} {'ulko' if side == 'exterior' else 'sisä'}vuorilauta ({fmt_mm(w)} mm) ulottuu "
                   f"seinän {g.id} pinnan ulkopuolelle (seinän pää, yläpinta tai lattia).", o.id)
    key = (g.id, sign)
    for oid, a0, a1, b0, b1 in spans.get(key, []):
        if min(a1, s_hi) - max(a0, s_lo) > EPS and min(b1, z_hi) - max(b0, z_lo) > EPS:
            issues.add("TRIM_OVERLAP", Severity.warning,
                       f"Aukon {o.id} vuorilauta menee päällekkäin aukon {oid} vuorilaudan kanssa seinällä {g.id}.",
                       o.id)
            break
    spans.setdefault(key, []).append((o.id, s_lo, s_hi, z_lo, z_hi))
    return res


# ------------------------------------------------------------------ kalusteet

@dataclass
class _Fx:
    fx: Fixture
    item: Optional[ComponentBase]
    rect: Rect
    res: FixtureResult
    room: Optional[Room]
    rects: list[Rect] = field(default_factory=list)   # lauteen tasojen pohjaprojektiot (L/U-muoto); tyhjä = [rect]

    def parts_rects(self) -> list[Rect]:
        return self.rects or [self.rect]


def _find_room(fp: "FloorPrep", fx: Fixture, issues: _Issues) -> Optional[Room]:
    if fx.room_id is not None:
        r = next((r for r in fp.floor.rooms if r.id == fx.room_id), None)
        if r is not None:
            return r
        issues.add("FIXTURE_ROOM_UNKNOWN", Severity.warning,
                   f"Kalusteen {fx.id} huonetta {fx.room_id} ei ole kerroksessa {fp.floor.id}; huone päätellään "
                   "sijainnista.", fx.id)
    for r in fp.floor.rooms:
        poly = [(p.x, p.y) for p in r.polygon]
        if len(poly) >= 3 and inside_tol((fx.x_mm, fx.y_mm), poly, 1.0):
            return r
    return None


def _ceiling(fx: Fixture, fp: "FloorPrep", issues: _Issues) -> tuple[Optional[float], bool]:
    """(sisäkorkeus, oletettu?). Oletus: kerroksen seinien matalin yläpinta (simuloitu)."""
    v = _param(fx, "ceiling_height_mm", issues)
    if v is not None:
        return v, False
    tops = [fp.layouts[g.id].top_z for g in fp.geoms]
    if not tops:
        return None, True
    return min(tops), True


def _fixtures(spec: BuildingSpec, lib: Library, fp: "FloorPrep", roof: Optional[RoofResult], rules: ComponentRules,
              issues: _Issues, other_ids: set[str]) -> list[FixtureResult]:
    seen: set[str] = set()
    placed: list[_Fx] = []
    walls = _wall_rects(fp)
    ext = [g for g in fp.geoms if g.is_exterior]
    loop = exterior_loop([((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y), g.thickness)
                          for g in ext]) if ext else None
    inner = loop[1] if loop else None
    tops = [fp.layouts[g.id].top_z for g in fp.geoms]
    ceiling_note_done = False

    for fx in fp.floor.fixtures:
        if fx.id in seen or fx.id in other_ids:
            issues.add("DUPLICATE_ID", Severity.error, f"Kalusteen tunniste {fx.id} on jo käytössä.", fx.id)
            continue
        seen.add(fx.id)
        for k in fx.params:
            if k not in FIXTURE_PARAMS[fx.kind]:
                issues.add("FIXTURE_PARAM_UNKNOWN", Severity.info,
                           f"Kalusteen {fx.id} parametria {k} ei käytetä ({fx.kind.value}).", fx.id)
        want = FIXTURE_CATEGORY[fx.kind]
        item: Optional[ComponentBase] = None
        if fx.product_ref:
            cat, item = find_component(lib, fx.product_ref)
            if item is None:
                issues.add("COMPONENT_UNKNOWN", Severity.error,
                           f"Kalusteen {fx.id} tuotetta {fx.product_ref} ei löydy komponenttikirjastosta; kalustetta "
                           "ei muodosteta.", fx.id)
                continue
            if cat != want:
                issues.add("FIXTURE_PRODUCT_KIND_MISMATCH", Severity.error,
                           f"Kaluste {fx.id} ({fx.kind.value}) viittaa tuotteeseen {item.id} kategoriassa {cat} "
                           f"(odotettiin {want}); kalustetta ei muodosteta.", fx.id)
                continue
            _unverified(issues, item)
        elif fx.kind != FixtureKind.sauna_bench:
            issues.add("FIXTURE_PRODUCT_REQUIRED", Severity.error,
                       f"Kaluste {fx.id} ({fx.kind.value}) tarvitsee tuotteen (product_ref); kalustetta ei "
                       "muodosteta.", fx.id)
            continue
        room = _find_room(fp, fx, issues)
        built = _build_fixture(fx, item, fp, roof, rules, issues, tops)
        if built is None:
            continue
        rect, res = built
        res.room_id = room.id if room else None
        rects = [(pt.box.min.x, pt.box.min.y, pt.box.max.x, pt.box.max.y) for pt in res.parts] \
            if fx.kind == FixtureKind.sauna_bench and res.params_used.get("shape", "straight") != "straight" else []
        placed.append(_Fx(fx, item, rect, res, room, rects))

    # savupiippu kiukaan päällä (keskipiste puukiukaan pohjaprojektion sisällä): piippu alkaa kiukaan yläpinnasta
    stacked: set[tuple[str, str]] = set()
    for c in placed:
        if c.fx.kind != FixtureKind.chimney:
            continue
        for h in placed:
            if h.fx.kind != FixtureKind.sauna_heater or (getattr(h.item, "type", "") or "").lower() != "wood":
                continue
            r = h.rect
            if r[0] + EPS < c.fx.x_mm < r[2] - EPS and r[1] + EPS < c.fx.y_mm < r[3] - EPS:
                _stack_on_heater(c, h)
                stacked.add((c.fx.id, h.fx.id))
                break
    # tarkistukset (kaikki kalusteet muodostettu, jotta kiuas löytää savupiipun)
    chimneys = [p for p in placed if p.fx.kind == FixtureKind.chimney]
    for p in placed:
        fx, res = p.fx, p.res
        cx, cy = fx.x_mm, fx.y_mm
        if inner is not None and not inside_tol((cx, cy), inner, 1.0):
            issues.add("FIXTURE_OUTSIDE_BUILDING", Severity.warning,
                       f"Kalusteen {fx.id} keskipiste on rakennuksen sisäpinnan ulkopuolella.", fx.id)
        gaps, hits = _gaps(p.rect, walls)
        for wid in hits:
            issues.add("FIXTURE_COLLIDES_WALL", Severity.warning,
                       f"Kaluste {fx.id} on päällekkäin seinän {wid} hirsirungon kanssa.", fx.id)
        if fx.kind == FixtureKind.sauna_heater:
            ceil, assumed = _ceiling(fx, fp, issues)
            if assumed and ceil is not None and not ceiling_note_done:
                ceiling_note_done = True
                issues.add("SAUNA_CEILING_ASSUMED", Severity.info,
                           f"Saunan sisäkorkeutena käytetään seinien yläpintaa {fmt_mm(ceil)} mm (simuloitu; anna "
                           "kiukaalle params.ceiling_height_mm, kun katon korko tiedetään).", fx.id)
            _check_heater(p, fp, gaps, ceil, chimneys, rules, issues, lib)
        elif fx.kind == FixtureKind.chimney:
            _check_chimney(p, gaps, issues)
        elif fx.kind == FixtureKind.sauna_bench:
            _check_bench(p, inner, placed, rules, issues)
    # kalusteiden keskinäinen päällekkäisyys (kiuas–laude tarkistetaan erikseen)
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            kinds = {a.fx.kind, b.fx.kind}
            if kinds == {FixtureKind.sauna_heater, FixtureKind.sauna_bench}:
                continue
            if (a.fx.id, b.fx.id) in stacked or (b.fx.id, a.fx.id) in stacked:
                continue
            if any(_overlap(ra, rb) > EPS for ra in a.parts_rects() for rb in b.parts_rects()):
                issues.add("FIXTURE_OVERLAP", Severity.warning,
                           f"Kalusteet {a.fx.id} ja {b.fx.id} ovat päällekkäin.", b.fx.id)
    return [p.res for p in placed]


def _stack_on_heater(c: _Fx, h: _Fx) -> None:
    """Savupiippu puukiukaan päällä: piipun osa alkaa kiukaan yläpinnasta (luonnos)."""
    z0 = h.res.height_mm
    top = c.res.height_mm
    if top <= z0:
        return
    for part in c.res.parts:
        if part.kind == "chimney_stack":
            part.box = Box3(min=Point3(x=part.box.min.x, y=part.box.min.y, z=r1(z0)), max=part.box.max)
    c.res.bbox = Box3(min=Point3(x=c.res.bbox.min.x, y=c.res.bbox.min.y, z=r1(z0)), max=c.res.bbox.max)
    c.res.params_used["base_z_mm"] = r1(z0)
    c.res.params_used["on_heater"] = h.fx.id
    c.res.notes.append(f"Piippu kiukaan {h.fx.id} päällä: alkaa kiukaan yläpinnasta {fmt_mm(z0)} mm (luonnos).")


def _build_fixture(fx: Fixture, item: Optional[ComponentBase], fp: "FloorPrep", roof: Optional[RoofResult],
                   rules: ComponentRules, issues: _Issues, tops: list[float]) -> Optional[tuple[Rect, FixtureResult]]:
    cx, cy, deg = fx.x_mm, fx.y_mm, int(fx.rotation_deg)
    base = dict(fixture_id=fx.id, floor_id=fp.floor.id, kind=fx.kind, product_ref=fx.product_ref,
                center=Point2(x=r1(cx), y=r1(cy)), rotation_deg=deg)
    if fx.kind == FixtureKind.sauna_heater:
        assert isinstance(item, SaunaHeaterProduct)
        rnd = not ((item.width_mm or 0) > 0 and (item.depth_mm or 0) > 0) and (item.outer_diameter_mm or 0) > 0
        miss = [k for k in ("width_mm", "depth_mm", "height_mm") if not (getattr(item, k) or 0) > 0
                and not (rnd and k != "height_mm")]
        if miss:
            _missing(issues, item, miss, f"kiukaan {fx.id} geometriaa ei muodosteta")
            return None
        if rnd:
            w = d = float(item.outer_diameter_mm)
        else:
            w, d = float(item.width_mm), float(item.depth_mm)
        h = float(item.height_mm)
        rect = _local_rect_to_world(cx, cy, deg, -w / 2, -d / 2, w / 2, d / 2)
        res = FixtureResult(**base, footprint=_rect_poly(rect), bbox=_box(rect, 0, h), height_mm=r1(h), round=rnd,
                            parts=[FixturePart(id=f"{fx.id}-BODY", kind="body", box=_box(rect, 0, h))],
                            status=DataStatus.verified if is_verified(item) else DataStatus.preliminary)
        return rect, res
    if fx.kind == FixtureKind.chimney:
        assert isinstance(item, ChimneyProduct)
        rnd = False
        if (item.outer_w_mm or 0) > 0 and (item.outer_d_mm or 0) > 0:
            w, d = float(item.outer_w_mm), float(item.outer_d_mm)
        elif (item.outer_diameter_mm or 0) > 0:
            w = d = float(item.outer_diameter_mm)
            rnd = True
        else:
            _missing(issues, item, ["outer_w_mm/outer_d_mm tai outer_diameter_mm"],
                     f"savupiipun {fx.id} geometriaa ei muodosteta")
            return None
        rect = _local_rect_to_world(cx, cy, deg, -w / 2, -d / 2, w / 2, d / 2)
        ref_z = roof.ridge_z_mm if roof is not None else (max(tops) if tops else 0.0)
        slope_m = _slope_m_to_ridge(roof, cx, cy)
        rule_top = ref_z + rules.chimney_above_ridge_mm + rules.chimney_per_slope_m_mm * slope_m
        given = _param(fx, "height_mm", issues)
        top = given if given is not None else rule_top
        notes = [f"Yläpää {'annettu' if given is not None else 'sääntö'}: harja/seinän yläpinta "
                 f"{fmt_mm(ref_z)} mm + {fmt_mm(rules.chimney_above_ridge_mm)} mm + "
                 f"{fmt_mm(rules.chimney_per_slope_m_mm)} mm × {slope_m:.2f} lapemetriä harjaan (SIMULOITU "
                 "luonnossääntö, ei viranomaisvaatimus)."]
        issues.add("CHIMNEY_HEIGHT_SIMULATED", Severity.info,
                   f"Savupiipun {fx.id} korkeus ({fmt_mm(top)} mm) perustuu simuloituun luonnossääntöön "
                   f"(vähintään {fmt_mm(rules.chimney_above_ridge_mm)} mm harjan yläpuolelle + "
                   f"{fmt_mm(rules.chimney_per_slope_m_mm)} mm / lapemetri harjaan); ei viranomaisväite – "
                   "tarkista tuotteen asennusohje ja voimassa olevat määräykset.", fx.id)
        if given is not None and given < rule_top - EPS:
            issues.add("CHIMNEY_HEIGHT_LOW", Severity.warning,
                       f"Savupiipun {fx.id} korkeus {fmt_mm(given)} mm jää alle luonnossäännön {fmt_mm(rule_top)} mm "
                       "(harja + simuloitu vähimmäisnousu).", fx.id)
        res = FixtureResult(**base, footprint=_rect_poly(rect), bbox=_box(rect, 0, top), height_mm=r1(top), round=rnd,
                            parts=[FixturePart(id=f"{fx.id}-STACK", kind="chimney_stack", box=_box(rect, 0, top))],
                            roof_z_mm=None if (z := _roof_z_at(roof, cx, cy)) is None else r1(z),
                            params_used={"top_z_mm": r1(top), "rule_top_z_mm": r1(rule_top),
                                         "rule_above_ridge_mm": rules.chimney_above_ridge_mm,
                                         "slope_m_to_ridge": round(slope_m, 3)},
                            status=DataStatus.simulated, notes=notes)
        return rect, res
    # laude (parametrinen)
    b = item if isinstance(item, SaunaBenchProduct) else None
    used: dict[str, float | str] = {}
    defaults: list[str] = []

    def pick(key: str, prod: Optional[float], default: float) -> float:
        v = _param(fx, key, issues)
        if v is None and prod is not None and prod > 0:
            v = float(prod)
        if v is None:
            v = default
            defaults.append(key)
        used[key] = r1(v)
        return v

    L = pick("length_mm", b.length_mm if b else None, rules.bench_length_mm)
    D = pick("depth_mm", b.depth_mm if b else None, rules.bench_top_depth_mm)
    tiers = int(round(pick("tiers", b.tiers if b else None, float(rules.bench_tiers))))
    used["tiers"] = float(tiers)
    top_prod = b.top_bench_height_mm if b else None
    if top_prod is None and b is not None and b.top_bench_to_ceiling_mm:
        ceil, _ = _ceiling(fx, fp, issues)
        if ceil is not None:
            top_prod = ceil - b.top_bench_to_ceiling_mm
    H = pick("top_bench_height_mm", top_prod, rules.bench_top_height_mm)
    rise_prod = b.step_mm if b else None
    if (rise_prod is None or rise_prod <= 0) and b is not None:
        # status guideline -lauteet: nousu ohjeen vaihteluvälin keskiarvona (tasojen nousu, varalla askelman nousu)
        for key in ("tier_rise_range_mm", "step_rise_range_mm"):
            rng = getattr(b, key)
            if rng and len(rng) == 2:
                rise_prod = (float(rng[0]) + float(rng[1])) / 2.0
                if "step_rise_mm" not in fx.params:
                    used["step_rise_source"] = f"{key} keskiarvo"
                break
    rise = pick("step_rise_mm", rise_prod, rules.bench_step_rise_mm)
    Dl = pick("lower_depth_mm", None, rules.bench_lower_depth_mm)
    if tiers < 1 or H - (tiers - 1) * rise <= rules.bench_platform_thickness_mm:
        issues.add("BENCH_TIERS_INVALID", Severity.warning,
                   f"Lauteen {fx.id} tasot eivät mahdu: {tiers} tasoa, ylin {fmt_mm(H)} mm, nousu {fmt_mm(rise)} mm. "
                   "Alimmat tasot jätetään pois.", fx.id)
        tiers = max(1, min(tiers, int((H - rules.bench_platform_thickness_mm) // rise) + 1)) if rise > 0 else 1
        used["tiers"] = float(tiers)
    shape = _bench_shape(fx, b, issues)
    notes = []
    # tasojen ulkoreunat takaseinästä: a_k = D + k · Dl (a_-1 = 0). Taso k = rengas [a_(k-1), a_k] takaseinästä ja
    # L/U-muodossa myös siiven sivuseinästä → tasot eivät mene päällekkäin (kulmassa porrastus jatkuu).
    # porraslaude: tasojen määrä sisältää askelman (kirjaston generic-stepped: tiers 3 = ylä- ja alalaude + askelma)
    seats = max(1, tiers - 1) if shape == "stepped" else tiers
    sd = pick("step_depth_mm", None, rules.bench_footstep_depth_mm) if shape == "stepped" else 0.0
    a = [D + k * Dl for k in range(seats)]
    T = a[-1]
    wings: tuple[str, ...] = ()
    WL = 0.0
    if shape in ("l_shape", "u_shape"):
        side = _sparam(fx, "wing_side", issues) or "left"
        wings = ("left", "right") if shape == "u_shape" else (side,)
        WL = pick("wing_length_mm", None, rules.bench_wing_length_mm)
        if shape == "l_shape":
            used["wing_side"] = side
        if WL < T + 100 - EPS:
            issues.add("BENCH_SHAPE_INVALID", Severity.warning,
                       f"Lauteen {fx.id} siiven pituus {fmt_mm(WL)} mm on liian lyhyt tasojen syvyyteen {fmt_mm(T)} mm "
                       "nähden; laude piirretään suorana.", fx.id)
            wings, WL = (), 0.0
        if shape == "u_shape" and L < 2 * T + 300 - EPS:
            issues.add("BENCH_SHAPE_INVALID", Severity.warning,
                       f"U-lauteen {fx.id} pituus {fmt_mm(L)} mm ei riitä kahdelle siivelle (syvyys {fmt_mm(T)} mm); "
                       "laude piirretään suorana.", fx.id)
            wings, WL = (), 0.0
    if shape in ("l_shape", "u_shape") and not wings:
        shape = "straight"
    used["shape"] = shape
    back = (T + sd) / 2 if shape == "stepped" else T / 2     # keskipiste = pohjaprojektion keskipiste (L/U: päälaude)
    parts: list[FixturePart] = []
    for k in range(seats):
        ap, ak = (a[k - 1] if k else 0.0), a[k]
        zt = H - k * rise
        x0 = -L / 2 + (ap if "left" in wings else 0.0)
        x1 = L / 2 - (ap if "right" in wings else 0.0)
        r = _local_rect_to_world(cx, cy, deg, x0, back - ak, x1, back - ap)
        parts.append(FixturePart(id=f"{fx.id}-T{k + 1}", kind="bench_tier", tier=k + 1,
                                 box=_box(r, zt - rules.bench_platform_thickness_mm, zt)))
        for w in wings:
            if WL <= ak + EPS:
                continue
            lx0, lx1 = (-L / 2 + ap, -L / 2 + ak) if w == "left" else (L / 2 - ak, L / 2 - ap)
            r = _local_rect_to_world(cx, cy, deg, lx0, back - WL, lx1, back - ak)
            parts.append(FixturePart(id=f"{fx.id}-T{k + 1}{'L' if w == 'left' else 'R'}", kind="bench_tier",
                                     tier=k + 1, box=_box(r, zt - rules.bench_platform_thickness_mm, zt)))
    front = T
    if shape == "stepped":
        srise = rules.bench_footstep_rise_mm
        rng = getattr(b, "step_rise_range_mm", None) if b is not None else None
        if rng and len(rng) == 2:
            srise = (float(rng[0]) + float(rng[1])) / 2.0
        used["footstep_rise_mm"] = r1(srise)
        zs = H - (seats - 1) * rise - srise
        if zs <= rules.bench_platform_thickness_mm + EPS:
            issues.add("BENCH_STEP_SKIPPED", Severity.info,
                       f"Lauteen {fx.id} askelma jätetään pois: alin taso on liian matalalla ({fmt_mm(H - (seats - 1) * rise)} "
                       "mm).", fx.id)
        else:
            r = _local_rect_to_world(cx, cy, deg, -L / 2, back - T - sd, L / 2, back - T)
            parts.append(FixturePart(id=f"{fx.id}-S1", kind="bench_step", box=_box(
                r, zs - rules.bench_platform_thickness_mm, zs)))
            front = T + sd
    if wings:
        used["wing_length_mm"] = r1(WL)
        loc = _bench_outline(L, back, T, WL, wings)
        foot = [Point2(x=r1(cx + _rot(x, y, deg)[0]), y=r1(cy + _rot(x, y, deg)[1])) for x, y in loc]
        xs, ys = [q.x for q in foot], [q.y for q in foot]
        rect = (min(xs), min(ys), max(xs), max(ys))
    else:
        rect = _local_rect_to_world(cx, cy, deg, -L / 2, back - front, L / 2, back)
        foot = _rect_poly(rect)
    if defaults:
        notes.append("Luonnosoletuksia käytetty: " + ", ".join(defaults) + " (simuloitu, ei valmistajatieto).")
    if shape != "straight":
        notes.append(f"Laudemuoto {shape}: luonnosgeometria (tasot portaittain, kulmat ja siivet simuloituja).")
    if b is not None and (b.type or "straight") not in BENCH_SHAPES:
        issues.add("BENCH_SHAPE_SIMPLIFIED", Severity.info,
                   f"Laudemalli {b.id} on tyyppiä {b.type}; luonnosgeometria piirretään suorana porraslauteena.",
                   fx.id)
    res = FixtureResult(**base, footprint=foot, bbox=_box(rect, 0, H), height_mm=r1(H), parts=parts,
                        params_used=used, status=DataStatus.simulated, notes=notes)
    return rect, res


def _sparam(fx: Fixture, key: str, issues: _Issues) -> Optional[str]:
    if key not in fx.params:
        return None
    v = fx.params[key]
    allowed = BENCH_STR_PARAMS.get(key, ())
    if isinstance(v, str) and v in allowed:
        return v
    issues.add("FIXTURE_PARAM_INVALID", Severity.warning,
               f"Kalusteen {fx.id} parametri {key} = {v!r} ei ole sallittu ({', '.join(allowed)}); parametri ohitetaan.",
               fx.id)
    return None


def _bench_shape(fx: Fixture, b: Optional[SaunaBenchProduct], issues: _Issues) -> str:
    """Lauteen muoto: params.shape, muuten tuotteen tyyppi (straight/l_shape/u_shape/stepped), muuten suora."""
    v = _sparam(fx, "shape", issues)
    if v is not None:
        return v
    t = (b.type if b is not None else None) or "straight"
    return t if t in BENCH_SHAPES else "straight"


def _bench_outline(L: float, back: float, T: float, WL: float, wings: tuple[str, ...]) -> list[tuple[float, float]]:
    """L/U-lauteen ulkoreuna paikallisessa kehyksessä vastapäivään (takareuna +y, siivet eteen −y)."""
    yb, yt, yw = back - T, back, back - WL
    xl, xr = -L / 2, L / 2
    pts: list[tuple[float, float]] = []
    if "left" in wings:
        pts += [(xl, yw), (xl + T, yw), (xl + T, yb)]
    else:
        pts += [(xl, yb)]
    if "right" in wings:
        pts += [(xr - T, yb), (xr - T, yw), (xr, yw)]
    else:
        pts += [(xr, yb)]
    pts += [(xr, yt), (xl, yt)]
    return pts


def _slope_m_to_ridge(roof: Optional[RoofResult], x: float, y: float) -> float:
    """Lappeen pituus (m) piipun keskipisteestä lähimmälle harjalle (vaakaetäisyys / cos p); ei harjaa → 0."""
    if roof is None or roof.pitch_deg <= 0:
        return 0.0
    best: Optional[float] = None
    for ln in roof.lines:
        if ln.kind != "ridge":
            continue
        ax, ay, bx, by = ln.start.x, ln.start.y, ln.end.x, ln.end.y
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
        d = math.hypot(x - (ax + t * dx), y - (ay + t * dy))
        best = d if best is None else min(best, d)
    if best is None:
        return 0.0
    return best / math.cos(math.radians(roof.pitch_deg)) / 1000.0


def _room_volume(p: _Fx, fp: "FloorPrep", ceil: float, rules: ComponentRules, lib: Library) -> tuple[float, float]:
    """(brutto m³, mitoitus m³ = brutto × hirsikerroin + lasipinta-ala × kerroin)."""
    poly = [(q.x, q.y) for q in p.room.polygon]  # type: ignore[union-attr]
    gross = abs(polygon_area(poly)) / 1e6 * ceil / 1000.0
    glass = 0.0
    by_id = {g.id: g for g in fp.geoms}
    for wid, ops in fp.openings.items():
        g = by_id[wid]
        for o in ops:
            px, py = g.point_at(o.offset_mm + o.width_mm / 2)
            near = False
            for sgn in (1.0, -1.0):
                d = g.thickness / 2 + 20
                if inside_tol((px - g.uy * d * sgn, py + g.ux * d * sgn), poly, 30.0):
                    near = True
            if not near:
                continue
            if o.kind == OpeningKind.window:
                glass += o.width_mm * o.height_mm / 1e6
            elif o.product_ref:
                _, it = find_component(lib, o.product_ref)
                if isinstance(it, DoorProduct) and (it.type or "") == "sauna_glass":
                    glass += o.width_mm * o.height_mm / 1e6
    eff = gross * rules.log_wall_volume_factor + glass * rules.glass_m3_per_m2
    return gross, eff


def _check_heater(p: _Fx, fp: "FloorPrep", gaps: dict, ceil: Optional[float], chimneys: list[_Fx],
                  rules: ComponentRules, issues: _Issues, lib: Library) -> None:
    fx, item = p.fx, p.item
    assert isinstance(item, SaunaHeaterProduct)
    deg = int(fx.rotation_deg)
    room = p.room
    if room is None or ("sauna" not in (room.function or "").lower() and "sauna" not in (room.name or "").lower()):
        where = f"huoneessa {room.id} ({room.function or room.name})" if room else "ei missään huoneessa"
        issues.add("HEATER_NOT_IN_SAUNA", Severity.warning,
                   f"Kiuas {fx.id} on {where}; kiukaan paikaksi odotetaan huonetta, jonka käyttötarkoitus on sauna.",
                   fx.id)
    # tilavuus
    if room is not None and ceil is not None and len(room.polygon) >= 3:
        gross, eff = _room_volume(p, fp, ceil, rules, lib)
        p.res.room_volume_m3 = round(gross, 2)
        p.res.effective_room_volume_m3 = round(eff, 2)
        if item.room_min_m3 is None or item.room_max_m3 is None:
            _missing(issues, item, [k for k in ("room_min_m3", "room_max_m3") if getattr(item, k) is None],
                     "saunan tilavuuden sopivuutta ei voi tarkistaa")
        if (item.room_min_m3 is not None and eff < item.room_min_m3 - 1e-9) or \
                (item.room_max_m3 is not None and eff > item.room_max_m3 + 1e-9):
            issues.add("HEATER_ROOM_VOLUME", Severity.warning,
                       f"Kiukaan {fx.id} ({item.id}) tilavuusalue on "
                       f"{format(item.room_min_m3, 'g') if item.room_min_m3 is not None else '?'}–"
                       f"{format(item.room_max_m3, 'g') if item.room_max_m3 is not None else '?'} m³, mutta saunan "
                       f"{room.id} "
                       f"mitoitustilavuus on {eff:.1f} m³ (brutto {gross:.1f} m³ × hirsiseinäkerroin "
                       f"{rules.log_wall_volume_factor:g} + lasipinnat; alustava sääntö).", fx.id)
    if item.min_room_height_mm is not None and ceil is not None and ceil < item.min_room_height_mm - EPS:
        issues.add("HEATER_ROOM_HEIGHT", Severity.warning,
                   f"Saunan sisäkorkeus {fmt_mm(ceil)} mm on alle kiukaan {item.id} vähimmäiskorkeuden "
                   f"{fmt_mm(item.min_room_height_mm)} mm.", fx.id)
    # suojaetäisyydet palaviin (hirsi)seiniin
    need = {"front": item.clearance_front_mm, "back": item.clearance_back_mm, "left": item.clearance_side_mm,
            "right": item.clearance_side_mm}
    miss = [k for k, v in (("clearance_front_mm", item.clearance_front_mm), ("clearance_back_mm", item.clearance_back_mm),
                           ("clearance_side_mm", item.clearance_side_mm),
                           ("clearance_ceiling_mm", item.clearance_ceiling_mm)) if v is None]
    _missing(issues, item, miss, "suojaetäisyyksiä ei voi tarkistaa näiltä osin")
    for side in ("front", "back", "left", "right"):
        req = need[side]
        if req is None:
            continue
        d = _world_dir(side, deg)
        if d in gaps and gaps[d][0] < req - EPS:
            issues.add("HEATER_CLEARANCE", Severity.warning,
                       f"Kiukaan {fx.id} {_SIDE_FI[side]} on {fmt_mm(max(gaps[d][0], 0))} mm hirsiseinästä "
                       f"{gaps[d][1]} (palava pinta); tuotteen {item.id} suojaetäisyys {fmt_mm(req)} mm.", fx.id)
    if item.clearance_ceiling_mm is not None and ceil is not None and item.height_mm:
        free = ceil - float(item.height_mm)
        if free < item.clearance_ceiling_mm - EPS:
            issues.add("HEATER_CLEARANCE", Severity.warning,
                       f"Kiukaan {fx.id} yläpuolella on {fmt_mm(max(free, 0))} mm kattoon; tuotteen {item.id} "
                       f"suojaetäisyys kattoon {fmt_mm(item.clearance_ceiling_mm)} mm.", fx.id)
    # puukiuas ja savupiippu
    if (item.type or "").lower() == "wood":
        if not chimneys:
            issues.add("HEATER_NO_CHIMNEY", Severity.warning,
                       f"Puulämmitteinen kiuas {fx.id} tarvitsee savupiipun; kerroksessa ei ole savupiippua.", fx.id)
        else:
            near = min(chimneys, key=lambda c: (math.hypot(c.fx.x_mm - fx.x_mm, c.fx.y_mm - fx.y_mm), c.fx.id))
            dist = math.hypot(near.fx.x_mm - fx.x_mm, near.fx.y_mm - fx.y_mm)
            p.res.connects_to = near.fx.id
            if dist > rules.heater_chimney_max_distance_mm + EPS:
                issues.add("HEATER_CHIMNEY_FAR", Severity.warning,
                           f"Puukiukaan {fx.id} etäisyys lähimpään savupiippuun {near.fx.id} on {fmt_mm(dist)} mm "
                           f"(luonnosraja {fmt_mm(rules.heater_chimney_max_distance_mm)} mm, simuloitu).", fx.id)
            ch = near.item
            if isinstance(ch, ChimneyProduct) and item.flue_diameter_mm and ch.flue_diameter_mm and \
                    abs(item.flue_diameter_mm - ch.flue_diameter_mm) > 1.0:
                issues.add("HEATER_FLUE_MISMATCH", Severity.warning,
                           f"Kiukaan {fx.id} savuliitäntä Ø{fmt_mm(item.flue_diameter_mm)} mm ei vastaa savupiipun "
                           f"{near.fx.id} hormia Ø{fmt_mm(ch.flue_diameter_mm)} mm.", fx.id)


def _check_chimney(p: _Fx, gaps: dict, issues: _Issues) -> None:
    item = p.item
    assert isinstance(item, ChimneyProduct)
    if item.clearance_combustible_mm is None:
        _missing(issues, item, ["clearance_combustible_mm"], "suojaetäisyyttä palaviin seiniin ei voi tarkistaa")
        return
    for d in ("+x", "-x", "+y", "-y"):
        if d in gaps and gaps[d][0] < item.clearance_combustible_mm - EPS:
            issues.add("CHIMNEY_CLEARANCE", Severity.warning,
                       f"Savupiippu {p.fx.id} on {fmt_mm(max(gaps[d][0], 0))} mm hirsiseinästä {gaps[d][1]} (palava "
                       f"pinta); tuotteen {item.id} suojaetäisyys palaviin {fmt_mm(item.clearance_combustible_mm)} mm.",
                       p.fx.id)


def _check_bench(p: _Fx, inner: Optional[list[tuple[float, float]]], placed: list[_Fx], rules: ComponentRules,
                 issues: _Issues) -> None:
    fx = p.fx
    polys = [[(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])] for r in p.parts_rects()]
    if p.room is not None and len(p.room.polygon) >= 3:
        rp = [(q.x, q.y) for q in p.room.polygon]
        if not all(polygon_within(poly, rp, rules.room_tol_mm) for poly in polys):
            issues.add("BENCH_OUTSIDE_ROOM", Severity.warning,
                       f"Laude {fx.id} ei mahdu huoneeseen {p.room.id}.", fx.id)
    elif inner is not None and not all(polygon_within(poly, inner, rules.room_tol_mm) for poly in polys):
        issues.add("BENCH_OUTSIDE_ROOM", Severity.warning,
                   f"Laude {fx.id} ulottuu rakennuksen sisäpinnan ulkopuolelle.", fx.id)
    for h in placed:
        if h.fx.kind != FixtureKind.sauna_heater:
            continue
        if any(_overlap(r, h.rect) > EPS for r in p.parts_rects()):
            issues.add("BENCH_HEATER_CLASH", Severity.warning,
                       f"Laude {fx.id} on päällekkäin kiukaan {h.fx.id} kanssa.", fx.id)
            continue
        it = h.item
        assert isinstance(it, SaunaHeaterProduct)
        deg = int(h.fx.rotation_deg)
        exp: dict[str, float] = {}
        for side, v in (("front", it.clearance_front_mm), ("back", it.clearance_back_mm),
                        ("left", it.clearance_side_mm), ("right", it.clearance_side_mm)):
            if v is not None:
                exp[_world_dir(side, deg)] = float(v)
        if exp and any(_overlap(r, _expand(h.rect, exp)) > EPS for r in p.parts_rects()):
            issues.add("BENCH_HEATER_CLEARANCE", Severity.warning,
                       f"Laude {fx.id} on kiukaan {h.fx.id} suojaetäisyyden sisällä (tuotteen {it.id} "
                       "suojaetäisyydet palaviin materiaaleihin).", fx.id)


# ------------------------------------------------------------------ julkinen

def compute_fittings(spec: BuildingSpec, lib: Library, floors: list["FloorPrep"], roof: Optional[RoofResult],
                     rules: ComponentRules = DEFAULT_RULES) -> FittingsResult:
    out = FittingsResult()
    if not uses_components(spec):
        return out
    issues = _Issues()
    comps = components_of(lib)
    if comps.load_issues:
        issues.add("COMPONENT_LIBRARY_ISSUES", Severity.info,
                   f"Komponenttikirjaston latauksessa ohitettiin {len(comps.load_issues)} virheellistä riviä/kenttää "
                   f"(versio {comps.version}).", None)
    for fi, fp in enumerate(floors):
        other = {w.id for w in fp.floor.walls} | {o.id for o in fp.floor.openings} | {r.id for r in fp.floor.rooms}
        out.opening_details += _opening_details(spec, lib, fp, rules, issues)
        out.fixtures += _fixtures(spec, lib, fp, roof if fi == 0 else None, rules, issues, other)
    out.issues = issues.items
    return out

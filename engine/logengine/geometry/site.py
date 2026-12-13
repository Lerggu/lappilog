"""Tontti ja sijoittelu (schema 1.5, docs/GEOMETRY_ENGINE.md "Tontti").

Puhtaat, deterministiset funktiot (mm, astetta). Tarkistukset ovat LUONNOS-tason varoituksia käyttäjän syöttämiä
rajoja vasten; tämä EI ole määräystenmukaisuustarkastus (CLAUDE.md §8, §14). Ohjelma ei keksi kaava- tai
määräysarvoja: tarkistus tehdään vain, kun käyttäjä on antanut rajan (SiteRules).

Koordinaatistot:
- rakennuksen paikallinen (D-003): seinien koordinaatit speksissä,
- tontin paikallinen: tonttiraja, rakennusalat, korkeuspisteet; rakennus sijoitetaan
  `tontti = R(rotation_deg) · paikallinen + (x_mm, y_mm)` (kierto vastapäivään),
- ilmansuunnat: `Site.north_deg` = todellisen pohjoisen suunta myötäpäivään tontin +y-akselista.
"""
from __future__ import annotations

import math
from typing import Optional

from ..model import (BuildingSpec, DataStatus, Issue, Library, Point2, RoofResult, Severity, Site, SiteBuildingResult,
                     SiteDistance, SiteResult, Terrain, WallKind)
from .footprint import normalize_ccw, polygon_area, polygon_perimeter
from .polygons import _segments_touch, dedupe, dist_point_segment, exterior_loop, is_simple, point_in_polygon, \
    polygon_within
from .rounding import r1

Pt = tuple[float, float]

MAIN_ID = "main"
BOUNDARY_ID = "boundary"
INSIDE_TOL_MM = 1.0
DISCLAIMER = ("Ei määräystenmukaisuustarkastus. Tontin tarkistukset ovat luonnosvaroituksia vain käyttäjän syöttämiä "
              "rajoja ja tietoja vasten; kaavan, rakennusjärjestyksen ja rakentamismääräysten tulkinta kuuluu "
              "pääsuunnittelijalle ja rakennusvalvonnalle.")
FLOOR_AREA_METHOD = ("Luonnos: rakennuksen ulkoseinien ulkopintojen rajaama ala × kerrosluku. Ei kaavan tai "
                     "rakentamismääräysten mukaisia kerrosala-lisäyksiä tai -vähennyksiä (esim. ulkoseinän paksuus, "
                     "ullakko, kellari) – tarkistettava pääsuunnittelijalta.")
_NC = " (ei määräystenmukaisuustarkastus)"
IDW_POWER = 2.0


# ------------------------------------------------------------------ muunnokset

def cos_sin(deg: float) -> tuple[float, float]:
    """cos ja sin asteina; 90°:n monikerrat tarkasti (ei 6e-17-kohinaa → bitilleen sama JSON)."""
    d = float(deg) % 360.0
    exact = {0.0: (1.0, 0.0), 90.0: (0.0, 1.0), 180.0: (-1.0, 0.0), 270.0: (0.0, -1.0)}
    if d in exact:
        return exact[d]
    r = math.radians(d)
    return math.cos(r), math.sin(r)


def to_site(p: Pt, x_mm: float, y_mm: float, rotation_deg: float) -> Pt:
    c, s = cos_sin(rotation_deg)
    return (c * p[0] - s * p[1] + x_mm, s * p[0] + c * p[1] + y_mm)


def to_local(p: Pt, x_mm: float, y_mm: float, rotation_deg: float) -> Pt:
    c, s = cos_sin(rotation_deg)
    dx, dy = p[0] - x_mm, p[1] - y_mm
    return (c * dx + s * dy, -s * dx + c * dy)


def compass_azimuth(dx: float, dy: float, north_deg: float) -> float:
    """Tontin koordinaatiston suuntavektorin atsimuutti (astetta myötäpäivään todellisesta pohjoisesta, 0–360)."""
    a = math.degrees(math.atan2(dx, dy)) - north_deg
    return round(a % 360.0, 6) % 360.0


def compass_vector(azimuth_deg: float, north_deg: float) -> Pt:
    """Atsimuutin (pohjoisesta myötäpäivään) yksikkövektori tontin koordinaatistossa."""
    c, s = cos_sin(azimuth_deg + north_deg)
    return (s, c)


# ------------------------------------------------------------------ rakennuksen ääriviiva

def building_outline(spec: BuildingSpec, lib: Library) -> tuple[Optional[list[Pt]], bool]:
    """Päärakennuksen ulkoseinien ulkopinnan monikulmio paikallisessa koordinaatistossa (tason 0 kerros).
    Palauttaa (ääriviiva, likimääräinen). Jos ulkoseinät eivät muodosta suljettua kehää, käytetään seinien
    rajaavaa suorakaidetta (likimääräinen = True). Ei seiniä → (None, False)."""
    widths = {p.id: float(p.width_mm) for p in lib.profiles}
    floor = next((f for f in spec.floors if f.level == 0), None)
    if floor is None:
        return None, False
    ext = [((w.start.x, w.start.y), (w.end.x, w.end.y), widths.get(w.profile_id, 0.0)) for w in floor.walls
           if w.kind == WallKind.exterior]
    if ext and all(t > 0 for *_, t in ext):
        loop = exterior_loop(ext, 1.0)
        if loop is not None:
            return normalize_ccw(loop[0]), False
    walls = floor.walls
    if not walls:
        return None, False
    xs: list[float] = []
    ys: list[float] = []
    for w in walls:
        h = widths.get(w.profile_id, 0.0) / 2
        for p in (w.start, w.end):
            xs += [p.x - h, p.x + h]
            ys += [p.y - h, p.y + h]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        return None, False
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True


def building_height(roof: Optional[RoofResult], wall_tops: list[float]) -> Optional[float]:
    """Korkein kohta z = 0:sta: harja / korkea räystäs, muuten seinien yläpinta. Ei maanpinnasta (maasto luonnos)."""
    if roof is not None:
        return r1(max(roof.ridge_z_mm, max(wall_tops, default=0.0)))
    return r1(max(wall_tops)) if wall_tops else None


# ------------------------------------------------------------------ etäisyydet

def _closest_on_segment(p: Pt, a: Pt, b: Pt) -> Pt:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 <= 1e-12:
        return a
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return (a[0] + t * dx, a[1] + t * dy)


def polygons_intersect(p: list[Pt], q: list[Pt]) -> bool:
    """Leikkaavatko tai koskettavatko monikulmiot (reunat leikkaavat tai toinen on toisen sisällä)."""
    n, m = len(p), len(q)
    for i in range(n):
        for j in range(m):
            if _segments_touch(p[i], p[(i + 1) % n], q[j], q[(j + 1) % m]):
                return True
    return point_in_polygon(p[0], q) or point_in_polygon(q[0], p)


def closest_points(p: list[Pt], q: list[Pt]) -> tuple[float, Pt, Pt]:
    """Monikulmioiden reunojen lyhin etäisyys ja lähimmät pisteet (p:n piste, q:n piste). Deterministinen:
    ensimmäinen minimi kärkijärjestyksessä."""
    best: Optional[tuple[float, Pt, Pt]] = None
    n, m = len(p), len(q)
    for i in range(n):
        for j in range(m):
            a, b = q[j], q[(j + 1) % m]
            c = _closest_on_segment(p[i], a, b)
            d = math.hypot(p[i][0] - c[0], p[i][1] - c[1])
            if best is None or d < best[0] - 1e-9:
                best = (d, p[i], c)
    for j in range(m):
        for i in range(n):
            a, b = p[i], p[(i + 1) % n]
            c = _closest_on_segment(q[j], a, b)
            d = math.hypot(q[j][0] - c[0], q[j][1] - c[1])
            if best is None or d < best[0] - 1e-9:
                best = (d, c, q[j])
    assert best is not None
    return best


def boundary_distance(poly: list[Pt], boundary: list[Pt]) -> tuple[float, Pt, Pt]:
    """Rakennuksen lyhin etäisyys tonttirajaan (reunat; rakennus voi olla rajan ulkopuolella)."""
    return closest_points(poly, boundary)


# ------------------------------------------------------------------ maasto

def terrain_z(t: Terrain, p: Pt, north_deg: float, ref: Pt) -> Optional[float]:
    """Maanpinnan korko pisteessä (luonnos). Korkeuspisteet: käänteisen etäisyyden painotus (IDW, p = 2; pisteessä
    tarkka arvo). Muuten tasainen kaltevuus `slope_pct` suuntaan `slope_direction_deg` (korko 0 pisteessä `ref`)."""
    if t.points:
        num = den = 0.0
        for q in t.points:
            d = math.hypot(p[0] - q.x, p[1] - q.y)
            if d < 1e-6:
                return q.z_mm
            w = 1.0 / d ** IDW_POWER
            num += w * q.z_mm
            den += w
        return num / den
    if t.slope_pct is not None and t.slope_direction_deg is not None:
        ux, uy = compass_vector(t.slope_direction_deg, north_deg)
        return -(t.slope_pct / 100.0) * ((p[0] - ref[0]) * ux + (p[1] - ref[1]) * uy)
    return None


# ------------------------------------------------------------------ analyysi

def _issue(out: list[Issue], code: str, sev: Severity, msg: str, eid: Optional[str], *, suffix: bool = True) -> None:
    out.append(Issue(code=code, severity=sev, message=msg + (_NC if suffix else ""), entity_id=eid))


def _pt(p: Pt) -> Point2:
    return Point2(x=r1(p[0]), y=r1(p[1]))


def _fmt(v: float) -> str:
    v = r1(v)
    return str(int(v)) if v == int(v) else f"{v:.1f}"


def _m2(a_mm2: float) -> float:
    return round(abs(a_mm2) / 1e6, 2)


def analyze_site(spec: BuildingSpec, lib: Library, roof: Optional[RoofResult], wall_tops: list[float],
                 floors_main: int) -> tuple[SiteResult, list[Issue]]:
    """Tontin luonnosanalyysi ja varoitukset. Edellyttää `spec.site`."""
    site: Site = spec.site  # type: ignore[assignment]
    assert site is not None
    issues: list[Issue] = []
    rules = site.rules

    boundary = dedupe([(p.x, p.y) for p in site.boundary])
    b_valid: Optional[bool] = None
    b_area = b_perim = None
    if site.boundary:
        b_valid = len(boundary) >= 3 and is_simple(boundary) and abs(polygon_area(boundary)) > 1.0
        if b_valid:
            b_area = _m2(polygon_area(boundary))
            b_perim = r1(polygon_perimeter(boundary))
        else:
            _issue(issues, "SITE_BOUNDARY_INVALID", Severity.warning,
                   "Tonttiraja ei ole yksinkertainen monikulmio (vähintään 3 pistettä, sivut eivät leikkaa); "
                   "tonttirajaan liittyviä tarkistuksia ei tehty.", BOUNDARY_ID)
    else:
        _issue(issues, "SITE_BOUNDARY_MISSING", Severity.info,
               "Tonttirajaa ei ole annettu; sijoittelua ei voi tarkistaa tonttiin nähden.", BOUNDARY_ID)
    areas = []
    for a in site.building_areas:
        poly = dedupe([(p.x, p.y) for p in a.polygon])
        if len(poly) >= 3 and is_simple(poly) and abs(polygon_area(poly)) > 1.0:
            areas.append((a.id, poly))
        else:
            _issue(issues, "SITE_BUILDING_AREA_INVALID", Severity.warning,
                   f"Rakennusala {a.id} ei ole yksinkertainen monikulmio; sitä ei käytetty tarkistuksissa.", a.id)

    # rakennukset tontin koordinaatistossa
    blds: list[tuple[str, str, bool, str, list[Pt], int, Optional[float]]] = []
    outline, approx = building_outline(spec, lib)
    if outline is not None:
        pl = site.placement
        poly = [to_site(p, pl.x_mm, pl.y_mm, pl.rotation_deg) for p in outline]
        blds.append((MAIN_ID, spec.name, True, "main", poly, max(1, floors_main), building_height(roof, wall_tops)))
        if approx:
            _issue(issues, "SITE_FOOTPRINT_APPROXIMATE", Severity.info,
                   "Ulkoseinät eivät muodosta suljettua kehää; päärakennuksen ääriviivana käytetään seinien rajaavaa "
                   "suorakaidetta.", MAIN_ID)
    else:
        _issue(issues, "SITE_NO_MAIN_FOOTPRINT", Severity.info,
               "Päärakennuksella ei ole seiniä; sitä ei sijoiteta tontille.", MAIN_ID)
    for b in site.buildings:
        loc = dedupe([(p.x, p.y) for p in b.outline])
        if len(loc) < 3 or not is_simple(loc) or abs(polygon_area(loc)) <= 1.0:
            _issue(issues, "SITE_BUILDING_OUTLINE_INVALID", Severity.warning,
                   f"Rakennuksen {b.id} ääriviiva ei ole yksinkertainen monikulmio; sitä ei tarkistettu.", b.id)
            continue
        poly = [to_site(p, b.x_mm, b.y_mm, b.rotation_deg) for p in loc]
        blds.append((b.id, b.name, False, b.kind, poly, b.floors, b.height_mm))

    ref = (0.0, 0.0)
    if b_valid:
        ref = (sum(p[0] for p in boundary) / len(boundary), sum(p[1] for p in boundary) / len(boundary))

    results: list[SiteBuildingResult] = []
    total_fa = 0.0
    for bid, name, is_main, kind, poly, nfl, height in blds:
        poly = normalize_ccw(poly) if polygon_area(poly) < 0 else poly
        fa = _m2(polygon_area(poly))
        floor_area = round(fa * nfl, 2)
        total_fa += floor_area
        inside_b = None
        bdist = None
        if b_valid:
            inside_b = polygon_within(poly, boundary, INSIDE_TOL_MM)
            d, a, c = boundary_distance(poly, boundary)
            bdist = SiteDistance(from_id=bid, to_id=BOUNDARY_ID, distance_mm=r1(d), a=_pt(a), b=_pt(c),
                                 overlaps=not inside_b)
            if not inside_b:
                _issue(issues, "SITE_BUILDING_OUTSIDE_BOUNDARY", Severity.warning,
                       f"Rakennus {name} ({bid}) ulottuu tonttirajan ulkopuolelle.", bid)
            elif rules.min_boundary_distance_mm is not None and d < rules.min_boundary_distance_mm - 0.05:
                _issue(issues, "SITE_BOUNDARY_DISTANCE_BELOW_MIN", Severity.warning,
                       f"Rakennuksen {name} ({bid}) etäisyys tonttirajaan on {_fmt(d)} mm; käyttäjän antama "
                       f"vähimmäisetäisyys on {_fmt(rules.min_boundary_distance_mm)} mm.", bid)
        inside_a = None
        if areas:
            inside_a = any(polygon_within(poly, ap, INSIDE_TOL_MM) for _, ap in areas)
            if not inside_a:
                _issue(issues, "SITE_BUILDING_OUTSIDE_BUILDING_AREA", Severity.warning,
                       f"Rakennus {name} ({bid}) ei ole kokonaan minkään käyttäjän piirtämän rakennusalan sisällä.", bid)
        if rules.max_floors is not None and nfl > rules.max_floors:
            _issue(issues, "SITE_MAX_FLOORS_EXCEEDED", Severity.warning,
                   f"Rakennuksen {name} ({bid}) kerrosluku {nfl} ylittää käyttäjän antaman enimmäiskerrosluvun "
                   f"{rules.max_floors}.", bid)
        if rules.max_height_mm is not None and height is not None and height > rules.max_height_mm + 0.05:
            _issue(issues, "SITE_HEIGHT_EXCEEDS_LIMIT", Severity.warning,
                   f"Rakennuksen {name} ({bid}) korkein kohta {_fmt(height)} mm (z = 0:sta, ei maanpinnasta) ylittää "
                   f"käyttäjän antaman enimmäiskorkeuden {_fmt(rules.max_height_mm)} mm.", bid)
        tmin = tmax = None
        if site.terrain is not None:
            zs = [terrain_z(site.terrain, p, site.north_deg, ref) for p in poly]
            if all(z is not None for z in zs) and zs:
                tmin, tmax = r1(min(zs)), r1(max(zs))  # type: ignore[type-var]
                if tmax - tmin > 0.05:
                    _issue(issues, "SITE_TERRAIN_HEIGHT_DIFFERENCE", Severity.info,
                           f"Maaston korkeusero rakennuksen {name} ({bid}) nurkkien välillä on noin {_fmt(tmax - tmin)} mm "
                           "(luonnos, interpoloitu käyttäjän tiedoista); huomioi perustuksissa.", bid)
        results.append(SiteBuildingResult(
            id=bid, name=name, is_main=is_main, kind=kind, polygon=[_pt(p) for p in poly], footprint_area_m2=fa,
            floors=nfl, floor_area_m2=floor_area, height_mm=height, inside_boundary=inside_b,
            inside_building_area=inside_a, boundary_distance=bdist, terrain_min_z_mm=tmin, terrain_max_z_mm=tmax))

    # rakennusten väliset etäisyydet (listajärjestyksessä)
    distances: list[SiteDistance] = []
    for i in range(len(blds)):
        for j in range(i + 1, len(blds)):
            ia, na, pa = blds[i][0], blds[i][1], blds[i][4]
            ib, nb, pb = blds[j][0], blds[j][1], blds[j][4]
            over = polygons_intersect(pa, pb)
            if over:
                d, a, c = 0.0, pa[0], pa[0]
            else:
                d, a, c = closest_points(pa, pb)
            distances.append(SiteDistance(from_id=ia, to_id=ib, distance_mm=r1(d), a=_pt(a), b=_pt(c), overlaps=over))
            pair = f"{na} ({ia}) ja {nb} ({ib})"
            if over:
                _issue(issues, "SITE_BUILDINGS_OVERLAP", Severity.warning, f"Rakennukset {pair} ovat päällekkäin.", ib)
                continue
            if rules.min_building_distance_mm is not None and d < rules.min_building_distance_mm - 0.05:
                _issue(issues, "SITE_BUILDING_DISTANCE_BELOW_MIN", Severity.warning,
                       f"Rakennusten {pair} etäisyys on {_fmt(d)} mm; käyttäjän antama vähimmäisetäisyys on "
                       f"{_fmt(rules.min_building_distance_mm)} mm.", ib)
            if rules.fire_distance_mm is not None and d < rules.fire_distance_mm - 0.05:
                _issue(issues, "SITE_FIRE_DISTANCE_BELOW_USER_VALUE", Severity.warning,
                       f"Rakennusten {pair} etäisyys on {_fmt(d)} mm; käyttäjän antama paloturvallisuusetäisyys on "
                       f"{_fmt(rules.fire_distance_mm)} mm. Ohjelma ei määritä paloturvallisuusetäisyyksiä.", ib)

    total_fa = round(total_fa, 2)
    used_pct = None
    if rules.building_rights_m2 is not None:
        used_pct = round(total_fa / rules.building_rights_m2 * 100.0, 1)
        if total_fa > rules.building_rights_m2 + 1e-9:
            _issue(issues, "SITE_FLOOR_AREA_EXCEEDS_RIGHTS", Severity.warning,
                   f"Luonnoslaskennan kerrosala {total_fa:.2f} m² ylittää käyttäjän syöttämän rakennusoikeuden "
                   f"{rules.building_rights_m2:.2f} k-m².", None)
    if blds:
        _issue(issues, "SITE_FLOOR_AREA_PRELIMINARY", Severity.info,
               "Kerrosala on luonnoslaskenta (ulkopintojen ala × kerrosluku), ei kaavan mukainen kerrosala.", None)
    has_rules = any(getattr(rules, k) is not None for k in (
        "building_rights_m2", "min_boundary_distance_mm", "min_building_distance_mm", "fire_distance_mm",
        "max_floors", "max_height_mm"))
    if not has_rules:
        _issue(issues, "SITE_RULES_MISSING", Severity.info,
               "Kaavamääräyksiä tai rajoja ei ole syötetty; etäisyyksiä, kerroslukua ja rakennusoikeutta ei tarkistettu.",
               None)
    _issue(issues, "SITE_NOT_COMPLIANCE_CHECK", Severity.info, DISCLAIMER, None, suffix=False)

    res = SiteResult(
        disclaimer=DISCLAIMER, north_deg=site.north_deg, boundary_area_m2=b_area, boundary_perimeter_mm=b_perim,
        boundary_valid=b_valid, buildings=results, distances=distances, floor_area_total_m2=total_fa,
        floor_area_method=FLOOR_AREA_METHOD, floor_area_status=DataStatus.simulated,
        building_rights_m2=rules.building_rights_m2, building_rights_used_pct=used_pct, rules_status=rules.status,
        terrain_status=site.terrain.status if site.terrain is not None else None)
    return res, issues

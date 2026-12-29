"""Parvi, 1,5-kerros (polviseinä) ja katettu terassi (schema 1.6). LUONNOS: ei rakennelaskentaa.

Kutsutaan `validate.prepare`-funktiossa ennen kantavia rakenteita: `compute_loft` laskee parven alueen, välipohjan
korot, vapaat korkeudet (alueet, joissa vapaa korkeus ≥ rajat) ja terassikatosten geometrian. Kantavat osat
(välipohjapalkit, vaihtopalkit, kaide, katoksen pilarit, palkit ja parret) lisätään `structure.compute_structure`-
funktiossa (`add_loft_members`, `add_terrace_roof_members`), jolloin ne saavat saman käsittelyn kuin muut rakenneosat
(materiaalit, kustannukset, STRUCTURE_SIZING_REQUIRED). Speksi ilman loft-, knee_wall_mm- ja Terrace.roof-kenttiä ei
tuota mitään (aiempi tulos bitilleen ennallaan).

Kaikki oletukset (`LoftParams`, `TerraceRoofParams`) ovat SIMULOITUJA luonnosarvoja eivätkä valmistajan tai
viranomaisen arvoja. Poikkileikkaukset ja jaot luetaan rakennekirjaston luonnosoletuksista (system_defaults).
Ks. docs/GEOMETRY_ENGINE.md "Parvi ja 1,5-kerros" ja "Katettu terassi".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Literal, Optional

from .geometry.footprint import polygon_area, polygon_perimeter
from .geometry.rounding import fmt_mm, r1
from .model import (BuildingSpec, DataStatus, Issue, Library, LoftAccessResult, LoftRailing, LoftResult, LoftZone,
                    Point2, Point3, RoofLine, RoofPlane, RoofResult, RoomResult, Severity, Terrace, TerraceRoofResult)

if TYPE_CHECKING:  # pragma: no cover
    from .geometry.roof import RoofComputation
    from .structure import _Ctx
    from .validate import FloorPrep

Pt = tuple[float, float]
Side = Literal["-x", "+x", "-y", "+y"]


@dataclass(frozen=True)
class LoftParams:
    """Parven luonnosoletukset (SIMULOITU, ei valmistajan / viranomaisen arvoja; OPEN_QUESTIONS OQ-LOFT-001)."""
    floor_build_up_mm: float = 28.0        # lattialaudoitus vasojen päällä
    roof_build_up_mm: float = 250.0        # kattorakenne kattolinjan alla lappeen normaalin suunnassa (parsi + verhous)
    joist_bearing_mm: float = 100.0        # vasan tukipituus hirsiseinässä (lovi), kumpikin pää
    railing_height_mm: float = 1000.0      # kaiteen korkeus lattiapinnasta
    railing_render_mm: tuple[float, float] = (45.0, 95.0)   # käsijohteen piirtomitat (vain 3D)
    clear_height_thresholds_mm: tuple[float, float] = (1500.0, 2200.0)
    min_piece_mm: float = 100.0            # lyhyempiä vasan kappaleita ei muodosteta (aukon reunassa)


@dataclass(frozen=True)
class TerraceRoofParams:
    """Terassikatoksen luonnosoletukset (SIMULOITU; OQ-LOFT-004)."""
    shed_pitch_deg: float = 14.0           # oman pulpettikatoksen oletuskaltevuus
    min_clear_height_mm: float = 2000.0    # vapaan korkeuden luonnosraja terassin pinnasta palkin alapintaan (varoitus)
    adjacency_tol_mm: float = 150.0        # terassin reunan ja seinän ulkopinnan suurin väli, jotta katos liittyy seinään


DEFAULT_LOFT_PARAMS = LoftParams()
DEFAULT_TERRACE_ROOF_PARAMS = TerraceRoofParams()


def uses_loft(spec: BuildingSpec) -> bool:
    """Käyttääkö speksi schema 1.6:n kenttiä (parvi, polviseinä tai terassikatos)."""
    return spec.loft is not None or spec.knee_wall_mm is not None or any(t.roof is not None for t in spec.terraces)


def uses_loft_structure(spec: BuildingSpec) -> bool:
    """Tuottaako speksi kantavia osia parvesta tai terassikatoksesta (rakennekirjasto mukaan spec_hashiin)."""
    return spec.loft is not None or any(t.roof is not None for t in spec.terraces)


# ------------------------------------------------------------------ apurit

def _p2(x: float, y: float) -> Point2:
    return Point2(x=r1(x), y=r1(y))


def _p3(x: float, y: float, z: float) -> Point3:
    return Point3(x=r1(x), y=r1(y), z=r1(z))


def _r3(x: float) -> float:
    v = round(float(x), 3)
    return 0.0 if v == 0 else v


def _ccw(pts: list[Pt]) -> list[Pt]:
    a = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    return pts if a >= 0 else list(reversed(pts))


def _clip_halfplane(poly: list[Pt], f: Callable[[float, float], float]) -> list[Pt]:
    """Sutherland–Hodgman: monikulmion osa, jossa lineaarinen f(x, y) ≥ 0."""
    out: list[Pt] = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        fp, fq = f(*p), f(*q)
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _clip_rect(poly: list[Pt], x0: float, y0: float, x1: float, y1: float) -> list[Pt]:
    for f in (lambda x, y: x - x0, lambda x, y: x1 - x, lambda x, y: y - y0, lambda x, y: y1 - y):
        if len(poly) < 3:
            return []
        poly = _clip_halfplane(poly, f)
    return poly if len(poly) >= 3 else []


def _plane_fn(pl: RoofPlane) -> Optional[tuple[float, float, float]]:
    """Lappeen taso z = a·x + b·y + c (None, jos pystysuora / surkastunut)."""
    pts = pl.polygon
    if len(pts) < 3:
        return None
    a0 = pts[0]
    for i in range(1, len(pts) - 1):
        b0, c0 = pts[i], pts[i + 1]
        ux, uy, uz = b0.x - a0.x, b0.y - a0.y, b0.z - a0.z
        vx, vy, vz = c0.x - a0.x, c0.y - a0.y, c0.z - a0.z
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        if abs(nz) > 1e-9:
            a, b = -nx / nz, -ny / nz
            return a, b, a0.z - a * a0.x - b * a0.y
    return None


def _issue(out: list[Issue], code: str, sev: Severity, msg: str, eid: Optional[str]) -> None:
    if not any(i.code == code and i.entity_id == eid and i.message == msg for i in out):
        out.append(Issue(code=code, severity=sev, message=msg, entity_id=eid))


def _outer_rect(floors: list["FloorPrep"], roof_comp: Optional["RoofComputation"], spec: BuildingSpec
                ) -> Optional[tuple[float, float, float, float, str]]:
    """Päärungon ulkopintojen suorakaide ja harjan suunta: katon siipi A tai ulkoseinien suorakaide."""
    if roof_comp is not None and roof_comp.rects:
        r = roof_comp.rects[0]
        return r.x0, r.y0, r.x1, r.y1, r.ridge_axis
    if not floors:
        return None
    from .geometry.roof import _outer_bbox
    ext = [g for g in floors[0].geoms if g.is_exterior]
    bb = _outer_bbox(ext) if ext else None
    if bb is None:
        return None
    return (*bb, spec.roof.ridge_axis)


# ------------------------------------------------------------------ tulos ja geometria rakenteille

@dataclass
class _LoftGeo:
    axis: str                     # harjan suunta (u-akseli)
    u0: float                     # parven alue u-suunnassa (sisäpinnat)
    u1: float
    v0: float                     # sisäpinnat v-suunnassa (räystässeinät)
    v1: float
    joist_top: float
    floor_z: float
    bearing: float
    eave_walls: list[str]
    hole: Optional[tuple[float, float, float, float]]     # (u0, u1, v0, v1) välipohjan aukko
    railings: list[tuple[str, Pt, Pt]]
    railing_top: float
    flooring_m2: float
    joist_section: Optional[str]
    joist_spacing: Optional[float]


@dataclass
class _TerraceGeo:
    tid: str
    rtype: str
    side: Optional[Side]
    f: float                      # rakennuksen pinnan koordinaatti (side ≠ None) tai terassin reuna
    w0: float
    w1: float
    D: float
    level: float
    pitch: float
    o: float
    z_high: float                 # shed: z kohdassa d = 0; gable: räystäslinja; extension: z seinän pinnassa
    d_start: float                # lappeen alku d-suunnassa
    walls: list[str]
    frame: Side = "-y"            # (w, d)-kehyksen puoli (vapaasti seisovalla valittu)
    spec_roof: object = None


@dataclass
class LoftOutput:
    result: Optional[LoftResult] = None
    terrace_roofs: list[TerraceRoofResult] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    geo: Optional[_LoftGeo] = None
    terrace_geo: list[_TerraceGeo] = field(default_factory=list)


# ------------------------------------------------------------------ parvi

def _uv(axis: str, u: float, v: float) -> Pt:
    return (u, v) if axis == "x" else (v, u)


def _loft(spec: BuildingSpec, floors: list["FloorPrep"], roof_comp: Optional["RoofComputation"],
          out: LoftOutput, P: LoftParams) -> None:
    L = spec.loft
    assert L is not None
    issues = out.issues
    fp0 = floors[0] if floors and floors[0].geoms else None
    rect = _outer_rect(floors, roof_comp, spec) if fp0 is not None else None
    if fp0 is None or rect is None:
        _issue(issues, "LOFT_NO_BUILDING", Severity.warning,
               f"Parvea {L.id} ei muodostettu: rakennuksen ulkoseiniä (päärungon suorakaidetta) ei löydy.", L.id)
        return
    ext = [g for g in fp0.geoms if g.is_exterior]
    X0, Y0, X1, Y1, axis = rect
    t = max(g.thickness for g in ext)
    ix0, iy0, ix1, iy1 = X0 + t, Y0 + t, X1 - t, Y1 - t
    if ix1 - ix0 < 500 or iy1 - iy0 < 500:
        _issue(issues, "LOFT_NO_BUILDING", Severity.warning, f"Parvea {L.id} ei muodostettu: sisäala on liian pieni.",
               L.id)
        return
    U0, U1, V0, V1 = (ix0, ix1, iy0, iy1) if axis == "x" else (iy0, iy1, ix0, ix1)
    length = U1 - U0
    depth = L.depth_mm
    if L.side == "full":
        u0, u1 = U0, U1
    else:
        if depth is None:
            depth = length / 2
            _issue(issues, "LOFT_DEPTH_DEFAULT", Severity.info,
                   f"Parven {L.id} syvyyttä ei annettu: luonnoksessa puolet sisäpituudesta ({fmt_mm(depth)} mm).", L.id)
        if depth > length:
            _issue(issues, "LOFT_DEPTH_CLIPPED", Severity.warning,
                   f"Parven {L.id} syvyys {fmt_mm(depth)} mm ylittää sisäpituuden {fmt_mm(length)} mm; rajattu.", L.id)
            depth = length
        u0, u1 = (U0, U0 + depth) if L.side == "start" else (U1 - depth, U1)
    open_edges: list[Side] = []
    if u1 < U1 - 1.0:
        open_edges.append("+x" if axis == "x" else "+y")
    if u0 > U0 + 1.0:
        open_edges.append("-x" if axis == "x" else "-y")

    lay = fp0.layouts
    ground = max(lay[g.id].ground_top for g in ext)
    wall_top = roof_comp.base_z if roof_comp is not None and roof_comp.result is not None else \
        max(lay[g.id].top_z for g in ext)
    fbu = L.floor_build_up_mm if L.floor_build_up_mm is not None else P.floor_build_up_mm
    rbu = L.roof_build_up_mm if L.roof_build_up_mm is not None else P.roof_build_up_mm
    if L.floor_z_mm is not None:
        floor_z = float(L.floor_z_mm)
        joist_top = floor_z - fbu
        fz_status = DataStatus.user_entered
    else:
        joist_top = ground
        floor_z = ground + fbu
        fz_status = DataStatus.simulated
    if L.floor_z_mm is not None and joist_top < ground - 1.0:
        interior = [g.id for g in fp0.geoms if not g.is_exterior and lay[g.id].top_z > joist_top + 1.0]
        if interior:
            _issue(issues, "LOFT_BELOW_INTERIOR_WALLS", Severity.warning,
                   f"Parven {L.id} välipohja (vasojen yläpinta {fmt_mm(joist_top)} mm) on väliseinien "
                   f"{', '.join(sorted(interior))} yläpinnan alapuolella; väliseinät tai välipohja on sovitettava.", L.id)

    region = [(u0, V0), (u1, V0), (u1, V1), (u0, V1)]
    region_xy = _ccw([_uv(axis, u, v) for u, v in region])
    rx0, ry0 = min(p[0] for p in region_xy), min(p[1] for p in region_xy)
    rx1, ry1 = max(p[0] for p in region_xy), max(p[1] for p in region_xy)

    # kulkuaukko
    hole: Optional[tuple[float, float, float, float]] = None
    acc_res: Optional[LoftAccessResult] = None
    gaps: dict[str, list[tuple[float, float]]] = {}
    if L.access is not None:
        a = L.access
        ax0, ax1 = a.x_mm - a.size_x_mm / 2, a.x_mm + a.size_x_mm / 2
        ay0, ay1 = a.y_mm - a.size_y_mm / 2, a.y_mm + a.size_y_mm / 2
        au0, au1, av0, av1 = (ax0, ax1, ay0, ay1) if axis == "x" else (ay0, ay1, ax0, ax1)
        hu0, hu1, hv0, hv1 = max(au0, u0), min(au1, u1), max(av0, V0), min(av1, V1)
        hole_poly = None
        if hu1 - hu0 > 1.0 and hv1 - hv0 > 1.0:
            hole = (hu0, hu1, hv0, hv1)
            hole_poly = [_p2(*p) for p in _ccw([_uv(axis, u, v) for u, v in
                                                ((hu0, hv0), (hu1, hv0), (hu1, hv1), (hu0, hv1))])]
        gap_total = 0.0
        for e in open_edges:
            ue = u1 if e.startswith("+") else u0
            if au0 <= ue + 1.0 and au1 >= ue - 1.0 and min(av1, V1) - max(av0, V0) > 1.0:
                gaps.setdefault(e, []).append((max(av0, V0), min(av1, V1)))
                gap_total += min(av1, V1) - max(av0, V0)
        if hole is None and not gaps:
            _issue(issues, "LOFT_ACCESS_OUTSIDE", Severity.warning,
                   f"Parven {L.id} kulkuaukko ({a.kind}) ei ole parven alueella eikä sen avoimella reunalla.", L.id)
        acc_res = LoftAccessResult(
            kind=a.kind, polygon=[_p2(*p) for p in _ccw([(ax0, ay0), (ax1, ay0), (ax1, ay1), (ax0, ay1)])],
            hole=hole_poly, hole_area_m2=_r3((hole[1] - hole[0]) * (hole[3] - hole[2]) / 1e6) if hole else 0.0,
            railing_gap_mm=r1(gap_total))
        if hole is not None and a.kind == "stair":
            _issue(issues, "LOFT_STAIR_OPENING_RAILING", Severity.info,
                   f"Parven {L.id} porrasaukon kaide ja portaan mitat suunniteltava (vain aukkovaraus mallissa).", L.id)
    else:
        _issue(issues, "LOFT_ACCESS_MISSING", Severity.warning,
               f"Parvelle {L.id} ei ole merkitty kulkua (tikkaat / porras); lisää kulkuaukko (set_loft access).", L.id)

    # kaiteet avoimilla reunoilla (kulkuaukon kohdalle aukko)
    rail_h = L.railing_height_mm if L.railing_height_mm is not None else P.railing_height_mm
    railings: list[tuple[str, Pt, Pt]] = []
    if open_edges and L.railing:
        k = 0
        for e in sorted(open_edges):
            ue = u1 if e.startswith("+") else u0
            segs = [(V0, V1)]
            for g0, g1 in sorted(gaps.get(e, [])):
                nxt = []
                for s0, s1 in segs:
                    if g1 <= s0 or g0 >= s1:
                        nxt.append((s0, s1))
                        continue
                    if g0 - s0 > 1.0:
                        nxt.append((s0, g0))
                    if s1 - g1 > 1.0:
                        nxt.append((g1, s1))
                segs = nxt
            for s0, s1 in segs:
                k += 1
                railings.append((f"{L.id}-RL{k}", _uv(axis, ue, s0), _uv(axis, ue, s1)))
    elif open_edges:
        _issue(issues, "LOFT_RAILING_MISSING", Severity.warning,
               f"Parven {L.id} avoimella reunalla ei ole kaidetta (railing = false): putoamissuojaus puuttuu.", L.id)

    area_mm2 = (u1 - u0) * (V1 - V0) - ((hole[1] - hole[0]) * (hole[3] - hole[2]) if hole else 0.0)

    # vapaat korkeudet katon lappeista
    rr: Optional[RoofResult] = roof_comp.result if roof_comp is not None else None
    zones: list[LoftZone] = []
    cmax: Optional[float] = None
    usable = full = None
    if rr is None:
        _issue(issues, "LOFT_NO_ROOF", Severity.warning,
               f"Parven {L.id} vapaata korkeutta ei laskettu: katon geometriaa ei muodostettu.", L.id)
    else:
        pieces: list[tuple[list[Pt], tuple[float, float, float], float]] = []
        for pl in rr.planes:
            fn = _plane_fn(pl)
            if fn is None:
                continue
            poly = _clip_rect(_ccw([(p.x, p.y) for p in pl.polygon]), rx0, ry0, rx1, ry1)
            if len(poly) < 3 or polygon_area(poly) < 1.0:
                continue
            off = rbu / math.cos(math.radians(pl.slope_deg))
            pieces.append((poly, fn, off))
            for x, y in poly:
                h = fn[0] * x + fn[1] * y + fn[2] - off - floor_z
                cmax = h if cmax is None else max(cmax, h)
        for thr in P.clear_height_thresholds_mm:
            polys: list[list[Point2]] = []
            area = 0.0
            for poly, fn, off in pieces:
                c = fn[2] - off - floor_z - thr
                clipped = _clip_halfplane(poly, lambda x, y, fn=fn, c=c: fn[0] * x + fn[1] * y + c)
                if len(clipped) >= 3 and polygon_area(clipped) > 1.0:
                    area += polygon_area(clipped)
                    polys.append([_p2(*p) for p in _ccw(clipped)])
            if hole is not None:
                # välipohjan aukko vähennetään (aukon ja vyöhykkeen leikkaus)
                hx = [_uv(axis, u, v) for u, v in ((hole[0], hole[2]), (hole[1], hole[3]))]
                hx0, hx1 = sorted((hx[0][0], hx[1][0]))
                hy0, hy1 = sorted((hx[0][1], hx[1][1]))
                for poly, fn, off in pieces:
                    c = fn[2] - off - floor_z - thr
                    inner = _clip_rect(poly, hx0, hy0, hx1, hy1)
                    cl = _clip_halfplane(inner, lambda x, y, fn=fn, c=c: fn[0] * x + fn[1] * y + c) if inner else []
                    if len(cl) >= 3:
                        area -= polygon_area(cl)
            zones.append(LoftZone(min_clear_height_mm=thr, polygons=polys, area_m2=_r3(max(area, 0.0) / 1e6)))
        usable = zones[0].area_m2 if zones else None
        full = zones[1].area_m2 if len(zones) > 1 else None
        if cmax is not None and cmax < P.clear_height_thresholds_mm[0]:
            _issue(issues, "LOFT_LOW_HEADROOM", Severity.warning,
                   f"Parven {L.id} suurin vapaa korkeus on {fmt_mm(cmax)} mm (alle {fmt_mm(P.clear_height_thresholds_mm[0])} "
                   "mm): parvi on käytännössä varastotila. Nosta polviseinää tai kattokulmaa.", L.id)

    # huoneet
    rooms: list[RoomResult] = []
    for rm in L.rooms:
        pts = [(p.x, p.y) for p in rm.polygon]
        rooms.append(RoomResult(room_id=rm.id, floor_id=L.id, name=rm.name, function=rm.function,
                                area_m2=_r3(abs(polygon_area(pts)) / 1e6), perimeter_mm=r1(polygon_perimeter(pts))))
        if any(x < rx0 - 50 or x > rx1 + 50 or y < ry0 - 50 or y > ry1 + 50 for x, y in pts):
            _issue(issues, "LOFT_ROOM_OUTSIDE", Severity.warning,
                   f"Parven huone {rm.id} ulottuu parven alueen ulkopuolelle.", rm.id)

    eave_axis = axis
    eave_walls = sorted(g.id for g in ext if g.axis == eave_axis)
    out.geo = _LoftGeo(axis=axis, u0=u0, u1=u1, v0=V0, v1=V1, joist_top=joist_top, floor_z=floor_z,
                       bearing=P.joist_bearing_mm, eave_walls=eave_walls, hole=hole, railings=railings,
                       railing_top=floor_z + rail_h, flooring_m2=area_mm2 / 1e6,
                       joist_section=L.joist_section, joist_spacing=L.joist_spacing_mm)

    # aukot räystässeinillä vasojen kohdalla
    for g in ext:
        if g.axis != eave_axis:
            continue
        for o in fp0.openings.get(g.id, []):
            s_lo, s_hi = o.offset_mm, o.offset_mm + o.width_mm
            p_lo, p_hi = g.point_at(s_lo), g.point_at(s_hi)
            c_lo = p_lo[0] if axis == "x" else p_lo[1]
            c_hi = p_hi[0] if axis == "x" else p_hi[1]
            if min(max(c_lo, c_hi), u1) - max(min(c_lo, c_hi), u0) > 1.0 and \
                    o.sill_mm + o.height_mm > joist_top - 250.0:
                _issue(issues, "LOFT_JOISTS_AT_OPENING", Severity.warning,
                       f"Aukko {o.id} on räystässeinällä {g.id} parven välipohjapalkkien tasolla; vasojen tuenta "
                       "aukon kohdalla (vaihtopalkki / sijainti) suunniteltava.", o.id)

    notes = ["Luonnos: välipohjapalkit (vasat) räystässeinien varassa, lovettu hirteen (lovia ei mallinneta hirsien "
             "työstöihin); ei rakennelaskentaa.",
             f"Vapaa korkeus = kattolinja − kattorakenne {fmt_mm(rbu)} mm (lappeen normaalin suunnassa) − lattiapinta "
             f"{fmt_mm(floor_z)} mm; rajat {', '.join(fmt_mm(x) for x in P.clear_height_thresholds_mm)} mm (luonnos)."]
    if spec.knee_wall_mm:
        notes.append(f"Polviseinä {fmt_mm(spec.knee_wall_mm)} mm korottaa ulkoseiniä; väliseinät jäävät alakerran "
                     "korkeuteen.")
    out.result = LoftResult(
        loft_id=L.id, kind=L.kind, side=L.side, region=[_p2(*p) for p in region_xy], open_edges=sorted(open_edges),
        ground_storey_top_z_mm=r1(ground), joist_top_z_mm=r1(joist_top), floor_z_mm=r1(floor_z),
        floor_z_status=fz_status, floor_build_up_mm=r1(fbu), roof_build_up_mm=r1(rbu), wall_top_z_mm=r1(wall_top),
        knee_wall_mm=spec.knee_wall_mm, knee_height_above_floor_mm=r1(wall_top - floor_z),
        gross_area_m2=_r3(area_mm2 / 1e6), clear_height_max_mm=r1(cmax) if cmax is not None else None, zones=zones,
        usable_area_m2=usable, full_height_area_m2=full,
        railing_height_mm=r1(rail_h) if railings else None,
        railings=[LoftRailing(id=i, start=_p2(*a), end=_p2(*b), length_mm=r1(math.dist(a, b))) for i, a, b in railings],
        access=acc_res, rooms=rooms, notes=notes)
    _issue(issues, "LOFT_GEOMETRY_SIMULATED", Severity.info,
           f"Parven {L.id} geometria on luonnos: lattiarakenne {fmt_mm(fbu)} mm, kattorakenne {fmt_mm(rbu)} mm, kaide "
           f"{fmt_mm(rail_h)} mm ja vapaan korkeuden rajat ovat simuloituja oletuksia (ei rakennelaskentaa).", L.id)
    _issue(issues, "LOFT_REGULATIONS_NOT_CHECKED", Severity.info,
           "Parven / yläkerran kaiteen korkeutta, portaan mittoja, poistumisteitä, huonekorkeusvaatimuksia ja "
           "paloturvallisuutta ei tarkisteta; ohjelma ei väitä määräystenmukaisuutta.", L.id)
    _issue(issues, "LOFT_JOIST_POCKETS_NOT_MACHINED", Severity.blocks_production,
           f"Parven {L.id} välipohjapalkkien tukeutumista hirsiseinään (lovet, painumavara) ei ole mallinnettu hirsien "
           "työstöihin; liitos vahvistettava valmistajalta. Tuotanto estetty.", L.id)


def add_loft_members(c: "_Ctx", lft: LoftOutput) -> None:
    """Välipohjapalkit, vaihto- ja reunapalkit sekä kaiteen käsijohde rakenteisiin (source = loft)."""
    from .structure import _defaults, _sec_or_default, _spacing, positions
    from .model import StructureMaterial
    G = lft.geo
    spec = c.spec
    if G is None or spec.loft is None:
        return
    lid = spec.loft.id
    sec = _sec_or_default(c, G.joist_section, "joists", "member_section", f"Parven {lid} välipohjapalkit", lid)
    spacing = _spacing(c, "joists", G.joist_spacing, lid)
    w = float(sec.width_mm) if sec else c.render_w

    def P(u: float, v: float, z: float) -> tuple[float, float, float]:
        x, y = _uv(G.axis, u, v)
        return (x, y, z)

    va, vb = G.v0 - G.bearing, G.v1 + G.bearing
    span = G.v1 - G.v0
    n_joists = 0
    if spacing is not None:
        pos = positions(G.u0 + w / 2, G.u1 - w / 2, spacing)
        H = G.hole
        if H is not None:
            # vaihtopalkit (trimmers) aukon molemmin puolin, jos aukko ei ole parven reunalla
            extra = [u for u in (H[0] - w / 2, H[1] + w / 2) if G.u0 + w / 2 - 1 <= u <= G.u1 - w / 2 + 1]
            pos = sorted(set([round(u, 3) for u in pos if not (H[0] - w < u < H[1] + w)] + [round(u, 3) for u in extra]))
        k = 0
        for u in pos:
            k += 1
            kind = "trimmer" if H is not None and (abs(u - (H[0] - w / 2)) < 1e-3 or abs(u - (H[1] + w / 2)) < 1e-3) \
                else "floor_joist"
            c.box(f"LF-{lid}-J{k:02d}", kind, sec, P(u, va, G.joist_top), P(u, vb, G.joist_top), (0.0, 0.0, 1.0),
                  source="loft", span=span, pitch=0.0, depends=G.eave_walls)
            n_joists += 1
        if H is not None:
            # aukon kohdan katkaistut vasat ja otsapalkit (headers)
            cut = positions(max(H[0], G.u0) + w / 2, min(H[1], G.u1) - w / 2, spacing) if H[1] - H[0] > 2 * w else []
            hk = 0
            for v_edge, sgn in ((H[2], -1.0), (H[3], 1.0)):
                if (sgn < 0 and v_edge <= G.v0 + 1.0) or (sgn > 0 and v_edge >= G.v1 - 1.0):
                    continue
                hk += 1
                vh = v_edge + sgn * w / 2
                c.box(f"LF-{lid}-H{hk}", "header", sec, P(H[0] - w, vh, G.joist_top), P(H[1] + w, vh, G.joist_top),
                      (0.0, 0.0, 1.0), source="loft", span=H[1] - H[0], pitch=0.0)
                c.connector("loft", "beam_bracket", 2)
                for i, u in enumerate(cut, start=1):
                    a, b = (va, v_edge - w) if sgn < 0 else (v_edge + w, vb)
                    if b - a < DEFAULT_LOFT_PARAMS.min_piece_mm:
                        continue
                    c.box(f"LF-{lid}-C{hk}{i:02d}", "floor_joist", sec, P(u, a, G.joist_top), P(u, b, G.joist_top),
                          (0.0, 0.0, 1.0), source="loft", span=abs(b - a), pitch=0.0, depends=G.eave_walls)
        c.sizing_targets.append((f"{lid}:floor_joist", "floor_joist", sec, span, spacing))
        c.hint(f"{lid}:floor_joist", "floor", spacing)
    rw, rh = DEFAULT_LOFT_PARAMS.railing_render_mm
    for rid, a, b in G.railings:
        m = c.box(f"LF-{rid}", "railing", None, (a[0], a[1], G.railing_top), (b[0], b[1], G.railing_top),
                  (0.0, 0.0, 1.0), source="loft", depends=[lid])
        m.render_width_mm, m.render_height_mm = rw, rh
        m.start = _p3(a[0], a[1], G.railing_top - rh / 2)
        m.end = _p3(b[0], b[1], G.railing_top - rh / 2)
    rail_len = sum(math.dist(a, b) for _, a, b in G.railings) / 1000.0
    c.extra_materials.append(StructureMaterial(
        key=f"loft:misc:loft_flooring", group="loft", category="misc", ref="loft_flooring",
        description=f"Parven {lid} lattia (laudoitus vasojen päällä)", quantity=round(G.flooring_m2, 3), unit="m2",
        note="Luonnosmäärä: parven ala − välipohjan aukko."))
    if rail_len > 0:
        c.extra_materials.append(StructureMaterial(
            key=f"loft:misc:loft_railing", group="loft", category="misc", ref="loft_railing",
            description=f"Parven {lid} kaide", quantity=round(rail_len, 3), unit="jm",
            note="Luonnosmäärä: avoimien reunojen pituus − kulkuaukko. Kaiteen rakenne suunniteltava."))
    _ = (_defaults, n_joists)


# ------------------------------------------------------------------ terassikatos

def _terrace_side(t: Terrace, ext: list, tol: float) -> tuple[Optional[Side], float, list[str], float]:
    """Terassin reuna, joka on ulkoseinän ulkopintaa vasten: (puoli, pinnan koordinaatti, seinät, limitys mm)."""
    xs, ys = [p.x for p in t.polygon], [p.y for p in t.polygon]
    tx0, tx1, ty0, ty1 = min(xs), max(xs), min(ys), max(ys)
    best: tuple[Optional[Side], float, list[str], float] = (None, 0.0, [], 0.0)
    for side in ("+y", "-y", "+x", "-x"):
        edge = {"+y": ty1, "-y": ty0, "+x": tx1, "-x": tx0}[side]
        axis = "x" if side.endswith("y") else "y"
        r0, r1_ = (tx0, tx1) if axis == "x" else (ty0, ty1)
        walls, ov, face = [], 0.0, None
        for g in ext:
            if g.axis != axis:
                continue
            c = g.wall.start.y if axis == "x" else g.wall.start.x
            fc = c - g.thickness / 2 if side.startswith("+") else c + g.thickness / 2
            if abs(fc - edge) > tol:
                continue
            a0, a1 = sorted((g.wall.start.x, g.wall.end.x) if axis == "x" else (g.wall.start.y, g.wall.end.y))
            o = min(a1 + g.thickness / 2, r1_) - max(a0 - g.thickness / 2, r0)
            if o > 1.0:
                walls.append(g.id)
                ov += o
                face = fc
        if walls and ov > best[3] + 1.0:
            best = (side, float(face), sorted(walls), ov)
    return best


def _wd(side: Side, f: float, w: float, d: float) -> Pt:
    return {"+y": (w, f - d), "-y": (w, f + d), "+x": (f - d, w), "-x": (f + d, w)}[side]


def _ed(side: Side) -> Pt:
    return {"+y": (0.0, -1.0), "-y": (0.0, 1.0), "+x": (-1.0, 0.0), "-x": (1.0, 0.0)}[side]


def _terrace_roofs(spec: BuildingSpec, floors: list["FloorPrep"], roof_comp: Optional["RoofComputation"],
                   out: LoftOutput, P: TerraceRoofParams) -> None:
    from .fittings import _roof_z_at
    fp0 = floors[0] if floors and floors[0].geoms else None
    ext = [g for g in fp0.geoms if g.is_exterior] if fp0 is not None else []
    rr = roof_comp.result if roof_comp is not None else None
    wall_top = (roof_comp.base_z if rr is not None else
                max((fp0.layouts[g.id].top_z for g in ext), default=float(spec.target_wall_height_mm))
                if fp0 is not None else float(spec.target_wall_height_mm))
    issues = out.issues
    for t in spec.terraces:
        tr = t.roof
        if tr is None:
            continue
        if len(t.polygon) < 3:
            continue
        xs, ys = [p.x for p in t.polygon], [p.y for p in t.polygon]
        tx0, tx1, ty0, ty1 = min(xs), max(xs), min(ys), max(ys)
        if abs(polygon_area([(p.x, p.y) for p in t.polygon]) - (tx1 - tx0) * (ty1 - ty0)) > 1.0:
            _issue(issues, "TERRACE_ROOF_BBOX", Severity.info,
                   f"Terassin {t.id} katos lasketaan terassin ympäröivän suorakaiteen mukaan (monikulmio ei ole "
                   "suorakaide).", t.id)
        side, face, walls, _ = _terrace_side(t, ext, P.adjacency_tol_mm)
        rtype = tr.type
        main_pitch = float(rr.pitch_deg) if rr is not None and rr.pitch_deg > 0 else float(spec.roof.pitch_deg)
        eave_side = False
        z_face = wall_top
        if side is not None:
            w_mid = ((tx0 + tx1) / 2) if side.endswith("y") else ((ty0 + ty1) / 2)
            zo = _roof_z_at(rr, *_wd(side, face, w_mid, 1.0))
            zi = _roof_z_at(rr, *_wd(side, face, w_mid, -1.0))
            eave_side = zo is not None and zi is not None and zo < zi - 1e-6
            zf = _roof_z_at(rr, *_wd(side, face, w_mid, 0.0))
            if zf is not None:
                z_face = min(zf, wall_top) if eave_side else wall_top
        if rtype == "extension" and (side is None or not eave_side or rr is None or rr.type.value == "flat"):
            _issue(issues, "TERRACE_ROOF_EXTENSION_UNSUPPORTED", Severity.warning,
                   f"Terassin {t.id} katosta ei voi tehdä päärakennuksen lappeen jatkeena (terassi ei ole kaltevan "
                   "katon räystässivulla); katos lasketaan omana pulpettina.", t.id)
            rtype = "shed"
        if tr.pitch_deg is not None:
            pitch, p_status = float(tr.pitch_deg), DataStatus.user_entered
        elif rtype == "shed":
            pitch, p_status = P.shed_pitch_deg, DataStatus.simulated
        else:
            pitch, p_status = main_pitch, DataStatus.simulated
        if rtype == "extension" and abs(pitch - main_pitch) > 1e-6:
            _issue(issues, "TERRACE_ROOF_PITCH_FROM_MAIN", Severity.info,
                   f"Terassin {t.id} katos on päärakennuksen lappeen jatke: kaltevuus {main_pitch:g}° (annettu "
                   f"{pitch:g}° ohitetaan).", t.id)
            pitch = main_pitch
        o = float(tr.overhang_mm)
        tan_p = math.tan(math.radians(pitch))
        if side is not None:
            sd: Side = side
            f = face
            w0, w1 = (tx0, tx1) if sd.endswith("y") else (ty0, ty1)
            far = {"+y": ty0, "-y": ty1, "+x": tx0, "-x": tx1}[sd]
            D = abs(far - f)
            d_start = 0.0
        else:
            # vapaasti seisova: w pidemmän sivun suuntaan, korkea reuna pienemmällä koordinaatilla
            if tx1 - tx0 >= ty1 - ty0:
                sd, f, w0, w1, D = "-y", ty0, tx0, tx1, ty1 - ty0
            else:
                sd, f, w0, w1, D = "-x", tx0, ty0, ty1, tx1 - tx0
            d_start = -o
            _issue(issues, "TERRACE_ROOF_FREESTANDING", Severity.info,
                   f"Terassi {t.id} ei ole rakennuksen seinää vasten: katos on vapaasti seisova (pilarit kaikilla "
                   "kantavilla sivuilla); jäykistys suunniteltava.", t.id)
        if tr.eave_z_mm is not None:
            z_high = float(tr.eave_z_mm)
        elif side is not None and eave_side and rr is not None:
            z_high = rr.eave_z_mm if rtype != "extension" else z_face
        else:
            z_high = wall_top
        if rtype == "extension":
            z_high = z_face
            d_start = max(0.0, float(rr.overhang_mm)) if rr is not None else 0.0
        out.terrace_geo.append(_TerraceGeo(tid=t.id, rtype=rtype, side=sd if side is not None else None, f=f, w0=w0,
                                           w1=w1, D=D, level=float(t.level_mm), pitch=pitch, o=o, z_high=z_high,
                                           d_start=d_start, walls=walls, frame=sd, spec_roof=tr))
        g = out.terrace_geo[-1]
        planes, lines = _terrace_planes(g, sd, tan_p)
        area = sum(pl.area_m2 for pl in planes)
        plan = sum(pl.plan_area_m2 for pl in planes)
        zs = [p.z for pl in planes for p in pl.polygon]
        if not planes:
            _issue(issues, "TERRACE_ROOF_EMPTY", Severity.warning,
                   f"Terassin {t.id} katos jää päärakennuksen räystään alle (terassi kapeampi kuin räystäs); katosta ei "
                   "muodostettu.", t.id)
        notes = [f"Luonnos: kaltevuus {pitch:g}° ({'annettu' if p_status == DataStatus.user_entered else 'oletus'}), "
                 f"räystäs {fmt_mm(o)} mm; pilarit, palkit ja parret rakennekirjaston luonnosoletuksilla."]
        if rtype == "gable" and side is not None and rr is not None:
            ridge = g.z_high + (w1 - w0) / 2 * tan_p
            zj = _roof_z_at(rr, *_wd(sd, f, (w0 + w1) / 2, 1.0))
            if zj is not None and ridge > zj + 1.0:
                _issue(issues, "TERRACE_ROOF_JUNCTION", Severity.warning,
                       f"Terassin {t.id} katoksen harja ({fmt_mm(ridge)} mm) nousee päärakennuksen katon yläpuolelle "
                       f"liittymässä ({fmt_mm(zj)} mm): kattojen liittymä (laakso / pellitys) suunniteltava.", t.id)
        if side is not None and eave_side and rtype == "shed":
            notes.append("Pulpettikatos alkaa päärakennuksen räystään korosta seinän pinnassa (räystään alla).")
        out.terrace_roofs.append(TerraceRoofResult(
            terrace_id=t.id, type=rtype, requested_type=tr.type, pitch_deg=pitch, pitch_status=p_status,
            overhang_mm=r1(o), attached_side=side, attached_wall_ids=walls, planes=planes, lines=lines,
            area_m2=_r3(area), plan_area_m2=_r3(plan), high_z_mm=r1(max(zs) if zs else g.z_high),
            eave_z_mm=r1(min(zs) if zs else g.z_high), notes=notes))
    if out.terrace_roofs:
        _issue(issues, "TERRACE_ROOF_SIMULATED", Severity.info,
               "Terassikatosten geometria, oletuskaltevuus ja rakenteet ovat luonnosarvoja (ei rakennelaskentaa, ei "
               "kattoliittymien detaljeja).", spec.id)


def _terrace_planes(g: _TerraceGeo, sd: Side, tan_p: float) -> tuple[list[RoofPlane], list[RoofLine]]:
    planes: list[RoofPlane] = []
    lines: list[RoofLine] = []
    cos_p = math.cos(math.atan(tan_p))
    o = g.o
    pid = f"TR-{g.tid}"

    def add_plane(name: str, quad_wd: list[Pt], zf: Callable[[float, float], float]) -> None:
        pts = [(w, d, zf(w, d)) for w, d in quad_wd]
        xy = [_wd(sd, g.f, w, d) for w, d, _ in pts]
        plan = abs(polygon_area(xy))
        if plan < 1.0:
            return
        sgn = sum(xy[i][0] * xy[(i + 1) % len(xy)][1] - xy[(i + 1) % len(xy)][0] * xy[i][1] for i in range(len(xy)))
        poly = [_p3(x, y, z) for (x, y), (_, _, z) in zip(xy, pts)]
        if sgn < 0:
            poly.reverse()
        planes.append(RoofPlane(id=f"{pid}-{name}", wing_id=pid, kind="slope", polygon=poly,
                                slope_deg=round(math.degrees(math.atan(tan_p)), 6), plan_area_m2=_r3(plan / 1e6),
                                area_m2=_r3(plan / cos_p / 1e6)))

    def add_line(kind: str, name: str, a: tuple[float, float, float], b: tuple[float, float, float]) -> None:
        pa, pb = _wd(sd, g.f, a[0], a[1]), _wd(sd, g.f, b[0], b[1])
        lines.append(RoofLine(id=f"{pid}-{name}", kind=kind, wing_id=pid, start=_p3(pa[0], pa[1], a[2]),
                              end=_p3(pb[0], pb[1], b[2]), length_mm=r1(math.dist((*pa, a[2]), (*pb, b[2])))))

    wl, wr = g.w0 - o, g.w1 + o
    d1 = g.D + o
    if g.rtype in ("shed", "extension"):
        if d1 - g.d_start <= 1.0:
            return planes, lines
        z0 = g.z_high + (0.0 if g.rtype == "shed" else 0.0)

        def zf(w: float, d: float) -> float:
            return z0 - d * tan_p
        add_plane("S1", [(wl, g.d_start), (wr, g.d_start), (wr, d1), (wl, d1)], zf)
        add_line("eave", "E1", (wl, d1, zf(0, d1)), (wr, d1, zf(0, d1)))
    else:
        wm = (g.w0 + g.w1) / 2
        half = (g.w1 - g.w0) / 2
        ze = g.z_high
        zr = ze + half * tan_p

        def zl(w: float, d: float) -> float:
            return ze + (w - g.w0) * tan_p

        def zr_(w: float, d: float) -> float:
            return ze + (g.w1 - w) * tan_p
        add_plane("S1", [(wl, g.d_start), (wm, g.d_start), (wm, d1), (wl, d1)], zl)
        add_plane("S2", [(wm, g.d_start), (wr, g.d_start), (wr, d1), (wm, d1)], zr_)
        add_line("ridge", "R1", (wm, g.d_start, zr), (wm, d1, zr))
        add_line("eave", "E1", (wl, g.d_start, ze - o * tan_p), (wl, d1, ze - o * tan_p))
        add_line("eave", "E2", (wr, g.d_start, ze - o * tan_p), (wr, d1, ze - o * tan_p))
    return planes, lines


def add_terrace_roof_members(c: "_Ctx", lft: LoftOutput) -> None:
    """Terassikatosten pilarit, palkit, parret ja harjapalkki rakenteisiin (source = terrace_roof)."""
    from .structure import _defaults, _sec_or_default, positions
    from .model import StructureMaterial
    for g, res in zip(lft.terrace_geo, lft.terrace_roofs):
        tr = g.spec_roof
        tid = g.tid
        if not res.planes:
            continue
        sd: Side = g.frame
        psec = _sec_or_default(c, tr.post_section, "open_side", "column_section", f"Terassin {tid} katoksen pilarit", tid)
        bsec = _sec_or_default(c, tr.beam_section, "open_side", "beam_section", f"Terassin {tid} katoksen palkit", tid)
        rsec = _sec_or_default(c, tr.rafter_section, "rafters", "member_section", f"Terassin {tid} katoksen parret", tid)
        # seinään liittyvä matalampi katos: kinostumaoletus; lappeen jatkeella ei korkeuseroa
        lk = "canopy_drift" if g.side is not None and g.rtype != "extension" else "canopy"
        bw = (g.D / 2 if g.rtype != "gable" else (g.w1 - g.w0) / 4) + g.o        # palkin kuormitusleveys
        psp = tr.post_spacing_mm or _num(_defaults(c, "open_side").get("column_spacing_mm"))
        rsp = tr.rafter_spacing_mm or _num(_defaults(c, "rafters").get("spacing_mm"))
        if psp is None or rsp is None:
            c.issue("STRUCTURE_DEFAULTS_MISSING", Severity.warning,
                    f"Terassin {tid} katos: rakennekirjastossa ei ole pilarivälin tai parsijaon oletusta; anna "
                    "post_spacing_mm ja rafter_spacing_mm.", tid)
            continue
        pw = float(psec.width_mm) if psec else c.render_w
        bh = float(bsec.height_mm) if bsec else c.render_h
        rw = float(rsec.width_mm) if rsec else c.render_w
        rh = float(rsec.height_mm) if rsec else c.render_h
        tan_p = math.tan(math.radians(g.pitch))
        cos_p, sin_p = math.cos(math.radians(g.pitch)), math.sin(math.radians(g.pitch))
        rv = rh / cos_p                        # parren pystykorkeus
        ex, ey = _ed(sd)
        W = lambda w, d, z: (*_wd(sd, g.f, w, d), z)      # noqa: E731
        deps = [f"TR-{tid}-S1"] + ([f"TR-{tid}-S2"] if g.rtype == "gable" else [])
        posts: list[str] = []
        min_clear: Optional[float] = None

        def post_line(prefix: str, a: tuple[float, float], b: tuple[float, float], top_fn) -> list[str]:
            """Pilarit suoralla (w, d)-pisteestä a pisteeseen b (tasajako ≤ psp) ja palkki niiden päällä."""
            nonlocal min_clear
            L = math.dist(a, b)
            ids: list[str] = []
            for k, s in enumerate(positions(pw / 2, L - pw / 2, psp), start=1):
                w = a[0] + (b[0] - a[0]) * s / L
                d = a[1] + (b[1] - a[1]) * s / L
                top = top_fn(w, d) - bh
                if top <= g.level + 100:
                    continue
                pid = f"TR-{tid}-{prefix}P{k}"
                x, y = _wd(sd, g.f, w, d)
                c.box(pid, "column", psec, (x, y, g.level), (x, y, top), (0.0, 1.0, 0.0), source="terrace_roof",
                      top_line=False, depends=[f"TR-{tid}-{prefix}B"])
                c.connector("terrace_roof", "column_base", 1)
                c.connector("terrace_roof", "column_cap", 1)
                c.sizing_targets.append((pid, "column", psec, top - g.level, None))
                c.hint(pid, lk, bw, pitch=g.pitch, area_mm2=bw * psp * 1.25)      # 1,25: jatkuvan palkin välituki
                ids.append(pid)
                min_clear = (top - g.level) if min_clear is None else min(min_clear, top - g.level)
            za, zb = top_fn(*a) - bh / 2, top_fn(*b) - bh / 2
            bid = f"TR-{tid}-{prefix}B"
            c.box(bid, "beam", bsec, W(a[0], a[1], za), W(b[0], b[1], zb), (0.0, 0.0, 1.0), source="terrace_roof",
                  span=L, top_line=False, depends=ids)
            c.connector("terrace_roof", "beam_bracket", 2)
            c.sizing_targets.append((bid, "beam", bsec, psp, None))
            c.hint(bid, lk, bw, pitch=g.pitch)
            posts.extend(ids)
            return ids

        if g.rtype in ("shed", "extension"):
            zf = lambda w, d: g.z_high - d * tan_p - rv       # noqa: E731  (parren alapinta)
            d_out = g.D - pw / 2
            post_line("A", (g.w0, d_out), (g.w1, d_out), zf)
            if g.side is None:
                post_line("H", (g.w0, pw / 2), (g.w1, pw / 2), zf)
            elif g.rtype == "shed":
                zl_ = g.z_high - rv
                c.box(f"TR-{tid}-LG", "beam", rsec, W(g.w0 - g.o, rw / 2, zl_ - rh / 2),
                      W(g.w1 + g.o, rw / 2, zl_ - rh / 2), (0.0, 0.0, 1.0), source="terrace_roof", top_line=False,
                      depends=g.walls, span=g.w1 - g.w0)
            d_a = 0.0 if g.side is not None else -g.o
            d_b = g.D + g.o
            up = (ex * sin_p, ey * sin_p, cos_p)
            rafters = positions(g.w0 - g.o + rw / 2, g.w1 + g.o - rw / 2, rsp)
            for k, w in enumerate(rafters, start=1):
                c.box(f"TR-{tid}-R{k:02d}", "rafter", rsec, W(w, d_a, g.z_high - d_a * tan_p),
                      W(w, d_b, g.z_high - d_b * tan_p), up, source="terrace_roof", pitch=g.pitch, span=g.D,
                      depends=deps + g.walls)
            c.connector("terrace_roof", "rafter_tie", 2 * len(rafters))
            c.sizing_targets.append((f"{tid}:rafter", "rafter", rsec, g.D, rsp))
            c.hint(f"{tid}:rafter", lk, rsp, pitch=g.pitch)
        else:
            ze, half = g.z_high, (g.w1 - g.w0) / 2
            wm = (g.w0 + g.w1) / 2
            d0 = 0.0 if g.side is not None else 0.0
            zl_fn = lambda w, d: ze - rv                     # noqa: E731
            post_line("E1", (g.w0 + pw / 2, d0), (g.w0 + pw / 2, g.D), zl_fn)
            post_line("E2", (g.w1 - pw / 2, d0), (g.w1 - pw / 2, g.D), zl_fn)
            zr = ze + half * tan_p
            d_a = 0.0 if g.side is not None else -g.o
            d_b = g.D + g.o
            zrb = zr - rv                                    # harjapalkin yläpinta = parsien alapinta harjalla
            c.box(f"TR-{tid}-RB", "ridge_beam", bsec, W(wm, d_a, zrb - bh / 2), W(wm, d_b, zrb - bh / 2),
                  (0.0, 0.0, 1.0), source="terrace_roof", top_line=False, span=g.D, depends=g.walls)
            c.connector("terrace_roof", "beam_bracket", 2)
            c.sizing_targets.append((f"TR-{tid}-RB", "ridge_beam", bsec, g.D, None))
            c.hint(f"TR-{tid}-RB", lk, half, pitch=g.pitch)
            xr, yr = _wd(sd, g.f, wm, g.D - pw / 2)
            if zrb - bh > g.level + 100:
                c.box(f"TR-{tid}-RP", "column", psec, (xr, yr, g.level), (xr, yr, zrb - bh), (0.0, 1.0, 0.0),
                      source="terrace_roof", top_line=False, depends=[f"TR-{tid}-RB"])
                c.connector("terrace_roof", "column_base", 1)
                c.connector("terrace_roof", "column_cap", 1)
                c.sizing_targets.append((f"TR-{tid}-RP", "column", psec, zrb - bh - g.level, None))
                c.hint(f"TR-{tid}-RP", lk, half, pitch=g.pitch, area_mm2=half * (g.D / 2 + g.o))
                posts.append(f"TR-{tid}-RP")
            ew = _wd(sd, 0.0, 1.0, 0.0)
            wx, wy = ew[0] - _wd(sd, 0.0, 0.0, 0.0)[0], ew[1] - _wd(sd, 0.0, 0.0, 0.0)[1]
            pairs = positions(d_a + rw / 2, d_b - rw / 2, rsp)
            for k, d in enumerate(pairs, start=1):
                for side_id, (wa, wb, sgn) in (("S1", (g.w0 - g.o, wm, 1.0)), ("S2", (g.w1 + g.o, wm, -1.0))):
                    za = ze + (wa - g.w0) * tan_p if sgn > 0 else ze + (g.w1 - wa) * tan_p
                    up = (-sgn * wx * sin_p, -sgn * wy * sin_p, cos_p)
                    c.box(f"TR-{tid}-R{k:02d}-{side_id}", "rafter", rsec, W(wa, d, za), W(wb, d, zr), up,
                          source="terrace_roof", pitch=g.pitch, span=half, depends=deps)
            c.connector("terrace_roof", "rafter_tie", 4 * len(pairs))
            c.sizing_targets.append((f"{tid}:rafter", "rafter", rsec, half, rsp))
            c.hint(f"{tid}:rafter", lk, rsp, pitch=g.pitch)
        res.posts = len(posts)
        res.clear_height_mm = r1(min_clear) if min_clear is not None else None
        if min_clear is not None and min_clear < DEFAULT_TERRACE_ROOF_PARAMS.min_clear_height_mm:
            c.issue("TERRACE_ROOF_LOW_CLEARANCE", Severity.warning,
                    f"Terassin {tid} katoksen vapaa korkeus palkin alla on {fmt_mm(min_clear)} mm (luonnosraja "
                    f"{fmt_mm(DEFAULT_TERRACE_ROOF_PARAMS.min_clear_height_mm)} mm): nosta kiinnityskorkoa (eave_z_mm), "
                    "loivenna kattoa tai valitse oma pulpetti.", tid)
        c.extra_materials.append(StructureMaterial(
            key=f"terrace_roof:misc:terrace_roof_cover:{tid}", group="terrace_roof", category="misc",
            ref="terrace_roof_cover", description=f"Terassin {tid} katoksen kate ja aluskate (lappeiden ala)",
            quantity=round(res.area_m2, 3), unit="m2", note="Luonnosmäärä lappeiden pinta-alasta (hukka ei mukana)."))


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


# ------------------------------------------------------------------ pääfunktio

def compute_loft(spec: BuildingSpec, lib: Library, floors: list["FloorPrep"],
                 roof_comp: Optional["RoofComputation"],
                 params: LoftParams = DEFAULT_LOFT_PARAMS,
                 terrace_params: TerraceRoofParams = DEFAULT_TERRACE_ROOF_PARAMS) -> LoftOutput:
    out = LoftOutput()
    if not uses_loft(spec):
        return out
    if spec.knee_wall_mm:
        _issue(out.issues, "KNEE_WALL", Severity.info,
               f"Polviseinä {fmt_mm(spec.knee_wall_mm)} mm: ulkoseinät korotetaan alakerran tavoitekorkeuden "
               f"{fmt_mm(spec.target_wall_height_mm)} mm yläpuolelle (kertoihin pyöristettynä); väliseinät jäävät "
               "alakerran korkeuteen. Polviseinän jäykistys (vaakarakenne, kattorakenteen tuenta) suunniteltava.",
               spec.id)
    if spec.loft is not None:
        _loft(spec, floors, roof_comp, out, params)
    if any(t.roof is not None for t in spec.terraces):
        _terrace_roofs(spec, floors, roof_comp, out, terrace_params)
    _ = lib
    return out


def interior_frame(spec: BuildingSpec, floors: list["FloorPrep"], roof_comp: Optional["RoofComputation"]
                   ) -> Optional[tuple[str, float, float, float, float]]:
    """Päärungon sisäpintojen suorakaide harjan kehyksessä: (harjan akseli, U0, U1, V0, V1) tai None.
    Sama laskenta kuin parven alueella (työkalujen oletussijoittelua varten)."""
    fp0 = floors[0] if floors and floors[0].geoms else None
    rect = _outer_rect(floors, roof_comp, spec) if fp0 is not None else None
    if fp0 is None or rect is None:
        return None
    t = max(g.thickness for g in fp0.geoms if g.is_exterior)
    X0, Y0, X1, Y1, axis = rect
    ix0, iy0, ix1, iy1 = X0 + t, Y0 + t, X1 - t, Y1 - t
    if ix1 - ix0 < 500 or iy1 - iy0 < 500:
        return None
    return (axis, ix0, ix1, iy0, iy1) if axis == "x" else (axis, iy0, iy1, ix0, ix1)

"""Katon geometria (vaihe 2): lappeet 3D-monikulmioina, harja, laaksot, räystäät, pinta-alat ja kattotuolien
alustava jako sekä päätykolmio-/pulpettipäätyalueet hirsigenerointia varten.

Referenssi (sama kuin R-10): kattolinja kulkee tasossa T (= ulkoseinän yläpinta n · H) seinien ULKOPINTOJEN kohdalla
ja nousee kulmassa pitch_deg. Räystäs ulottuu vaakasuunnassa overhang_mm ulkopinnasta, joten räystään reuna on
korkeudella T − overhang · tan(pitch). Katon rakennepaksuutta, ruodelinjaa tai kattotuolien mitoitusta EI mallinneta
(luonnos; status simulated).

Tuetut yhdistelmät:
- gable + suorakaide (ei siipiä): kaksi lapetta (MVP:n päätykolmiot ennallaan).
- gable + siivet (L/T/U): päärungon harja läpi, siivet ristipäätynä; kattolaaksot liittymäkohdassa.
- shed (pulpetti) + suorakaide: yksi lape; päätyseinille yksipuoliset vinot kerrat, korkean räystään seinälle
  lisäkerrat (yksinkertaistus, ks. LOG_RULES R-10b).
- flat + suorakaide tai siivet: vaakasuorat tasot räystäineen.
- shed + siivet: ei tuettu → varoitus ROOF_SHAPE_UNSUPPORTED, kattoa ei muodosteta.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Literal, Optional

from ..model import (BuildingSpec, DataStatus, Issue, Point3, RafterLayout, RoofLine, RoofPlane, RoofResult,
                     RoofType, RoofWing, Severity)
from .courses import WallLayout
from .footprint import polygon_area
from .rounding import fmt_mm, r1
from .topology import Topology
from .walls import TOL_MM, WallGeom

Pt = tuple[float, float]


@dataclass(frozen=True)
class RoofParams:
    """Kattotuolien/vasojen alustava jako. SIMULOITUJA luonnosarvoja (ei rakennelaskentaa, ei valmistajatietoa)."""
    rafter_spacing_mm: float = 900.0   # kattotuolit / kattokannattajat k900 (luonnos)
    joist_spacing_mm: float = 600.0    # tasakaton vasat k600 (luonnos)


DEFAULT_ROOF_PARAMS = RoofParams()


@dataclass(frozen=True)
class GableRegion:
    """Seinän osa, jolle muodostetaan kattolinjaan rajautuvia hirsikertoja seinän yläpinnan yläpuolelle.

    kind = gable: kolmio (molemmat päät viistot tai toinen, jos slope_* = False); shed_end: pulpettipääty (toinen pää
    pystysuora korkean seinän sisäpintaa vasten); shed_raise: korkean räystään seinän suorakaiteiset lisäkerrat
    korkeuteen z_cap asti."""
    kind: Literal["gable", "shed_end", "shed_raise"]
    s_left: float
    s_right: float
    slope_left: bool = True
    slope_right: bool = True
    z_cap: Optional[float] = None


@dataclass
class RoofComputation:
    result: Optional[RoofResult]
    regions: dict[str, list[GableRegion]] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    # schema 1.4 (kantavat rakenteet): käytetyt katon suorakaiteet (päärunko ensin, siivet; ohitetut siivet pois),
    # kattolinjan taso T ja räystään ulottuma. Täytetään vain, kun katto muodostettiin.
    rects: list["_Rect"] = field(default_factory=list)
    base_z: float = 0.0
    overhang: float = 0.0


def _r3(x: float) -> float:
    v = round(float(x), 3)
    return 0.0 if v == 0 else v


def _issue(issues: list[Issue], code: str, sev: Severity, msg: str, entity: Optional[str] = None) -> None:
    issues.append(Issue(code=code, severity=sev, message=msg, entity_id=entity))


# ---------------------------------------------------------------- suorakaiteet ja seinät

@dataclass(frozen=True)
class _Rect:
    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    ridge_axis: Literal["x", "y"]


def _outer_bbox(ext: list[WallGeom]) -> Optional[tuple[float, float, float, float]]:
    xs = [(g.wall.start.x - g.thickness / 2, g.wall.start.x + g.thickness / 2) for g in ext if g.axis == "y"]
    ys = [(g.wall.start.y - g.thickness / 2, g.wall.start.y + g.thickness / 2) for g in ext if g.axis == "x"]
    if not xs or not ys:
        return None
    return (min(a for a, _ in xs), min(a for a, _ in ys), max(b for _, b in xs), max(b for _, b in ys))


def _is_rectangle(ext: list[WallGeom], bb: tuple[float, float, float, float]) -> bool:
    """Kaikkien ulkoseinien ulkopinta on suorakaiteen reunalla ja jokainen reuna on katettu."""
    x0, y0, x1, y1 = bb
    cover = {"S": 0.0, "N": 0.0, "W": 0.0, "E": 0.0}
    for g in ext:
        h = g.thickness / 2
        if g.axis == "x":
            c = g.wall.start.y
            side = "S" if abs(c - h - y0) <= TOL_MM else ("N" if abs(c + h - y1) <= TOL_MM else None)
        else:
            c = g.wall.start.x
            side = "W" if abs(c - h - x0) <= TOL_MM else ("E" if abs(c + h - x1) <= TOL_MM else None)
        if side is None:
            return False
        cover[side] += g.length
    # Kunkin sivun keskilinjat kattavat sivun (keskilinja on paksuuden verran lyhyempi kuin ulkosivu).
    need = {"S": x1 - x0, "N": x1 - x0, "W": y1 - y0, "E": y1 - y0}
    return all(cover[k] > 0.5 * need[k] for k in cover)


def _inside_union(p: Pt, rects: list[_Rect]) -> bool:
    return any(r.x0 < p[0] < r.x1 and r.y0 < p[1] < r.y1 for r in rects)


def _wings_mismatch(ext: list[WallGeom], rects: list[_Rect]) -> list[str]:
    """Ulkoseinät, joiden ulkopinta ei ole siipien yhdisteen reunalla (siivet vanhentuneet seinämuutoksen jälkeen).
    Tarkistetaan kolmesta kohdasta seinää; siipien saumakohdat (suorakaiteen reuna seinän suunnassa) ohitetaan."""
    bad: list[str] = []
    for g in ext:
        nx, ny = -g.uy, g.ux
        edges = [r.x0 for r in rects] + [r.x1 for r in rects] if g.axis == "x" else \
            [r.y0 for r in rects] + [r.y1 for r in rects]
        checked, ok_all = 0, True
        for frac in (0.25, 0.5, 0.75):
            mx, my = g.point_at(g.length * frac)
            along = mx if g.axis == "x" else my
            if any(abs(along - e) < 1.0 for e in edges):
                continue
            checked += 1
            ok = False
            for sgn in (1.0, -1.0):
                fx, fy = mx + sgn * nx * g.thickness / 2, my + sgn * ny * g.thickness / 2
                a = _inside_union((fx + nx * 0.5, fy + ny * 0.5), rects)
                b = _inside_union((fx - nx * 0.5, fy - ny * 0.5), rects)
                if a != b:
                    ok = True
            ok_all = ok_all and ok
        if checked and not ok_all:
            bad.append(g.id)
    return bad


# ---------------------------------------------------------------- päätyalueet (hirsigenerointi)

def _legacy_gable_regions(spec: BuildingSpec, ext: list[WallGeom], topo: Topology,
                          by_id: dict[str, WallGeom]) -> dict[str, list[GableRegion]]:
    """MVP-sääntö R-10: harjaa vastaan kohtisuorat ulkoseinät, kattolinja seinän omien nurkkien ulkopinnoista."""
    out: dict[str, list[GableRegion]] = {}
    for g in ext:
        if g.axis == spec.roof.ridge_axis:
            continue
        ends = topo.ends[g.id]
        sl = -by_id[ends["start"].other_id].thickness / 2 if ends["start"].kind == "corner" else 0.0
        sr = g.length + (by_id[ends["end"].other_id].thickness / 2 if ends["end"].kind == "corner" else 0.0)
        out[g.id] = [GableRegion("gable", sl, sr)]
    return out


def _shed_regions(spec: BuildingSpec, ext: list[WallGeom], topo: Topology, by_id: dict[str, WallGeom],
                  layouts: dict[str, WallLayout], tan_p: float) -> dict[str, list[GableRegion]]:
    """Pulpettikatto (suorakaide): päätyseinille yksipuolinen vino, korkean räystään seinälle lisäkerrat."""
    out: dict[str, list[GableRegion]] = {}
    r = spec.roof.ridge_axis
    perp = "y" if r == "x" else "x"
    eave_walls = [g for g in ext if g.axis == r]
    if not eave_walls:
        return out

    def coord(g: WallGeom) -> float:
        return g.wall.start.y if r == "x" else g.wall.start.x

    hi_max = spec.roof.shed_high_side == "max"
    high_c = max(coord(g) for g in eave_walls) if hi_max else min(coord(g) for g in eave_walls)
    low_c = min(coord(g) for g in eave_walls) if hi_max else max(coord(g) for g in eave_walls)
    highs = [g for g in eave_walls if abs(coord(g) - high_c) <= TOL_MM]
    lows = [g for g in eave_walls if abs(coord(g) - low_c) <= TOL_MM]
    t_h = max(g.thickness for g in highs)
    t_l = max(g.thickness for g in lows)
    span_in = abs(high_c - low_c) + t_l / 2 - t_h / 2      # matalan ulkopinnasta korkean sisäpintaan

    for g in ext:
        if g.axis == r:
            continue
        ends = topo.ends[g.id]
        sl = -by_id[ends["start"].other_id].thickness / 2 if ends["start"].kind == "corner" else 0.0
        sr = g.length + (by_id[ends["end"].other_id].thickness / 2 if ends["end"].kind == "corner" else 0.0)
        p_end = g.point_at(g.length)
        p_start = g.point_at(0.0)
        c_end = p_end[1] if perp == "y" else p_end[0]
        c_start = p_start[1] if perp == "y" else p_start[0]
        high_at_end = (c_end > c_start) == hi_max
        if high_at_end:
            e = ends["end"]
            s_v = g.length - (by_id[e.other_id].thickness / 2 if e.kind == "corner" else 0.0)
            out[g.id] = [GableRegion("shed_end", sl, s_v, True, False)]
        else:
            e = ends["start"]
            s_v = by_id[e.other_id].thickness / 2 if e.kind == "corner" else 0.0
            out[g.id] = [GableRegion("shed_end", s_v, sr, False, True)]
    for g in highs:
        T = layouts[g.id].top_z
        ends = topo.ends[g.id]
        sl = -by_id[ends["start"].other_id].thickness / 2 if ends["start"].kind == "corner" else 0.0
        sr = g.length + (by_id[ends["end"].other_id].thickness / 2 if ends["end"].kind == "corner" else 0.0)
        out.setdefault(g.id, []).append(GableRegion("shed_raise", sl, sr, False, False, T + span_in * tan_p))
    return out


def _wing_gable_edges(rects: list[_Rect]) -> list[tuple[str, str, float, float, float, float]]:
    """Päätysivut: (siipi, seinän akseli, vakiokoordinaatti, alku, loppu, ulospäin-etumerkki).
    Päärunko: molemmat harjaa vastaan kohtisuorat sivut. Siipi: vain päärungosta poispäin oleva sivu."""
    main = rects[0]
    out = []
    for i, w in enumerate(rects):
        if w.ridge_axis == "x":       # harja x → päädyt x = x0 / x1 (seinät y-suuntaisia)
            cand = [("y", w.x0, w.y0, w.y1, -1.0), ("y", w.x1, w.y0, w.y1, 1.0)]
            if i > 0:
                if abs(w.x1 - main.x0) <= TOL_MM:
                    cand = [cand[0]]
                elif abs(w.x0 - main.x1) <= TOL_MM:
                    cand = [cand[1]]
        else:
            cand = [("x", w.y0, w.x0, w.x1, -1.0), ("x", w.y1, w.x0, w.x1, 1.0)]
            if i > 0:
                if abs(w.y1 - main.y0) <= TOL_MM:
                    cand = [cand[0]]
                elif abs(w.y0 - main.y1) <= TOL_MM:
                    cand = [cand[1]]
        out += [(w.id, *c) for c in cand]
    return out


def _wing_regions(rects: list[_Rect], ext: list[WallGeom], issues: list[Issue]) -> dict[str, list[GableRegion]]:
    out: dict[str, list[GableRegion]] = {}
    for wid, axis, c, r0, r1, sgn in _wing_gable_edges(rects):
        hit = False
        for g in ext:
            if g.axis != axis:
                continue
            cc = g.wall.start.x if axis == "y" else g.wall.start.y
            if abs(cc + sgn * g.thickness / 2 - c) > TOL_MM:
                continue
            a0, a1 = sorted((g.wall.start.y, g.wall.end.y) if axis == "y" else (g.wall.start.x, g.wall.end.x))
            if min(a1, r1) - max(a0, r0) <= TOL_MM:
                continue
            p0 = (cc, r0) if axis == "y" else (r0, cc)
            p1 = (cc, r1) if axis == "y" else (r1, cc)
            sl, sr = sorted((g.s_of(*p0), g.s_of(*p1)))
            out.setdefault(g.id, []).append(GableRegion("gable", sl, sr))
            hit = True
        if not hit:
            _issue(issues, "ROOF_GABLE_WALL_MISSING", Severity.warning,
                   f"Katon siiven {wid} päätysivulle ({'x' if axis == 'y' else 'y'} = {fmt_mm(c)} mm) ei löydy "
                   "ulkoseinää; päätykolmiohirsiä ei muodosteta.", wid)
    for k in out:
        out[k].sort(key=lambda reg: reg.s_left)
    return out


# ---------------------------------------------------------------- lappeet

class _Builder:
    """Kerää lappeet ja viivat paikallisesta kehyksestä (u harjan suuntaan, v poikki) rakennuksen koordinaatteihin."""

    def __init__(self, axis: Literal["x", "y"], tan_p: float, pitch: float):
        self.axis = axis
        self.tan_p = tan_p
        self.pitch = pitch
        self.planes: list[RoofPlane] = []
        self.lines: list[RoofLine] = []
        self.raw_plan = 0.0      # pyöristämättömät summat (kokonaisalat eivät kerrytä pyöristysvirhettä)
        self.raw_area = 0.0
        self._line_no: dict[tuple[str, str], int] = {}

    def g(self, u: float, v: float) -> Pt:
        return (u, v) if self.axis == "x" else (v, u)

    def plane(self, pid: str, wing: str, pts_uv: list[Pt], zf: Callable[[float, float], float], kind="slope",
              mirror: Optional[Callable[[float], float]] = None) -> None:
        pts: list[tuple[float, float, float]] = []
        for u, v in pts_uv:
            z = zf(u, v)
            vv = mirror(v) if mirror else v
            x, y = self.g(u, vv)
            p = (r1(x), r1(y), r1(z))
            if not pts or pts[-1] != p:
                pts.append(p)
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts.pop()
        plan = polygon_area([(p[0], p[1]) for p in pts])
        if plan < 0:
            pts.reverse()
        k = min(range(len(pts)), key=lambda i: (pts[i][1], pts[i][0], pts[i][2]))
        pts = pts[k:] + pts[:k]
        pa = abs(plan) / 1e6
        slope = 0.0 if kind == "flat" else self.pitch
        area = pa if kind == "flat" else pa / math.cos(math.radians(self.pitch))
        self.raw_plan += pa
        self.raw_area += area
        self.planes.append(RoofPlane(id=pid, wing_id=wing, kind=kind, polygon=[Point3(x=x, y=y, z=z) for x, y, z in pts],
                                     slope_deg=slope, plan_area_m2=_r3(pa), area_m2=_r3(area)))

    def line(self, kind: str, wing: str, a: tuple[float, float, float], b: tuple[float, float, float],
             mirror: Optional[Callable[[float], float]] = None) -> None:
        def P(p):
            vv = mirror(p[1]) if mirror else p[1]
            x, y = self.g(p[0], vv)
            return Point3(x=r1(x), y=r1(y), z=r1(p[2]))
        pa, pb = P(a), P(b)
        length = math.dist((pa.x, pa.y, pa.z), (pb.x, pb.y, pb.z))
        if length < 0.05:
            return
        key = (wing, kind)
        self._line_no[key] = self._line_no.get(key, 0) + 1
        code = {"ridge": "R", "valley": "V", "eave": "E", "verge": "G"}[kind]
        self.lines.append(RoofLine(id=f"RL-{wing}-{code}{self._line_no[key]}", kind=kind, wing_id=wing,
                                   start=pa, end=pb, length_mm=r1(length)))


def _local(axis: str, r: _Rect) -> tuple[float, float, float, float]:
    return (r.x0, r.y0, r.x1, r.y1) if axis == "x" else (r.y0, r.x0, r.y1, r.x1)


def _gable(rects: list[_Rect], T: float, o: float, pitch: float, params: RoofParams,
           issues: list[Issue]) -> tuple[_Builder, list[RafterLayout], float]:
    main = rects[0]
    ax = main.ridge_axis
    tan_p = math.tan(math.radians(pitch))
    cos_p = math.cos(math.radians(pitch))
    B = _Builder(ax, tan_p, pitch)
    u0, v0, u1, v1 = _local(ax, main)
    vr, half = (v0 + v1) / 2, (v1 - v0) / 2
    zr, ze = T + half * tan_p, T - o * tan_p
    ridge_top = zr

    sides: dict[int, list[tuple[str, float, float, float]]] = {1: [], -1: []}
    for w in rects[1:]:
        if w.ridge_axis == ax:
            _issue(issues, "ROOF_WING_NOT_ADJACENT", Severity.warning,
                   f"Katon siiven {w.id} harja on päärungon suuntainen; ristipäätyä ei voi muodostaa, siipi ohitetaan.",
                   w.id)
            continue
        wu0, wv0, wu1, wv1 = _local(ax, w)
        if abs(wv0 - v1) <= TOL_MM:
            side, far = 1, wv1
        elif abs(wv1 - v0) <= TOL_MM:
            side, far = -1, 2 * vr - wv0
        else:
            _issue(issues, "ROOF_WING_NOT_ADJACENT", Severity.warning,
                   f"Katon siipi {w.id} ei liity päärungon räystäänpuoleiseen sivuun; siipi ohitetaan.", w.id)
            continue
        if wu0 < u0 - TOL_MM or wu1 > u1 + TOL_MM:
            _issue(issues, "ROOF_WING_NOT_ADJACENT", Severity.warning,
                   f"Katon siipi {w.id} ulottuu päärungon pään ohi; siipi ohitetaan.", w.id)
            continue
        if (wu1 - wu0) / 2 > half + TOL_MM:
            _issue(issues, "ROOF_WING_RIDGE_HIGHER", Severity.warning,
                   f"Katon siipi {w.id} ({fmt_mm(wu1 - wu0)} mm) on leveämpi kuin päärunko ({fmt_mm(v1 - v0)} mm): "
                   "siiven harja nousisi päärungon harjaa korkeammalle. Lappeet on muodostettu yksinkertaistettuna "
                   "(siiven harja katkaistu päärungon harjan korkeudelle).", w.id)
        sides[side].append((w.id, wu0, wu1, far))

    rafters: list[RafterLayout] = []
    for side in (-1, 1):
        mir = (lambda v: v) if side == 1 else (lambda v: 2 * vr - v)
        ws = sorted(sides[side], key=lambda t: -(t[1] + t[2]))
        # päärungon lape (peilattuna pohjoiseen: z = T + (v1 - v) tan)
        zA = lambda u, v: T + (v1 - v) * tan_p  # noqa: E731
        pts: list[Pt] = [(u1 + o, v1 + o)]
        prev_left = u1 + o
        for wid, wu0, wu1, far in ws:
            hw = min((wu1 - wu0) / 2, half)
            uc, vm = (wu0 + wu1) / 2, v1 - hw
            a, b = min(wu1 + o, u1 + o), max(wu0 - o, u0 - o)
            if a > prev_left + TOL_MM:
                _issue(issues, "ROOF_EAVES_CLASH", Severity.warning,
                       f"Katon siiven {wid} räystäs osuu viereisen siiven räystääseen (siipien väli alle 2 × räystään "
                       f"ulottuma {fmt_mm(o)} mm); lappeet ovat päällekkäin.", wid)
            pts += [(a, v1 + o), (uc, vm), (b, v1 + o)]
            B.line("eave", main.id, (prev_left, v1 + o, ze), (a, v1 + o, ze), mir)
            prev_left = b
            # siiven lappeet
            zrw = T + hw * tan_p
            ridge_top = max(ridge_top, zrw)
            B.plane(f"RF-{wid}-S1", wid, [(wu0 - o, far + o), (uc, far + o), (uc, vm), (wu0 - o, v1 + o)],
                    lambda u, v, wu0=wu0: T + (u - wu0) * tan_p, mirror=mir)
            B.plane(f"RF-{wid}-S2", wid, [(wu1 + o, v1 + o), (uc, vm), (uc, far + o), (wu1 + o, far + o)],
                    lambda u, v, wu1=wu1: T + (wu1 - u) * tan_p, mirror=mir)
            B.line("ridge", wid, (uc, far + o, zrw), (uc, vm, zrw), mir)
            B.line("valley", wid, (wu0 - o, v1 + o, ze), (uc, vm, zrw), mir)
            B.line("valley", wid, (wu1 + o, v1 + o, ze), (uc, vm, zrw), mir)
            B.line("eave", wid, (wu0 - o, far + o, ze), (wu0 - o, v1 + o, ze), mir)
            B.line("eave", wid, (wu1 + o, v1 + o, ze), (wu1 + o, far + o, ze), mir)
            B.line("verge", wid, (wu0 - o, far + o, ze), (uc, far + o, zrw), mir)
            B.line("verge", wid, (uc, far + o, zrw), (wu1 + o, far + o, ze), mir)
            run = (far + o) - vm
            rafters.append(RafterLayout(
                wing_id=wid, kind="rafter_pair", axis="y" if ax == "x" else "x", spacing_mm=params.rafter_spacing_mm,
                count=int(math.floor(run / params.rafter_spacing_mm + 1e-9)) + 1,
                length_mm=r1((hw + o) / cos_p),
                note="Luonnos: tasajako siiven harjan pituudelle; laaksojen lyhyet kattotuolit ja laaksopalkit "
                     "yksinkertaistettu. Ei rakennelaskentaa."))
        pts += [(u0 - o, v1 + o), (u0 - o, vr), (u1 + o, vr)]
        B.line("eave", main.id, (prev_left, v1 + o, ze), (u0 - o, v1 + o, ze), mir)
        B.plane(f"RF-{main.id}-S{1 if side == -1 else 2}", main.id, pts, zA, mirror=mir)
        B.line("verge", main.id, (u0 - o, v1 + o, ze), (u0 - o, vr, zr), mir)
        B.line("verge", main.id, (u1 + o, v1 + o, ze), (u1 + o, vr, zr), mir)
    B.line("ridge", main.id, (u0 - o, vr, zr), (u1 + o, vr, zr))
    rafters.insert(0, RafterLayout(
        wing_id=main.id, kind="rafter_pair", axis=ax, spacing_mm=params.rafter_spacing_mm,
        count=int(math.floor((u1 - u0 + 2 * o) / params.rafter_spacing_mm + 1e-9)) + 1,
        length_mm=r1((half + o) / cos_p),
        note="Luonnos: tasajako harjan pituudelle räystäineen. Ei rakennelaskentaa."))
    return B, rafters, ridge_top


def _shed(rect: _Rect, T: float, o: float, pitch: float, high_side: str, params: RoofParams
          ) -> tuple[_Builder, list[RafterLayout], float]:
    ax = rect.ridge_axis
    tan_p = math.tan(math.radians(pitch))
    cos_p = math.cos(math.radians(pitch))
    B = _Builder(ax, tan_p, pitch)
    u0, v0, u1, v1 = _local(ax, rect)
    if high_side == "max":
        z = lambda u, v: T + (v - v0) * tan_p  # noqa: E731
    else:
        z = lambda u, v: T + (v1 - v) * tan_p  # noqa: E731
    B.plane(f"RF-{rect.id}-S1", rect.id, [(u0 - o, v0 - o), (u1 + o, v0 - o), (u1 + o, v1 + o), (u0 - o, v1 + o)], z)
    for v in (v0 - o, v1 + o):
        B.line("eave", rect.id, (u0 - o, v, z(0, v)), (u1 + o, v, z(0, v)))
    for u in (u0 - o, u1 + o):
        B.line("verge", rect.id, (u, v0 - o, z(0, v0 - o)), (u, v1 + o, z(0, v1 + o)))
    top = max(z(0, v0 - o), z(0, v1 + o))
    raf = [RafterLayout(wing_id=rect.id, kind="rafter", axis=ax, spacing_mm=params.rafter_spacing_mm,
                        count=int(math.floor((u1 - u0 + 2 * o) / params.rafter_spacing_mm + 1e-9)) + 1,
                        length_mm=r1((v1 - v0 + 2 * o) / cos_p),
                        note="Luonnos: pulpettikaton kattokannattajat tasajaolla. Ei rakennelaskentaa.")]
    return B, raf, top


def _flat(rects: list[_Rect], T: float, o: float, params: RoofParams) -> tuple[_Builder, list[RafterLayout]]:
    main = rects[0]
    B = _Builder("x", 0.0, 0.0)
    raf: list[RafterLayout] = []
    z = lambda u, v: T  # noqa: E731
    for i, r in enumerate(rects):
        x0, y0, x1, y1 = r.x0 - o, r.y0 - o, r.x1 + o, r.y1 + o
        if i > 0:       # siipi päättyy päärungon räystään reunaan
            if abs(r.y0 - main.y1) <= TOL_MM:
                y0 = main.y1 + o
            elif abs(r.y1 - main.y0) <= TOL_MM:
                y1 = main.y0 - o
            elif abs(r.x0 - main.x1) <= TOL_MM:
                x0 = main.x1 + o
            elif abs(r.x1 - main.x0) <= TOL_MM:
                x1 = main.x0 - o
        B.plane(f"RF-{r.id}-S1", r.id, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z, kind="flat")
        long_x = (x1 - x0) >= (y1 - y0)
        along, span = ((x1 - x0), (y1 - y0)) if long_x else ((y1 - y0), (x1 - x0))
        raf.append(RafterLayout(wing_id=r.id, kind="joist", axis="x" if long_x else "y",
                                spacing_mm=params.joist_spacing_mm,
                                count=int(math.floor(along / params.joist_spacing_mm + 1e-9)) + 1, length_mm=r1(span),
                                note="Luonnos: tasakaton vasat lyhyemmän sivun suuntaan. Ei rakennelaskentaa."))
    return B, raf


# ---------------------------------------------------------------- pääfunktio

def compute_roof(spec: BuildingSpec, geoms: list[WallGeom], topo: Topology, layouts: dict[str, WallLayout],
                 params: RoofParams = DEFAULT_ROOF_PARAMS) -> RoofComputation:
    issues: list[Issue] = []
    roof = spec.roof
    ext = [g for g in geoms if g.is_exterior]
    by_id = {g.id: g for g in geoms}
    comp = RoofComputation(None, {}, issues)
    if not ext:
        return comp
    tan_p = math.tan(math.radians(roof.pitch_deg))
    o = float(roof.overhang_mm)
    if o < 0:
        _issue(issues, "ROOF_OVERHANG_INVALID", Severity.warning,
               f"Räystään ulottuma {fmt_mm(o)} mm on negatiivinen; käytetään 0 mm.", spec.id)
        o = 0.0
    tops = sorted({r1(layouts[g.id].top_z) for g in ext})
    T = tops[-1]
    if len(tops) > 1:
        _issue(issues, "ROOF_BASE_HEIGHT_VARIES", Severity.warning,
               f"Ulkoseinien yläpinnat vaihtelevat ({', '.join(fmt_mm(t) for t in tops)} mm); katto lasketaan "
               f"ylimmästä ({fmt_mm(T)} mm).", spec.id)

    rects: list[_Rect]
    if roof.wings:
        rects = [_Rect(w.id, w.x0, w.y0, w.x1, w.y1, w.ridge_axis) for w in _ordered_wings(roof.wings)]
        bad = _wings_mismatch(ext, rects)
        if bad:
            _issue(issues, "ROOF_WINGS_MISMATCH", Severity.warning,
                   f"Katon siivet eivät vastaa ulkoseiniä ({', '.join(bad)}); katto ja päätykolmiot on laskettu "
                   "siipien mukaan. Luo rakennus uudelleen (create_building) tai korjaa seinät.", spec.id)
    else:
        bb = _outer_bbox(ext)
        if bb is None or not _is_rectangle(ext, bb):
            _issue(issues, "ROOF_FOOTPRINT_NOT_RECTANGLE", Severity.warning,
                   "Ulkoseinät eivät muodosta suorakaidetta eikä katon siipiä ole määritetty; katon geometriaa ei "
                   "muodosteta (päätykolmiot MVP-säännöllä). Käytä create_building-työkalun muotoa L/T/U.", spec.id)
            if roof.type == RoofType.gable and roof.gable_logs:
                comp.regions = _legacy_gable_regions(spec, ext, topo, by_id)
            return comp
        rects = [_Rect("A", *bb, roof.ridge_axis)]

    if roof.type == RoofType.shed and len(rects) > 1:
        _issue(issues, "ROOF_SHAPE_UNSUPPORTED", Severity.warning,
               "Pulpettikattoa ei tueta L/T/U-muodoille; katon geometriaa ja pulpettipäätyjä ei muodosteta. "
               "Valitse harja- tai tasakatto.", spec.id)
        return comp

    rafters: list[RafterLayout]
    if roof.type == RoofType.gable:
        B, rafters, top = _gable(rects, T, o, roof.pitch_deg, params, issues)
        ze = T - o * tan_p
        if roof.gable_logs:
            comp.regions = (_wing_regions(rects, ext, issues) if roof.wings
                            else _legacy_gable_regions(spec, ext, topo, by_id))
    elif roof.type == RoofType.shed:
        B, rafters, top = _shed(rects[0], T, o, roof.pitch_deg, roof.shed_high_side, params)
        ze = T - o * tan_p
        if roof.gable_logs:
            comp.regions = _shed_regions(spec, ext, topo, by_id, layouts, tan_p)
            _issue(issues, "SHED_WALLS_SIMPLIFIED", Severity.info,
                   "Pulpettikaton päätyseinien vinot kerrat päättyvät korkean seinän sisäpintaan ja korkean seinän "
                   "lisäkerrat sen sisäpinnan kattolinjaan (yksinkertaistus, simuloitu sääntö R-10b).", spec.id)
    else:
        B, rafters = _flat(rects, T, o, params)
        top = ze = T

    planes = B.planes
    result = RoofResult(
        type=roof.type, pitch_deg=0.0 if roof.type == RoofType.flat else float(roof.pitch_deg), overhang_mm=r1(o),
        base_z_mm=r1(T), eave_z_mm=r1(ze), ridge_z_mm=r1(top), planes=planes, lines=B.lines,
        area_m2=_r3(B.raw_area), plan_area_m2=_r3(B.raw_plan),
        rafters=rafters, gable_wall_ids=[g.id for g in geoms if g.id in comp.regions], status=DataStatus.simulated)
    comp.result = result
    used_wings = {p.wing_id for p in planes}
    comp.rects = [r for r in rects if r.id in used_wings]
    comp.base_z = T
    comp.overhang = o
    _issue(issues, "ROOF_GEOMETRY_SIMULATED", Severity.info,
           "Katon geometria, pinta-alat ja kattotuolien jako ovat luonnosarvoja (kattolinja seinän ulkopinnasta, "
           "rakennepaksuutta ei mallinneta, ei rakennelaskentaa).", spec.id)
    return comp


def _ordered_wings(wings: list[RoofWing]) -> list[RoofWing]:
    """Päärunko ensin (ensimmäinen role = main; jos puuttuu, listan ensimmäinen), muut listajärjestyksessä."""
    mains = [w for w in wings if w.role == "main"]
    first = mains[0] if mains else wings[0]
    return [first] + [w for w in wings if w is not first]

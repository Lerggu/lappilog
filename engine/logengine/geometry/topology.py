"""Seinien liitostopologia: nurkat (L), T-liitokset ja vapaat päät.

- Nurkka: kahden kohtisuoran seinän keskilinjojen päätepisteet yhtyvät (toleranssi TOL_MM).
- T-liitos: seinän ("varsi", stem) päätepiste on toisen kohtisuoran seinän ("isäntä", host)
  keskilinjalla, ei sen päätepisteessä.
- Vapaa pää: ei kumpaakaan.
- Ristiliitos (X, vaihe 2): kahden VÄLISEINÄN keskilinjat risteävät molempien sisäpisteessä → `x`-liitos,
  molemmat seinät jatkuvat ja saavat salvoksen. Ulkoseinän risteys on edelleen error.
- Sisänurkka (vaihe 2): kahden ulkoseinän nurkka, jonka seinärunkojen välinen neljännes on rakennuksen ulkopuolella
  (L/T/U-muodon sisäkulma). Merkitään `WallEnd.inner` / `Notch.inner`; hirsisäännöt logs/builder.py.

Läpikäyntijärjestys on seinien listajärjestys, joten tulos ja tunnisteet ovat deterministisiä.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from ..model import Issue, Severity
from .walls import TOL_MM, WallGeom


@dataclass(frozen=True)
class WallEnd:
    kind: Literal["corner", "t_stem", "free"]
    other_id: Optional[str] = None
    joint_id: Optional[str] = None
    inner: bool = False          # sisänurkka (ulkoseinien nurkka, jonka kulma-alue on rakennuksen ulkopuolella)


@dataclass(frozen=True)
class Notch:
    """Salvos seinän akselilla: keskikohta s_center, leveys = risteävän seinän paksuus."""
    s_center: float
    width: float
    kind: Literal["corner", "t_host", "x"]
    other_id: str
    joint_id: str
    inner: bool = False


@dataclass(frozen=True)
class JointInfo:
    id: str
    kind: Literal["corner", "t", "x"]
    wall_ids: tuple[str, ...]
    point: tuple[float, float]


@dataclass
class Topology:
    ends: dict[str, dict[str, WallEnd]] = field(default_factory=dict)   # wall_id -> {"start","end"}
    notches: dict[str, list[Notch]] = field(default_factory=dict)        # wall_id -> salvokset
    joints: list[JointInfo] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    def end(self, wall_id: str, which: str) -> WallEnd:
        return self.ends[wall_id][which]


def _close(p: tuple[float, float], q: tuple[float, float]) -> bool:
    return abs(p[0] - q[0]) <= TOL_MM and abs(p[1] - q[1]) <= TOL_MM


def _endpoints(g: WallGeom) -> dict[str, tuple[float, float]]:
    return {"start": (g.wall.start.x, g.wall.start.y), "end": (g.wall.end.x, g.wall.end.y)}


def analyze_topology(geoms: list[WallGeom]) -> Topology:
    topo = Topology()
    fid = geoms[0].floor_id if geoms else ""
    for g in geoms:
        topo.ends[g.id] = {}
        topo.notches[g.id] = []
    joint_ids: set[str] = set()

    for g in geoms:
        for which, p in _endpoints(g).items():
            corner_partners = [o for o in geoms if o.id != g.id and o.axis != g.axis
                               and any(_close(p, q) for q in _endpoints(o).values())]
            if corner_partners:
                o = corner_partners[0]
                if len(corner_partners) > 1:
                    topo.issues.append(Issue(
                        code="MULTIPLE_WALLS_AT_NODE", severity=Severity.warning,
                        message=f"Seinän {g.id} päähän liittyy useita seiniä; nurkkana käsitellään vain {o.id}.",
                        entity_id=g.id))
                a, b = sorted((g, o), key=lambda w: w.index)
                jid = f"{fid}-JC-{a.id}-{b.id}"
                topo.ends[g.id][which] = WallEnd("corner", o.id, jid)
                if jid not in joint_ids:
                    joint_ids.add(jid)
                    # Piste = kahden keskilinjan leikkaus (akselinsuuntaisille: x pystyseinältä, y vaakaseinältä).
                    xw = a if a.axis == "y" else b
                    yw = a if a.axis == "x" else b
                    topo.joints.append(JointInfo(jid, "corner", (a.id, b.id), (xw.wall.start.x, yw.wall.start.y)))
                # Salvos tämän seinän akselilla risteämiskohdassa (s = 0 tai L).
                s = 0.0 if which == "start" else g.length
                topo.notches[g.id].append(Notch(s, o.thickness, "corner", o.id, jid))
                continue

            hosts = [o for o in geoms if o.id != g.id and o.axis != g.axis
                     and abs(o.perp_of(*p)) <= TOL_MM and TOL_MM < o.s_of(*p) < o.length - TOL_MM]
            if hosts:
                h = hosts[0]
                jid = f"{fid}-JT-{h.id}-{g.id}"
                topo.ends[g.id][which] = WallEnd("t_stem", h.id, jid)
                if jid not in joint_ids:
                    joint_ids.add(jid)
                    topo.joints.append(JointInfo(jid, "t", (h.id, g.id), p))
                topo.notches[h.id].append(Notch(h.s_of(*p), g.thickness, "t_host", g.id, jid))
                continue

            topo.ends[g.id][which] = WallEnd("free")

    # Risteävät seinät (molempien keskilinjojen sisäpisteessä): väliseinien X-liitos tuettu (vaihe 2),
    # ulkoseinän risteys ei.
    for i, g in enumerate(geoms):
        for o in geoms[i + 1:]:
            if o.axis == g.axis:
                continue
            # leikkauspiste akselinsuuntaisille seinille
            xw, yw = (g, o) if g.axis == "y" else (o, g)
            p = (xw.wall.start.x, yw.wall.start.y)
            if all(abs(w.perp_of(*p)) <= TOL_MM and TOL_MM < w.s_of(*p) < w.length - TOL_MM for w in (g, o)):
                if g.is_exterior or o.is_exterior:
                    topo.issues.append(Issue(
                        code="WALL_CROSSING_UNSUPPORTED", severity=Severity.error,
                        message=f"Seinät {g.id} ja {o.id} risteävät (X-liitos); ristiliitos on tuettu vain kahden "
                                "väliseinän välillä, ei ulkoseinän läpi.",
                        entity_id=o.id))
                    continue
                jid = f"{fid}-JX-{g.id}-{o.id}"
                if jid in joint_ids:
                    continue
                joint_ids.add(jid)
                topo.joints.append(JointInfo(jid, "x", (g.id, o.id), p))
                topo.notches[g.id].append(Notch(g.s_of(*p), o.thickness, "x", o.id, jid))
                topo.notches[o.id].append(Notch(o.s_of(*p), g.thickness, "x", g.id, jid))

    _mark_inner_corners(geoms, topo)
    for g in geoms:
        topo.notches[g.id].sort(key=lambda n: (n.s_center, n.other_id))
    return topo


def _exterior_loop_inside(p: tuple[float, float], ext: list[WallGeom]) -> bool:
    """Säteenheitto ulkoseinien keskilinjoja vastaan (+x-suunta, vain y-suuntaiset seinät leikkaavat)."""
    x, y = p
    inside = False
    for w in ext:
        if w.axis != "y":
            continue
        wx = w.wall.start.x
        y0, y1 = sorted((w.wall.start.y, w.wall.end.y))
        if wx > x and y0 <= y < y1:
            inside = not inside
    return inside


def _mark_inner_corners(geoms: list[WallGeom], topo: Topology) -> None:
    """Sisänurkka: ulkoseinien nurkka, jossa seinärunkojen välinen kulma-alue on rakennuksen ulkopuolella ja
    vastakkainen kulma-alue sisäpuolella (L/T/U-muodon sisäkulma). Molemmat ehdot vaaditaan, jotta avoin (ei
    suljettu) ulkoseinäketju ei tuota vääriä sisänurkkia."""
    ext = [g for g in geoms if g.is_exterior]
    by_id = {g.id: g for g in geoms}
    inner_joints: set[str] = set()
    for g in ext:
        for which, e in list(topo.ends[g.id].items()):
            if e.kind != "corner":
                continue
            o = by_id[e.other_id]
            if not o.is_exterior:
                continue
            p = (g.wall.start.x, g.wall.start.y) if which == "start" else (g.wall.end.x, g.wall.end.y)
            # seinärungon suunta nurkasta poispäin
            sg = 1.0 if which == "start" else -1.0
            oe = topo.ends[o.id]
            ow = "start" if oe.get("start") and oe["start"].joint_id == e.joint_id else "end"
            so = 1.0 if ow == "start" else -1.0
            dg = (g.ux * sg, g.uy * sg)
            do = (o.ux * so, o.uy * so)
            a = o.thickness / 2 + 50.0
            b = g.thickness / 2 + 50.0
            q_in = (p[0] + dg[0] * a + do[0] * b, p[1] + dg[1] * a + do[1] * b)
            q_out = (p[0] - dg[0] * a - do[0] * b, p[1] - dg[1] * a - do[1] * b)
            if not _exterior_loop_inside(q_in, ext) and _exterior_loop_inside(q_out, ext):
                topo.ends[g.id][which] = WallEnd(e.kind, e.other_id, e.joint_id, True)
                inner_joints.add(e.joint_id)
    for wid, notches in topo.notches.items():
        topo.notches[wid] = [Notch(n.s_center, n.width, n.kind, n.other_id, n.joint_id, True)
                             if n.kind == "corner" and n.joint_id in inner_joints else n for n in notches]

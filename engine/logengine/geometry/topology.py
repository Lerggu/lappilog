"""Seinien liitostopologia: nurkat (L), T-liitokset ja vapaat päät.

- Nurkka: kahden kohtisuoran seinän keskilinjojen päätepisteet yhtyvät (toleranssi TOL_MM).
- T-liitos: seinän ("varsi", stem) päätepiste on toisen kohtisuoran seinän ("isäntä", host)
  keskilinjalla, ei sen päätepisteessä.
- Vapaa pää: ei kumpaakaan.
- Risteävät seinät (X) eivät ole MVP:ssä tuettuja → error.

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


@dataclass(frozen=True)
class Notch:
    """Salvos seinän akselilla: keskikohta s_center, leveys = risteävän seinän paksuus."""
    s_center: float
    width: float
    kind: Literal["corner", "t_host"]
    other_id: str
    joint_id: str


@dataclass(frozen=True)
class JointInfo:
    id: str
    kind: Literal["corner", "t"]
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

    # Risteävät seinät (molempien keskilinjojen sisäpisteessä) – ei tuettu.
    for i, g in enumerate(geoms):
        for o in geoms[i + 1:]:
            if o.axis == g.axis:
                continue
            # leikkauspiste akselinsuuntaisille seinille
            xw, yw = (g, o) if g.axis == "y" else (o, g)
            p = (xw.wall.start.x, yw.wall.start.y)
            if all(abs(w.perp_of(*p)) <= TOL_MM and TOL_MM < w.s_of(*p) < w.length - TOL_MM for w in (g, o)):
                topo.issues.append(Issue(
                    code="WALL_CROSSING_UNSUPPORTED", severity=Severity.error,
                    message=f"Seinät {g.id} ja {o.id} risteävät (X-liitos); MVP ei tue risteäviä seiniä.",
                    entity_id=o.id))

    for g in geoms:
        topo.notches[g.id].sort(key=lambda n: (n.s_center, n.other_id))
    return topo

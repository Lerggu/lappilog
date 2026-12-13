"""Hirsikertojen korkeusjako tehollisesta nousukorkeudesta H (EI nimelliskorkeudesta).

Säännöt (ks. docs/LOG_RULES.md, R-01…R-03):
- Ulkoseinä: kertamäärä n = lähin kokonaisluku target_wall_height_mm / H (puolikas pyöristyy ylöspäin),
  vähintään 1. Seinän yläpinta top_z = n · H.
- Väliseinä, joka liittyy ulkoseinään (T tai nurkka): n = floor(min(isäntäseinien top_z) / H), jotta
  väliseinä ei nouse ulkoseinää korkeammaksi. Muuten kuten ulkoseinä.
- Lomitus (puolen kerran siirto): harjan suuntaiset seinät (räystässeinät, wall.axis == roof.ridge_axis)
  alkavat puolikkaalla alahirrellä ja päättyvät puolikkaaseen ylähirteen; harjaa vastaan kohtisuorat
  (päätyseinät) alkavat täydellä hirrellä. Molemmat päättyvät samaan korkeuteen n · H.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Optional

from ..model import BuildingSpec, Issue, Severity
from .rounding import fmt_mm
from .topology import Topology
from .walls import WallGeom


@dataclass(frozen=True)
class CourseSlot:
    index: int            # kerran numero seinässä (0 = alin)
    z_bottom: float       # hirren alapinta
    eff_height: float     # kerran osuus seinän korkeudesta (H tai H/2)
    height_mm: float      # hirren oma korkeus (nimellinen; puolikkailla lyhennetty)
    kind: Literal["full", "half_bottom", "half_top"]


@dataclass
class WallLayout:
    n_eff: int                     # kokonaisia nousuja (top_z = n_eff · H)
    course_height: float           # H
    phase: int                     # 0 = alkaa täydellä hirrellä, 1 = alkaa puolikkaalla alahirrellä
    top_z: float
    slots: list[CourseSlot] = field(default_factory=list)
    # schema 1.6: alakerran seinäkorkeus kertoihin pyöristettynä (välipohjan kannatustaso). Ilman polviseinää = top_z.
    ground_top: float = 0.0


def course_slots(n: int, H: float, nominal: float, phase: int) -> list[CourseSlot]:
    if phase == 0:
        return [CourseSlot(k, k * H, H, nominal, "full") for k in range(n)]
    slots = [CourseSlot(0, 0.0, H / 2, nominal - H / 2, "half_bottom")]
    slots += [CourseSlot(k, (k - 0.5) * H, H, nominal, "full") for k in range(1, n)]
    slots.append(CourseSlot(n, (n - 0.5) * H, H / 2, H / 2, "half_top"))
    return slots


def nearest_count(target: float, H: float) -> int:
    return max(1, int(math.floor(target / H + 0.5)))


def compute_layouts(geoms: list[WallGeom], topo: Topology, spec: BuildingSpec) -> tuple[dict[str, WallLayout], list[Issue]]:
    issues: list[Issue] = []
    layouts: dict[str, WallLayout] = {}
    by_id = {g.id: g for g in geoms}
    ridge = spec.roof.ridge_axis

    knee = float(spec.knee_wall_mm or 0.0)    # schema 1.6: polviseinä korottaa vain ulkoseiniä

    def make(g: WallGeom, n: int, ground_n: Optional[int] = None) -> WallLayout:
        H = g.course_height
        phase = 1 if g.axis == ridge else 0
        gt = (ground_n if ground_n is not None else n) * H
        return WallLayout(n, H, phase, n * H, course_slots(n, H, float(g.profile.height_mm), phase), ground_top=gt)

    def exterior_hosts(g: WallGeom) -> list[WallGeom]:
        ids = [e.other_id for e in topo.ends[g.id].values() if e.other_id]
        return [by_id[i] for i in ids if by_id[i].is_exterior]

    def x_partners(g: WallGeom) -> list[str]:
        return [n.other_id for n in topo.notches[g.id] if n.kind == "x"]

    pending: list[WallGeom] = []
    x_only: list[WallGeom] = []
    for g in geoms:
        if not g.is_exterior and exterior_hosts(g):
            pending.append(g)
            continue
        if not g.is_exterior and x_partners(g):
            x_only.append(g)      # vaihe 2: väliseinä, joka liittyy muihin vain ristiliitoksella
            continue
        target = spec.target_wall_height_mm + (knee if g.is_exterior else 0.0)
        n = nearest_count(target, g.course_height)
        ground_n = nearest_count(spec.target_wall_height_mm, g.course_height) if knee and g.is_exterior else None
        layouts[g.id] = make(g, n, ground_n)
        if abs(n * g.course_height - target) > 0.05:
            what = f"{fmt_mm(spec.target_wall_height_mm)} + polviseinä {fmt_mm(knee)} = {fmt_mm(target)}" \
                if knee and g.is_exterior else fmt_mm(target)
            issues.append(Issue(
                code="WALL_HEIGHT_ROUNDED", severity=Severity.info,
                message=f"Seinän {g.id} korkeus pyöristyy hirsikertoihin: tavoite {what} mm, "
                        f"toteutuu {fmt_mm(n * g.course_height)} mm ({n} × {fmt_mm(g.course_height)} mm).",
                entity_id=g.id))
    for g in pending:
        # polviseinä: väliseinä jää alakerran korkeuteen (ground_top = top_z ilman polviseinää)
        host_top = min(layouts[h.id].ground_top for h in exterior_hosts(g))
        n = max(1, int(math.floor(host_top / g.course_height + 1e-9)))
        layouts[g.id] = make(g, n)
        if abs(n * g.course_height - host_top) > 0.05:
            issues.append(Issue(
                code="WALL_HEIGHT_ROUNDED", severity=Severity.info,
                message=f"Väliseinän {g.id} korkeus {fmt_mm(n * g.course_height)} mm ({n} × "
                        f"{fmt_mm(g.course_height)} mm) jää alle ulkoseinän yläpinnan {fmt_mm(host_top)} mm.",
                entity_id=g.id))
    for g in x_only:
        # Ristiliitoksen kumppani on jo laskettu, jos se liittyy ulkoseinään: ei nousta sitä korkeammaksi.
        caps = [layouts[o].top_z for o in x_partners(g) if o in layouts]
        target = min(caps) if caps else spec.target_wall_height_mm
        n = max(1, int(math.floor(target / g.course_height + 1e-9))) if caps else nearest_count(target, g.course_height)
        layouts[g.id] = make(g, n)
        if abs(n * g.course_height - target) > 0.05:
            issues.append(Issue(
                code="WALL_HEIGHT_ROUNDED", severity=Severity.info,
                message=f"Väliseinän {g.id} korkeus pyöristyy hirsikertoihin: tavoite {fmt_mm(target)} mm, "
                        f"toteutuu {fmt_mm(n * g.course_height)} mm ({n} × {fmt_mm(g.course_height)} mm).",
                entity_id=g.id))
    return layouts, issues

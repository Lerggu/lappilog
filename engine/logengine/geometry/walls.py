"""Seinien geometria: keskilinja, suunta, pituus ja seinän paikallinen akseli s.

Seinän paikallinen akseli s kulkee keskilinjaa pitkin alkupisteestä (s = 0) loppupisteeseen (s = L).
MVP tukee vain akselinsuuntaisia (x- tai y-suuntaisia) suoria seiniä.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..model import Floor, Issue, Library, LogProfile, Severity, Wall, WallKind

TOL_MM = 1.0  # pisteiden yhtenevyystoleranssi (mm)


@dataclass(frozen=True)
class WallGeom:
    floor_id: str
    index: int          # seinän järjestys kerroksen walls-listassa (asennusjärjestyksen avain)
    wall: Wall
    profile: LogProfile
    length: float       # keskilinjan pituus
    ux: float           # suuntavektori
    uy: float

    @property
    def id(self) -> str:
        return self.wall.id

    @property
    def axis(self) -> str:
        return "x" if abs(self.ux) > 0.5 else "y"

    @property
    def thickness(self) -> float:
        return float(self.profile.width_mm)

    @property
    def is_exterior(self) -> bool:
        return self.wall.kind == WallKind.exterior

    @property
    def course_height(self) -> float:
        return float(self.profile.effective_course_height.value)  # validoitu ei-None:ksi

    def point_at(self, s: float) -> tuple[float, float]:
        return (self.wall.start.x + self.ux * s, self.wall.start.y + self.uy * s)

    def s_of(self, x: float, y: float) -> float:
        return (x - self.wall.start.x) * self.ux + (y - self.wall.start.y) * self.uy

    def perp_of(self, x: float, y: float) -> float:
        """Pisteen kohtisuora etäisyys keskilinjasta (etumerkillinen)."""
        return -(x - self.wall.start.x) * self.uy + (y - self.wall.start.y) * self.ux


def build_wall_geoms(floor: Floor, lib: Library) -> tuple[list[WallGeom], list[Issue]]:
    """Muodostaa kelvolliset seinät. Virheelliset seinät jätetään pois ja raportoidaan error-issueina."""
    profiles = {p.id: p for p in lib.profiles}
    issues: list[Issue] = []
    geoms: list[WallGeom] = []
    seen: set[str] = set()
    for idx, w in enumerate(floor.walls):
        if w.id in seen:
            issues.append(Issue(code="DUPLICATE_ID", severity=Severity.error,
                                message=f"Seinän tunniste {w.id} esiintyy useammin kuin kerran.", entity_id=w.id))
            continue
        seen.add(w.id)
        prof = profiles.get(w.profile_id)
        if prof is None:
            issues.append(Issue(code="UNKNOWN_PROFILE", severity=Severity.error,
                                message=f"Seinän {w.id} hirsiprofiilia '{w.profile_id}' ei löydy kirjastosta "
                                        f"{lib.manufacturer} {lib.version}.", entity_id=w.id))
            continue
        if prof.effective_course_height.value is None or prof.effective_course_height.value <= 0:
            issues.append(Issue(code="EFFECTIVE_HEIGHT_MISSING", severity=Severity.error,
                                message=f"Profiililta {prof.id} puuttuu tehollinen nousukorkeus; seinää {w.id} "
                                        "ei voi jakaa hirsikertoihin.", entity_id=w.id))
            continue
        dx, dy = w.end.x - w.start.x, w.end.y - w.start.y
        length = math.hypot(dx, dy)
        if length < TOL_MM:
            issues.append(Issue(code="WALL_ZERO_LENGTH", severity=Severity.error,
                                message=f"Seinän {w.id} pituus on nolla.", entity_id=w.id))
            continue
        if abs(dx) > TOL_MM and abs(dy) > TOL_MM:
            issues.append(Issue(code="WALL_NOT_AXIS_ALIGNED", severity=Severity.error,
                                message=f"Seinä {w.id} ei ole x- tai y-akselin suuntainen; MVP tukee vain "
                                        "suorakulmaisia pohjia.", entity_id=w.id))
            continue
        # Akselinsuuntainen: suuntavektori tarkalleen (±1, 0) tai (0, ±1); pituus akselin suuntaan.
        if abs(dx) >= abs(dy):
            ux, uy, length = (1.0 if dx > 0 else -1.0), 0.0, abs(dx)
        else:
            ux, uy, length = 0.0, (1.0 if dy > 0 else -1.0), abs(dy)
        geoms.append(WallGeom(floor_id=floor.id, index=idx, wall=w, profile=prof, length=length, ux=ux, uy=uy))
    return geoms, issues


def drop_overlapping_walls(geoms: list[WallGeom]) -> tuple[list[WallGeom], list[Issue]]:
    """Päällekkäiset seinät (BUG-005): kaksi samansuuntaista seinää, joiden hirsirungot leikkaavat
    (keskilinjojen etäisyys < (t1 + t2) / 2 ja akselivälit limittyvät yli TOL_MM:n). Myöhempi seinä
    (listajärjestyksessä) on virheellinen: error-issue WALL_OVERLAP ja seinä jätetään pois kuten muutkin
    virheelliset seinät. Päistään kosketuksissa olevat (jatkuvat) seinät eivät ole päällekkäisiä."""
    kept: list[WallGeom] = []
    issues: list[Issue] = []
    for g in geoms:
        clash = None
        for o in kept:
            if o.axis != g.axis:
                continue
            gap = abs(o.perp_of(g.wall.start.x, g.wall.start.y))
            if gap >= (o.thickness + g.thickness) / 2 - TOL_MM:
                continue
            s0, s1 = sorted((o.s_of(g.wall.start.x, g.wall.start.y), o.s_of(g.wall.end.x, g.wall.end.y)))
            if min(s1, o.length) - max(s0, 0.0) > TOL_MM:
                clash = o
                break
        if clash is not None:
            issues.append(Issue(code="WALL_OVERLAP", severity=Severity.error,
                                message=f"Seinä {g.id} on päällekkäin seinän {clash.id} kanssa (samansuuntaiset hirsirungot "
                                        f"leikkaavat); seinää {g.id} ei generoida.", entity_id=g.id))
            continue
        kept.append(g)
    return kept, issues

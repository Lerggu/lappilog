"""Kantavat rakenteet (schema 1.4): kattoristikot, kattoparret + harjapalkki, orret, vasat, pilarit ja palkit.

Kutsutaan `validate.prepare`-funktion lopussa (kuten komponentit ja pintakäsittely), joten `validate_spec` ja
`generate_model` näkevät samat issuet. Speksi ilman `roof.structure`-, `columns`- ja `beams`-kenttiä ei tuota mitään
(aiemman version tulos bitilleen ennallaan).

EI RAKENNELASKENTAA (CLAUDE.md §14): malli tuottaa osien geometrian, määrät ja luonnosmääräsäännöt. Sallittu
jänneväli haetaan VAIN kirjaston julkisesta, nimetystä jännevälitaulukosta (StructuralLibrary.span_tables); ilman
sitä arvo on None ja malli varoittaa (STRUCTURE_SIZING_REQUIRED, estää tuotannon, ei luonnostelua). Kattoristikot
mitoittaa ristikkovalmistaja: malli antaa vain määrän, jännevälin, kaltevuuden ja k-välin (TrussScheduleRow).

Geometrian viite (D-009): katon kattolinja (RoofPlane) kulkee ulkoseinän yläpinnan tasossa seinän ulkopinnan kohdalla.
Kantavien osien yläpinta asetetaan kattolinjaan, joten osat piirretään kattolinjan alapuolelle; rakennepaksuutta ei
lisätä katon korkoon (luonnos, STRUCTURE_GEOMETRY_SIMULATED). Ks. docs/GEOMETRY_ENGINE.md "Kantavat rakenteet".
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from pydantic import ValidationError

from .countries import ground_snow_load_values
from .geometry.polygons import exterior_loop, point_in_polygon
from .geometry.rounding import fmt_mm, r1
from .model import (BuildingSpec, DataStatus, Issue, Library, Point3, RoofResult, RoofSnowLoad, RoofStructureSystem,
                    RoofType, Severity, SizingCheck, SpanTable, StructuralItem, StructuralLibrary, StructuralMember,
                    StructuralSection, StructureMaterial, StructureResult, TrussScheduleRow)

if TYPE_CHECKING:  # pragma: no cover
    from .geometry.roof import RoofComputation, _Rect
    from .loft import LoftOutput
    from .validate import FloorPrep

MM3_TO_M3 = 1e-9
EMPTY = StructuralLibrary()
ROOF_SYSTEMS = (RoofStructureSystem.trusses, RoofStructureSystem.rafters, RoofStructureSystem.purlins)
SYSTEM_NAMES_FI = {"trusses": "kattoristikot", "rafters": "kattoparret ja harjapalkki", "purlins": "orret",
                   "none": "ei kantavaa rakennetta"}
KIND_NAMES_FI = {"truss": "kattoristikko", "rafter": "kattoparsi", "verge_rafter": "päätyräystään parsi",
                 "valley_rafter": "laaksoparsi", "ridge_beam": "harjapalkki", "purlin": "orsi",
                 "ridge_purlin": "harjaorsi", "joist": "vasa", "column": "pilari", "beam": "palkki",
                 "floor_joist": "välipohjapalkki", "trimmer": "vaihtopalkin kantava palkki", "header": "vaihtopalkki",
                 "railing": "kaide"}


# ------------------------------------------------------------------ kirjasto

def load_structural(base_dir: Path) -> StructuralLibrary:
    """Lukee rakennekirjaston `<base_dir>/structural.json` (puuttuva → tyhjä kirjasto, ei kaada latausta)."""
    path = Path(base_dir) / "structural.json"
    if not path.is_file():
        return EMPTY
    raw = path.read_bytes()
    issues: list[str] = []
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        return StructuralLibrary(load_issues=[f"structural.json: tiedostoa ei voitu lukea ({type(e).__name__})."])

    def items(key: str, model):
        out = []
        seen: set[str] = set()
        for i, it in enumerate(data.get(key) or []):
            if not isinstance(it, dict) or not isinstance(it.get("id"), str) or it["id"] in seen:
                issues.append(f"structural.json {key}[{i}]: puuttuva tai toistuva id; ohitetaan.")
                continue
            try:
                out.append(model.model_validate(it))
                seen.add(it["id"])
            except ValidationError as e:
                issues.append(f"structural.json {key}[{i}] ({it['id']}): virheellinen rivi ({e.error_count()}); ohitetaan.")
        return out

    defaults = {k: dict(v) for k, v in (data.get("system_defaults") or {}).items()
                if isinstance(v, dict) and not k.startswith("_")}
    return StructuralLibrary(
        version=str(data.get("library_version") or (data.get("_meta") or {}).get("library_version") or "unknown"),
        digest=hashlib.sha256(raw).hexdigest(),
        sections=items("sections", StructuralSection), connectors=items("connectors", StructuralItem),
        sheathing=items("sheathing", StructuralItem), underlays=items("underlays", StructuralItem),
        system_defaults=defaults,
        spacing_choices_mm=[float(x) for x in data.get("spacing_choices_mm") or [] if isinstance(x, (int, float))],
        span_tables=items("span_tables", SpanTable),
        truss_rules=dict(data["truss_rules"]) if isinstance(data.get("truss_rules"), dict) else {},
        snow_rules=dict(data["snow_rules"]) if isinstance(data.get("snow_rules"), dict) else {},
        load_issues=issues, **_load_design(Path(base_dir) / "preliminary_design.json", issues))


def _load_design(path: Path, issues: list[str]) -> dict:
    """Alustavan mitoituksen lähtöarvot; puuttuva tai rikkinäinen tiedosto → ei alustavaa mitoitusta."""
    if not path.is_file():
        return {}
    raw = path.read_bytes()
    try:
        return {"design": json.loads(raw.decode("utf-8")), "design_digest": hashlib.sha256(raw).hexdigest()}
    except ValueError:
        issues.append("preliminary_design.json: tiedostoa ei voitu lukea; alustavaa mitoitusta ei lasketa.")
        return {}


def structural_of(lib: Library) -> StructuralLibrary:
    return lib.structural if lib.structural is not None else EMPTY


def structural_tag(lib: Library) -> str:
    s = structural_of(lib)
    return f"{s.version}#{s.digest[:16]}"


def find_section(lib: Library, sid: Optional[str]) -> Optional[StructuralSection]:
    if not sid:
        return None
    return next((s for s in structural_of(lib).sections if s.id == sid), None)


def uses_structure(spec: BuildingSpec) -> bool:
    """Käyttääkö speksi schema 1.4:n kantavien rakenteiden kenttiä (vaikuttaa spec_hashiin ja schema_versioon)."""
    return spec.roof.structure is not None or bool(spec.columns) or bool(spec.beams) or \
        spec.loft is not None or any(t.roof is not None for t in spec.terraces)   # schema 1.6: parvi, katos


def system_default(lib: Library, key: str, name: str) -> Optional[object]:
    return (structural_of(lib).system_defaults.get(key) or {}).get(name)


# ------------------------------------------------------------------ apurit

@dataclass
class Hint:
    """Kuormitustieto alustavaan mitoitukseen: load = roof | canopy | canopy_drift | floor."""
    load: str
    width_mm: float
    pitch: float = 0.0
    area_mm2: Optional[float] = None     # pilarin kuormitusala vaakatasossa
    span_mm: Optional[float] = None      # palkin suurin tukiväli, jos eri kuin sizing_targets-jänneväli


@dataclass
class StructureOutput:
    result: Optional[StructureResult] = None
    issues: list[Issue] = field(default_factory=list)


def _p3(x: float, y: float, z: float) -> Point3:
    return Point3(x=r1(x), y=r1(y), z=r1(z))


def _unit(x: float, y: float, z: float) -> Point3:
    n = math.sqrt(x * x + y * y + z * z) or 1.0
    f = lambda v: 0.0 if abs(v / n) < 5e-7 else round(v / n, 6)  # noqa: E731
    return Point3(x=f(x), y=f(y), z=f(z))


def positions(a: float, b: float, s: float) -> list[float]:
    """Tasajako välille [a, b] niin, että jako ≤ s (molemmat päät mukana). Deterministinen."""
    if b <= a + 1e-6:
        return [(a + b) / 2]
    n = int(math.ceil((b - a) / s - 1e-9)) + 1
    return [a + i * (b - a) / (n - 1) for i in range(n)]


class _Frame:
    """Paikallinen kehys: u harjan suuntaan, v poikki. axis = harjan suunta maailmassa."""

    def __init__(self, axis: str):
        self.axis = axis

    def p(self, u: float, v: float, z: float) -> tuple[float, float, float]:
        return (u, v, z) if self.axis == "x" else (v, u, z)

    def vec(self, du: float, dv: float, dz: float) -> tuple[float, float, float]:
        return (du, dv, dz) if self.axis == "x" else (dv, du, dz)


class _Ctx:
    def __init__(self, spec: BuildingSpec, lib: Library):
        self.spec = spec
        self.lib = lib
        self.sl = structural_of(lib)
        self.members: list[StructuralMember] = []
        self.issues: list[Issue] = []
        self.connectors: dict[tuple[str, str], int] = {}     # (group, connector id) -> kpl
        self.trusses: list[TrussScheduleRow] = []
        self.sizing: list[SizingCheck] = []
        self.sizing_targets: list[tuple] = []      # (kohde, laji, poikkileikkaus, jänneväli, jako)
        self.hints: dict[str, "Hint"] = {}         # kohde → kuormitustieto alustavaan mitoitukseen (sizing.py)
        self.notes: list[str] = []
        self.extra_materials: list[StructureMaterial] = []   # schema 1.6: parven lattia/kaide, katoksen kate (misc)
        render = self.sl.system_defaults.get("truss_render") or {}
        self.render_w = float(render.get("width_mm") or 48.0) if isinstance(render.get("width_mm"), (int, float)) else 48.0
        self.render_h = float(render.get("height_mm") or 148.0) if isinstance(render.get("height_mm"), (int, float)) else 148.0

    def issue(self, code: str, sev: Severity, msg: str, entity: Optional[str] = None) -> None:
        if not any(i.code == code and i.entity_id == entity and i.message == msg for i in self.issues):
            self.issues.append(Issue(code=code, severity=sev, message=msg, entity_id=entity))

    def hint(self, target: str, load: str, width_mm: float, *, pitch: float = 0.0, area_mm2: Optional[float] = None,
             span_mm: Optional[float] = None) -> None:
        self.hints[target] = Hint(load, width_mm, pitch, area_mm2, span_mm)

    def connector(self, group: str, cid: str, n: int) -> None:
        if n > 0:
            self.connectors[(group, cid)] = self.connectors.get((group, cid), 0) + n

    def section(self, sid: Optional[str], what: str, entity: str) -> Optional[StructuralSection]:
        sec = next((s for s in self.sl.sections if s.id == sid), None) if sid else None
        if sid and sec is None:
            self.issue("STRUCTURE_SECTION_UNKNOWN", Severity.warning,
                       f"{what}: poikkileikkausta '{sid}' ei löydy rakennekirjastosta {self.sl.version}; osa piirretään "
                       "ilman mittoja eikä sen määrää lasketa.", entity)
        return sec

    def box(self, mid: str, kind: str, sec: Optional[StructuralSection], a: tuple[float, float, float],
            b: tuple[float, float, float], up: tuple[float, float, float], *, wing: Optional[str] = None,
            source: str = "roof", span: Optional[float] = None, pitch: Optional[float] = None,
            depends: Optional[list[str]] = None, top_line: bool = True) -> StructuralMember:
        """Laatikko-osa. Jos top_line, a/b ovat yläpinnan keskiviiva ja akseli siirretään up-vektorin suuntaan alas
        h/2; muuten a/b ovat valmiiksi keskiöakseli."""
        w = float(sec.width_mm) if sec else None
        h = float(sec.height_mm) if sec else None
        upv = _unit(*up)
        if top_line:
            d = (h if h is not None else self.render_h) / 2
            a = (a[0] - upv.x * d, a[1] - upv.y * d, a[2] - upv.z * d)
            b = (b[0] - upv.x * d, b[1] - upv.y * d, b[2] - upv.z * d)
        L = math.dist(a, b)
        m = StructuralMember(
            id=mid, kind=kind, source=source, wing_id=wing, section_id=sec.id if sec else None,
            material=sec.material if sec else None, width_mm=w, height_mm=h,
            render_width_mm=w if w is not None else self.render_w, render_height_mm=h if h is not None else self.render_h,
            start=_p3(*a), end=_p3(*b), up=upv, length_mm=r1(L),
            volume_m3=round(w * h * L * MM3_TO_M3, 6) if w is not None and h is not None else None,
            span_mm=r1(span) if span is not None else None, pitch_deg=pitch, depends_on=sorted(set(depends or [])))
        self.members.append(m)
        return m


def _walls_on_line(ext, axis: str, c_outer: float, r0: float, r1_: float, outward: float) -> list[str]:
    """Ulkoseinät, joiden ulkopinta on suoralla (akseli `axis`, vakiokoordinaatti c_outer) ja jotka limittyvät väliin."""
    out = []
    for g in ext:
        if g.axis != axis:
            continue
        cc = g.wall.start.y if axis == "x" else g.wall.start.x
        if abs(cc + outward * g.thickness / 2 - c_outer) > 1.0:
            continue
        a0, a1 = sorted((g.wall.start.x, g.wall.end.x) if axis == "x" else (g.wall.start.y, g.wall.end.y))
        if min(a1, r1_) - max(a0, r0) > 1.0:
            out.append(g.id)
    return sorted(out)


# ------------------------------------------------------------------ katon järjestelmät

@dataclass
class _Roof:
    T: float
    o: float
    pitch: float
    tan: float
    cos: float
    t: float          # ulkoseinän paksuus (suurin)
    ext: list
    result: RoofResult


def _defaults(c: _Ctx, key: str) -> dict:
    return c.sl.system_defaults.get(key) or {}


def _spacing(c: _Ctx, key: str, given: Optional[float], entity: str) -> Optional[float]:
    if given is not None:
        return float(given)
    v = _defaults(c, key).get("spacing_mm")
    if isinstance(v, (int, float)) and v > 0:
        return float(v)
    c.issue("STRUCTURE_DEFAULTS_MISSING", Severity.warning,
            f"Rakennekirjastossa ei ole oletusjakoa ({key}); anna k-jako (spacing_mm). Kattorakennetta ei muodosteta.",
            entity)
    return None


def _sec_or_default(c: _Ctx, given: Optional[str], key: str, name: str, what: str, entity: str
                    ) -> Optional[StructuralSection]:
    sid = given if given else _defaults(c, key).get(name)
    if not isinstance(sid, str) or not sid:
        c.issue("STRUCTURE_DEFAULTS_MISSING", Severity.warning,
                f"{what}: poikkileikkausta ei ole annettu eikä kirjastossa ole oletusta ({key}.{name}).", entity)
        return None
    return c.section(sid, what, entity)


def _verges(c: _Ctx, F: _Frame, R: _Roof, wid: str, sec, u_list: list[float], v0: float, v1: float, vr: float,
            zr: float, ze: float, depends: list[str]) -> int:
    """Päätyräystään parret (molemmat lappeet) annetuissa u-kohdissa."""
    n = 0
    for k, u in enumerate(u_list, start=1):
        for side, (va, vb, nv) in (("S1", (v0 - R.o, vr, -1.0)), ("S2", (v1 + R.o, vr, 1.0))):
            a = F.p(u, va, ze)
            b = F.p(u, vb, zr)
            up = F.vec(0, nv * math.sin(math.radians(R.pitch)), math.cos(math.radians(R.pitch)))
            c.box(f"RS-{wid}-G{k}-{side}", "verge_rafter", sec, a, b, up, wing=wid, pitch=R.pitch, depends=depends)
            n += 1
    return n


def _gable_rect(c: _Ctx, R: _Roof, sys_: RoofStructureSystem, rect: "_Rect", ends: tuple[str, str],
                spacing: float, half_cap: Optional[float], st) -> None:
    """Harjakaton yksi suorakaide (päärunko tai siipi) omassa kehyksessään. ends = (u0-pään laji, u1-pään laji):
    log_gable | frame_gable | junction."""
    F = _Frame(rect.ridge_axis)
    if rect.ridge_axis == "x":
        u0, v0, u1, v1 = rect.x0, rect.y0, rect.x1, rect.y1
    else:
        u0, v0, u1, v1 = rect.y0, rect.x0, rect.y1, rect.x1
    vr = (v0 + v1) / 2
    half = (v1 - v0) / 2
    if half_cap is not None:
        half = min(half, half_cap)
    zr = R.T + half * R.tan
    ze = R.T - R.o * R.tan
    wid = rect.id
    eave_axis = rect.ridge_axis
    eave1 = _walls_on_line(R.ext, eave_axis, v0, min(u0, u1), max(u0, u1), -1.0)
    eave2 = _walls_on_line(R.ext, eave_axis, v1, min(u0, u1), max(u0, u1), 1.0)
    gable_axis = "y" if eave_axis == "x" else "x"
    gw0 = _walls_on_line(R.ext, gable_axis, u0, v0, v1, -1.0) if ends[0] != "junction" else []
    gw1 = _walls_on_line(R.ext, gable_axis, u1, v0, v1, 1.0) if ends[1] != "junction" else []
    planes = [p.id for p in R.result.planes if p.wing_id == wid]
    sin_p, cos_p = math.sin(math.radians(R.pitch)), R.cos

    def inner(end: int, w: float) -> float:
        kind = ends[end]
        if end == 0:
            return u0 + (R.t if kind == "log_gable" else 0.0) + w / 2
        return u1 - (R.t if kind == "log_gable" else 0.0) - w / 2

    gable_ends_u = [u for u, k in ((u0, ends[0]), (u1, ends[1])) if k != "junction"]
    if sys_ == RoofStructureSystem.trusses:
        pos = positions(inner(0, c.render_w), inner(1, c.render_w), spacing)
        for k, u in enumerate(pos, start=1):
            m = c.box(f"RS-{wid}-T{k:02d}", "truss", None, F.p(u, v0, R.T), F.p(u, v1, R.T), F.vec(0, 0, 1),
                      wing=wid, span=v1 - v0, pitch=R.pitch, depends=eave1 + eave2 + planes, top_line=False)
            m.outline = [_p3(*F.p(u, v0 - R.o, ze)), _p3(*F.p(u, vr, zr)), _p3(*F.p(u, v1 + R.o, ze))]
            m.bottom_chord = [_p3(*F.p(u, v0, R.T)), _p3(*F.p(u, v1, R.T))]
        c.connector("roof", "rafter_tie", 2 * len(pos))
        c.trusses.append(TrussScheduleRow(
            wing_id=wid, truss_type="gable", count=len(pos), span_mm=r1(v1 - v0), pitch_deg=R.pitch,
            spacing_mm=spacing, actual_spacing_mm=r1((pos[-1] - pos[0]) / (len(pos) - 1)) if len(pos) > 1 else 0.0,
            overhang_mm=r1(R.o), top_chord_length_mm=r1((half + R.o) / cos_p), height_mm=r1(zr - R.T),
            note="Ristikkovalmistaja mitoittaa (ei rakennelaskentaa mallissa)."
                 + (" Laaksojen täytekehät ja siiven liittymä valmistajan suunnittelemia." if ends[0] == "junction"
                    or ends[1] == "junction" else "")))
        if R.o > 0 and gable_ends_u:
            vsec = _sec_or_default(c, None, "trusses", "verge_section", "Päätyräystään parret", wid)
            w = vsec.width_mm if vsec else c.render_w
            us = [u0 - R.o + w / 2 if u == u0 else u1 + R.o - w / 2 for u in gable_ends_u]
            n = _verges(c, F, R, wid, vsec, us, v0, v1, vr, zr, ze, planes + gw0 + gw1)
            c.connector("roof", "rafter_tie", n)
        return

    if sys_ == RoofStructureSystem.rafters:
        sec = _sec_or_default(c, st.member_section, "rafters", "member_section", "Kattoparret", wid)
        rsec = _sec_or_default(c, st.ridge_section, "rafters", "ridge_section", "Harjapalkki", wid)
        w = sec.width_mm if sec else c.render_w
        h = sec.height_mm if sec else c.render_h
        hr = rsec.height_mm if rsec else c.render_h
        rb_id = f"RS-{wid}-RB"
        pos = positions(inner(0, w), inner(1, w), spacing)
        span = vr - (v0 + R.t / 2)
        for k, u in enumerate(pos, start=1):
            for side, va, nv, walls in (("S1", v0 - R.o, -1.0, eave1), ("S2", v1 + R.o, 1.0, eave2)):
                c.box(f"RS-{wid}-R{k:02d}-{side}", "rafter", sec, F.p(u, va, ze), F.p(u, vr, zr),
                      F.vec(0, nv * sin_p, cos_p), wing=wid, span=span, pitch=R.pitch,
                      depends=walls + planes + [rb_id])
        c.connector("roof", "rafter_tie", 2 * len(pos))
        c.connector("roof", "ridge_hanger", 2 * len(pos))
        # harjapalkki: yläpinta parsien alapinnan tasolla harjalla
        ztop = zr - h / cos_p
        ua, ub = u0, u1
        rb = c.box(rb_id, "ridge_beam", rsec, F.p(ua, vr, ztop - hr / 2), F.p(ub, vr, ztop - hr / 2), F.vec(0, 0, 1),
                   wing=wid, span=(u1 - u0) - sum(R.t for k in ends if k == "log_gable"), pitch=None,
                   depends=gw0 + gw1, top_line=False)
        c.connector("roof", "beam_bracket", 2)
        c.sizing_targets.append((f"{wid}:rafter", "rafter", sec, span, spacing))
        c.sizing_targets.append((rb.id, "ridge_beam", rsec, rb.span_mm, None))
        c.hint(f"{wid}:rafter", "roof", spacing, pitch=R.pitch)
        c.hint(rb.id, "roof", span, pitch=R.pitch)          # puolet kummankin lappeen parresta
        if "frame_gable" in ends:
            c.issue("STRUCTURE_RIDGE_SUPPORT", Severity.warning,
                    f"Harjapalkin {rb.id} päässä ei ole hirsipäätyä (päätykolmiot muuta rakennetta): harjapalkki "
                    "tarvitsee pilarit tai muun tuen päätyihin (add_column). Vaatii rakennesuunnittelijan mitoituksen.",
                    rb.id)
        if "junction" in ends:
            c.issue("STRUCTURE_VALLEY_SIMPLIFIED", Severity.info,
                    f"Siiven {wid} harjapalkki päättyy päärungon räystäslinjaan; liittymän tuenta (laaksoparret, "
                    "päärungon parsien katkaisu) on luonnoksessa yksinkertaistettu.", wid)
        if R.o > 0 and gable_ends_u:
            vsec = _sec_or_default(c, None, "rafters", "verge_section", "Päätyräystään parret", wid)
            vw = vsec.width_mm if vsec else c.render_w
            us = [u0 - R.o + vw / 2 if u == u0 else u1 + R.o - vw / 2 for u in gable_ends_u]
            n = _verges(c, F, R, wid, vsec, us, v0, v1, vr, zr, ze, planes + gw0 + gw1)
            c.connector("roof", "rafter_tie", n)
        # laaksoparret (siiven laaksolinjat)
        k = 0
        for ln in R.result.lines:
            if ln.kind != "valley" or ln.wing_id != wid:
                continue
            k += 1
            a, b = (ln.start.x, ln.start.y, ln.start.z), (ln.end.x, ln.end.y, ln.end.z)
            c.box(f"RS-{wid}-V{k}", "valley_rafter", sec, a, b, (0.0, 0.0, 1.0), wing=wid, pitch=R.pitch,
                  depends=planes + [ln.id])
            c.connector("roof", "rafter_tie", 1)
            c.connector("roof", "ridge_hanger", 1)
        return

    # orret (purlins)
    psec = _sec_or_default(c, st.purlin_section, "purlins", "purlin_section", "Orret", wid)
    rsec = _sec_or_default(c, st.ridge_section, "purlins", "ridge_section", "Harjaorsi", wid)
    if not c.spec.roof.gable_logs:
        c.issue("STRUCTURE_PURLINS_NEED_GABLE", Severity.warning,
                "Orret tukeutuvat hirsipäätyihin, mutta päätykolmiot eivät ole hirttä (gable_logs = false): orsien "
                "päätuennat puuttuvat mallista. Vaatii rakennesuunnittelijan mitoituksen.", wid)
    ua = u0 - R.o if ends[0] != "junction" else u0
    ub = u1 + R.o if ends[1] != "junction" else u1
    free = (u1 - u0) - sum(R.t for k in ends if k == "log_gable")
    hr = rsec.height_mm if rsec else c.render_h
    rp = c.box(f"RS-{wid}-RP", "ridge_purlin", rsec, F.p(ua, vr, zr), F.p(ub, vr, zr), F.vec(0, 0, 1), wing=wid,
               span=free, depends=gw0 + gw1 + planes)
    c.connector("roof", "purlin_bracket", 2)
    c.sizing_targets.append((rp.id, "ridge_purlin", rsec, free, None))
    ridge_target = rp.id
    v_eave = v0 + R.t / 2
    run = (vr - v_eave) / cos_p
    n_int = max(0, int(math.ceil(run / spacing - 1e-9)) - 1)
    k_all = 0
    for side in ("S1", "S2"):
        for k in range(1, n_int + 1):
            dv = k * (vr - v_eave) / (n_int + 1)
            v = v_eave + dv if side == "S1" else v1 - R.t / 2 - dv
            z = R.T + ((v - v0) if side == "S1" else (v1 - v)) * R.tan
            pid = f"RS-{wid}-P{k:02d}-{side}"
            c.box(pid, "purlin", psec, F.p(ua, v, z), F.p(ub, v, z), F.vec(0, 0, 1), wing=wid, span=free,
                  depends=gw0 + gw1 + planes)
            k_all += 1
    c.connector("roof", "purlin_bracket", 2 * k_all)
    c.hint(ridge_target, "roof", (vr - v_eave) / (n_int + 1), pitch=R.pitch)
    if k_all:
        c.hint(f"{wid}:purlin", "roof", (vr - v_eave) / (n_int + 1), pitch=R.pitch)
        c.sizing_targets.append((f"{wid}:purlin", "purlin", psec, free, (vr - v_eave) / (n_int + 1) / cos_p))
    if "junction" in ends:
        c.issue("STRUCTURE_WING_PURLIN_SUPPORT", Severity.warning,
                f"Siiven {wid} orret päättyvät päärungon räystäslinjaan, jossa niillä ei ole hirsipäätyä tukena "
                "(laaksopalkki/tuki suunniteltava). Vaatii rakennesuunnittelijan mitoituksen.", wid)


def _shed(c: _Ctx, R: _Roof, sys_: RoofStructureSystem, rect: "_Rect", spacing: float, st) -> None:
    F = _Frame(rect.ridge_axis)
    if rect.ridge_axis == "x":
        u0, v0, u1, v1 = rect.x0, rect.y0, rect.x1, rect.y1
    else:
        u0, v0, u1, v1 = rect.y0, rect.x0, rect.y1, rect.x1
    hi_max = c.spec.roof.shed_high_side == "max"
    z = (lambda v: R.T + (v - v0) * R.tan) if hi_max else (lambda v: R.T + (v1 - v) * R.tan)
    nv = -1.0 if hi_max else 1.0          # lappeen normaalin v-komponentin etumerkki
    sin_p, cos_p = math.sin(math.radians(R.pitch)), R.cos
    up = F.vec(0, nv * sin_p, cos_p)
    wid = rect.id
    eave_axis = rect.ridge_axis
    end_axis = "y" if eave_axis == "x" else "x"
    eave1 = _walls_on_line(R.ext, eave_axis, v0, u0, u1, -1.0)
    eave2 = _walls_on_line(R.ext, eave_axis, v1, u0, u1, 1.0)
    gw0 = _walls_on_line(R.ext, end_axis, u0, v0, v1, -1.0)
    gw1 = _walls_on_line(R.ext, end_axis, u1, v0, v1, 1.0)
    planes = [p.id for p in R.result.planes if p.wing_id == wid]
    logs = c.spec.roof.gable_logs
    span = (v1 - v0) - R.t

    def inner(w: float) -> tuple[float, float]:
        e = R.t if logs else 0.0
        return u0 + e + w / 2, u1 - e - w / 2

    if sys_ == RoofStructureSystem.trusses:
        pos = positions(*inner(c.render_w), spacing)
        for k, u in enumerate(pos, start=1):
            m = c.box(f"RS-{wid}-T{k:02d}", "truss", None, F.p(u, v0, R.T), F.p(u, v1, R.T), F.vec(0, 0, 1),
                      wing=wid, span=v1 - v0, pitch=R.pitch, depends=eave1 + eave2 + planes, top_line=False)
            m.outline = [_p3(*F.p(u, v0 - R.o, z(v0 - R.o))), _p3(*F.p(u, v1 + R.o, z(v1 + R.o)))]
            m.bottom_chord = [_p3(*F.p(u, v0, R.T)), _p3(*F.p(u, v1, R.T))]
        c.connector("roof", "rafter_tie", 2 * len(pos))
        c.trusses.append(TrussScheduleRow(
            wing_id=wid, truss_type="mono", count=len(pos), span_mm=r1(v1 - v0), pitch_deg=R.pitch, spacing_mm=spacing,
            actual_spacing_mm=r1((pos[-1] - pos[0]) / (len(pos) - 1)) if len(pos) > 1 else 0.0, overhang_mm=r1(R.o),
            top_chord_length_mm=r1((v1 - v0 + 2 * R.o) / cos_p), height_mm=r1((v1 - v0) * R.tan),
            note="Pulpettiristikko; ristikkovalmistaja mitoittaa (ei rakennelaskentaa mallissa)."))
        return
    if sys_ == RoofStructureSystem.rafters:
        sec = _sec_or_default(c, st.member_section, "rafters", "member_section", "Kattoparret", wid)
        w = sec.width_mm if sec else c.render_w
        pos = positions(*inner(w), spacing)
        for k, u in enumerate(pos, start=1):
            c.box(f"RS-{wid}-R{k:02d}", "rafter", sec, F.p(u, v0 - R.o, z(v0 - R.o)), F.p(u, v1 + R.o, z(v1 + R.o)),
                  up, wing=wid, span=span, pitch=R.pitch, depends=eave1 + eave2 + planes)
        c.connector("roof", "rafter_tie", 2 * len(pos))
        c.sizing_targets.append((f"{wid}:rafter", "rafter", sec, span, spacing))
        c.hint(f"{wid}:rafter", "roof", spacing, pitch=R.pitch)
        if R.o > 0:
            vsec = _sec_or_default(c, None, "rafters", "verge_section", "Päätyräystään parret", wid)
            vw = vsec.width_mm if vsec else c.render_w
            for k, u in enumerate((u0 - R.o + vw / 2, u1 + R.o - vw / 2), start=1):
                c.box(f"RS-{wid}-G{k}", "verge_rafter", vsec, F.p(u, v0 - R.o, z(v0 - R.o)),
                      F.p(u, v1 + R.o, z(v1 + R.o)), up, wing=wid, pitch=R.pitch, depends=planes + gw0 + gw1)
            c.connector("roof", "rafter_tie", 2)
        return
    # orret päätyseinien varassa, kantavat seinät räystäillä
    psec = _sec_or_default(c, st.purlin_section, "purlins", "purlin_section", "Orret", wid)
    if not logs:
        c.issue("STRUCTURE_PURLINS_NEED_GABLE", Severity.warning,
                "Orret tukeutuvat hirsipäätyihin, mutta pulpettipäädyt eivät ole hirttä (gable_logs = false): orsien "
                "päätuennat puuttuvat mallista. Vaatii rakennesuunnittelijan mitoituksen.", wid)
    va, vb = v0 + R.t / 2, v1 - R.t / 2
    run = (vb - va) / cos_p
    n_int = max(0, int(math.ceil(run / spacing - 1e-9)) - 1)
    free = (u1 - u0) - (2 * R.t if logs else 0.0)
    for k in range(1, n_int + 1):
        v = va + k * (vb - va) / (n_int + 1)
        c.box(f"RS-{wid}-P{k:02d}", "purlin", psec, F.p(u0 - R.o, v, z(v)), F.p(u1 + R.o, v, z(v)), F.vec(0, 0, 1),
              wing=wid, span=free, depends=gw0 + gw1 + planes)
    c.connector("roof", "purlin_bracket", 2 * n_int)
    if n_int:
        c.hint(f"{wid}:purlin", "roof", (vb - va) / (n_int + 1), pitch=R.pitch)
        c.sizing_targets.append((f"{wid}:purlin", "purlin", psec, free, (vb - va) / (n_int + 1) / cos_p))


def _flat(c: _Ctx, R: _Roof, sys_: RoofStructureSystem, rects: list["_Rect"], spacing: float, st) -> None:
    main = rects[0]
    sec = None
    if sys_ == RoofStructureSystem.rafters:
        sec = _sec_or_default(c, st.member_section, "joists", "member_section", "Vasat", "roof")
    for i, r in enumerate(rects):
        x0, y0, x1, y1 = r.x0 - R.o, r.y0 - R.o, r.x1 + R.o, r.y1 + R.o
        if i > 0:
            if abs(r.y0 - main.y1) <= 1.0:
                y0 = main.y1 + R.o
            elif abs(r.y1 - main.y0) <= 1.0:
                y1 = main.y0 - R.o
            elif abs(r.x0 - main.x1) <= 1.0:
                x0 = main.x1 + R.o
            elif abs(r.x1 - main.x0) <= 1.0:
                x1 = main.x0 - R.o
        long_x = (r.x1 - r.x0) >= (r.y1 - r.y0)
        # vasat / ristikot lyhyemmän sivun suuntaan, jako pitkän sivun suuntaan
        F = _Frame("x" if long_x else "y")
        u0, v0, u1, v1 = (x0, y0, x1, y1) if long_x else (y0, x0, y1, x1)
        span = ((r.y1 - r.y0) if long_x else (r.x1 - r.x0)) - R.t
        planes = [p.id for p in R.result.planes if p.wing_id == r.id]
        w = (sec.width_mm if sec else c.render_w) if sys_ == RoofStructureSystem.rafters else c.render_w
        pos = positions(u0 + w / 2, u1 - w / 2, spacing)
        for k, u in enumerate(pos, start=1):
            if sys_ == RoofStructureSystem.rafters:
                c.box(f"RS-{r.id}-J{k:02d}", "joist", sec, F.p(u, v0, R.T), F.p(u, v1, R.T), F.vec(0, 0, 1),
                      wing=r.id, span=span, pitch=0.0, depends=planes)
            else:
                m = c.box(f"RS-{r.id}-T{k:02d}", "truss", None, F.p(u, v0 + R.o, R.T), F.p(u, v1 - R.o, R.T),
                          F.vec(0, 0, 1), wing=r.id, span=span + R.t, pitch=0.0, depends=planes, top_line=False)
                m.outline = [_p3(*F.p(u, v0, R.T)), _p3(*F.p(u, v1, R.T))]
        c.connector("roof", "rafter_tie", 2 * len(pos))
        if sys_ == RoofStructureSystem.rafters:
            c.sizing_targets.append((f"{r.id}:joist", "joist", sec, span, spacing))
            c.hint(f"{r.id}:joist", "roof", spacing)
        else:
            c.trusses.append(TrussScheduleRow(
                wing_id=r.id, truss_type="flat", count=len(pos), span_mm=r1(span + R.t), pitch_deg=0.0,
                spacing_mm=spacing, actual_spacing_mm=r1((pos[-1] - pos[0]) / (len(pos) - 1)) if len(pos) > 1 else 0.0,
                overhang_mm=r1(R.o), top_chord_length_mm=r1(v1 - v0),
                note="Tasakattoristikko; korkeus ja kallistukset ristikkovalmistajalta (ei mallissa)."))


# ------------------------------------------------------------------ pilarit ja palkit

def _eave_beam_width(c: _Ctx, comp: Optional["RoofComputation"], b) -> Optional[float]:
    """Kuormitusleveys palkille, joka kantaa katon räystäslinjaa (esim. katoksen avoin sivu); muuten None."""
    st = c.spec.roof.structure
    if comp is None or comp.result is None or len(comp.rects) != 1 or st is None or st.system not in (
            RoofStructureSystem.trusses, RoofStructureSystem.rafters):
        return None
    r = comp.rects[0]
    along_x = r.ridge_axis == "x" if comp.result.type != RoofType.flat else (r.x1 - r.x0) >= (r.y1 - r.y0)
    p, q = (b.start, b.end) if along_x else (b.start.model_copy(update={"x": b.start.y, "y": b.start.x}),
                                             b.end.model_copy(update={"x": b.end.y, "y": b.end.x}))
    v0, v1 = (r.y0, r.y1) if along_x else (r.x0, r.x1)
    if abs(p.y - q.y) > 1.0 or min(abs(p.y - v0), abs(p.y - v1)) > 400.0:
        return None
    ridge_beam = comp.result.type == RoofType.gable and st.system == RoofStructureSystem.rafters
    return (v1 - v0) / (4 if ridge_beam else 2) + comp.overhang


def _user_members(c: _Ctx, floors: list["FloorPrep"], roof: Optional[RoofResult], T: Optional[float],
                  comp: Optional["RoofComputation"] = None) -> None:
    spec = c.spec
    from .fittings import _roof_z_at
    ext0 = [g for g in floors[0].geoms if g.is_exterior] if floors else []
    outline = None
    if ext0:
        loop = exterior_loop([((g.wall.start.x, g.wall.start.y), (g.wall.end.x, g.wall.end.y), g.thickness)
                              for g in ext0])
        outline = loop[0] if loop else None
    wall_ids = {g.id for fp in floors for g in fp.geoms}
    col_ids = {col.id for col in spec.columns}
    base_T = T if T is not None else (max((fp.layouts[g.id].top_z for fp in floors for g in fp.geoms), default=None))
    beams_by_col: dict[str, list] = {}
    col_loads: dict[str, list[Optional[tuple[float, float]]]] = {}    # pilari → palkeittain (leveys, ala); None = ei tiedossa
    for b in spec.beams:
        for sid in b.support_ids:
            beams_by_col.setdefault(sid, []).append(b)
    beam_top: dict[str, float] = {}
    beam_h: dict[str, float] = {}
    for b in spec.beams:
        sec = c.section(b.section_id, f"Palkki {b.id}", b.id)
        top = b.top_z_mm if b.top_z_mm is not None else base_T
        if top is None:
            c.issue("STRUCTURE_HEIGHT_UNKNOWN", Severity.warning,
                    f"Palkin {b.id} korkoa ei voi päätellä (ei seiniä); anna top_z_mm.", b.id)
            continue
        beam_top[b.id] = top
        unknown = [s for s in b.support_ids if s not in col_ids and s not in wall_ids]
        if unknown:
            c.issue("STRUCTURE_SUPPORT_UNKNOWN", Severity.warning,
                    f"Palkin {b.id} tuki(a) {', '.join(unknown)} ei löydy pilareista eikä seinistä.", b.id)
        if not b.support_ids:
            c.issue("STRUCTURE_SUPPORT_MISSING", Severity.warning,
                    f"Palkille {b.id} ei ole merkitty tukia (support_ids); tuenta suunniteltava.", b.id)
        h = sec.height_mm if sec else c.render_h
        beam_h[b.id] = h
        zc = top - h / 2
        L = math.hypot(b.end.x - b.start.x, b.end.y - b.start.y)
        c.box(b.id, "beam", sec, (b.start.x, b.start.y, zc), (b.end.x, b.end.y, zc), (0.0, 0.0, 1.0),
              source="user", span=L, depends=list(b.support_ids), top_line=False)
        c.connector("columns_beams", "beam_bracket", 2)
        c.sizing_targets.append((b.id, "beam", sec, L, None))
        lw = _eave_beam_width(c, comp, b)
        sup_cols = [col for col in spec.columns if col.id in b.support_ids]
        if lw is not None and L > 1.0 and len(sup_cols) >= 2:
            ts = sorted(((k.x_mm - b.start.x) * (b.end.x - b.start.x) + (k.y_mm - b.start.y) * (b.end.y - b.start.y)) / L
                        for k in sup_cols)
            bay = max([y - x for x, y in zip(ts, ts[1:])] + [2 * ts[0], 2 * (L - ts[-1])])
            c.hint(b.id, "roof", lw, pitch=float(roof.pitch_deg) if roof is not None else 0.0, span_mm=bay)
            for k in sup_cols:
                col_loads.setdefault(k.id, []).append((lw, lw * bay * 1.25))    # 1,25: jatkuvan palkin välituki
        else:
            for k in sup_cols:
                col_loads.setdefault(k.id, []).append(None)
    for kid, loads in col_loads.items():
        if all(x is not None for x in loads):             # kaikkien pilariin tukeutuvien palkkien kuormat yhteensä
            c.hint(kid, "roof", max(x[0] for x in loads), pitch=float(roof.pitch_deg) if roof is not None else 0.0,
                   area_mm2=sum(x[1] for x in loads))
    for col in spec.columns:
        sec = c.section(col.section_id, f"Pilari {col.id}", col.id)
        top: Optional[float] = None
        if col.height_mm is not None:
            top = col.base_z_mm + col.height_mm
        else:
            sup = [beam_top[b.id] - beam_h[b.id] for b in beams_by_col.get(col.id, []) if b.id in beam_top]
            if sup:
                top = min(sup)
            else:
                rz = _roof_z_at(roof, col.x_mm, col.y_mm)
                top = rz if rz is not None else base_T
        if top is None or top <= col.base_z_mm + 1.0:
            c.issue("STRUCTURE_COLUMN_HEIGHT_INVALID", Severity.warning,
                    f"Pilarin {col.id} korkeutta ei voi päätellä tai se ei ole positiivinen; anna height_mm.", col.id)
            continue
        deps = sorted(b.id for b in beams_by_col.get(col.id, []))
        c.box(col.id, "column", sec, (col.x_mm, col.y_mm, col.base_z_mm), (col.x_mm, col.y_mm, top),
              (0.0, 1.0, 0.0), source="user", depends=deps, top_line=False)
        c.connector("columns_beams", "column_base", 1)
        c.connector("columns_beams", "column_cap", 1)
        inside = outline is not None and point_in_polygon((col.x_mm, col.y_mm), outline)
        if inside:
            c.connector("columns_beams", "settlement_adjuster", 1)
            c.issue("STRUCTURE_SETTLEMENT_ALLOWANCE", Severity.info,
                    f"Pilari {col.id} on hirsirungon sisällä: hirsiseinän liike (painumaton ≠ liikkumaton) on otettava "
                    "huomioon säätövaralla; tarve vahvistettava valmistajalta ja rakennesuunnittelijalta.", col.id)
        c.sizing_targets.append((col.id, "column", sec, top - col.base_z_mm, None))


# ------------------------------------------------------------------ mitoitustarkistus (vain taulukosta)

def _lookup(tables: list[SpanTable], kind: str, sid: str, spacing: Optional[float], snow: Optional[float]
            ) -> tuple[Optional[float], Optional[str]]:
    if spacing is None or snow is None:
        return None, None
    best: Optional[tuple[float, float, float, str]] = None
    for t in sorted(tables, key=lambda t: t.id):
        if t.member_kind != kind or not t.source or (t.status or "").lower() not in ("verified", "preliminary"):
            continue
        for row in t.rows:
            if row.section_id != sid or row.spacing_mm + 1e-6 < spacing or row.snow_load_kn_m2 + 1e-9 < snow:
                continue
            key = (row.spacing_mm, row.snow_load_kn_m2, -row.max_span_mm, t.id)
            if best is None or key < best:
                best = key
    if best is None:
        return None, None
    return -best[2], best[3]


def _sizing(c: _Ctx, snow: Optional[float]) -> None:
    for target, kind, sec, span, spacing in c.sizing_targets:
        allowed, table = (_lookup(c.sl.span_tables, kind, sec.id, spacing, snow) if sec is not None else (None, None))
        if allowed is None:
            res, note = "not_checked", "Vaatii rakennesuunnittelijan mitoituksen (ei julkista nimettyä taulukkoa " \
                                       "tälle osalle, k-välille ja lumikuormalle)."
        elif span is not None and span > allowed + 1e-6:
            res, note = "exceeds_table", f"Jänneväli ylittää taulukon {table} arvon; vaatii rakennesuunnittelijan mitoituksen."
        else:
            res, note = "within_table", f"Taulukon {table} rajoissa (alustava tarkistus, ei rakennelaskentaa)."
        c.sizing.append(SizingCheck(target=target, member_kind=kind, section_id=sec.id if sec else None,
                                    span_mm=r1(span) if span is not None else None,
                                    spacing_mm=r1(spacing) if spacing is not None else None, snow_load_kn_m2=snow,
                                    allowed_span_mm=allowed, table_id=table, result=res, note=note))
    unchecked = [s for s in c.sizing if s.result != "within_table"]
    if unchecked or c.trusses:
        what = ", ".join(sorted({s.target for s in unchecked})[:8])
        c.issue("STRUCTURE_SIZING_REQUIRED", Severity.blocks_production,
                "Kantavien rakenteiden mitoitus puuttuu: vaatii rakennesuunnittelijan mitoituksen"
                + (f" ({what}{' …' if len(unchecked) > 8 else ''})" if what else "")
                + ". Malli ei tee rakennelaskentaa eikä väitä määräystenmukaisuutta.", c.spec.id)
    for s in c.sizing:
        if s.result == "exceeds_table":
            c.issue("STRUCTURE_SPAN_EXCEEDS_TABLE", Severity.warning,
                    f"{s.target}: jänneväli {fmt_mm(s.span_mm or 0)} mm ylittää taulukon {s.table_id} arvon "
                    f"{fmt_mm(s.allowed_span_mm or 0)} mm.", s.target)


# ------------------------------------------------------------------ lumikuorma (alustava, ei mitoitus)

def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def snow_shape_mu1(pitch_deg: float, rules: dict) -> Optional[float]:
    """Muotokerroin μ1 harja- ja pulpettikatolle (SFS-EN 1991-1-3 §5.3.2, taulukko 5.2) kirjaston snow_rules.mu1
    -parametreilla: α ≤ full_until_deg → flat_value; full_until_deg < α < zero_from_deg → lineaarinen;
    α ≥ zero_from_deg → 0. Puuttuva/virheellinen sääntö → None (arvoa ei keksitä)."""
    m = rules.get("mu1") if isinstance(rules, dict) else None
    if not isinstance(m, dict):
        return None
    flat, a0, a1 = _num(m.get("flat_value")), _num(m.get("full_until_deg")), _num(m.get("zero_from_deg"))
    if flat is None or a0 is None or a1 is None or a1 <= a0:
        return None
    a = float(pitch_deg)
    if a <= a0:
        return flat
    if a >= a1:
        return 0.0
    return flat * (a1 - a) / (a1 - a0)


def _rule_value(rules: dict, key: str) -> Optional[float]:
    v = rules.get(key)
    return _num(v.get("value")) if isinstance(v, dict) else _num(v)


def roof_snow_load(sk: Optional[float], pitch_deg: Optional[float], rules: dict, *, source_sk: Optional[str] = None,
                   country: Optional[str] = None) -> Optional[RoofSnowLoad]:
    """s = μ1 · Ce · Ct · s_k. None, jos s_k, kaltevuus tai kirjaston sääntö puuttuu."""
    if sk is None or pitch_deg is None or not rules:
        return None
    mu = snow_shape_mu1(pitch_deg, rules)
    ce, ct = _rule_value(rules, "ce_default"), _rule_value(rules, "ct_default")
    if mu is None or ce is None or ct is None:
        return None
    src = rules.get("source") if isinstance(rules.get("source"), dict) else {}
    return RoofSnowLoad(
        ground_kn_m2=float(sk), ground_source=source_sk, country=country, pitch_deg=float(pitch_deg),
        mu1=round(mu, 4), ce=ce, ct=ct, roof_kn_m2=round(mu * ce * ct * float(sk), 3),
        method="s = μ1 · Ce · Ct · s_k (kinostumaton tapaus, μ1 kaltevuuden mukaan); alustava, ei mitoitus",
        source=str(src.get("standard")) if src.get("standard") else None)


def _fmt_kn(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _g(v: float) -> str:
    return f"{v:g}".replace(".", ",")


# ------------------------------------------------------------------ NR-ristikoiden sääntötarkistus (ei mitoitus)

def _by_span(rows, span: float) -> Optional[float]:
    """Ensimmäinen rivi, jonka max_span_mm ≥ jänneväli (None = loput). Rivit järjestetään rajan mukaan."""
    if not isinstance(rows, list):
        return None
    ok = [r for r in rows if isinstance(r, dict) and _num(r.get("value")) is not None
          and (r.get("max_span_mm") is None or _num(r.get("max_span_mm")) is not None)]
    ok.sort(key=lambda r: (r.get("max_span_mm") is None, _num(r.get("max_span_mm")) or 0.0))
    for r in ok:
        m = _num(r.get("max_span_mm"))
        if m is None or span <= m + 1e-6:
            return _num(r.get("value"))
    return None


def _nr_source(tr: dict) -> str:
    src = tr.get("source") if isinstance(tr.get("source"), dict) else {}
    parts = [src.get("publisher"), src.get("title"), (f"v{src['version']}" if src.get("version") else None),
             src.get("date")]
    return ", ".join(str(p) for p in parts if p) or "NR-ohje"


def _nr_trusses(c: _Ctx, sk: Optional[float], rsl: Optional[RoofSnowLoad]) -> None:
    """Täydentää ristikkorivit NR-ohjeen vähimmäismitoilla, korkeudella ja kaksiosaisuudella sekä varoittaa
    sääntöjen ylityksistä. Ei estä luonnosta; ristikkovalmistaja mitoittaa."""
    tr = c.sl.truss_rules or {}
    names = {t.get("id"): t.get("name_fi") for t in tr.get("truss_types") or [] if isinstance(t, dict)}
    src = _nr_source(tr) if tr else ""
    lumber = tr.get("typical_lumber") if isinstance(tr.get("typical_lumber"), dict) else {}
    hp = tr.get("single_piece_max_height_mm") if isinstance(tr.get("single_piece_max_height_mm"), dict) else {}
    h_lo, h_hi = _num(hp.get("min")), _num(hp.get("max"))
    for row in c.trusses:
        row.ground_snow_load_kn_m2 = sk
        row.roof_snow_load_kn_m2 = rsl.roof_kn_m2 if rsl is not None else None
        if not tr:
            continue
        row.type_name_fi = names.get(row.truss_type)
        L = float(row.span_mm)
        row.min_thickness_mm = _by_span(tr.get("min_thickness_mm"), L)
        row.min_chord_height_mm = _by_span(tr.get("min_chord_height_mm"), L)
        row.min_web_height_mm = _by_span(tr.get("min_web_height_mm"), L)
        ent = f"{c.spec.id}:truss:{row.wing_id}"
        dims = [f"paksuus ≥ {fmt_mm(row.min_thickness_mm)} mm" if row.min_thickness_mm is not None else None,
                f"paarteet ja reunasauvat ≥ {fmt_mm(row.min_chord_height_mm)} mm"
                if row.min_chord_height_mm is not None else None,
                f"uumasauvat ≥ {fmt_mm(row.min_web_height_mm)} mm" if row.min_web_height_mm is not None else None]
        braced = _num(tr.get("braced_web_min_height_mm"))
        if braced is not None:
            dims.append(f"nurjahdustuettu uumasauva {fmt_mm(braced)} mm")
        if any(dims):
            c.issue("NR_TRUSS_MIN_DIMENSIONS", Severity.info,
                    f"Siiven {row.wing_id} {row.type_name_fi or 'ristikot'} (jänneväli {fmt_mm(L)} mm): NR-ohjeen "
                    f"vähimmäismitat {', '.join(d for d in dims if d)} ({src}). Ristikkovalmistaja mitoittaa; "
                    "tieto välitetään tilausluonnokseen.", ent)
        if row.min_thickness_mm is not None and row.min_chord_height_mm is not None and (
                c.render_w + 1e-6 < row.min_thickness_mm or c.render_h + 1e-6 < row.min_chord_height_mm):
            c.issue("NR_TRUSS_RENDER_BELOW_MIN", Severity.warning,
                    f"Ristikon piirtomitta {fmt_mm(c.render_w)} × {fmt_mm(c.render_h)} mm (rakennekirjasto "
                    f"truss_render) alittaa NR-ohjeen vähimmäismitan ({fmt_mm(row.min_thickness_mm)} × "
                    f"{fmt_mm(row.min_chord_height_mm)} mm); 3D-kuva on vain kaavio.", ent)
        if row.height_mm is not None and h_lo is not None and h_hi is not None:
            if row.height_mm > h_hi + 1e-6:
                row.two_part = True
                c.issue("NR_TRUSS_TWO_PART", Severity.warning,
                        f"Siiven {row.wing_id} ristikon korkeus noin {fmt_mm(row.height_mm)} mm ylittää yksiosaisen "
                        f"ristikon enimmäiskorkeuden (noin {fmt_mm(h_lo)}–{fmt_mm(h_hi)} mm, {src}): ristikko "
                        "tehdään kahdessa osassa (esim. pukkiristikolla); ratkaisu ristikkovalmistajalta.", ent)
            elif row.height_mm > h_lo + 1e-6:
                row.two_part = None
                c.issue("NR_TRUSS_HEIGHT_LIMIT", Severity.info,
                        f"Siiven {row.wing_id} ristikon korkeus noin {fmt_mm(row.height_mm)} mm on yksiosaisen "
                        f"ristikon raja-alueella ({fmt_mm(h_lo)}–{fmt_mm(h_hi)} mm): kaksiosaisuus "
                        "ristikkovalmistajalta.", ent)
            else:
                row.two_part = False
        lmax, lfj = _num(lumber.get("max_length_mm")), _num(lumber.get("max_length_finger_jointed_mm"))
        tcl = float(row.top_chord_length_mm)
        if lfj is not None and tcl > lfj + 1e-6:
            c.issue("NR_TRUSS_CHORD_LENGTH", Severity.warning,
                    f"Siiven {row.wing_id} yläpaarteen pituus {fmt_mm(tcl)} mm ylittää sormijatketun sahatavaran "
                    f"tyypillisen enimmäispituuden {fmt_mm(lfj)} mm ({src}): paarre jatkettava; ristikkovalmistajan "
                    "ratkaisu.", ent)
        elif lmax is not None and tcl > lmax + 1e-6:
            c.issue("NR_TRUSS_CHORD_JOINT", Severity.info,
                    f"Siiven {row.wing_id} yläpaarre {fmt_mm(tcl)} mm on pidempi kuin sahatavaran tyypillinen "
                    f"enimmäispituus {fmt_mm(lmax)} mm: paarre sormijatkettu (enintään {fmt_mm(lfj or 0)} mm) tai "
                    "jatkettu naulalevyllä ristikkovalmistajan suunnitelman mukaan.", ent)


# ------------------------------------------------------------------ materiaalit

def _materials(c: _Ctx, roof: Optional[RoofResult], st) -> list[StructureMaterial]:
    out: list[StructureMaterial] = []
    groups: dict[tuple[str, str, str], list[StructuralMember]] = {}
    for m in c.members:
        if m.kind == "truss" or m.section_id is None or m.width_mm is None:
            continue
        sec = next(s for s in c.sl.sections if s.id == m.section_id)
        g = {"roof": "roof", "user": "columns_beams"}.get(m.source, m.source)
        groups.setdefault((g, sec.kind, sec.id), []).append(m)
    for (g, kind, sid), ms in sorted(groups.items()):
        sec = next(s for s in c.sl.sections if s.id == sid)
        jm = sum(m.length_mm for m in ms) / 1000.0
        vol = sum(m.volume_m3 or 0.0 for m in ms)
        lengths: dict[float, int] = {}
        for m in ms:
            lengths[m.length_mm] = lengths.get(m.length_mm, 0) + 1
        pieces = [{"length_mm": L, "count": float(n)} for L, n in sorted(lengths.items(), reverse=True)]
        kinds = ", ".join(sorted({KIND_NAMES_FI[m.kind] for m in ms}))
        if kind == "sawn":
            q, unit = round(jm, 3), "jm"
        else:
            q, unit = round(vol, 4), "m3"
        out.append(StructureMaterial(
            key=f"{g}:{kind}:{sid}", group=g, category=kind, ref=sid, description=f"{sec.name or sid} ({kinds})",
            quantity=q, unit=unit, count=len(ms), volume_m3=round(vol, 4), pieces=pieces,
            note="Tilauspituudet ilman jatkoksia ja katkaisuoptimointia (luonnos)."))
    for row in c.trusses:
        out.append(StructureMaterial(
            key=f"roof:truss:{row.truss_type}:{row.wing_id}", group="roof", category="truss", ref=row.truss_type,
            description=f"Kattoristikko ({'harja' if row.truss_type == 'gable' else 'pulpetti' if row.truss_type == 'mono' else 'tasakatto'}), "
                        f"siipi {row.wing_id}, jänneväli {fmt_mm(row.span_mm)} mm, {row.pitch_deg:g}°, k{fmt_mm(row.spacing_mm)}",
            quantity=float(row.count), unit="kpl", count=row.count, span_mm=row.span_mm,
            note="Ristikkovalmistaja mitoittaa; määrä tilausluonnokseen."))
    names = {i.id: i for i in c.sl.connectors}
    for (g, cid), n in sorted(c.connectors.items()):
        it = names.get(cid)
        out.append(StructureMaterial(key=f"{g}:connector:{cid}", group=g, category="connector", ref=cid,
                                     description=(it.name if it and it.name else cid), quantity=float(n), unit="kpl",
                                     count=n, note=(it.rule or "") if it else "Kiinnike puuttuu kirjastosta."))
    if roof is not None and st is not None and st.system in ROOF_SYSTEMS and any(m.source == "roof" for m in c.members):
        area = roof.area_m2
        sh = {i.kind: i for i in c.sl.sheathing}
        if st.sheathing == "boards" and "boards" in sh:
            it = sh["boards"]
            q = area * (1 + (it.waste_pct or 0) / 100)
            out.append(StructureMaterial(key=f"roof:sheathing:{it.id}", group="roof", category="sheathing", ref=it.id,
                                         description=it.name or it.id, quantity=round(q, 3), unit="m2",
                                         note=it.note or ""))
        if st.sheathing == "battens" and "battens" in sh and (sh["battens"].spacing_mm or 0) > 0:
            it = sh["battens"]
            q = area / (it.spacing_mm / 1000.0)
            out.append(StructureMaterial(key=f"roof:sheathing:{it.id}", group="roof", category="sheathing", ref=it.id,
                                         description=it.name or it.id, quantity=round(q, 3), unit="jm",
                                         note=it.note or ""))
            if st.underlay == "membrane" and "counter_battens" in sh:
                cb = sh["counter_battens"]
                slope = sum(m.length_mm for m in c.members if m.kind in ("rafter", "verge_rafter", "valley_rafter"))
                for m in c.members:
                    if m.kind == "truss" and len(m.outline) >= 2:
                        slope += sum(math.dist((a.x, a.y, a.z), (b.x, b.y, b.z)) for a, b in zip(m.outline, m.outline[1:]))
                if slope > 0:
                    out.append(StructureMaterial(key=f"roof:sheathing:{cb.id}", group="roof", category="sheathing",
                                                 ref=cb.id, description=cb.name or cb.id,
                                                 quantity=round(slope / 1000.0, 3), unit="jm", note=cb.note or ""))
        if st.underlay == "membrane" and c.sl.underlays:
            it = c.sl.underlays[0]
            q = area * (1 + (it.waste_pct or 0) / 100)
            out.append(StructureMaterial(key=f"roof:underlay:{it.id}", group="roof", category="underlay", ref=it.id,
                                         description=it.name or it.id, quantity=round(q, 3), unit="m2",
                                         note=it.note or ""))
    out += c.extra_materials
    order = {"roof": 0, "columns_beams": 1, "loft": 2, "terrace_roof": 3}
    cat = {"truss": 0, "glulam": 1, "sawn": 2, "connector": 3, "sheathing": 4, "underlay": 5, "misc": 6}
    return sorted(out, key=lambda m: (order[m.group], cat[m.category], m.key))


# ------------------------------------------------------------------ pääfunktio

def compute_structure(spec: BuildingSpec, lib: Library, floors: list["FloorPrep"],
                      roof_comp: Optional["RoofComputation"], lft: Optional["LoftOutput"] = None) -> StructureOutput:
    if not uses_structure(spec):
        return StructureOutput()
    c = _Ctx(spec, lib)
    st = spec.roof.structure
    roof = roof_comp.result if roof_comp is not None else None
    for msg in c.sl.load_issues[:5]:
        c.issue("STRUCTURAL_LIBRARY_ISSUE", Severity.info, msg, spec.id)
    snow = st.snow_load_kn_m2 if st is not None else None
    T: Optional[float] = roof_comp.base_z if roof_comp is not None and roof is not None else None
    spacing: Optional[float] = None
    if st is not None and st.system == RoofStructureSystem.none:
        c.issue("ROOF_STRUCTURE_NOT_DESIGNED", Severity.warning,
                "Kattorakennetta ei ole valittu (system = none): kantavia osia ei mallinneta, ja katon hinta-arvio "
                "sisältää kattorakenteen yleisellä €/m²-hinnalla. Valitse ristikot, parret tai orret.", spec.id)
    elif st is not None:
        sys_ = st.system
        key = {"trusses": "trusses", "rafters": "rafters", "purlins": "purlins"}[sys_.value]
        if roof is None or roof_comp is None or not roof_comp.rects:
            c.issue("STRUCTURE_NO_ROOF", Severity.warning,
                    f"Kattorakennetta ({SYSTEM_NAMES_FI[sys_.value]}) ei muodostettu, koska katon geometriaa ei "
                    "muodostettu (ks. katon varoitukset).", spec.id)
        elif sys_ == RoofStructureSystem.purlins and roof.type == RoofType.flat:
            c.issue("STRUCTURE_SYSTEM_UNSUPPORTED", Severity.warning,
                    "Orsirakenne vaatii harja- tai pulpettikaton (päätyjen varassa); tasakatolle valitse kattoparret "
                    "(vasat) tai ristikot. Kattorakennetta ei muodostettu.", spec.id)
        else:
            if roof.type == RoofType.flat and sys_ == RoofStructureSystem.rafters:
                key = "joists"
            spacing = _spacing(c, key, st.spacing_mm, spec.id)
            if spacing is not None:
                ext = [g for g in floors[0].geoms if g.is_exterior]
                R = _Roof(T=roof_comp.base_z, o=roof_comp.overhang, pitch=float(roof.pitch_deg),
                          tan=math.tan(math.radians(roof.pitch_deg)), cos=math.cos(math.radians(roof.pitch_deg)),
                          t=max(g.thickness for g in ext), ext=ext, result=roof)
                rects = roof_comp.rects
                if roof.type == RoofType.gable:
                    main = rects[0]
                    gk = "log_gable" if spec.roof.gable_logs else "frame_gable"
                    m_half = ((main.y1 - main.y0) if main.ridge_axis == "x" else (main.x1 - main.x0)) / 2
                    _gable_rect(c, R, sys_, main, (gk, gk), spacing, None, st)
                    for w in rects[1:]:
                        # siiven kehyksessä u = siiven harjan suunta; liittymäpää päärungon puolella
                        far_hi = (w.x0 >= main.x1 - 1.0) if w.ridge_axis == "x" else (w.y0 >= main.y1 - 1.0)
                        ends = ("junction", gk) if far_hi else (gk, "junction")
                        _gable_rect(c, R, sys_, w, ends, spacing, m_half, st)
                    if len(rects) > 1:
                        c.issue("STRUCTURE_VALLEY_SIMPLIFIED", Severity.info,
                                "Siipien liittymät (laaksot) on mallinnettu yksinkertaistettuina: päärungon osat jatkuvat "
                                "liittymän ohi, siiven osat päättyvät päärungon räystäslinjaan.", spec.id)
                elif roof.type == RoofType.shed:
                    _shed(c, R, sys_, rects[0], spacing, st)
                else:
                    _flat(c, R, sys_, rects, spacing, st)
                if sys_ == RoofStructureSystem.trusses:
                    c.issue("STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER", Severity.blocks_production,
                            "Kattoristikot mitoittaa ja valmistaa ristikkovalmistaja: malli antaa vain määrän, "
                            "jännevälin, kaltevuuden ja k-välin tilausluonnokseen.", spec.id)
                if snow is None:
                    c.issue("SNOW_LOAD_UNKNOWN", Severity.warning,
                            "Lumikuorma ei ole tiedossa (rakennuspaikkaa ei ole annettu eikä maaprofiilissa ole "
                            "vahvistettua arvoa): vaatii rakennesuunnittelijan mitoituksen.", spec.id)
                c.issue("STRUCTURE_SETTLEMENT_NOTE", Severity.info,
                        "Kattorakenteen liitokset hirsiseinään on tehtävä hirren liikkeen sallivina (painumaton ≠ "
                        "liikkumaton, CLAUDE.md §2); liitosdetaljit ovat luonnosmääriä.", spec.id)
    rsl: Optional[RoofSnowLoad] = None
    if snow is not None and st is not None:
        country = st.snow_load_country
        if country is None:
            c.issue("SNOW_LOAD_COUNTRY_UNKNOWN", Severity.info,
                    "Lumikuorman s_k maata ei ole merkitty (snow_load_country): arvoa ei ole tarkistettu kansallisen "
                    "liitteen arvojoukkoa vasten.", spec.id)
        else:
            vals = ground_snow_load_values(country)
            if vals is None:
                c.issue("SNOW_LOAD_NATIONAL_VALUES_MISSING", Severity.info,
                        f"Maalle {country} ei ole kirjattu lähteellistä maan ominaislumikuorman arvojoukkoa; s_k = "
                        f"{_fmt_kn(snow)} kN/m² on käyttäjän antama ja tarkistamaton.", spec.id)
            elif not any(abs(v - snow) < 1e-9 for v in vals):
                c.issue("SNOW_LOAD_NOT_IN_NATIONAL_SET", Severity.warning,
                        f"s_k = {_fmt_kn(snow)} kN/m² ei ole maan {country} kansallisen liitteen arvo "
                        f"({', '.join(_fmt_kn(v) for v in vals)} kN/m²).", spec.id)
        if roof is not None:
            rsl = roof_snow_load(snow, float(roof.pitch_deg), c.sl.snow_rules, source_sk=st.snow_load_source,
                                 country=country)
            if rsl is not None:
                c.issue("ROOF_SNOW_LOAD_PRELIMINARY", Severity.warning,
                        f"Katon lumikuorma (alustava) s = μ1 · Ce · Ct · s_k = {_g(rsl.mu1)} · {_g(rsl.ce)} · {_g(rsl.ct)} · "
                        f"{_fmt_kn(snow)} = {_fmt_kn(rsl.roof_kn_m2)} kN/m² (kaltevuus {_g(rsl.pitch_deg)}°, "
                        f"SFS-EN 1991-1-3 taulukko 5.2). Kinostumaton tapaus; ei mitoitus: kinostumat, lumiesteet ja "
                        "epäsymmetrinen kuorma rakennesuunnittelijalta.", spec.id)
            else:
                c.issue("ROOF_SNOW_RULES_MISSING", Severity.info,
                        "Katon lumikuormaa ei laskettu: rakennekirjastossa ei ole muotokerroinsääntöä (snow_rules).",
                        spec.id)
    _nr_trusses(c, snow, rsl)
    if spec.columns or spec.beams:
        _user_members(c, floors, roof, T, roof_comp)
    if lft is not None:     # schema 1.6: parven välipohja ja kaide, terassikatokset
        from .loft import add_loft_members, add_terrace_roof_members
        add_loft_members(c, lft)
        add_terrace_roof_members(c, lft)
    if c.members or (st is not None and st.system != RoofStructureSystem.none):
        c.issue("STRUCTURE_GEOMETRY_SIMULATED", Severity.info,
                "Kantavien rakenteiden geometria ja määrät ovat luonnosarvoja: osat piirretään kattolinjan alapuolelle "
                "(rakennepaksuutta ei lisätä katon korkoon), jako on tasajako ja liitosdetaljit luonnosmääräsäännöillä. "
                "Ei rakennelaskentaa; ei määräystenmukaisuusväitettä.", spec.id)
    _sizing(c, snow)
    from .sizing import preliminary_design
    preliminary = preliminary_design(c, floors, roof_comp, lft)
    result = StructureResult(
        system=st.system if st is not None else None, spacing_mm=spacing,
        sheathing=st.sheathing if st is not None else None, underlay=st.underlay if st is not None else None,
        members=c.members, trusses=c.trusses, materials=_materials(c, roof, st), sizing=c.sizing,
        snow_load_kn_m2=snow, snow_load_status=DataStatus.user_entered if snow is not None else DataStatus.missing,
        snow_load_source=st.snow_load_source if st is not None else None, roof_snow_load=rsl,
        library_version=c.sl.version,
        status=DataStatus.simulated, preliminary=preliminary,
        notes=["Luonnos: ei rakennelaskentaa. Mitoitus = rakennesuunnittelija; ristikot = ristikkovalmistaja."])
    return StructureOutput(result=result, issues=c.issues)


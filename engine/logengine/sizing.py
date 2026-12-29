"""Alustava mitoitus (Eurokoodi 5 -kaavat): parret, vasat, orret, harjapalkit, palkit, pilarit ja leveät aukot.

ALUSTAVA (CLAUDE.md §14): tulos ohjaa luonnosta ja hinta-arviota. Se ei ole rakennesuunnittelijan mitoitus, ei poista
STRUCTURE_SIZING_REQUIRED-estettä eikä väitä määräystenmukaisuutta. Laskenta käynnistyy vain, kun käyttäjä on antanut
lumikuorman ja maastoluokan (RoofStructure.snow_load_kn_m2 + wind_terrain). Kaikki lähtöarvot ovat tiedostossa
manufacturers/structural/preliminary_design.json lähteineen ja statuksineen.

Yksinkertaistukset (varmalla puolella, ellei toisin mainita): palkit yksiaukkoisina, kokokerroin kh = 1, tuuli painaa kattoa
samaan aikaan lumen kanssa, kmod keskipitkän kuorman mukaan. Mukana EIVÄT ole: laaksojen kinostumat, noste ja ankkurointi,
jäykistys, tukipainet, kiepahdus, värähtely, palo ja perustukset (`open_items`). Yksiköt: N ja mm, kuormat kN/m².
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Optional

from .geometry.rounding import fmt_mm, r1
from .model import (BuildingSpec, Library, PreliminaryCheck, PreliminaryDesign, PreliminaryLoads, PreliminaryOpening,
                    RoofStructureSystem, RoofType, Severity, StructuralSection)

if TYPE_CHECKING:  # pragma: no cover
    from .structure import Hint, _Ctx

GRAVITY = 9.81
# laji → (käyttötarkoitus kirjastossa, taipumaryhmä)
KINDS = {"rafter": ("rafter", "secondary"), "joist": ("joist", "secondary"), "floor_joist": ("joist", "floor"),
         "purlin": ("purlin", "secondary"), "ridge_purlin": ("ridge_beam", "main"), "ridge_beam": ("ridge_beam", "main"),
         "beam": ("beam", "main"), "column": ("column", "main")}
OPEN_ITEMS = [
    "Laaksojen, lumiesteiden ja korkeuserojen lumikinostumat sekä epäsymmetrinen lumikuorma",
    "Tuulen noste, ankkurointi ja rakennuksen jäykistys",
    "Hirsiseinien kantavuus, ylityshirret ja tukipaineet (Vaaran lujuustiedot puuttuvat)",
    "Laaksoparret, päätyräystäät, vaihtopalkit sekä liitokset ja kiinnikkeet",
    "Kiepahdus, lattian värähtely, palonkesto, painumavarat ja perustukset",
]


@dataclass(frozen=True)
class Line:
    """Palkin ominaiskuormat: tasainen g, s, w [N/mm = kN/m] ja keskellä oleva pistekuorma pg, ps, pw [N]."""
    g: float
    s: float
    w: float
    floor: bool = False
    pg: float = 0.0
    ps: float = 0.0
    pw: float = 0.0


def peak_pressure(terrain: str, height_mm: float, D: dict) -> float:
    """Puuskanopeuspaine qp(z) kN/m² (EN 1991-1-4 kaavat 4.3–4.8, co = kI = 1)."""
    W = D["wind"]
    t = W["terrains"][terrain]
    z0 = t["z0"]
    z = max(height_mm / 1000.0, t["zmin"])
    kr = t.get("kr", 0.19 * (z0 / 0.05) ** 0.07)
    ln = math.log(z / z0)
    vm = kr * ln * W["vb0_ms"]
    return (1 + 7 / ln) * 0.5 * W["rho"] * vm * vm / 1000.0


def _interp(points: list[list[float]], x: float) -> float:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * max(0.0, x - x0) / (x1 - x0)
    return points[-1][1]


def check_beam(sec: StructuralSection, L: float, q: Line, group: str, D: dict, *, cos_p: float = 1.0
               ) -> tuple[float, str, float]:
    """(käyttöaste, määräävä tarkistus, murtorajatilan viivakuorma kN/m). L = vaakasuora jänneväli."""
    m, t, k = D["materials"][sec.material], D["timber"], D["combinations"]
    b, h = float(sec.width_mm), float(sec.height_mm)
    own = m["rho_mean"] * GRAVITY * b * h * 1e-9 / cos_p
    g = q.g + own
    psi0 = k["psi0_wind"]
    worst = (0.0, "bending")
    q_max = 0.0
    for kmod, qd, pd in (
            (t["kmod_permanent"], k["g_only"] * g, k["g_only"] * q.pg),
            (t["kmod_medium"], k["g"] * g + k["q"] * (q.s + psi0 * q.w), k["g"] * q.pg + k["q"] * (q.ps + psi0 * q.pw))):
        qd, pd = qd * k["kfi"], pd * k["kfi"]
        q_max = max(q_max, qd)
        M, V = qd * L * L / 8 + pd * L / 4, (qd * L + pd) / 2
        fm, fv = kmod * m["fm_k"] / m["gamma_m"], kmod * m["fv_k"] / m["gamma_m"]
        worst = max(worst, (M / (b * h * h / 6) / fm, "bending"), (1.5 * V / (t["kcr"] * b * h) / fv, "shear"))
    EI = m["e_mean"] * b * h ** 3 / 12
    Ls = L / cos_p                                       # todellinen pituus; kuorman kohtisuora osuus sisältyy q·cos²
    defl = lambda qq, pp: 5 * qq * cos_p ** 2 * Ls ** 4 / (384 * EI) + pp * cos_p * Ls ** 3 / (48 * EI)  # noqa: E731
    wg, ws = defl(g, q.pg), defl(q.s, q.ps)
    psi2 = k["psi2_floor"] if q.floor else k["psi2_snow"]
    lim = D["deflection"][group]
    if lim["inst"]:
        worst = max(worst, ((wg + ws) * lim["inst"] / Ls, "deflection"))
    fin = wg * (1 + t["kdef"]) + ws * (1 + psi2 * t["kdef"])
    return *max(worst, (fin * lim["fin"] / Ls, "deflection")), q_max


def check_column(sec: StructuralSection, H: float, N: float, D: dict) -> float:
    """Keskeisesti puristetun pilarin nurjahdus (EN 1995-1-1 kohta 6.3.2); N = murtorajatilan voima [N]."""
    m = D["materials"][sec.material]
    b, h = float(sec.width_mm), float(sec.height_mm)
    lam = H / (min(b, h) / math.sqrt(12))
    rel = lam / math.pi * math.sqrt(m["fc0_k"] / m["e05"])
    k = 0.5 * (1 + m["beta_c"] * (rel - 0.3) + rel * rel)
    kc = 1.0 if rel <= 0.3 else 1 / (k + math.sqrt(k * k - rel * rel))
    return N / (b * h) / (kc * D["timber"]["kmod_medium"] * m["fc0_k"] / m["gamma_m"])


def _candidates(c: "_Ctx", kind: str, at_least: Optional[StructuralSection], D: dict) -> list[StructuralSection]:
    """Kirjaston poikkileikkaukset pienimmästä suurimpaan; ei nykyistä kevyempiä eikä matalampia."""
    use = KINDS[kind][0]
    out = [s for s in c.sl.sections if use in s.uses and s.material in D["materials"] and s.width_mm and s.height_mm]
    if at_least is not None:
        a0 = at_least.width_mm * at_least.height_mm
        out = [s for s in out if s.width_mm * s.height_mm >= a0 and s.height_mm >= at_least.height_mm]
    return sorted(out, key=lambda s: (s.width_mm * s.height_mm, s.id))


class _Loads:
    def __init__(self, D: dict, sk: float, terrain: str, height_mm: float):
        self.D, self.sk = D, sk
        self.qp = peak_pressure(terrain, height_mm, D)

    def line(self, load: str, width_mm: float, pitch: float) -> Line:
        w = width_mm / 1000.0                            # kN/m² · m = kN/m = N/mm
        D, cos_p = self.D, math.cos(math.radians(pitch))
        if load == "floor":
            return Line(D["dead_load"]["floor_kn_m2"] * w, D["imposed"]["floor_kn_m2"] * w, 0.0, True)
        g = D["dead_load"]["roof_kn_m2" if load == "roof" else "canopy_kn_m2"] / cos_p
        mu = D["snow"]["mu_drift" if load == "canopy_drift" else "mu_min"]
        cp = _interp(D["wind"]["roof_pressure"], pitch) + D["wind"]["internal"]
        return Line(g * w, mu * self.sk * w, cp * self.qp * w)


def _beam_check(c: "_Ctx", target: str, kind: str, sec: Optional[StructuralSection], span: float,
                spacing: Optional[float], h: "Hint", Q: _Loads) -> PreliminaryCheck:
    D, group = Q.D, KINDS[kind][1]
    L = h.span_mm or span
    cos_p = math.cos(math.radians(h.pitch)) if kind == "rafter" else 1.0     # muut osat ovat vaakasuoria
    line = Q.line(h.load, h.width_mm, h.pitch)
    out = PreliminaryCheck(target=target, member_kind=kind, section_id=sec.id if sec else None, span_mm=r1(L),
                           spacing_mm=r1(spacing) if spacing is not None else None, load_width_mm=r1(h.width_mm))
    if sec is not None:
        u, gov, qd = check_beam(sec, L, line, group, D, cos_p=cos_p)
        out.utilization, out.governing, out.load_uls_kn_m, out.ok = round(u, 3), gov, round(qd, 2), u <= 1.0
    cands = _candidates(c, kind, sec, D)
    options = [(spacing, line)]
    if kind == "rafter" and spacing is not None and abs(h.width_mm - spacing) < 1.0:
        options += [(x, Q.line(h.load, x, h.pitch)) for x in D["spacing_candidates_mm"]["rafter"] if x < spacing]
    for sp, ln in options:
        hit = next((s for s in cands if check_beam(s, L, ln, group, D, cos_p=cos_p)[0] <= 1.0), None)
        if hit is not None:
            out.recommended_section_id, out.recommended_spacing_mm = hit.id, sp
            break
    if cands:
        out.max_span_mm = max(_max_span(s, options[-1][1], group, D, cos_p) for s in cands)
    return out


def _max_span(sec: StructuralSection, q: Line, group: str, D: dict, cos_p: float = 1.0) -> float:
    """Suurin riittävä jänneväli 100 mm:n askelin (käyttöaste kasvaa jännevälin mukana)."""
    lo, hi = 0, 300
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if check_beam(sec, mid * 100.0, q, group, D, cos_p=cos_p)[0] <= 1.0 else (lo, mid - 1)
    return lo * 100.0


def _column_check(c: "_Ctx", target: str, sec: Optional[StructuralSection], height: float, h: "Hint", Q: _Loads
                  ) -> PreliminaryCheck:
    k = Q.D["combinations"]
    ln = Q.line(h.load, 1000.0, h.pitch)
    n = k["kfi"] * max(k["g_only"] * ln.g, k["g"] * ln.g + k["q"] * (ln.s + k["psi0_wind"] * ln.w)) * h.area_mm2 / 1000.0
    out = PreliminaryCheck(target=target, member_kind="column", section_id=sec.id if sec else None, span_mm=r1(height),
                           load_width_mm=r1(h.width_mm), force_uls_kn=round(n / 1000.0, 1))
    if sec is not None:
        u = check_column(sec, height, n, Q.D)
        out.utilization, out.governing, out.ok = round(u, 3), "buckling", u <= 1.0
    hit = next((s for s in _candidates(c, "column", sec, Q.D) if check_column(s, height, n, Q.D) <= 1.0), None)
    out.recommended_section_id = hit.id if hit else None
    return out


def _openings(c: "_Ctx", floors: list, comp: Any, lft: Any, Q: _Loads) -> list[PreliminaryOpening]:
    """Rajaa leveämmät aukot ulkoseinissä: liimapuisen ylityspalkin alustava koko (kuormana katto ja yläpuolinen seinä)."""
    if not floors or comp is None or comp.result is None or not comp.rects:
        return []
    if len(comp.rects) != 1:          # L/T/U: katon kuorman jakautumista ei päätellä; aukko kerrotaan silti
        return sorted((PreliminaryOpening(
            opening_id=o.id, wall_id=g.id, width_mm=r1(o.width_mm), note="Ei laskettu: rakennuksen muoto ei ole suorakaide.")
            for g in floors[0].geoms if g.is_exterior for o in floors[0].openings.get(g.id, [])
            if o.width_mm > Q.D["opening"]["review_width_mm"]), key=lambda x: x.opening_id)
    r, D, st = comp.rects[0], Q.D, c.spec.roof.structure
    flat = comp.result.type == RoofType.flat
    along_x = r.ridge_axis == "x" if not flat else (r.x1 - r.x0) >= (r.y1 - r.y0)
    v0, v1 = (r.y0, r.y1) if along_x else (r.x0, r.x1)
    pitch = 0.0 if flat else float(comp.result.pitch_deg)
    gable = comp.result.type == RoofType.gable
    purlins = st.system == RoofStructureSystem.purlins
    if purlins:
        share = st.spacing_mm or 1200.0
    else:
        share = (v1 - v0) / (4 if gable and st.system == RoofStructureSystem.rafters else 2)
    eave = Q.line("roof", share + comp.overhang, pitch)
    if lft is not None and lft.geo is not None:
        f = Q.line("floor", (v1 - v0) / 2, 0.0)
        eave = Line(eave.g + f.g, eave.s + f.s, eave.w)
    # päätyseinälle tukeutuvat vaakakannattajat: (kuormitusleveys, tukireaktion pituus)
    def bearing(kinds: tuple[str, ...]) -> Optional[tuple[float, float]]:
        t = next((t for t in c.sizing_targets if t[1] in kinds and t[0] in c.hints
                  and c.hints[t[0]].load == "roof" and t[3]), None)
        return (c.hints[t[0]].width_mm, t[3] / 2 + comp.overhang) if t is not None else None
    ridge, purlin = bearing(("ridge_beam", "ridge_purlin")), bearing(("purlin",)) if purlins else None
    sections = [s for s in _candidates(c, "beam", None, D) if s.kind == "glulam"]
    T = comp.base_z
    out = []
    for g in floors[0].geoms:
        if not g.is_exterior:
            continue
        on_eave = (g.axis == "x") == along_x
        for o in floors[0].openings.get(g.id, []):
            if o.width_mm <= D["opening"]["review_width_mm"]:
                continue
            if on_eave:
                ln = eave
            else:
                a, b = g.point_at(o.offset_mm), g.point_at(o.offset_mm + o.width_mm)
                lo, hi = sorted((a[1], b[1]) if along_x else (a[0], b[0]))
                pts = []                                    # tukireaktiot varmalla puolella aukon keskelle
                if ridge is not None and lo < (v0 + v1) / 2 < hi:
                    pts.append((ridge, 1))
                if purlin is not None:                      # aukolle osuu enintään näin monta orsiväliä
                    pts.append((purlin, int(o.width_mm // purlin[0]) + 1))
                ln = Line(0.0, 0.0, 0.0)
                for (width, half), n in pts:
                    q = Q.line("roof", width, pitch)
                    ln = replace(ln, pg=ln.pg + n * q.g * half, ps=ln.ps + n * q.s * half, pw=ln.pw + n * q.w * half)
            for t in (lft.terrace_geo if lft is not None else []):       # samaan seinään tukeutuva terassikatos
                if g.id not in t.walls:
                    continue
                load = "canopy" if t.rtype == "extension" else "canopy_drift"
                if t.rtype == "gable":                      # katoksen harjapalkin tukireaktio
                    q, half = Q.line(load, (t.w1 - t.w0) / 2, t.pitch), t.D / 2
                    ln = replace(ln, pg=ln.pg + q.g * half, ps=ln.ps + q.s * half, pw=ln.pw + q.w * half)
                else:
                    q = Q.line(load, t.D / 2, t.pitch)
                    ln = replace(ln, g=ln.g + q.g, s=ln.s + q.s, w=ln.w + q.w)
            top = float(T if on_eave else comp.result.ridge_z_mm)      # aukon yläpuolinen hirsiseinä
            own = max(0.0, top - o.sill_mm - o.height_mm) * g.thickness * 1e-6 * D["opening"]["wall_kn_m3"]
            ln = replace(ln, g=ln.g + own)
            best = next(((s, u) for s in sections if (u := check_beam(s, o.width_mm, ln, "main", D)[0]) <= 1.0), None)
            out.append(PreliminaryOpening(
                opening_id=o.id, wall_id=g.id, width_mm=r1(o.width_mm), lintel_section_id=best[0].id if best else None,
                utilization=round(best[1], 3) if best else None,
                max_width_mm=max((_max_span(s, ln, "main", D) for s in sections), default=None)))
    return sorted(out, key=lambda x: x.opening_id)


def preliminary_design(c: "_Ctx", floors: list, comp: Any, lft: Any) -> Optional[PreliminaryDesign]:
    """Alustava mitoitus kontekstin osille; None, jos kuormia tai lähtöarvoja ei ole. Lisää varoitukset kontekstiin."""
    st, D = c.spec.roof.structure, c.sl.design
    if not D or st is None or st.snow_load_kn_m2 is None or st.wind_terrain is None or comp is None or comp.result is None:
        return None
    if st.snow_load_country != D["wind"]["country"]:      # tuulen perusnopeus tunnetaan vain tälle maalle
        c.issue("PRELIM_COUNTRY_UNSUPPORTED", Severity.info,
                f"Alustavaa mitoitusta ei lasketa: tuulen lähtöarvot ovat vain maalle {D['wind']['country']}.", "roof")
        return None
    sk, height = float(st.snow_load_kn_m2), float(comp.result.ridge_z_mm)
    Q = _Loads(D, sk, st.wind_terrain, height)
    checks = []
    for target, kind, sec, span, spacing in c.sizing_targets:
        h = c.hints.get(target)
        if h is None or span is None:
            checks.append(PreliminaryCheck(target=target, member_kind=kind, section_id=sec.id if sec else None,
                                           span_mm=r1(span) if span is not None else None,
                                           note="Ei laskettu: kuormitus ei ole tiedossa."))
        elif kind == "column":
            checks.append(_column_check(c, target, sec, span, h, Q))
        else:
            checks.append(_beam_check(c, target, kind, sec, span, spacing, h, Q))
    openings = _openings(c, floors, comp, lft, Q)
    from .structure import KIND_NAMES_FI
    for k in checks:
        if k.ok is False:
            what = f"{KIND_NAMES_FI.get(k.member_kind, k.member_kind)} {k.target}"
            if k.recommended_section_id:
                msg = f"nykyinen koko ei riitä; alustava ehdotus {k.recommended_section_id}."
            elif k.max_span_mm:
                msg = (f"jänneväli {fmt_mm(k.span_mm)} mm on liian suuri; vahvimmalla kirjaston poikkileikkauksella "
                       f"enintään noin {fmt_mm(k.max_span_mm)} mm.")
            else:
                msg = "mikään kirjaston poikkileikkaus ei riitä."
            c.issue("PRELIM_MEMBER_INSUFFICIENT", Severity.warning, f"Alustava mitoitus: {what}: {msg}", k.target)
    for o in openings:
        c.issue("PRELIM_OPENING_REVIEW", Severity.warning,
                f"Aukko {o.opening_id} on {fmt_mm(o.width_mm)} mm leveä ulkoseinässä: "
                + (o.note if o.note else f"alustava ylityspalkki {o.lintel_section_id}." if o.lintel_section_id else
                   f"liian leveä kirjaston palkeille (enintään noin {fmt_mm(o.max_width_mm or 0)} mm)."), o.opening_id)
    dl, sn = D["dead_load"], D["snow"]
    return PreliminaryDesign(
        version=str(D["version"]), checks=checks, openings=openings,
        loads=PreliminaryLoads(
            snow_ground_kn_m2=sk, snow_roof_kn_m2=round(sn["mu_min"] * sk, 3), snow_canopy_kn_m2=round(sn["mu_drift"] * sk, 3),
            wind_terrain=st.wind_terrain, wind_basic_ms=D["wind"]["vb0_ms"], wind_peak_kn_m2=round(Q.qp, 3),
            wind_height_mm=r1(height), dead_roof_kn_m2=dl["roof_kn_m2"], dead_canopy_kn_m2=dl["canopy_kn_m2"],
            dead_floor_kn_m2=dl["floor_kn_m2"], imposed_floor_kn_m2=D["imposed"]["floor_kn_m2"]),
        assumptions=["Käyttöluokka 2, seuraamusluokka CC2 (KFI = 1,0), aikaluokka keskipitkä (lumi).",
                     "Palkit yksiaukkoisina; väliseinien tukea ei lasketa hyödyksi.",
                     "Oma paino on oletus; tarkista valitun katteen ja eristeen mukaan.",
                     "Katon muotokerroin vähintään 0,8; seinään liittyvän matalamman katoksen kinostumaoletus 1,6."],
        open_items=list(OPEN_ITEMS), sources=[s["title"] for s in D["sources"]])


# ------------------------------------------------------------------ ehdotettujen kokojen käyttöönotto

def _largest(lib: Library, ids: list[str]) -> str:
    secs = {s.id: s for s in lib.structural.sections}
    return max(ids, key=lambda i: (secs[i].width_mm * secs[i].height_mm, i))


def sizing_calls(spec: BuildingSpec, lib: Library, design: PreliminaryDesign) -> list[tuple[str, dict[str, Any]]]:
    """Työkalukutsut, jotka ottavat ehdotetut koot käyttöön. Osa, jolle mikään koko ei riitä, jää ennalleen."""
    fields: dict[tuple[str, str], dict[str, list]] = {}

    def add(owner: tuple[str, str], key: str, value: Any) -> None:
        fields.setdefault(owner, {}).setdefault(key, []).append(value)

    terraces = {t.id for t in spec.terraces if t.roof is not None}
    for k in design.checks:
        if k.ok is not False or not k.recommended_section_id:
            continue
        sid = k.recommended_section_id
        head = k.target.split(":")[0]
        tid = head if head in terraces else next((t for t in terraces if k.target.startswith(f"TR-{t}-")), None)
        if tid is not None:
            key = {"rafter": "rafter_section", "column": "post_section"}.get(k.member_kind, "beam_section")
            add(("terrace", tid), key, sid)
            if k.member_kind == "rafter" and k.recommended_spacing_mm != k.spacing_mm:
                add(("terrace", tid), "rafter_spacing_mm", k.recommended_spacing_mm)
        elif k.member_kind == "floor_joist":
            add(("loft", ""), "joist_section", sid)
        elif k.member_kind in ("beam", "column"):
            add(("member", k.target), "section_id", sid)
        else:
            key = {"purlin": "purlin_section", "ridge_purlin": "ridge_section", "ridge_beam": "ridge_section"}.get(
                k.member_kind, "member_section")
            add(("roof", ""), key, sid)
            if k.member_kind == "rafter" and k.recommended_spacing_mm != k.spacing_mm:
                add(("roof", ""), "spacing_mm", k.recommended_spacing_mm)
    calls: list[tuple[str, dict[str, Any]]] = []
    for (owner, oid), f in sorted(fields.items()):
        args = {k: (min(v) if k.endswith("spacing_mm") else _largest(lib, v)) for k, v in sorted(f.items())}
        if owner == "roof":
            calls.append(("set_roof_structure", {"system": spec.roof.structure.system.value, **args}))
        elif owner == "terrace":
            t = next(t for t in spec.terraces if t.id == oid)
            calls.append(("set_terrace_roof", {"terrace_id": oid, "type": t.roof.type, **args}))
        elif owner == "loft":
            calls.append(("set_loft", args))
        else:
            calls.append(("update_structural_member", {"member_id": oid, **args}))
    return calls

"""Rakennesuunnittelijan lähtötietokooste `structural-brief.pdf` (CLAUDE.md §14): kuormat, alustavat käyttöasteet, leveät
aukot, ristikot, oletukset ja avoimet kohdat. Suomeksi. Luvut tulevat mallista (logengine.sizing); tässä ei lasketa mitään.
Ei hintoja eikä asiakkaan tietoja. Kooste ei ole rakennelaskelma eikä hyväksyntä."""
from __future__ import annotations

import io
from typing import Any

from logengine.model import BuildingSpec, GeneratedModel, Library
from logengine.structure import KIND_NAMES_FI
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Spacer

from .pdf import P, _doc, _Frame, _styles, _table, fmt, plan_drawing

STAMP = "ALUSTAVA – EI RAKENNELASKELMA"
GOVERNING = {"bending": "taivutus", "shear": "leikkaus", "deflection": "taipuma", "buckling": "nurjahdus"}
TERRAIN = {"0": "0 (meri)", "I": "I (järvi, aukea)", "II": "II (maaseutu)", "III": "III (metsä, asutus)"}


def structural_brief_pdf(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel,
                         lib: Library) -> bytes:
    st = model.structure
    d = st.preliminary
    if d is None:
        raise ValueError("mallissa ei ole alustavaa mitoitusta")
    S, L, D = _styles(), d.loads, lib.structural.design
    names = {s.id: s.name or s.id for s in lib.structural.sections}
    buf = io.BytesIO()
    frame = _Frame("Lähtötiedot rakennesuunnittelijalle", project_name, version, spec.status.value, STAMP)
    doc = _doc(buf, f"Lähtötiedot rakennesuunnittelijalle – {project_name}")

    def table(rows: list[list[Any]], widths: list[float], right: int | None = None):
        return _table([[P(x, S["small"]) for x in r] for r in rows], [w * mm for w in widths], align_right_from=right)

    story: list = [
        P("Lähtötiedot rakennesuunnittelijalle", S["h1"]),
        P(STAMP + ". Pätevä rakennesuunnittelija tarkistaa kuormat ja mitoittaa rakenteet.", S["warn"]), Spacer(1, 4),
        plan_drawing(spec, lib, 180, 95)[0],
        P("Kuormat", S["h2"]),
        table([["Kuorma", "Arvo", "Peruste"],
               ["Maan lumikuorma s_k", f"{fmt(L.snow_ground_kn_m2, 2)} kN/m²", st.snow_load_source or "–"],
               ["Katon lumikuorma", f"{fmt(L.snow_roof_kn_m2, 2)} kN/m²",
                f"muotokerroin vähintään {fmt(D['snow']['mu_min'], 1)}"],
               ["Seinään liittyvä matalampi katos", f"{fmt(L.snow_canopy_kn_m2, 2)} kN/m²",
                f"kinostumaoletus {fmt(D['snow']['mu_drift'], 1)}"],
               ["Tuulen puuskanopeuspaine", f"{fmt(L.wind_peak_kn_m2, 2)} kN/m²",
                f"vb,0 = {fmt(L.wind_basic_ms, 0)} m/s, maastoluokka {TERRAIN[L.wind_terrain]}, korkeus {fmt(L.wind_height_mm)} mm"],
               ["Yläpohjan ja katon oma paino", f"{fmt(L.dead_roof_kn_m2, 2)} kN/m²", "oletus lappeen neliötä kohti"],
               ["Katoksen oma paino", f"{fmt(L.dead_canopy_kn_m2, 2)} kN/m²", "oletus lappeen neliötä kohti"],
               *([["Parven lattia", f"{fmt(L.dead_floor_kn_m2, 2)} + {fmt(L.imposed_floor_kn_m2, 2)} kN/m²",
                   "oma paino (oletus) + hyötykuorma"]] if any(k.member_kind == "floor_joist" for k in d.checks) else [])],
              [60, 35, 85]),
        P("Kantavat osat", S["h2"])]
    rows: list[list[Any]] = [["Osa", "Poikkileikkaus", "Jänneväli / korkeus mm", "k-jako mm", "Leveys mm",
                              "Kuorma (murtoraja)", "Aste", "Määräävä", "Tulos"]]
    for k in d.checks:
        load = f"{fmt(k.load_uls_kn_m, 1)} kN/m" if k.load_uls_kn_m is not None else \
            f"{fmt(k.force_uls_kn, 1)} kN" if k.force_uls_kn is not None else "–"
        res = "ei laskettu" if k.ok is None else "riittää" if k.ok else "EI RIITÄ" + (
            f"; vahvin koko noin {fmt(k.max_span_mm)} mm asti" if k.max_span_mm else "")
        rows.append([f"{KIND_NAMES_FI.get(k.member_kind, k.member_kind)} {k.target}", names.get(k.section_id, "–"),
                     fmt(k.span_mm), fmt(k.spacing_mm), fmt(k.load_width_mm), load,
                     f"{fmt(k.utilization * 100)} %" if k.utilization is not None else "–",
                     GOVERNING.get(k.governing or "", "–"), res])
    story.append(table(rows, [27, 30, 19, 13, 15, 19, 13, 18, 26]) if d.checks else
                 P("Ei laskettuja osia (ristikkokatto).", S["body"]))
    if d.checks:
        story.append(P("Leveys = kuormitusleveys. Aste = käyttöaste, enintään 100 % riittää.", S["small"]))
    if st.trusses:
        story += [P("Kattoristikot (mitoittaa ristikkovalmistaja)", S["h2"]),
                  table([["Siipi", "Määrä", "Jänneväli mm", "Kaltevuus °", "k-jako mm", "Räystäs mm"]]
                        + [[t.wing_id, str(t.count), fmt(t.span_mm), fmt(t.pitch_deg, 1), fmt(t.actual_spacing_mm),
                            fmt(t.overhang_mm)] for t in st.trusses], [20, 20, 35, 35, 35, 35])]
    if d.openings:
        story += [P(f"Yli {fmt(D['opening']['review_width_mm'])} mm leveät aukot", S["h2"]),
                  table([["Aukko", "Seinä", "Leveys mm", "Alustava ylityspalkki", "Käyttöaste"]]
                        + [[o.opening_id, o.wall_id, fmt(o.width_mm), names.get(o.lintel_section_id, o.note or "EI RIITÄVÄÄ KOKOA"),
                            f"{fmt(o.utilization * 100)} %" if o.utilization is not None else "–"] for o in d.openings],
                        [25, 25, 30, 70, 30])]
    mats = sorted({s.material for s in lib.structural.sections if s.material in D["materials"]})
    story += [P("Materiaalit ja kertoimet", S["h2"]),
              table([["Luokka", "fm,k", "fv,k", "fc,0,k", "E,mean", "γM"]]
                    + [[m, *(fmt(D["materials"][m][x], 1) for x in ("fm_k", "fv_k", "fc0_k")),
                        fmt(D["materials"][m]["e_mean"]), fmt(D["materials"][m]["gamma_m"], 2)] for m in mats],
                    [30, 30, 30, 30, 30, 30]),
              P(f"Lujuudet N/mm². kmod {fmt(D['timber']['kmod_medium'], 1)} (lumi) ja {fmt(D['timber']['kmod_permanent'], 1)} "
                f"(oma paino), kdef {fmt(D['timber']['kdef'], 1)}, kcr {fmt(D['timber']['kcr'], 2)}. Kuormayhdistelmät "
                f"{fmt(D['combinations']['g_only'], 2)} G sekä {fmt(D['combinations']['g'], 2)} G + "
                f"{fmt(D['combinations']['q'], 1)} S + {fmt(D['combinations']['q'], 1)} · "
                f"{fmt(D['combinations']['psi0_wind'], 1)} W.", S["body"]),
              P(f"Taipumarajat: pääkannattimet hetkellinen L/{fmt(D['deflection']['main']['inst'])} ja lopullinen "
                f"L/{fmt(D['deflection']['main']['fin'])}, orret ja parret lopullinen "
                f"L/{fmt(D['deflection']['secondary']['fin'])}.", S["body"])]
    for title, items in (("Oletukset", d.assumptions), ("Rakennesuunnittelijan ratkaistavaksi", d.open_items),
                         ("Lähteet", d.sources)):
        lines = [P("• " + x, S["body"]) for x in items]
        story += [KeepTogether([P(title, S["h2"]), *lines[:2]]), *lines[2:]]
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

"""Alustava mitoitus (logengine/sizing.py): kaavat käsinlaskua vasten, laukaisu, ehdotukset ja rajat."""
from __future__ import annotations

import math

import pytest

from logengine import templates as tpl
from logengine.generate import generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, Floor
from logengine.ops import apply_tool
from logengine.sizing import Line, check_beam, check_column, peak_pressure, sizing_calls
from logengine.validate import prepare

LIB = load_library()
D = LIB.structural.design
SEC = {s.id: s for s in LIB.structural.sections}


def build(tid: str, sk: float | None = 2.75, terrain: str | None = "II", **params) -> BuildingSpec:
    s = apply_tool(BuildingSpec(id="x", name="x", floors=[Floor(id="F0")]), "create_from_template",
                   {"template_id": tid, **params}, library=LIB).spec
    if sk is None:
        return s
    return load(s, sk, terrain)


def load(s: BuildingSpec, sk: float, terrain: str | None) -> BuildingSpec:
    return apply_tool(s, "set_roof_structure", {"system": s.roof.structure.system.value, "snow_load_kn_m2": sk,
                      "snow_load_source": "testi", "snow_load_country": "FI", "wind_terrain": terrain}, library=LIB).spec


def design(s):
    return prepare(s, LIB).structure.result.preliminary


def solve(s):
    for _ in range(5):
        calls = sizing_calls(s, LIB, design(s))
        if not calls:
            return s
        for n, a in calls:
            s = apply_tool(s, n, a, library=LIB).spec
    raise AssertionError("ei suppene")


def test_beam_matches_hand_calculation():
    # GL30c 90 × 270, L = 4 m, g = 1 ja s = 4 kN/m
    b, h, L = 90.0, 270.0, 4000.0
    own = 430 * 9.81 * b * h * 1e-9
    g = 1 + own
    q = 1.15 * g + 1.5 * 4
    bend = q * L ** 2 / 8 / (b * h ** 2 / 6) / (0.8 * 30 / 1.25)
    shear = 1.5 * q * L / 2 / (0.67 * b * h) / (0.8 * 3.5 / 1.25)
    EI = 13000 * b * h ** 3 / 12
    w = lambda x: 5 * x * L ** 4 / (384 * EI)                               # noqa: E731
    inst = (w(g) + w(4)) / (L / 400)
    fin = (w(g) * 1.8 + w(4) * (1 + 0.2 * 0.8)) / (L / 300)
    u, gov, qd = check_beam(SEC["gl30c-90x270"], L, Line(1, 4, 0), "main", D)
    assert qd == pytest.approx(q)
    assert u == pytest.approx(max(bend, shear, inst, fin)) and gov == "deflection"


def test_column_matches_hand_calculation():
    lam = 3000 / (140 / math.sqrt(12)) / math.pi * math.sqrt(24.5 / 10800)
    k = 0.5 * (1 + 0.1 * (lam - 0.3) + lam ** 2)
    kc = 1 / (k + math.sqrt(k ** 2 - lam ** 2))
    assert check_column(SEC["gl30c-140x140"], 3000, 50_000, D) == pytest.approx(
        50_000 / 140 ** 2 / (kc * 0.8 * 24.5 / 1.25))


def test_peak_pressure_terrain_ii_and_order():
    # maastoluokka II, z = 10 m: ce(z) ≈ 2,35 → qp ≈ 2,35 · 0,5 · 1,25 · 21² ≈ 0,65 kN/m²
    assert peak_pressure("II", 10_000, D) == pytest.approx(0.65, abs=0.01)
    qs = [peak_pressure(t, 5000, D) for t in ("0", "I", "II", "III")]
    assert qs == sorted(qs, reverse=True)


def test_only_runs_with_snow_and_terrain_and_keeps_old_hash():
    assert design(build("vierasmaja", None)) is None
    s = build("vierasmaja", 2.75, None)
    assert design(s) is None
    assert '"wind_terrain"' not in __import__("logengine.generate", fromlist=["x"]).canonical_spec_json(s)
    assert spec_hash(s, LIB) != spec_hash(load(s, 2.75, "II"), LIB)


@pytest.mark.parametrize("tid", list(tpl.TEMPLATES))
@pytest.mark.parametrize("sk", [2.0, 3.5])
def test_all_templates_converge_and_production_stays_blocked(tid, sk):
    s = build(tid, sk, "0")
    if s.roof.structure is None:
        pytest.skip("ei kattorakennetta")
    s = solve(s)
    d = design(s)
    for k in d.checks:
        assert k.ok is not False or k.recommended_section_id is None
    m = generate_model(s, LIB)
    codes = {i.code for i in m.issues}
    assert m.production_blocked and "STRUCTURE_SIZING_REQUIRED" in codes
    assert ("PRELIM_MEMBER_INSUFFICIENT" in codes) == any(k.ok is False for k in d.checks)


def test_section_grows_with_snow_and_never_below_library_default():
    area = lambda sk: (lambda x: x.width_mm * x.height_mm)(SEC[next(                               # noqa: E731
        k.section_id for k in design(solve(build("vierasmaja", sk))).checks if k.member_kind == "ridge_beam")])
    assert 90 * 270 <= area(2.0) <= area(2.75) <= area(3.5)
    assert area(2.75) > 90 * 270


def test_max_span_is_the_real_limit():
    from logengine.sizing import _candidates, _max_span

    class C:
        sl = LIB.structural
    q = Line(3, 6, 1)
    for s in _candidates(C, "ridge_beam", None, D):
        m = _max_span(s, q, "main", D)
        assert check_beam(s, m, q, "main", D)[0] <= 1 < check_beam(s, m + 100, q, "main", D)[0]


def test_too_long_ridge_beam_warns_and_trusses_have_no_ridge_beam():
    s = solve(build("saunamokki"))
    bad = [k for k in design(s).checks if k.ok is False]
    assert [k.member_kind for k in bad] == ["ridge_beam"] and bad[0].max_span_mm < bad[0].span_mm
    s = apply_tool(s, "set_roof_structure", {"system": "trusses"}, library=LIB).spec
    assert s.roof.structure.wind_terrain == "II"                      # kuormat säilyvät järjestelmän vaihdossa
    assert all(k.ok is not False for k in design(s).checks)


def test_open_side_beam_loaded_by_half_roof():
    d = design(build("katos"))
    k = next(k for k in d.checks if k.target == "B1")
    s = build("katos")
    depth = max(w.end.y for f in s.floors for w in f.walls)
    assert k.ok and depth / 2 < k.load_width_mm < depth / 2 + 1200 and k.span_mm <= 2400


def test_wide_opening_gets_lintel():
    d = design(build("konehalli"))
    assert [o.opening_id for o in d.openings] == ["D1"] and d.openings[0].lintel_section_id.startswith("gl30c")
    assert not design(build("rantasauna")).openings


def test_purlin_reactions_load_gable_opening():
    """Päätyseinän leveälle aukolle tulevat harjaorren lisäksi muut orret, joten palkki on suurempi kuin parsikatolla."""
    s = build("autotalli")
    rafters = design(s).openings[0]
    p = design(apply_tool(s, "set_roof_structure", {"system": "purlins"}, library=LIB).spec).openings[0]
    a = lambda o: SEC[o.lintel_section_id].width_mm * SEC[o.lintel_section_id].height_mm    # noqa: E731
    assert a(p) > a(rafters)
    s = apply_tool(build("konehalli"), "set_roof_structure", {"system": "purlins"}, library=LIB).spec
    assert design(s).openings[0].lintel_section_id is None


def widen(s, oid, w=2500, offset=None):
    return s.model_copy(update={"floors": [f.model_copy(update={"openings": [
        o.model_copy(update={"width_mm": float(w), "offset_mm": offset or o.offset_mm}) if o.id == oid else o for o in f.openings]}) for f in s.floors]})


def test_canopy_adds_load_to_opening_behind_it():
    s = widen(build("saunamokki"), "O1", offset=1700.0)                 # ikkuna räystässeinässä W1, terassi T1 sen edessä
    lintel = lambda x: next(o for o in design(x).openings if o.opening_id == "O1")            # noqa: E731
    base = lintel(s)
    for kind in ("shed", "gable"):
        s2 = apply_tool(s, "set_terrace_roof", {"terrace_id": "T1", "type": kind}, library=LIB).spec
        assert lintel(s2).max_width_mm < base.max_width_mm, kind


def test_non_rectangular_building_reports_opening_as_not_calculated():
    s = build("saunarakennus-l")
    ext = {w.id for f in s.floors for w in f.walls if w.kind.value == "exterior"}
    wide = [widen(s, o.id, offset=700.0) for f in s.floors for o in f.openings if o.wall_id in ext]
    s, x = next((t, d.openings[0]) for t in wide if (d := design(t)) and d.openings)
    assert x.lintel_section_id is None and x.note
    assert any(i.code == "PRELIM_OPENING_REVIEW" and "Ei laskettu" in i.message for i in generate_model(s, LIB).issues)


def test_column_carrying_two_beams_gets_both_loads_in_any_order():
    s = build("katos")
    b = s.beams[0]
    cols = {k.id: k for k in s.columns}
    ids = sorted(b.support_ids, key=lambda i: cols[i].x_mm)
    mid = cols[ids[1]]
    p = b.start.model_copy(update={"x": mid.x_mm})
    b1 = b.model_copy(update={"end": p, "support_ids": ids[:2]})
    b2 = b.model_copy(update={"id": "B2", "start": p, "support_ids": ids[1:]})
    f = [next(k.force_uls_kn for k in design(s.model_copy(update={"beams": x})).checks if k.target == mid.id)
         for x in ([b1, b2], [b2, b1])]
    one = next(k.force_uls_kn for k in design(s.model_copy(update={"beams": [b1]})).checks if k.target == mid.id)
    assert f[0] == f[1] > one


def test_other_countries_are_not_calculated_with_finnish_wind():
    s = build("vierasmaja")
    st = s.roof.structure.model_copy(update={"snow_load_country": "NO"})
    s = s.model_copy(update={"roof": s.roof.model_copy(update={"structure": st})})
    assert design(s) is None
    assert "PRELIM_COUNTRY_UNSUPPORTED" in {i.code for i in generate_model(s, LIB).issues}

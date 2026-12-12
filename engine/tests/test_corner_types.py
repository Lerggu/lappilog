"""D-007: nurkkatyypit (ristinurkka, lyhytnurkka, jiirinurkka, lohenpyrstönurkka, citynurkka) §17-testirakennuksella.

Tarkistetaan jokaiselle tyypille: determinismi, hirren päiden paikat (ulkonema vs. tasanurkka), liitos- ja
työstölajit, puolen kerran lomitus, katkaisusuunnitelman kattavuus ja issuet. Odotusarvot lasketaan käsin.
"""
from __future__ import annotations

import pytest

from logengine import fixtures as fx
from logengine.costs.calc import calculate_costs, load_pricing
from logengine.generate import generate_model
from logengine.model import CornerType, CuttingParams, MachiningKind, Severity
from logengine.ops import ToolError, apply_tool
from logengine.optimize.cutting import optimize_cutting
from test_qa_helpers import TOL, lib

LIB = lib()
T = 202.0              # ulkoseinän paksuus
H = 250.0              # simuloitu tehollinen nousukorkeus 202×260 (D-004)
OVERHANG = 250.0       # corner_overhang_mm oletus
EXPECT = {
    # tyyppi: (joint kind, machining kind, ulkonema?)
    "cross": ("corner_cross", "corner_notch", True),
    "short": ("corner_short", "corner_notch", False),
    "miter": ("corner_miter", "corner_notch", False),
    "dovetail": ("corner_dovetail", "dovetail_notch", False),
    "city": ("corner_city", "city_notch", False),
}
ALL = [c.value for c in CornerType]


def spec_for(ct: str):
    s = fx.test_building()
    s.corner_type = CornerType(ct)
    return s


def model_for(ct: str):
    return generate_model(spec_for(ct), LIB)


def test_all_types_covered():
    assert set(ALL) == set(EXPECT)
    # vanhat arvot säilyvät (taaksepäin yhteensopivuus)
    assert [CornerType.cross.value, CornerType.short.value, CornerType.miter.value] == ["cross", "short", "miter"]


@pytest.mark.parametrize("ct", ALL)
def test_deterministic(ct):
    assert model_for(ct).model_dump_json() == model_for(ct).model_dump_json()


@pytest.mark.parametrize("ct", ALL)
def test_log_ends_and_kinds(ct):
    jk, mk, overhang = EXPECT[ct]
    m = model_for(ct)
    walls = {w.id: w for w in fx.test_building().floors[0].walls}
    corner_joints = [j for j in m.joints if j.kind.value.startswith("corner_")]
    assert sorted(j.kind.value for j in corner_joints) == [jk] * 4
    ext = (T / 2 + OVERHANG) if overhang else T / 2   # keskilinjan päästä: risteävän seinän ulkopinta (+ ulkonema)
    for wid in ("W1", "W2", "W3", "W4"):
        w = walls[wid]
        L = abs(w.end.x - w.start.x) + abs(w.end.y - w.start.y)
        rect = [l for l in m.logs if l.wall_id == wid and l.top_cut is None]
        for c in sorted({l.course for l in rect}):
            pcs = [l for l in rect if l.course == c]
            lo = min(l.start_mm for l in pcs)
            hi = max(l.start_mm + l.length_mm for l in pcs)
            assert lo == pytest.approx(-ext, abs=TOL), (wid, c)
            assert hi == pytest.approx(L + ext, abs=TOL), (wid, c)
        notches = [op for l in rect for op in l.machining if op.kind.value in ("corner_notch", "dovetail_notch", "city_notch")]
        assert notches and {op.kind.value for op in notches} == {mk}
        assert all(op.params["corner_type"] == ct for op in notches)
        assert all(op.length_mm == pytest.approx(T, abs=TOL) for op in notches)
        if not overhang:
            # tasanurkka: salvos on hirren päässä (alku 0 tai loppu = pituus − T)
            for l in rect:
                for op in l.machining:
                    if op.kind.value == mk:
                        assert op.position_mm == pytest.approx(0, abs=TOL) or \
                            op.position_mm == pytest.approx(l.length_mm - T, abs=TOL)


@pytest.mark.parametrize("ct", ["dovetail", "city"])
def test_new_type_params_simulated(ct):
    m = model_for(ct)
    ops = [op for l in m.logs for op in l.machining if op.kind.value == EXPECT[ct][1]]
    assert ops
    for op in ops:
        p = op.params
        assert p["status"] == "simulated" and p["rule_status"] == "simulated"
        assert p["dimensions_status"] == "missing" and p["flush_with_outer_face"] == "yes"
        assert p["log_end"] in ("start", "end")
        assert p["notch_width_mm"] == T
    shape = {op.params["shape"] for op in ops}
    assert shape == ({"dovetail"} if ct == "dovetail" else {"concealed_flush"})
    if ct == "city":
        assert {op.params["joint_concealed"] for op in ops} == {"yes"}
        assert {op.params["end_grain_visible"] for op in ops} == {"no"}
    else:
        assert {op.params["end_grain_visible"] for op in ops} == {"yes"}


@pytest.mark.parametrize("ct", ALL)
def test_issues_per_type(ct):
    m = model_for(ct)
    codes = {i.code: i.severity for i in m.issues}
    assert codes["LOG_RULES_SIMULATED"] == Severity.blocks_production and m.production_blocked
    assert ("CORNER_RULES_PRELIMINARY" in codes) == (ct != "cross")
    assert ("CORNER_JOINT_UNVERIFIED" in codes) == (ct in ("dovetail", "city"))
    if "CORNER_JOINT_UNVERIFIED" in codes:
        assert codes["CORNER_JOINT_UNVERIFIED"] == Severity.blocks_production
    assert ("CORNER_COURSE_LEVEL_SIMPLIFIED" in codes) == (ct in ("miter", "city"))


@pytest.mark.parametrize("ct", ALL)
def test_half_course_interlock_holds(ct):
    """R-03: räystässeinät (W2, W4; harja y) alkavat puolikkaalla alahirrellä, päätyseinät täydellä."""
    m = model_for(ct)
    for wid, half in (("W1", False), ("W2", True), ("W3", False), ("W4", True)):
        c0 = [l for l in m.logs if l.wall_id == wid and l.course == 0]
        assert c0 and all(l.origin.z == 0 for l in c0)
        hts = {l.height_mm for l in c0}
        assert hts == ({260.0 - H / 2} if half else {260.0}), (wid, hts)
        c1 = [l for l in m.logs if l.wall_id == wid and l.course == 1]
        assert {l.origin.z for l in c1} == ({H / 2} if half else {H})


@pytest.mark.parametrize("ct", ALL)
def test_cutting_plan_and_costs(ct):
    m = model_for(ct)
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), time_limit_s=1)
    placed = sorted(p.log_id for b in plan.bars for p in b.pieces)
    assert placed == sorted(l.id for l in m.logs)
    pricing = load_pricing()
    c = calculate_costs(m.logs, plan, pricing, library=LIB, spec=spec_for(ct))
    cnc = {ln.description for ln in c.internal_lines if ln.category == "cnc"}
    assert f"CNC {EXPECT[ct][1]}" in cnc


def test_flush_types_shorter_than_cross():
    """Tasanurkissa hirret ovat 2 × ulkonema lyhyempiä kuin ristinurkassa (suorakaidekerrat)."""
    cross = {l.id: l.length_mm for l in model_for("cross").logs if l.top_cut is None}
    for ct in ("short", "miter", "dovetail", "city"):
        other = {l.id: l.length_mm for l in model_for(ct).logs if l.top_cut is None}
        assert set(other) == set(cross)
        diffs = {round(cross[k] - other[k], 1) for k in cross if not k.startswith("F0-W5")}
        assert diffs <= {0.0, OVERHANG, 2 * OVERHANG}


def test_cost_fallback_for_old_pricing():
    m = model_for("dovetail")
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), time_limit_s=1)
    pricing = load_pricing()
    for k in ("dovetail_notch", "city_notch"):
        del pricing["cnc"][k]
    c = calculate_costs(m.logs, plan, pricing, library=LIB, spec=spec_for("dovetail"))
    line = next(ln for ln in c.internal_lines if ln.description.startswith("CNC dovetail_notch"))
    assert line.unit_price_eur == pricing["cnc"]["corner_notch"]["price"] and "corner_notch" in line.description


@pytest.mark.parametrize("ct,name", [("dovetail", "lohenpyrstönurkka"), ("city", "citynurkka"), ("cross", "ristinurkka")])
def test_set_corner_type_tool(ct, name):
    r = apply_tool(fx.test_building(), "set_corner_type", {"corner_type": ct}, library=LIB)
    assert r.spec.corner_type.value == ct and name in r.summary


def test_create_building_accepts_new_types():
    r = apply_tool(fx.test_building(), "create_building", {"width_mm": 6000, "depth_mm": 8000, "corner_type": "city"},
                   library=LIB)
    assert r.spec.corner_type == CornerType.city


def test_invalid_corner_type_rejected():
    with pytest.raises(ToolError):
        apply_tool(fx.test_building(), "set_corner_type", {"corner_type": "lohenpyrsto"}, library=LIB)


def test_machining_kind_enum_backward_compatible():
    assert MachiningKind.corner_notch.value == "corner_notch"
    assert {"dovetail_notch", "city_notch"} <= {k.value for k in MachiningKind}

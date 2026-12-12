"""Regressiotestit moottorin korjauksille (BUG-002, BUG-005, BUG-009, BUG-011, OBS-1). Ks. project-memory/BUGS.md."""
from __future__ import annotations

import pytest

from logengine import fixtures as fx
from logengine.costs import bar_prices, calculate_costs, load_pricing, model_openings_count
from logengine.generate import generate_model
from logengine.model import BuildingSpec, CuttingParams, Floor, Point2, Wall
from logengine.ops import apply_tool
from logengine.optimize import material_balance, optimize_cutting
from logengine.optimize.capacity import max_piece_length_mm, piece_fits
from logengine.validate import validate_spec
from test_qa_helpers import build, lib

LIB = lib()
RAW = {r.id: r for r in LIB.raw_materials}
EXT_RAW = RAW["vaara-raw-210x288"] if "vaara-raw-210x288" in RAW else next(iter(RAW.values()))


def _all_placed(model, params=CuttingParams()):
    plan = optimize_cutting(model.logs, LIB, params, time_limit_s=1)
    placed = [p.log_id for b in plan.bars for p in b.pieces]
    assert sorted(placed) == sorted(l.id for l in model.logs)
    assert not [i for i in plan.issues if i.severity.value == "error"], plan.issues
    return plan


# ------------------------------------------------------------------ BUG-002

def test_capacity_single_source_of_truth():
    assert max_piece_length_mm(EXT_RAW) == pytest.approx(12200 - 2 * 20 - 5)
    assert piece_fits(12155.0, EXT_RAW) and not piece_fits(12155.1, EXT_RAW)
    p = CuttingParams(kerf_mm=10, end_allowance_mm=500)
    assert max_piece_length_mm(EXT_RAW, p) == pytest.approx(12200 - 1000 - 10)
    assert max_piece_length_mm(EXT_RAW, CuttingParams(stock_length_mm=6100)) == pytest.approx(6100 - 45)
    assert max_piece_length_mm(None) is None


@pytest.mark.parametrize("w", range(11655, 11662))
def test_splice_boundary_12155_to_12161(w):
    """Ristinurkan ulkoseinän hirsi = leveys + 500 mm → 12 155 … 12 161 mm, eli tarkalleen aihion raja."""
    m = generate_model(build(w, 5000), LIB)
    raw_len = w + 500
    assert max(l.length_mm for l in m.logs) <= 12155.0 + 1e-9
    if raw_len > 12155:   # pitää jatkaa
        assert any(j.kind.value == "splice" for j in m.joints)
    _all_placed(m)


def test_test_building_every_log_in_plan():
    _all_placed(generate_model(fx.test_building(), LIB))


def test_30m_wall_every_log_in_plan():
    m = generate_model(build(30000, 5000), LIB)
    assert any(l.length_mm > 12000 for l in m.logs)
    _all_placed(m)


@pytest.mark.parametrize("params", [CuttingParams(end_allowance_mm=500), CuttingParams(kerf_mm=20, end_allowance_mm=250),
                                    CuttingParams(stock_length_mm=6100.0)],
                         ids=["allow500", "kerf20", "stock6100"])
def test_generation_with_same_cutting_params_fits_plan(params):
    """Käyttäjän katkaisuparametrit: kun malli generoidaan samoilla, jokainen hirsi mahtuu (BUG-002 / OBS-5)."""
    m = generate_model(build(25000, 30000), LIB, cutting=params)
    assert max(l.length_mm for l in m.logs) <= max_piece_length_mm(EXT_RAW, params) + 1e-9
    _all_placed(m, params)


def test_cutting_params_do_not_change_spec_hash():
    s = build(8000, 6000)
    assert generate_model(s, LIB).spec_hash == generate_model(s, LIB, cutting=CuttingParams(end_allowance_mm=300)).spec_hash


def test_splice_impossible_is_reported_not_crash():
    m = generate_model(build(6000, 5000), LIB, cutting=CuttingParams(stock_length_mm=250.0))
    assert any(i.code == "SPLICE_NOT_POSSIBLE" and i.severity.value == "error" for i in m.issues)
    assert m.production_blocked


def test_short_stock_still_splices_without_stagger():
    """Lyhyt aihio (1 000 mm): porrastettua jakoa ei löydy → jaetaan ilman porrastusta, kaikki mahtuu."""
    p = CuttingParams(stock_length_mm=1000.0)
    m = generate_model(build(6000, 5000), LIB, cutting=p)
    assert not any(i.code == "SPLICE_NOT_POSSIBLE" for i in m.issues)
    _all_placed(m, p)


# ------------------------------------------------------------------ BUG-005

def _with_wall(start, end, kind="exterior"):
    return apply_tool(fx.test_building(), "add_wall", {"start": start, "end": end, "kind": kind}, library=LIB).spec


def test_duplicate_wall_flagged_and_excluded():
    base = generate_model(fx.test_building(), LIB)
    s = _with_wall({"x": 101, "y": 101}, {"x": 5899, "y": 101})
    m = generate_model(s, LIB)
    dup = s.floors[0].walls[-1].id
    iss = [i for i in m.issues if i.code == "WALL_OVERLAP"]
    assert len(iss) == 1 and iss[0].severity.value == "error" and iss[0].entity_id == dup
    assert not any(l.wall_id == dup for l in m.logs)
    assert len(m.logs) == len(base.logs) and m.production_blocked
    assert any(i.code == "WALL_OVERLAP" for i in validate_spec(s, LIB))


def test_partial_and_offset_parallel_overlap_flagged():
    # osittain päällekkäinen, 50 mm sivussa (rungot leikkaavat)
    s = _with_wall({"x": 3000, "y": 151}, {"x": 5000, "y": 151})
    assert any(i.code == "WALL_OVERLAP" for i in generate_model(s, LIB).issues)


def test_collinear_touching_and_distant_parallel_walls_not_flagged():
    walls = [Wall(id="A", start=Point2(x=0, y=0), end=Point2(x=3000, y=0), profile_id=fx.EXT),
             Wall(id="B", start=Point2(x=3000, y=0), end=Point2(x=6000, y=0), profile_id=fx.EXT),
             Wall(id="C", start=Point2(x=0, y=202), end=Point2(x=3000, y=202), profile_id=fx.EXT)]
    s = BuildingSpec(id="ov", floors=[Floor(id="F0", walls=walls)])
    m = generate_model(s, LIB)
    assert not any(i.code == "WALL_OVERLAP" for i in m.issues)
    assert {l.wall_id for l in m.logs} == {"A", "B", "C"}


# ------------------------------------------------------------------ BUG-011

def test_empty_model_is_production_blocked():
    s = BuildingSpec(id="empty", floors=[])
    m = generate_model(s, LIB)
    assert m.logs == [] and m.production_blocked
    assert any(i.code == "EMPTY_MODEL" and i.severity.value == "blocks_production" for i in m.issues)
    assert any(i.code == "EMPTY_MODEL" for i in validate_spec(s, LIB))


def test_non_empty_model_has_no_empty_issue():
    assert not any(i.code == "EMPTY_MODEL" for i in generate_model(fx.test_building(), LIB).issues)


# ------------------------------------------------------------------ BUG-009

def test_cost_counts_only_valid_openings():
    pricing = load_pricing()
    s = fx.test_building()   # suoraan speksiin: työkalut hylkäävät tämän (BUG-001), mutta tallennettu speksi voi sisältää sen
    f = s.floors[0]
    f.openings = [o.model_copy(update={"offset_mm": 0.0}) if o.id == "O1" else o for o in f.openings]
    m = generate_model(s, LIB)
    assert any(i.code == "OPENING_AT_JOINT" and i.entity_id == "O1" for i in m.issues)
    assert model_openings_count(s, LIB) == {"window": 3, "door": 1}
    assert model_openings_count(fx.test_building(), LIB) == {"window": 4, "door": 1}
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), bar_prices(pricing, LIB), time_limit_s=1)
    c = calculate_costs(m.logs, plan, pricing, library=LIB, spec=s)
    win = [l for l in c.internal_lines if l.description == "Aukko window"]
    assert win and win[0].quantity == 3
    # taaksepäin yhteensopiva: eksplisiittinen openings_count toimii kuten ennen
    c2 = calculate_costs(m.logs, plan, pricing, library=LIB, openings_count={"window": 3, "door": 1})
    assert c2.model_dump_json() == c.model_dump_json()
    with pytest.raises(ValueError):
        calculate_costs(m.logs, plan, pricing, library=LIB, spec=s, openings_count={"window": 1})


# ------------------------------------------------------------------ OBS-1 (höyläyshukka näkyviin)

def test_planing_loss_exposed_and_total_loss_identity():
    m = generate_model(fx.test_building(), LIB)
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), time_limit_s=1)
    bal = material_balance(plan, m.logs, LIB)
    assert bal["total_loss_m3"] == pytest.approx(
        bal["purchased_m3"] - bal["nominal_m3"] - bal["reusable_offcuts_m3"], abs=1e-9)
    assert bal["total_loss_m3"] == pytest.approx(plan.waste_volume_m3 + bal["planing_loss_m3"], abs=1e-9)
    info = [i for i in plan.issues if i.code == "PLANING_LOSS"]
    assert len(info) == 1 and "waste_volume_m3" in info[0].message and "Kokonaishukka" in info[0].message

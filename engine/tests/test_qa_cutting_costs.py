"""T-008: katkaisusuunnitelman pätevyys, materiaalitase, hukka- ja kustannuslaskennan aritmetiikka sekä
työkalujen virheelliset syötteet (CLAUDE.md §6, §7, §17)."""
from __future__ import annotations

import itertools
import json
import math

import pytest

from logengine import fixtures as fx
from logengine.costs import MissingPriceError, bar_prices, calculate_costs, load_pricing
from logengine.generate import generate_model
from logengine.model import CuttingParams
from logengine.ops import TOOLS, ToolError, apply_tool, validate_args
from logengine.optimize import material_balance, optimize_cutting, optimize_multi
from test_qa_helpers import build, lib

LIB = lib()
MODEL = generate_model(fx.test_building(), LIB)
PRICING = load_pricing()
RAW = {r.id: r for r in LIB.raw_materials}
PROF = {p.id: p for p in LIB.profiles}
LOGS = {l.id: l for l in MODEL.logs}

PARAMS = [CuttingParams(), CuttingParams(kerf_mm=0, end_allowance_mm=0), CuttingParams(kerf_mm=3.3, end_allowance_mm=17.7),
          CuttingParams(kerf_mm=10, end_allowance_mm=100, min_reusable_offcut_mm=500),
          CuttingParams(stock_length_mm=6100.0), CuttingParams(kerf_mm=20, end_allowance_mm=0, stock_length_mm=12200.0)]


_CACHE: dict = {}


def _plan(p, logs=None):
    key = (p.model_dump_json(), None if logs is None else tuple(l.id for l in logs))
    if key not in _CACHE:      # optimointi on deterministinen -> välimuisti nopeuttaa testejä
        _CACHE[key] = optimize_cutting(logs or MODEL.logs, LIB, p, bar_prices(PRICING, LIB), time_limit_s=1)
    return _CACHE[key].model_copy(deep=True)


@pytest.mark.parametrize("params", PARAMS, ids=lambda p: f"k{p.kerf_mm}-e{p.end_allowance_mm}-s{p.stock_length_mm}")
def test_cutting_plan_validity(params):
    plan = _plan(params)
    errors = [i for i in plan.issues if i.severity.value == "error"]
    placed = [x.log_id for b in plan.bars for x in b.pieces]
    dropped = {i.entity_id for i in errors if i.code == "PIECE_TOO_LONG"}
    # jokainen hirsi tasan kerran (poislukien ne, jotka eivät mahdu aihioon ja on raportoitu virheenä)
    assert sorted(placed) == sorted(set(LOGS) - dropped)
    assert len(placed) == len(set(placed))
    for b in plan.bars:
        raw = RAW[b.raw_material_id]
        assert b.profile_id and PROF[b.profile_id].raw_material_id == raw.id
        used = 2 * params.end_allowance_mm + sum(p.length_mm + params.kerf_mm for p in b.pieces)
        assert used <= b.stock_length_mm + 1e-6, b.id                       # mahtuu aihioon terineen
        off = params.end_allowance_mm
        for p in b.pieces:                                                 # sijainnit peräkkäin, ei päällekkäisyyttä
            assert p.offset_mm == pytest.approx(off, abs=1e-6)
            assert p.length_mm == LOGS[p.log_id].length_mm
            assert LOGS[p.log_id].profile_id == b.profile_id               # profiili vastaa aihion profiilia
            off += p.length_mm + params.kerf_mm
        assert b.waste_mm == pytest.approx(2 * params.end_allowance_mm + len(b.pieces) * params.kerf_mm)
        assert b.offcut_mm == pytest.approx(b.stock_length_mm - b.waste_mm - sum(p.length_mm for p in b.pieces), abs=1e-6)
        assert b.offcut_mm >= -1e-9
        assert b.offcut_reusable == (b.offcut_mm >= params.min_reusable_offcut_mm)
    assert len(plan.bars) <= plan.baseline_bars or dropped


@pytest.mark.parametrize("params", PARAMS, ids=lambda p: f"k{p.kerf_mm}-e{p.end_allowance_mm}-s{p.stock_length_mm}")
def test_material_balance_closes_and_volumes_are_consistent(params):
    plan = _plan(params)
    bal = material_balance(plan, MODEL.logs, LIB)
    assert abs(bal["balance_residual_m3"]) < 1e-9
    assert bal["purchased_m3"] == pytest.approx(plan.purchased_volume_m3, abs=1e-9)
    # ostettu = valmis nimellinen + höyläys/muotoilu + terä/päätyvara + jäännökset
    total = bal["nominal_m3"] + bal["planing_loss_m3"] + bal["kerf_and_allowances_m3"] + \
        bal["reusable_offcuts_m3"] + bal["non_reusable_offcuts_m3"]
    assert total == pytest.approx(bal["purchased_m3"], abs=1e-9)
    # itsenäinen laskenta aihioista
    purchased = sum(RAW[b.raw_material_id].width_mm * RAW[b.raw_material_id].height_mm * b.stock_length_mm
                    for b in plan.bars) / 1e9
    assert purchased == pytest.approx(plan.purchased_volume_m3, abs=1e-9)
    assert plan.waste_volume_m3 == pytest.approx(bal["kerf_and_allowances_m3"] + bal["non_reusable_offcuts_m3"], abs=1e-9)
    assert plan.reusable_offcut_volume_m3 == pytest.approx(bal["reusable_offcuts_m3"], abs=1e-9)
    assert plan.nominal_volume_m3 <= plan.purchased_volume_m3
    assert 0 <= plan.waste_volume_m3 <= plan.purchased_volume_m3
    assert plan.actual_volume_m3 == plan.nominal_volume_m3        # dokumentoitu: työstövähennyksiä ei vielä lasketa


def test_default_plan_numbers_for_test_building():
    plan = _plan(CuttingParams())
    assert len(plan.bars) == 35 and plan.baseline_bars == 42
    assert plan.purchased_volume_m3 == pytest.approx(23.4102384, abs=1e-6)
    assert plan.nominal_volume_m3 == pytest.approx(17.674792, abs=1e-6)
    # baseline = naiivi next-fit hirsinumerojärjestyksessä per profiili (laskettu tässä itsenäisesti)
    cap = 12200 - 40
    base_by_raw: dict[str, int] = {}
    for pid in sorted({l.profile_id for l in MODEL.logs}):
        n, load = 0, None
        for l in sorted((x for x in MODEL.logs if x.profile_id == pid), key=lambda x: (x.number, x.id)):
            w = l.length_mm + 5
            if load is None or load + w > cap:
                n, load = n + 1, w
            else:
                load += w
        base_by_raw[PROF[pid].raw_material_id] = base_by_raw.get(PROF[pid].raw_material_id, 0) + n
    assert sum(base_by_raw.values()) == plan.baseline_bars
    price = bar_prices(PRICING, LIB)
    bars_by_raw: dict[str, int] = {}
    for b in plan.bars:
        bars_by_raw[b.raw_material_id] = bars_by_raw.get(b.raw_material_id, 0) + 1
    exp_save = sum((base_by_raw[r] - bars_by_raw[r]) * price[r] for r in bars_by_raw)
    exp_base_cost = sum(base_by_raw[r] * price[r] for r in bars_by_raw)
    assert plan.savings_eur == pytest.approx(exp_save, rel=1e-9)
    assert plan.savings_pct == pytest.approx(100 * exp_save / exp_base_cost, rel=1e-9)


def test_cutting_is_order_independent():
    a = _plan(CuttingParams())
    b = _plan(CuttingParams(), list(reversed(MODEL.logs)))
    assert a.model_dump_json() == b.model_dump_json()


def test_optimize_multi_allocation_sums_to_total():
    plan, alloc = optimize_multi({"a": MODEL.logs, "b": MODEL.logs[:40]}, LIB, CuttingParams(), time_limit_s=1)
    ids = [p.log_id for b in plan.bars for p in b.pieces]
    assert len(ids) == len(set(ids)) == 99 + 40
    assert sum(a["purchased_share_m3"] for a in alloc.values()) == pytest.approx(plan.purchased_volume_m3, abs=1e-9)
    assert sum(a["pieces"] for a in alloc.values()) == 139


@pytest.mark.parametrize("w", [11656, 11658, 11660])
@pytest.mark.xfail(strict=True, reason="BUG-002: moottori ei jatka hirttä, joka mahtuu 12 160 mm:iin mutta ei terän "
                                       "kanssa; kappaleet putoavat katkaisusuunnitelmasta (PIECE_TOO_LONG)")
def test_every_log_fits_default_cutting_plan_for_any_width(w):
    spec = build(w, 5000)
    m = generate_model(spec, LIB)
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), time_limit_s=1)
    placed = {p.log_id for b in plan.bars for p in b.pieces}
    assert placed == {l.id for l in m.logs}


@pytest.mark.parametrize("w", [3000, 6000, 11655, 11661, 12000, 14000, 20000, 29999])
def test_every_log_fits_default_cutting_plan_normal_widths(w):
    spec = build(w, 5000)
    m = generate_model(spec, LIB)
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), time_limit_s=1)
    assert {p.log_id for b in plan.bars for p in b.pieces} == {l.id for l in m.logs}
    assert not [i for i in plan.issues if i.severity.value == "error"]


# ---------------------------------------------------------------- kustannukset

def _cost(extras=None, count=None):
    plan = _plan(CuttingParams())
    return plan, calculate_costs(MODEL.logs, plan, PRICING, openings_count=count or {"window": 4, "door": 1},
                                 extras=extras, library=LIB)


def test_cost_arithmetic_recomputed_independently():
    plan, c = _cost()
    p = PRICING
    purchased = {}
    for b in plan.bars:
        r = RAW[b.raw_material_id]
        purchased[r.id] = purchased.get(r.id, 0) + r.width_mm * r.height_mm * b.stock_length_mm / 1e9
    raw_cost = sum(v * p["raw_material"][k]["price"] for k, v in purchased.items())
    jm = sum(l.length_mm for l in MODEL.logs) / 1000
    planing = jm * p["planing"]["default"]["price"]
    cuts = sum(len(b.pieces) for b in plan.bars) * p["cross_cutting"]["price"]
    ops = {}
    for l in MODEL.logs:
        for m in l.machining:
            ops[m.kind.value] = ops.get(m.kind.value, 0) + 1
    cnc = sum(n * p["cnc"][k]["price"] for k, n in ops.items())
    openings = 4 * p["openings"]["window"]["price"] + 1 * p["openings"]["door"]["price"]
    direct = raw_cost + planing + cuts + cnc + openings
    overhead = direct * p["overhead_pct"] / 100
    internal = direct + overhead
    excl = internal * (1 + p["margin_pct"] / 100)
    incl = excl * (1 + 25.5 / 100)
    assert c.internal_total_eur == pytest.approx(internal, rel=1e-9)
    assert c.customer_total_excl_vat_eur == pytest.approx(excl, rel=1e-9)
    assert c.customer_total_incl_vat_eur == pytest.approx(incl, rel=1e-9)
    assert (c.margin_pct, c.vat_pct) == (18.0, 25.5)
    assert sum(l.total_eur for l in c.internal_lines) == pytest.approx(c.internal_total_eur, rel=1e-12)
    for l in c.internal_lines:
        assert l.total_eur == pytest.approx(l.quantity * l.unit_price_eur, rel=1e-9), l.description
    # ALV 25,5 %: (incl - excl) / excl
    assert (c.customer_total_incl_vat_eur - c.customer_total_excl_vat_eur) / c.customer_total_excl_vat_eur == \
        pytest.approx(0.255, rel=1e-12)
    # sisäinen kustannus < asiakashinta ilman ALV < asiakashinta ALV:n kanssa
    assert c.internal_total_eur < c.customer_total_excl_vat_eur < c.customer_total_incl_vat_eur


def test_all_cost_lines_and_totals_flag_example_prices():
    _, c = _cost(extras={"roof": 100, "labour": 80, "transport": 600})
    assert c.contains_example_prices is True
    assert all(l.is_example_price for l in c.internal_lines)
    assert {"roof", "labour", "transport", "overhead", "raw_material", "planing", "cnc"} <= {l.category for l in c.internal_lines}
    assert PRICING["is_example"] is True and "ESIMERKKI" in PRICING["_warning"].upper()
    # esimerkkimerkintä ei katoa, vaikka asiakas antaisi oman rivin ilman lippua? -> oletus on esimerkki
    _, c2 = _cost(extras={"roof": {"quantity": 10, "unit_price_eur": 50.0}})
    roof = next(l for l in c2.internal_lines if l.category == "roof")
    assert roof.unit_price_eur == 50.0 and roof.total_eur == 500.0 and roof.is_example_price is True


def test_missing_price_raises_instead_of_silent_zero():
    broken = json.loads(json.dumps(PRICING))
    del broken["cnc"]["corner_notch"]
    with pytest.raises(MissingPriceError):
        calculate_costs(MODEL.logs, _plan(CuttingParams()), broken, library=LIB)
    broken2 = json.loads(json.dumps(PRICING))
    del broken2["raw_material"]["vaara-raw-210x288"]
    with pytest.raises(MissingPriceError):
        calculate_costs(MODEL.logs, _plan(CuttingParams()), broken2, library=LIB)


@pytest.mark.parametrize("margin,vat,oh", [(0, 0, 0), (18, 25.5, 8), (50, 24, 0), (100, 10, 20)])
def test_margin_vat_overhead_formulas(margin, vat, oh):
    pr = json.loads(json.dumps(PRICING))
    pr.update(margin_pct=margin, vat_pct=vat, overhead_pct=oh)
    plan = _plan(CuttingParams())
    c = calculate_costs(MODEL.logs, plan, pr, openings_count={"window": 4, "door": 1}, library=LIB)
    direct = sum(l.total_eur for l in c.internal_lines if l.category != "overhead")
    assert c.internal_total_eur == pytest.approx(direct * (1 + oh / 100), rel=1e-12)
    assert c.customer_total_excl_vat_eur == pytest.approx(c.internal_total_eur * (1 + margin / 100), rel=1e-12)
    assert c.customer_total_incl_vat_eur == pytest.approx(c.customer_total_excl_vat_eur * (1 + vat / 100), rel=1e-12)


def test_default_vat_is_25_5_when_pricing_omits_it():
    pr = json.loads(json.dumps(PRICING))
    del pr["vat_pct"]
    c = calculate_costs(MODEL.logs, _plan(CuttingParams()), pr, library=LIB)
    assert c.vat_pct == 25.5


# ---------------------------------------------------------------- työkalujen virheelliset syötteet

NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("args", [
    {"width_mm": -6000, "depth_mm": 8000}, {"width_mm": 0, "depth_mm": 8000}, {"width_mm": 1999, "depth_mm": 8000},
    {"width_mm": 30001, "depth_mm": 8000}, {"width_mm": NAN, "depth_mm": 8000}, {"width_mm": INF, "depth_mm": 8000},
    {"width_mm": "6000mm", "depth_mm": 8000}, {"width_mm": None, "depth_mm": 8000}, {"width_mm": [6000], "depth_mm": 8000},
    {"width_mm": {"a": 1}, "depth_mm": 8000}, {"width_mm": 6000}, {"width_mm": 6000, "depth_mm": 8000, "x": 1},
    {"width_mm": 6000, "depth_mm": 8000, "roof_pitch_deg": 0}, {"width_mm": 6000, "depth_mm": 8000, "roof_pitch_deg": 60},
    {"width_mm": 6000, "depth_mm": 8000, "roof_pitch_deg": NAN}, {"width_mm": 6000, "depth_mm": 8000, "ridge_axis": "z"},
    {"width_mm": 6000, "depth_mm": 8000, "corner_type": "round"}, {"width_mm": 6000, "depth_mm": 8000, "name": "x" * 201},
    {"width_mm": 6000, "depth_mm": 8000, "target_wall_height_mm": 999}, {"width_mm": 6000, "depth_mm": 8000,
                                                                          "target_wall_height_mm": 6001},
])
def test_create_building_rejects_invalid_args(args):
    with pytest.raises(ToolError) as e:
        apply_tool(fx.test_building(), "create_building", args, library=LIB)
    assert e.value.code == "VALIDATION_ERROR"


@pytest.mark.parametrize("tool,args", [
    ("add_window", {"wall_id": "W1", "offset_mm": -1}), ("add_window", {"wall_id": "W1", "offset_mm": NAN}),
    ("add_window", {"wall_id": "W1", "offset_mm": INF}), ("add_window", {"wall_id": "W1", "offset_mm": 100, "width_mm": 0}),
    ("add_window", {"wall_id": "W1", "offset_mm": 100, "width_mm": -5}), ("add_window", {"wall_id": "W1", "offset_mm": 100,
                                                                                         "height_mm": 1e9}),
    ("add_window", {"wall_id": "W1", "offset_mm": 100, "sill_mm": -1}), ("add_window", {"offset_mm": 100}),
    ("add_window", {"wall_id": 5, "offset_mm": 100}), ("add_window", {"wall_id": "W1", "offset_mm": 100, "id": "a b"}),
    ("add_window", {"wall_id": "W1", "offset_mm": 100, "id": "x" * 41}),
    ("add_window", {"wall_id": "W1", "offset_mm": 100, "product_ref": "p" * 101}),
    ("add_door", {"wall_id": "W1", "offset_mm": 100, "width_mm": 499}), ("add_door", {"wall_id": "W1", "offset_mm": 100,
                                                                                    "height_mm": 3001}),
    ("move_opening", {"opening_id": "O1"}), ("move_opening", {"opening_id": "O1", "offset_mm": "abc"}),
    ("set_roof_pitch", {"pitch_deg": -1}), ("set_roof_pitch", {"pitch_deg": 0}), ("set_roof_pitch", {"pitch_deg": 90}),
    ("set_roof_pitch", {"pitch_deg": NAN}), ("set_roof_pitch", {}), ("set_roof_pitch", {"pitch_deg": 20, "confirm": 1}),
    ("set_roof_type", {"type": "mansard"}), ("set_roof_type", {"type": "gable", "overhang_mm": -1}),
    ("add_wall", {"start": {"x": 0, "y": 0}}), ("add_wall", {"start": {"x": NAN, "y": 0}, "end": {"x": 1, "y": 1}}),
    ("add_wall", {"start": {"x": 1e9, "y": 0}, "end": {"x": 1, "y": 0}}),
    ("create_room", {"name": "", "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}]}),
    ("create_room", {"name": "a", "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0}]}),
    ("create_room", {"name": "a" * 101, "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}]}),
    ("add_terrace", {}), ("add_terrace", {"x_mm": 0, "y_mm": 0, "width_mm": 0, "depth_mm": 10}),
    ("add_terrace", {"x_mm": 0, "y_mm": 0, "width_mm": -3, "depth_mm": 10}),
    ("set_lock", {"target": "ceiling"}), ("set_corner_type", {"corner_type": "x"}),
    ("set_corner_type", {"corner_type": "cross", "corner_overhang_mm": -5}),
    ("update_building_dimensions", {"width_mm": NAN}), ("update_building_dimensions", {"depth_mm": 1}),
    ("calculate_materials", {"kerf_mm": -1}), ("calculate_materials", {"kerf_mm": NAN}),
    ("calculate_materials", {"end_allowance_mm": 501}), ("calculate_materials", {"stock_length_mm": 999}),
    ("calculate_costs", {"extras": {"roof": "abc"}}), ("calculate_costs", {"extras": [1]}),
    ("generate_quotation", {"valid_days": 0}), ("generate_quotation", {"valid_days": 366}),
    ("generate_quotation", {"customer_name": "x" * 201}), ("create_purchase_order_draft", {"notes": "x" * 2001}),
    ("export_manufacturing_data", {"format": "exe"}),
])
def test_tool_args_rejected(tool, args):
    with pytest.raises(ToolError) as e:
        validate_args(tool, args)
    assert e.value.code == "VALIDATION_ERROR"


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_every_tool_rejects_extra_fields_and_non_dict(tool):
    with pytest.raises(ToolError):
        validate_args(tool, {"zzz_unknown": 1})
    with pytest.raises(ToolError):
        validate_args(tool, [1, 2])      # type: ignore[arg-type]
    with pytest.raises(ToolError):
        validate_args(tool, "text")      # type: ignore[arg-type]


def test_unknown_ids_and_unknown_tool():
    spec = fx.test_building()
    for tool, args in [("move_opening", {"opening_id": "ZZ", "offset_mm": 100}), ("remove_opening", {"opening_id": "ZZ"}),
                       ("update_wall", {"wall_id": "ZZ", "kind": "interior"}), ("set_log_profile", {"wall_id": "ZZ",
                        "profile_id": "vaara-stabil-202x260"}), ("set_log_profile", {"wall_id": "W1", "profile_id": "x"}),
                       ("add_window", {"wall_id": "ZZ", "offset_mm": 100}), ("update_room", {"room_id": "R9", "name": "x"}),
                       ("set_lock", {"target": "wall", "id": "ZZ"}), ("add_wall", {"start": {"x": 0, "y": 0},
                        "end": {"x": 0, "y": 1000}, "profile_id": "nope"})]:
        with pytest.raises(ToolError) as e:
            apply_tool(spec, tool, args, library=LIB)
        assert e.value.code == "NOT_FOUND", (tool, e.value.code)
    with pytest.raises(ToolError) as e:
        apply_tool(spec, "does_not_exist", {}, library=LIB)
    assert e.value.code == "UNKNOWN_TOOL"


def test_blocked_and_compute_tools_never_mutate():
    spec = fx.test_building()
    for t in ("generate_production_plan", "export_manufacturing_data"):
        with pytest.raises(ToolError) as e:
            apply_tool(spec, t, {}, library=LIB)
        assert e.value.code == "PRODUCTION_BLOCKED"
    for t, td in TOOLS.items():
        if td.kind == "compute":
            with pytest.raises(ToolError):
                apply_tool(spec, t, {}, library=LIB)


def test_apply_tool_does_not_mutate_input():
    spec = fx.test_building()
    before = spec.model_dump_json()
    for t, a in [("move_opening", {"opening_id": "O1", "offset_mm": 900}), ("set_roof_pitch", {"pitch_deg": 22}),
                 ("update_building_dimensions", {"width_mm": 7000}), ("add_window", {"wall_id": "W2", "offset_mm": 4500})]:
        apply_tool(spec, t, a, library=LIB)
    assert spec.model_dump_json() == before


@pytest.mark.xfail(strict=True, reason="BUG-003: add_terrace ei rajaa koordinaatteja; 1e308 -> pinta-ala NaN, "
                                       "ääretön/NaN-arvot -> JSON/JSONB-virhe API:ssa")
@pytest.mark.parametrize("coord", [1e308, 1e12, -1e12])
def test_add_terrace_rejects_absurd_coordinates(coord):
    with pytest.raises(ToolError):
        apply_tool(fx.test_building(), "add_terrace", {"x_mm": coord, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000},
                   library=LIB)


@pytest.mark.xfail(strict=True, reason="BUG-004: calculate_costs.extras sallii negatiiviset ja mielivaltaisen suuret "
                                       "määrät -> negatiivinen kustannusrivi / miljardien euron hinta")
@pytest.mark.parametrize("extras", [{"labour": -100}, {"roof": -1e6}, {"labour": 1e15}])
def test_calculate_costs_extras_must_be_sane(extras):
    with pytest.raises(ToolError):
        validate_args("calculate_costs", {"extras": extras})


def test_calculate_costs_extras_ignored_keys_are_silent():
    """Dokumentoi: tuntematon extras-avain (esim. 'foo') ohitetaan hiljaa (ei virhettä, ei riviä)."""
    plan = _plan(CuttingParams())
    a = calculate_costs(MODEL.logs, plan, PRICING, library=LIB)
    b = calculate_costs(MODEL.logs, plan, PRICING, extras={"foo": 5}, library=LIB)
    assert a.internal_total_eur == b.internal_total_eur


@pytest.mark.xfail(strict=True, reason="BUG-005: päällekkäiset (kollineaariset) seinät eivät tuota issueta; "
                                       "kopioseinä kaksinkertaistaa hirret ilman varoitusta wall-overlap-koodilla")
def test_coincident_duplicate_wall_is_flagged():
    spec = fx.test_building()
    s2 = apply_tool(spec, "add_wall", {"start": {"x": 101, "y": 101}, "end": {"x": 5899, "y": 101}, "kind": "exterior"},
                    library=LIB).spec
    m = generate_model(s2, LIB)
    assert any("OVERLAP" in i.code and i.severity.value in ("error", "warning") for i in m.issues)


@pytest.mark.xfail(strict=True, reason="BUG-001: move_opening / add_window hyväksyvät aukon liitosalueelle; "
                                       "mallista tulee error-tilainen ja aukko katoaa hirsiluettelosta")
def test_tools_should_not_accept_openings_that_become_error_issues():
    spec = fx.test_building()
    try:
        s2 = apply_tool(spec, "move_opening", {"opening_id": "O1", "offset_mm": 0}, library=LIB).spec
    except ToolError:
        return
    m = generate_model(s2, LIB)
    assert not [i for i in m.issues if i.severity.value == "error"]


@pytest.mark.xfail(strict=True, reason="BUG-012: add_terrace hyväksyy surkastuneen (pinta-ala 0) monikulmion")
def test_degenerate_terrace_polygon_rejected():
    with pytest.raises(ToolError):
        apply_tool(fx.test_building(), "add_terrace", {"polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 1}, {"x": 2, "y": 2}]},
                   library=LIB)


@pytest.mark.xfail(strict=True, reason="BUG-012: set_lock hyväksyy mielivaltaisen (olemattoman) ominaisuuspolun")
def test_lock_path_must_refer_to_existing_property():
    with pytest.raises(ToolError):
        apply_tool(fx.test_building(), "set_lock", {"target": "field", "path": "a.b.c"}, library=LIB)

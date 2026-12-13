"""Vaihe 4: koneprofiili/adapteri, valmistusvalidointi, pakkaus/kuormat, laadunvalvonta, kokoonpano, varastopätkät."""
import pytest

from logengine import fixtures
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.model import CuttingParams, MachiningKind
from logengine.optimize import InventoryPiece, optimize_cutting, optimize_with_inventory
from logengine.production import (CHECKLISTS, AdapterNotAvailable, LoadLimits, MachineAdapter, MachineProfileSpec,
                                  Tolerances, assembly_sequence, estimate_step_minutes, evaluate_inspection,
                                  get_adapter, load_tolerances, plan_bundles, plan_loads, registered_adapters,
                                  validate_for_production)
from test_optimize_fixtures import LIB, mk_log

P110 = "vaara-stabil-110x210"
RAW110 = "vaara-raw-116x237"


@pytest.fixture(scope="module")
def model():
    lib = load_library("vaara")
    return generate_model(fixtures.test_building(), lib), lib


# ---------------------------------------------------------------- adapterit
def test_no_machine_adapters_registered():
    assert registered_adapters() == []
    with pytest.raises(AdapterNotAvailable):
        get_adapter("hundegger")
    with pytest.raises(TypeError):
        MachineAdapter()          # abstrakti


def test_machine_profile_defaults_unverified():
    m = MachineProfileSpec(name="Katkaisusaha", kind="saw")
    assert m.status == "unverified" and m.max_length_mm is None and m.supported_operations == []
    with pytest.raises(Exception):
        MachineProfileSpec(name="x", kind="saw", max_length_mm=-1)


# ---------------------------------------------------------------- validointi
def _verified(**kw):
    base = dict(name="CNC", kind="joinery_cnc", max_length_mm=13000, max_width_mm=300, max_height_mm=400,
                supported_operations=[k for k in MachiningKind], status="verified")
    base.update(kw)
    return MachineProfileSpec(**base)


def test_validation_fails_when_model_blocked_and_incomplete_without_data(model):
    m, lib = model
    assert m.production_blocked
    rep = validate_for_production(m, lib, None, None)
    assert rep.status == "failed"
    codes = {c.code: c.status for c in rep.checks}
    assert codes["MODEL_NOT_BLOCKED"] == "failed" and codes["TOLERANCES_CONFIRMED"] == "unverified"
    assert codes["MACHINE_PROFILE"] == "unverified" and codes["COLLISIONS"] == "manual"


def test_validation_incomplete_then_passed(model):
    m, lib = model
    rep = validate_for_production(m, lib, _verified(), None, blocking_reasons=[])
    assert rep.status == "incomplete"            # toleranssit puuttuvat
    rep = validate_for_production(m, lib, _verified(), Tolerances(confirmed=True, length_mm=1, source="t"),
                                  blocking_reasons=[])
    assert rep.status == "passed" and rep.manual_checks == ["COLLISIONS"]


def test_validation_machine_limits_and_unverified(model):
    m, lib = model
    tol = Tolerances(confirmed=True, length_mm=1, source="t")
    rep = validate_for_production(m, lib, _verified(max_length_mm=1000), tol, blocking_reasons=[])
    assert rep.status == "failed" and {c.code for c in rep.checks if c.status == "failed"} == {"MACHINE_MAX_LENGTH"}
    rep = validate_for_production(m, lib, _verified(supported_operations=[MachiningKind.end_cut]), tol, blocking_reasons=[])
    assert any(c.code == "MACHINE_OPERATIONS" and c.status == "failed" for c in rep.checks)
    rep = validate_for_production(m, lib, _verified(status="unverified", max_width_mm=None), tol, blocking_reasons=[])
    assert rep.status == "incomplete"
    rep = validate_for_production(m, lib, _verified(max_width_mm=100), tol, blocking_reasons=[])
    assert any(c.code == "MACHINE_CROSS_SECTION" and c.status == "failed" for c in rep.checks)


def test_validation_requires_machining_machine_kind(model):
    """BUG-035: pakkaus-, katkaisu- ja höyläyskone ei kelpaa työstövalidointiin; joinery_cnc ja other kelpaavat."""
    m, lib = model
    tol = Tolerances(confirmed=True, length_mm=1, source="t")
    for kind in ("packing", "saw", "planer"):
        rep = validate_for_production(m, lib, _verified(kind=kind), tol, blocking_reasons=[])
        assert rep.status == "failed" and any(c.code == "MACHINE_KIND" and c.status == "failed" for c in rep.checks), kind
    for kind in ("joinery_cnc", "other"):
        rep = validate_for_production(m, lib, _verified(kind=kind), tol, blocking_reasons=[])
        assert rep.status == "passed" and any(c.code == "MACHINE_KIND" and c.status == "ok" for c in rep.checks), kind


def test_validation_deterministic(model):
    m, lib = model
    a = validate_for_production(m, lib, _verified(), None).model_dump_json()
    b = validate_for_production(m, lib, _verified(), None).model_dump_json()
    assert a == b


def test_tolerances_not_confirmed_in_library():
    assert load_tolerances("vaara") is None       # OQ-V-006
    assert load_tolerances("ei-ole") is None


# ---------------------------------------------------------------- QC
def test_inspection_tolerance_missing_and_pass_fail():
    items = [{"code": "LENGTH", "expected_mm": 3000, "measured_mm": 3001}, {"code": "END_SQUARE", "ok": True},
             {"code": "LABEL_PRESENT", "ok": True}]
    st, rows = evaluate_inspection("cutting", items, None)
    assert st == "tolerance_missing" and rows[0]["result"] == "tolerance_missing" and rows[0]["message"] == "toleranssi puuttuu"
    tol = Tolerances(confirmed=True, length_mm=2.0, source="x")
    st, rows = evaluate_inspection("cutting", items, tol)
    assert st == "passed" and rows[0]["deviation_mm"] == 1.0
    items[0]["measured_mm"] = 3005
    assert evaluate_inspection("cutting", items, tol)[0] == "failed"
    items[0]["measured_mm"] = 3000
    items[1]["ok"] = False
    assert evaluate_inspection("cutting", items, tol)[0] == "failed"
    assert evaluate_inspection("cutting", [], tol)[0] == "incomplete"
    # vahvistamaton toleranssiobjekti ei kelpaa
    assert evaluate_inspection("cutting", [{"code": "LENGTH", "expected_mm": 1, "measured_mm": 1}], Tolerances())[1][0]["result"] == "tolerance_missing"
    assert set(CHECKLISTS) == {"cutting", "planing", "machining", "quality", "packing", "loading"}


# ---------------------------------------------------------------- pakkaus ja kuormat
def test_bundles_in_assembly_order_and_weight_unknown(model):
    m, _ = model
    plan = plan_bundles(m.logs, max_logs_per_bundle=10)
    assert plan.logs_total == len(m.logs)
    nums = [n for b in plan.bundles for n in b.log_numbers]
    assert len(nums) == len(m.logs) and len(set(nums)) == len(nums)
    ao = [l.assembly_order for l in sorted(m.logs, key=lambda l: (l.assembly_order, l.number, l.id))]
    flat = [lg for b in plan.bundles for lg in b.log_ids]
    assert flat == [l.id for l in sorted(m.logs, key=lambda l: (l.assembly_order, l.number, l.id))]
    assert all(len(b.log_ids) <= 10 for b in plan.bundles)
    assert plan.draft and plan.weight_kg is None and all(b.weight_kg is None for b in plan.bundles)
    assert abs(plan.volume_m3 - sum(l.volume_m3 for l in m.logs)) < 1e-4
    assert plan_bundles(m.logs, max_logs_per_bundle=10) == plan             # determinismi
    with pytest.raises(ValueError):
        plan_bundles(m.logs, max_logs_per_bundle=0)


def test_bundle_single_log_over_volume_limit_is_flagged():
    """BUG-041: yksittäinen hirsi, joka ylittää tilavuusrajan, tekee nipusta over_limit + huomautus."""
    logs = [mk_log(i + 1, P110, 3000.0) for i in range(3)]
    plan = plan_bundles(logs, max_logs_per_bundle=5, max_bundle_volume_m3=logs[0].volume_m3 / 2)
    assert len(plan.bundles) == 3 and all(b.over_limit for b in plan.bundles) and any("ylittää" in n for n in plan.notes)
    ok = plan_bundles(logs, max_logs_per_bundle=5, max_bundle_volume_m3=logs[0].volume_m3 * 10)
    assert not any(b.over_limit for b in ok.bundles) and ok.notes == []


def test_bundle_limits_with_weights():
    logs = [mk_log(i + 1, P110, 1000.0).model_copy(update={"weight_kg": 10.0}) for i in range(6)]
    plan = plan_bundles(logs, max_logs_per_bundle=100, max_bundle_weight_kg=25)
    assert [len(b.log_ids) for b in plan.bundles] == [2, 2, 2] and plan.weight_kg == 60 and not plan.draft
    plan = plan_bundles(logs, max_logs_per_bundle=100, max_bundle_volume_m3=logs[0].volume_m3 * 3.5)
    assert [len(b.log_ids) for b in plan.bundles] == [3, 3]


def test_load_split_and_limits():
    logs = [mk_log(i + 1, P110, 4000.0).model_copy(update={"weight_kg": 100.0}) for i in range(10)]
    plan = plan_bundles(logs, max_logs_per_bundle=2)          # 5 nippua á 200 kg
    loads, notes = plan_loads(plan, LoadLimits(max_length_mm=13600, max_weight_kg=450, max_volume_m3=1000))
    assert [l.bundle_numbers for l in loads] == [[1, 2], [3, 4], [5]] and notes == []
    assert all(not l.over_limit for l in loads)
    loads, notes = plan_loads(plan, LoadLimits(max_length_mm=3000, max_weight_kg=450, max_volume_m3=1000))
    assert all(l.over_limit for l in loads) and notes
    loads, _ = plan_loads(plan, LoadLimits(max_length_mm=13600, max_weight_kg=150, max_volume_m3=1000))
    assert len(loads) == 5 and all(l.over_limit for l in loads)      # yksi nippu 200 kg > 150
    # paino puuttuu -> huomio
    plan2 = plan_bundles([mk_log(1, P110, 1000.0)])
    _, notes = plan_loads(plan2, LoadLimits(max_length_mm=13600, max_weight_kg=1, max_volume_m3=100))
    assert any("paino puuttuu" in n for n in notes)


# ---------------------------------------------------------------- kokoonpano, arvio
def test_assembly_sequence_complete_and_ordered(model):
    m, _ = model
    seq = assembly_sequence(m.logs)
    ids = [l["log_id"] for f in seq for c in f["courses"] for w in c["walls"] for l in w["logs"]]
    assert sorted(ids) == sorted(l.id for l in m.logs)
    for f in seq:
        cs = [c["course"] for c in f["courses"]]
        assert cs == sorted(cs)


def test_estimates_simulated(model):
    m, _ = model
    assert all(estimate_step_minutes(k, m.logs) > 0 for k in ("cutting", "planing", "machining", "quality", "packing", "loading"))
    assert estimate_step_minutes("nope", m.logs) is None


# ---------------------------------------------------------------- varastopätkät
PR = CuttingParams(kerf_mm=5, end_allowance_mm=20, min_reusable_offcut_mm=1000)


def test_inventory_empty_equals_standard_plan():
    logs = [mk_log(i + 1, P110, float(l)) for i, l in enumerate([5000, 4000, 3000, 2000, 6000, 7000])]
    base = optimize_cutting(logs, LIB, PR, None, 1.0)
    res = optimize_with_inventory(logs, LIB, PR, [], None, 1.0)
    assert res.plan.model_dump_json() == base.model_dump_json() and res.inventory_bars == []
    assert res.new_bars == len(base.bars) and res.pieces_from_inventory == 0


def test_inventory_used_before_new_bars_and_deterministic():
    logs = [mk_log(i + 1, P110, float(l)) for i, l in enumerate([5000, 4000, 3000, 2000, 6000, 7000])]
    base = optimize_cutting(logs, LIB, PR, None, 1.0)
    inv = [InventoryPiece(id="I1", raw_material_id=RAW110, length_mm=8000, quantity=1),
           InventoryPiece(id="I2", raw_material_id=RAW110, length_mm=3100, quantity=2)]
    a = optimize_with_inventory(logs, LIB, PR, inv, None, 1.0)
    b = optimize_with_inventory(logs, LIB, PR, list(reversed(inv)), None, 1.0)
    assert a.model_dump_json() == b.model_dump_json()
    assert a.inventory_bars_used >= 1 and a.new_bars < len(base.bars) or a.new_bars <= len(base.bars)
    placed = [p.log_id for bar in a.inventory_bars for p in bar.pieces] + [p.log_id for bar in a.plan.bars for p in bar.pieces]
    assert sorted(placed) == sorted(l.id for l in logs)             # jokainen hirsi tasan kerran
    for bar in a.inventory_bars:                                     # kapasiteetti
        assert sum(p.length_mm + PR.kerf_mm for p in bar.pieces) + 2 * PR.end_allowance_mm <= bar.stock_length_mm + 1e-6
    assert all(a.inventory_used[k] <= {"I1": 1, "I2": 2}[k] for k in a.inventory_used)


def test_inventory_ignores_other_raw_and_profile_restricted_items():
    logs = [mk_log(1, P110, 3000.0)]
    inv = [InventoryPiece(id="X", raw_material_id="vaara-raw-141x288", length_mm=9000),
           InventoryPiece(id="Y", raw_material_id=RAW110, length_mm=9000, profile_id="vaara-stabil-134x210")]
    res = optimize_with_inventory(logs, LIB, PR, inv, None, 1.0)
    assert res.inventory_bars == [] and res.new_bars == 1


def test_inventory_reusable_offcuts_listed():
    logs = [mk_log(1, P110, 3000.0)]
    res = optimize_with_inventory(logs, LIB, PR, [InventoryPiece(id="L", raw_material_id=RAW110, length_mm=12200)], None, 1.0)
    assert res.new_bars == 0 and res.inventory_bars[0].offcut_reusable
    assert res.reusable_offcuts == [{"source": "inventory", "bar_id": "L#1", "raw_material_id": RAW110, "kind": "raw",
                                     "profile_id": None, "length_mm": round(12200 - 40 - 5 - 3000, 2)}]


def test_inventory_profile_offcut_keeps_kind_and_profile():
    """BUG-038: profiilipätkän ylijäämä on edelleen profiilia (kind=profile, profile_id säilyy)."""
    logs = [mk_log(1, P110, 3000.0)]
    inv = [InventoryPiece(id="PR", raw_material_id=RAW110, length_mm=12200, profile_id=P110, kind="profile")]
    res = optimize_with_inventory(logs, LIB, PR, inv, None, 1.0)
    off = [o for o in res.reusable_offcuts if o["source"] == "inventory"]
    assert off and off[0]["kind"] == "profile" and off[0]["profile_id"] == P110


def test_inventory_max_pieces_is_deterministic_and_skips_too_short():
    """BUG-040: laskenta ei rakenna instansseja koko saldosta; lyhimmät sopivat ensin, liian lyhyet ohitetaan."""
    logs = [mk_log(i, P110, 3000.0) for i in range(1, 6)]
    inv = [InventoryPiece(id="tiny", raw_material_id=RAW110, length_mm=500.0, quantity=5_000_000),
           InventoryPiece(id="big", raw_material_id=RAW110, length_mm=12200.0, quantity=5_000_000)]
    a = optimize_with_inventory(logs, LIB, PR, inv, None, 1.0, max_pieces=3)
    b = optimize_with_inventory(logs, LIB, PR, inv, None, 1.0, max_pieces=3)
    assert a.model_dump() == b.model_dump() and a.inventory_truncated is True
    assert "tiny" not in a.inventory_used and a.inventory_bars_used <= 3

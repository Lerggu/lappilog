import itertools

import pytest

from logengine.costs import bar_prices, load_pricing
from logengine.model import CuttingParams, Severity
from logengine.optimize import material_balance, optimize_cutting, optimize_multi, suggest_adjustments
from test_optimize_fixtures import LIB, mk_log, building_logs

P110 = "vaara-stabil-110x210"
PR = bar_prices(load_pricing("vaara"), LIB)


def test_empty():
    plan = optimize_cutting([], LIB)
    assert plan.bars == [] and plan.purchased_volume_m3 == 0 and plan.baseline_bars == 0
    assert plan.savings_eur is None


def test_textbook_known_optimum():
    # kerf 0, allowance 0, stock 10000: {6,4},{7,3},{5,5} -> kolme aihiota (optimi), summa 30 = 3*10
    params = CuttingParams(kerf_mm=0, end_allowance_mm=0, stock_length_mm=10000)
    lens = [6000, 4000, 7000, 3000, 5000, 5000]
    # järjestys joka antaa next-fitille huonon tuloksen
    order = [6000, 7000, 5000, 4000, 3000, 5000]
    logs = [mk_log(i + 1, P110, l) for i, l in enumerate(order)]
    plan = optimize_cutting(logs, LIB, params, PR)
    assert len(plan.bars) == 3
    assert plan.baseline_bars >= 4
    assert all(b.offcut_mm == 0 for b in plan.bars)
    assert plan.savings_eur > 0 and plan.savings_pct > 0


def test_solver_beats_ffd_case():
    # FFD:lle vaikea tapaus: optimi 2 aihiota (cap 100): {52,48}? -> käytä klassista: 44,44,... 
    params = CuttingParams(kerf_mm=0, end_allowance_mm=0, stock_length_mm=1000)
    lens = [442, 442, 252, 252, 252, 252, 252, 252, 127, 127, 127, 127, 106, 106, 84, 46, 37, 37, 12, 12, 12, 10, 10, 10, 10]
    logs = [mk_log(i + 1, P110, float(l)) for i, l in enumerate(lens)]
    plan = optimize_cutting(logs, LIB, params)
    total = sum(lens)
    assert len(plan.bars) == -(-total // 1000)   # saavuttaa alarajan


def test_piece_too_long():
    logs = [mk_log(1, P110, 12300.0), mk_log(2, P110, 3000.0)]
    plan = optimize_cutting(logs, LIB)
    codes = [(i.code, i.severity, i.entity_id) for i in plan.issues]
    assert ("PIECE_TOO_LONG", Severity.error, "L001") in codes
    assert len(plan.bars) == 1 and plan.bars[0].pieces[0].log_id == "L002"
    # tarkka raja: usable = 12200-40 = 12160, kappale+terä
    plan = optimize_cutting([mk_log(1, P110, 12155.0)], LIB)
    assert not [i for i in plan.issues if i.code == "PIECE_TOO_LONG"]
    plan = optimize_cutting([mk_log(1, P110, 12156.0)], LIB)
    assert [i for i in plan.issues if i.code == "PIECE_TOO_LONG"]


def test_unknown_profile_no_crash():
    plan = optimize_cutting([mk_log(1, P110, 3000.0).model_copy(update={"profile_id": "nope"})], LIB)
    assert plan.issues[0].code == "UNKNOWN_PROFILE"


def test_bar_geometry():
    plan = optimize_cutting([mk_log(1, P110, 6000.0), mk_log(2, P110, 4000.0)], LIB)
    b = plan.bars[0]
    assert [p.offset_mm for p in b.pieces] == [20.0, 20.0 + 6005.0]
    assert b.waste_mm == 2 * 20 + 2 * 5
    assert b.offcut_mm == pytest.approx(12200 - 50 - 10000)
    assert b.offcut_reusable and b.offcut_mm >= 1000


def test_offcut_classification():
    params = CuttingParams(min_reusable_offcut_mm=1000)
    # offcut = 12200 - 40 - 11000 - 5 = 1155 -> reusable ; 12200-40-11200-5 = 955 -> ei
    a = optimize_cutting([mk_log(1, P110, 11000.0)], LIB, params).bars[0]
    b = optimize_cutting([mk_log(1, P110, 11200.0)], LIB, params).bars[0]
    assert a.offcut_reusable and not b.offcut_reusable


def test_building_balance_and_baseline():
    logs = building_logs()
    plan = optimize_cutting(logs, LIB, bar_price_eur=PR, time_limit_s=1.0)
    assert not [i for i in plan.issues if i.severity == Severity.error]
    assert len(plan.bars) <= plan.baseline_bars
    bal = material_balance(plan, logs, LIB)
    assert abs(bal["balance_residual_m3"]) < 1e-9
    assert bal["purchased_m3"] == pytest.approx(plan.purchased_volume_m3)
    assert plan.waste_volume_m3 == pytest.approx(bal["kerf_and_allowances_m3"] + bal["non_reusable_offcuts_m3"])
    assert plan.reusable_offcut_volume_m3 == pytest.approx(bal["reusable_offcuts_m3"])
    assert plan.nominal_volume_m3 == pytest.approx(sum(l.volume_m3 for l in logs))
    assert bal["planing_loss_m3"] > 0
    # kaikki hirret sijoitettu täsmälleen kerran
    placed = sorted(p.log_id for b in plan.bars for p in b.pieces)
    assert placed == sorted(l.id for l in logs)
    for b in plan.bars:  # mahtuu
        assert sum(p.length_mm + plan.params.kerf_mm for p in b.pieces) <= b.stock_length_mm - 40 + 1e-9
    assert plan.savings_eur is not None and plan.savings_eur >= 0


def test_determinism():
    logs = building_logs()
    a = optimize_cutting(logs, LIB, bar_price_eur=PR, time_limit_s=1.0).model_dump_json()
    b = optimize_cutting(list(reversed(logs)), LIB, bar_price_eur=PR, time_limit_s=1.0).model_dump_json()
    c = optimize_cutting(logs, LIB, bar_price_eur=PR, time_limit_s=1.0).model_dump_json()
    assert a == c == b


def test_multi_project():
    p1 = building_logs()
    p2 = [mk_log(i + 1, "vaara-stabil-202x260", float(l)) for i, l in enumerate([5000, 4000, 3500, 2200, 6100])]
    plan, alloc = optimize_multi({"A": p1, "B": p2}, LIB, CuttingParams(), time_limit_s=1.0)
    assert set(alloc) == {"A", "B"}
    assert alloc["A"]["pieces"] == len(p1) and alloc["B"]["pieces"] == 5
    assert len(plan.bars) <= alloc["A"]["standalone_bars"] + alloc["B"]["standalone_bars"]
    assert sum(a["purchased_share_m3"] for a in alloc.values()) == pytest.approx(plan.purchased_volume_m3)
    assert all(p.log_id.split("/")[0] in ("A", "B") for b in plan.bars for p in b.pieces)
    allogs = [l.model_copy(update={"id": f"{k}/{l.id}"}) for k, v in (("A", p1), ("B", p2)) for l in v]
    assert abs(material_balance(plan, allogs, LIB)["balance_residual_m3"]) < 1e-9
    assert optimize_multi({"A": p1, "B": p2}, LIB, CuttingParams(), time_limit_s=1.0)[0].model_dump_json() == plan.model_dump_json()


def test_suggestions():
    # kaksi 6 100 mm kappaletta + terä ylittää cap 12160 (12210) -> 10 mm lyhennys mahtuu yhteen aihioon
    logs = [mk_log(1, P110, 6100.0), mk_log(2, P110, 6100.0)]
    plan = optimize_cutting(logs, LIB)
    assert len(plan.bars) == 2
    s = suggest_adjustments(plan, logs, LIB)
    assert s and s[0]["bars_saved"] == 1 and s[0]["shorten_mm"] == 50.0 and s[0]["requires_approval"]
    assert logs[0].length_mm == 6100.0   # ei muutettu
    assert suggest_adjustments(optimize_cutting([], LIB), [], LIB) == []

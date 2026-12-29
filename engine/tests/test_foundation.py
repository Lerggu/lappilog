"""Perustusvaihtoehdot: määrät, hash-yhteensopivuus, hinnat ja työkalu."""
import copy

import pytest

from logengine import fixtures as fx
from logengine.costs import calculate_costs, load_pricing
from logengine.foundation import DEFAULT_HEIGHT_MM, PIER_SPACING_MM
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import load_library
from logengine.ops import ToolError, apply_tool
from logengine.optimize import optimize_cutting

LIB = load_library("vaara")
SYSTEMS = ["slab", "strip", "crawl_space", "piers", "screw_piles"]


def with_foundation(system, **kw):
    return apply_tool(fx.test_building(), "set_foundation", {"system": system, **kw}, library=LIB).spec


def costs(spec, pricing=None, extras=None):
    m = generate_model(spec, LIB)
    return calculate_costs(m.logs, optimize_cutting(m.logs, LIB, time_limit_s=0.1), pricing or load_pricing(), spec=spec,
                           model=m, library=LIB, extras=extras)


def test_not_selected_keeps_hash_and_output():
    s = fx.test_building()
    assert '"system"' not in canonical_spec_json(s).split('"foundation"')[1][:40]
    assert "foundation" not in generate_model(s, LIB).model_dump(mode="json")
    back = apply_tool(with_foundation("slab"), "set_foundation", {"system": None}, library=LIB).spec
    assert spec_hash(back, LIB) == spec_hash(s, LIB)


@pytest.mark.parametrize("system", SYSTEMS)
def test_quantities_priced_and_block_production(system):
    s = with_foundation(system)
    m = generate_model(s, LIB)
    fd = m.foundation
    assert fd.height_mm == DEFAULT_HEIGHT_MM[system] and fd.area_m2 == 48.0 and fd.perimeter_m == 28.0
    assert any(i.code == "FOUNDATION_SIZING_REQUIRED" for i in m.issues) and m.production_blocked
    assert generate_model(s, LIB) == m and spec_hash(s, LIB) != spec_hash(fx.test_building(), LIB)
    c = costs(s)
    ln = [x for x in c.internal_lines if x.category == "foundation"]
    assert len(ln) == len(fd.quantities) and all(x.total_eur > 0 and x.is_example_price for x in ln)
    assert not [i for i in c.issues if i.code == "FOUNDATION_PRICE_MISSING"]
    direct = lambda b: sum(x.total_eur for x in b.internal_lines if x.category != "overhead")
    assert direct(c) - direct(costs(fx.test_building())) == pytest.approx(sum(x.total_eur for x in ln))


def test_piers_cover_corners_and_spacing():
    fd = generate_model(with_foundation("piers"), LIB).foundation
    pts = [(p.x, p.y) for p in fd.piers]
    xs, ys = [p.x for p in fd.outline], [p.y for p in fd.outline]
    for cx in (min(xs) + 101, max(xs) - 101):
        for cy in (min(ys) + 101, max(ys) - 101):
            assert min(abs(x - cx) + abs(y - cy) for x, y in pts) < 1
    side = sorted(x for x, y in pts if abs(y - (min(ys) + 101)) < 1)
    assert max(b - a for a, b in zip(side, side[1:])) <= PIER_SPACING_MM + 1
    assert next(q for q in fd.quantities if q.key == "pier").quantity == len(pts)


def test_height_changes_price_and_is_validated():
    total = lambda s: sum(x.total_eur for x in costs(s).internal_lines if x.category == "foundation")
    assert total(with_foundation("strip", height_mm=800)) > total(with_foundation("strip", height_mm=400))
    for args in ({"system": "slab", "height_mm": 50}, {"system": "raft"}, {"system": None, "height_mm": 300}, {}):
        with pytest.raises(ToolError):
            apply_tool(fx.test_building(), "set_foundation", args, library=LIB)


def test_price_fallback_missing_and_extras_override():
    s = with_foundation("piers")
    p = load_pricing()
    org = {k: v for k, v in p.items() if k != "foundation_types"}
    assert costs(s, org).internal_total_eur == pytest.approx(costs(s).internal_total_eur)
    bad = copy.deepcopy(p)
    bad["foundation_types"]["piers"]["pier"]["price"] = None
    c = costs(s, bad)
    assert [i.entity_id for i in c.issues if i.code == "FOUNDATION_PRICE_MISSING"] == ["foundation:pier"]
    ex = [x for x in costs(s, extras={"foundation": 10}).internal_lines if x.category == "foundation"]
    assert len(ex) == 1 and ex[0].quantity == 10


def test_locked_foundation():
    s = with_foundation("slab")
    s.locked_fields = ["foundation"]
    with pytest.raises(ToolError) as e:
        apply_tool(s, "set_foundation", {"system": "piers"}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"


def test_foundation_prices_have_source_or_are_marked_own_estimate():
    for system, rows in load_pricing()["foundation_types"].items():
        if system.startswith("_"):
            continue
        for key, e in rows.items():
            assert e["is_example"] is True, (system, key)
            if e["status"] == "web_estimate":
                lo, hi = e["range_incl_vat"]
                assert "https://" in e["source"] and e["note"]
                full = e["price"] + (rows["pier_shaft"]["price"] * 0.5 if key == "pier" else 0)
                assert lo <= full * 1.255 <= hi, (system, key)
            else:
                assert e["status"] == "own_estimate" and e["source"] is None

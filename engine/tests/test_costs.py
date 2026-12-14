import pytest

from logengine.costs import MissingPriceError, bar_prices, calculate_costs, load_pricing
from logengine.optimize import optimize_cutting
from test_optimize_fixtures import LIB, building_logs, mk_log

PRICING = load_pricing("vaara")
LOGS = building_logs()
PLAN = optimize_cutting(LOGS, LIB, time_limit_s=1.0)
EXTRAS = {"roof": 60.0, "floor": 48.0, "foundation": 48.0, "labour": 120, "transport": 350,
          "accessories": 1500, "packaging": 300}


def test_pricing_file_flags():
    assert PRICING["_warning"] == "ESIMERKKIHINNAT – ei Vaaran hinnasto"
    assert PRICING["is_example"] is True
    assert PRICING["vat_pct"] == 25.5

    def walk(d):
        for k, v in d.items():
            if isinstance(v, dict):
                if "price" in v:
                    # Ainoa poikkeus: julkaistu vähittäishinta lähteineen (Puumesta 2026-12-13, D-019)
                    assert v["is_example"] is True or (v.get("status") == "retail_published" and v.get("source")), k
                else:
                    walk(v)
    walk({k: v for k, v in PRICING.items() if isinstance(v, dict)})


def test_totals_arithmetic():
    c = calculate_costs(LOGS, PLAN, PRICING, openings_count={"window": 4, "door": 1}, extras=EXTRAS, library=LIB)
    assert c.internal_total_eur == pytest.approx(sum(l.total_eur for l in c.internal_lines))
    direct = sum(l.total_eur for l in c.internal_lines if l.category != "overhead")
    oh = [l for l in c.internal_lines if l.category == "overhead"][0]
    assert oh.total_eur == pytest.approx(direct * 0.08)
    assert c.customer_total_excl_vat_eur == pytest.approx(c.internal_total_eur * 1.18)
    assert c.customer_total_incl_vat_eur == pytest.approx(c.customer_total_excl_vat_eur * 1.255)
    for l in c.internal_lines:
        assert l.total_eur == pytest.approx(l.quantity * l.unit_price_eur)
    cats = {l.category for l in c.internal_lines}
    assert {"raw_material", "planing", "cross_cutting", "cnc", "windows_doors", "roof", "labour", "transport"} <= cats
    assert c.internal_total_eur < c.customer_total_excl_vat_eur   # sisäinen ≠ asiakashinta


def test_raw_material_quantity_matches_plan():
    c = calculate_costs(LOGS, PLAN, PRICING, library=LIB)
    q = sum(l.quantity for l in c.internal_lines if l.category == "raw_material")
    assert q == pytest.approx(PLAN.purchased_volume_m3)
    assert sum(l.quantity for l in c.internal_lines if l.category == "cross_cutting") == len(LOGS)


def test_missing_quantities_skipped():
    c = calculate_costs(LOGS, PLAN, PRICING, library=LIB)
    cats = {l.category for l in c.internal_lines}
    assert "roof" not in cats and "windows_doors" not in cats


def test_example_flags_propagate():
    c = calculate_costs(LOGS, PLAN, PRICING, extras=EXTRAS, library=LIB)
    assert c.contains_example_prices and all(l.is_example_price for l in c.internal_lines)
    # vahvistettu hinta ylikirjoituksella -> vain se rivi ei esimerkki
    ex = dict(EXTRAS, roof={"quantity": 60, "unit_price_eur": 100, "is_example_price": False})
    c2 = calculate_costs(LOGS, PLAN, PRICING, extras=ex, library=LIB)
    roof = [l for l in c2.internal_lines if l.category == "roof"][0]
    assert roof.is_example_price is False and roof.unit_price_eur == 100
    assert c2.contains_example_prices
    # kaikki hinnat vahvistettuja -> lippu False
    import copy
    pr = copy.deepcopy(PRICING)
    pr["is_example"] = False

    def unflag(d):
        for v in d.values():
            if isinstance(v, dict):
                if "is_example" in v:
                    v["is_example"] = False
                unflag(v)
    unflag(pr)
    assert calculate_costs(LOGS, PLAN, pr, library=LIB).contains_example_prices is False


def test_missing_price_raises():
    with pytest.raises(MissingPriceError):
        calculate_costs(LOGS, PLAN, {"raw_material": {}}, library=LIB)


def test_empty_plan_and_deterministic():
    c = calculate_costs([], optimize_cutting([], LIB), PRICING, library=LIB)
    assert c.internal_total_eur == 0 and c.customer_total_incl_vat_eur == 0
    a = calculate_costs(LOGS, PLAN, PRICING, extras=EXTRAS, library=LIB).model_dump_json()
    assert a == calculate_costs(LOGS, PLAN, PRICING, extras=EXTRAS, library=LIB).model_dump_json()


def test_bar_prices():
    bp = bar_prices(PRICING, LIB)
    assert bp["vaara-raw-210x288"] == pytest.approx(374.66 * 0.210 * 0.288 * 12.2)

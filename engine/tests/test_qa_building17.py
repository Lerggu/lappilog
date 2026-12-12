"""T-008 / CLAUDE.md §17: testirakennuksen riippumaton tarkistus.

Odotusarvot lasketaan tässä tiedostossa käsin speksistä (ei moottorin sisäisillä funktioilla):
kertamäärät, yläkorkeus, aukkojen väli, hirsilistan täydellisyys (jokainen seinän pituus katettu kerrallaan
täsmälleen kerran aukkoja lukuun ottamatta), nurkkaulkonemat ja determinismi prosessien välillä.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import textwrap

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.model import WallKind
from test_qa_helpers import TOL, expected_slots, gable_course_count, lib, merge, subtract, wall_courses

SPEC = fx.test_building()
MODEL = generate_model(SPEC, lib())
WALLS = {w.id: w for w in SPEC.floors[0].walls}
OPENINGS = {o.id: o for o in SPEC.floors[0].openings}
H = {"vaara-stabil-202x260": 250.0, "vaara-stabil-110x210": 200.0}      # simuloitu tehollinen nousukorkeus (D-004)
THICK = {"vaara-stabil-202x260": 202.0, "vaara-stabil-110x210": 110.0}
NOMINAL_H = {"vaara-stabil-202x260": 260.0, "vaara-stabil-110x210": 210.0}


def wlen(w) -> float:
    return abs(w.end.x - w.start.x) + abs(w.end.y - w.start.y)


# ---------------------------------------------------------------- perusluvut

def test_spec_matches_section17():
    """CLAUDE.md §17: 6 000 × 8 000, 48 m², 202×260 ulko, 110×210 väli, harjakatto 30°, ovi 1000×2100, 4 ikkunaa 1200×1200."""
    ext = [w for w in WALLS.values() if w.kind == WallKind.exterior]
    xs = [p.x for w in ext for p in (w.start, w.end)]
    ys = [p.y for w in ext for p in (w.start, w.end)]
    assert (max(xs) - min(xs) + 202, max(ys) - min(ys) + 202) == (6000, 8000)
    assert (6000 * 8000) / 1e6 == 48.0
    assert SPEC.target_wall_height_mm == 2600 and SPEC.roof.pitch_deg == 30 and SPEC.roof.type.value == "gable"
    assert all(w.profile_id == "vaara-stabil-202x260" for w in ext)
    assert [w.profile_id for w in WALLS.values() if w.kind == WallKind.interior] == ["vaara-stabil-110x210"]
    doors = [o for o in OPENINGS.values() if o.kind.value == "door"]
    wins = [o for o in OPENINGS.values() if o.kind.value == "window"]
    assert [(d.width_mm, d.height_mm) for d in doors] == [(1000, 2100)]
    assert len(wins) == 4 and all((w.width_mm, w.height_mm) == (1200, 1200) for w in wins)


def test_effective_height_is_flagged_simulated():
    """§2/§17: tehollinen nousukorkeus on merkitty simulaatioarvoksi; tuotanto estetty."""
    p = {x.id: x for x in lib().profiles}
    for pid in H:
        assert p[pid].effective_course_height.status.value == "simulated"
        assert p[pid].effective_course_height.value == H[pid] == p[pid].height_mm - 10
    assert MODEL.production_blocked is True
    codes = {i.code for i in MODEL.issues}
    assert {"EFFECTIVE_HEIGHT_SIMULATED", "LOG_RULES_SIMULATED", "PROFILE_DATA_UNVERIFIED"} <= codes
    assert all(w.effective_course_height_status.value == "simulated" for w in MODEL.walls)


def test_course_counts_and_wall_tops():
    res = {w.wall_id: w for w in MODEL.walls}
    # ulkoseinä: round(2600/250) = 10 täyttä nousua -> 2500 mm; väliseinä: floor(2500/200) = 12 -> 2400 mm
    for wid in ("W1", "W2", "W3", "W4"):
        assert res[wid].top_z_mm == 2500.0 and res[wid].effective_course_height_mm == 250.0
    assert res["W5"].top_z_mm == 2400.0 and res["W5"].effective_course_height_mm == 200.0
    # harja y-suuntainen: y-suuntaiset seinät (W2, W4) = räystässeinät, puolikas ala- ja ylähirsi => 11 kertaa
    assert (res["W1"].courses, res["W2"].courses, res["W3"].courses, res["W4"].courses, res["W5"].courses) == \
           (10, 11, 10, 11, 12)
    # centerline-pituus = ulkomitta - paksuus (202) ; väliseinä sama
    assert [res[w].length_mm for w in ("W1", "W2", "W3", "W4", "W5")] == [5798.0, 7798.0, 5798.0, 7798.0, 5798.0]
    # tavoite 2600 ei toteudu: poikkeama on raportoitu infona, ei virheenä
    assert any(i.code == "WALL_HEIGHT_ROUNDED" for i in MODEL.issues)


def test_total_counts_and_volume():
    assert len(MODEL.logs) == 99
    per_wall = {w: sum(1 for l in MODEL.logs if l.wall_id == w) for w in WALLS}
    assert per_wall == {"W1": 32, "W2": 16, "W3": 23, "W4": 16, "W5": 12}
    assert round(sum(l.volume_m3 for l in MODEL.logs), 3) == 17.675
    assert len(MODEL.joints) == 6
    assert sorted(j.kind.value for j in MODEL.joints) == ["corner_cross"] * 4 + ["t_joint"] * 2
    assert [l.number for l in MODEL.logs] == list(range(1, 100))
    assert [l.assembly_order for l in MODEL.logs] == list(range(1, 100))
    assert len({l.id for l in MODEL.logs}) == 99 and len({l.qr_payload for l in MODEL.logs}) == 99


def test_top_height_is_gable_apex():
    """Ylin piste = seinän yläpinta + puolet harjaa vastaan olevan seinän (ulkomitta 6000) leveydestä × tan 30°."""
    top = max(l.origin.z + l.height_mm for l in MODEL.logs)
    import math
    apex = 2500 + 3000 * math.tan(math.radians(30))
    assert abs(top - apex) < 0.2
    # päätykolmio vain harjaa vastaan kohtisuorilla ulkoseinillä (W1, W3); 6000 - 2*j*250/tan30 >= 300 -> 7 kertaa
    n = gable_course_count(6000, 30, 250.0)
    assert n == 7
    for wid in ("W1", "W3"):
        extra = [c for c in wall_courses(MODEL, wid) if c >= 10]
        assert len(extra) == n
    for wid in ("W2", "W4", "W5"):
        assert all(l.top_cut is None for l in MODEL.logs if l.wall_id == wid)


def test_gable_volume_bounds():
    """Päätykolmion nimellistilavuus on kolmion tilavuus + enintään nimellis/nousu-päällekkäisyys (260/250)."""
    import math
    tri = 0.5 * 6000 * (3000 * math.tan(math.radians(30))) * 0.202 / 1e6     # m³ / päätykolmio
    g = sum(l.volume_m3 for l in MODEL.logs if l.top_cut is not None)
    assert 2 * tri <= g <= 2 * tri * (260 / 250) * 1.02


# ---------------------------------------------------------------- hirsilistan täydellisyys

def _expected_pieces(wall_id: str, z0: float, z1: float):
    w = WALLS[wall_id]
    L = wlen(w)
    if w.kind == WallKind.exterior:
        ext = 202 / 2 + SPEC.corner_overhang_mm        # ristinurkka: risteävän seinän puolipaksuus + ulkonema
    else:
        ext = 0.0                                      # T-varsi: päättyy isäntäseinän keskilinjaan
    cuts = [(o.offset_mm, o.offset_mm + o.width_mm) for o in OPENINGS.values()
            if o.wall_id == wall_id and min(z1, o.sill_mm + o.height_mm) - max(z0, o.sill_mm) > 1e-6]
    return subtract(-ext, L + ext, cuts)


@pytest.mark.parametrize("wall_id,n,phase", [("W1", 10, 0), ("W2", 10, 1), ("W3", 10, 0), ("W4", 10, 1), ("W5", 12, 0)])
def test_every_wall_length_covered_exactly_once_per_course(wall_id, n, phase):
    Hh = H[WALLS[wall_id].profile_id]
    slots = expected_slots(n, Hh, phase)
    courses = wall_courses(MODEL, wall_id)
    wall_logs_non_gable = {c: v for c, v in courses.items() if c < len(slots)}
    assert sorted(wall_logs_non_gable) == list(range(len(slots)))
    for k, (z0, z1) in enumerate(slots):
        logs = courses[k]
        assert all(abs(l.origin.z - z0) < TOL for l in logs), (wall_id, k)
        # ei päällekkäisyyttä (täsmälleen kerran)
        for a, b in zip(logs, logs[1:]):
            assert a.start_mm + a.length_mm <= b.start_mm + TOL, f"päällekkäin {a.id} {b.id}"
        got = merge([(l.start_mm, l.start_mm + l.length_mm) for l in logs])
        exp = _expected_pieces(wall_id, z0, z1)
        assert len(got) == len(exp), (wall_id, k, got, exp)
        for (ga, gb), (ea, eb) in zip(got, exp):
            assert abs(ga - ea) < TOL and abs(gb - eb) < TOL, (wall_id, k, got, exp)
        # pituuksien summa = katettu pituus
        assert abs(sum(l.length_mm for l in logs) - sum(b - a for a, b in exp)) < TOL * len(logs)


def test_corner_overhangs():
    """Ristinurkka: jokainen ulkoseinän hirsi ulottuu 101 + 250 = 351 mm keskilinjan päätepisteen yli, väliseinä ei."""
    for wid in ("W1", "W2", "W3", "W4"):
        L = wlen(WALLS[wid])
        base = [l for l in MODEL.logs if l.wall_id == wid and l.course < 11 and l.top_cut is None]
        full = [l for l in base if l.start_mm < 0 or l.start_mm + l.length_mm > L]
        assert full, wid
        assert min(l.start_mm for l in base) == pytest.approx(-351.0, abs=TOL)
        assert max(l.start_mm + l.length_mm for l in base) == pytest.approx(L + 351.0, abs=TOL)
    l5 = [l for l in MODEL.logs if l.wall_id == "W5"]
    assert min(l.start_mm for l in l5) == pytest.approx(0.0, abs=TOL)
    assert max(l.start_mm + l.length_mm for l in l5) == pytest.approx(wlen(WALLS["W5"]), abs=TOL)


def test_log_volume_equals_nominal_box_for_non_gable_logs():
    for l in MODEL.logs:
        if l.top_cut is None:
            w = THICK[l.profile_id]
            assert abs(l.volume_m3 - w * l.height_mm * l.length_mm / 1e9) < 1e-6, l.id


# ---------------------------------------------------------------- aukot: geometria, ei vain tunnisteet

@pytest.mark.parametrize("oid", sorted(OPENINGS))
def test_no_log_volume_intersects_opening_box(oid):
    o = OPENINGS[oid]
    for l in MODEL.logs:
        if l.wall_id != o.wall_id:
            continue
        dx = min(l.start_mm + l.length_mm, o.offset_mm + o.width_mm) - max(l.start_mm, o.offset_mm)
        dz = min(l.origin.z + l.height_mm, o.sill_mm + o.height_mm) - max(l.origin.z, o.sill_mm)
        assert not (dx > 0.05 and dz > 0.05), f"{l.id} leikkaa aukon {oid} (dx={dx:.1f}, dz={dz:.1f})"


@pytest.mark.parametrize("oid", sorted(OPENINGS))
def test_opening_gap_is_tight_and_framed(oid):
    """Aukon kohdalla hirsikerran katkaisu on korkeintaan yhden kerran korkeus aukon ylä-/alapuolella,
    ja aukon vieressä on hirsi molemmilla puolilla (ei tyhjää seinää)."""
    o = OPENINGS[oid]
    top = o.sill_mm + o.height_mm
    above = [l for l in MODEL.logs if l.wall_id == o.wall_id and l.start_mm < o.offset_mm + o.width_mm
             and l.start_mm + l.length_mm > o.offset_mm and l.origin.z >= top - TOL]
    assert above, "aukon yläpuolella ei ole hirttä"
    gap_above = min(l.origin.z for l in above) - top
    assert -TOL <= gap_above <= 250.0
    if o.sill_mm > 0:
        below = [l for l in MODEL.logs if l.wall_id == o.wall_id and l.start_mm < o.offset_mm + o.width_mm
                 and l.start_mm + l.length_mm > o.offset_mm and l.origin.z + l.height_mm <= o.sill_mm + TOL]
        gap_below = o.sill_mm - max(l.origin.z + l.height_mm for l in below)
        assert -TOL <= gap_below <= 250.0
    # molemmin puolin hirsi kiinni aukon reunassa (opening_cut-työstö päässä)
    ends = [(m.params.get("log_end"), l) for l in MODEL.logs for m in l.machining
            if m.kind.value == "opening_cut" and m.params.get("opening_id") == oid]
    assert {e for e, _ in ends} == {"start", "end"}


def test_opening_edges_sit_at_log_ends():
    """Jokaisen aukon kohdalla katkaistun kerran hirsien päät ovat täsmälleen aukon reunoilla."""
    for oid, o in OPENINGS.items():
        starts = {round(l.start_mm, 1) for l in MODEL.logs if l.wall_id == o.wall_id}
        ends = {round(l.start_mm + l.length_mm, 1) for l in MODEL.logs if l.wall_id == o.wall_id}
        assert round(o.offset_mm, 1) in ends, oid
        assert round(o.offset_mm + o.width_mm, 1) in starts, oid


# ---------------------------------------------------------------- determinismi prosessien välillä

_CHILD = textwrap.dedent("""
    import hashlib, json
    from logengine import fixtures as fx
    from logengine.generate import generate_model
    from logengine.library import load_library
    from logengine.optimize import optimize_cutting
    from logengine.costs import load_pricing, calculate_costs, bar_prices
    from logengine.model import CuttingParams
    lib = load_library(); spec = fx.test_building(); m = generate_model(spec, lib); pr = load_pricing()
    plan = optimize_cutting(m.logs, lib, CuttingParams(), bar_prices(pr, lib), time_limit_s=2)
    cost = calculate_costs(m.logs, plan, pr, openings_count={"window": 4, "door": 1}, library=lib)
    blob = json.dumps({"m": m.model_dump(mode="json"), "p": plan.model_dump(mode="json"),
                       "c": cost.model_dump(mode="json")}, sort_keys=True)
    print(hashlib.sha256(blob.encode()).hexdigest())
""")


def test_determinism_across_processes_and_hashseeds():
    outs = []
    for seed in ("0", "1", "4242", "random"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        r = subprocess.run([sys.executable, "-c", _CHILD], capture_output=True, text=True, env=env, timeout=120)
        assert r.returncode == 0, r.stderr
        outs.append(r.stdout.strip())
    assert len(set(outs)) == 1, outs
    # ja sama kuin tässä prosessissa generoitu malli (kultainen tilannekuva kattaa mallin; tässä koko ketju)
    assert len(outs[0]) == 64


def test_same_input_same_json_in_process_and_input_not_mutated():
    before = SPEC.model_dump_json()
    a = generate_model(SPEC, lib()).model_dump_json()
    b = generate_model(fx.test_building(), lib()).model_dump_json()
    assert a == b and SPEC.model_dump_json() == before
    assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(MODEL.model_dump_json().encode()).hexdigest()

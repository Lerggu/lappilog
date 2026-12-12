"""T-008: ominaisuustestit (deterministinen parametrisointi, ei hypothesis-riippuvuutta).

Suorakaiteen koot × kattokaltevuudet × harjasuunnat × nurkkatyypit: hirsilista on täydellinen ja eheä,
aukkojen laatikot ovat tyhjiä hirsistä, jatkokset ovat sääntöjen mukaisia, numerointi on yhtenäinen.
Mittamuutokset (update_building_dimensions) ja niiden rajatapaukset.
"""
from __future__ import annotations

import itertools
import math

import pytest

from logengine.generate import generate_model
from logengine.model import BuildingSpec, Opening, OpeningKind, Severity
from logengine.ops import ToolError, apply_tool
from test_qa_helpers import TOL, build, expected_slots, gable_course_count, lib, merge, subtract, wall_courses

SIZES = [(3000, 3000), (4500, 7200), (6000, 8000), (9000, 4000), (12000, 11000), (15000, 6000)]
PITCHES = [5, 18, 30, 45, 59]
CORNERS = ["cross", "short", "miter", "dovetail", "city"]   # D-007: myös lohenpyrstö- ja citynurkka
EXT_T = 202.0
H = 250.0


def ext_start(corner: str) -> float:
    """Hirren ulkonema keskilinjan päästä: ristinurkka 101 + 250; tasanurkat (lyhyt/jiiri/lohenpyrstö/city): hirsi päättyy risteävän seinän ulkopintaan
    (= keskilinja + puolipaksuus 101)."""
    return 101.0 + (250.0 if corner == "cross" else 0.0)


@pytest.mark.parametrize("w,d", SIZES)
@pytest.mark.parametrize("pitch", PITCHES)
@pytest.mark.parametrize("ridge", ["x", "y"])
def test_rectangle_property_sweep(w, d, pitch, ridge):
    spec = build(w, d, pitch=pitch, ridge=ridge)
    m = generate_model(spec, lib())
    assert not [i for i in m.issues if i.severity == Severity.error]
    assert m.production_blocked is True                                  # simuloidut säännöt => aina estetty
    ids = [l.id for l in m.logs]
    assert len(ids) == len(set(ids)) and [l.number for l in m.logs] == list(range(1, len(ids) + 1))
    walls = {x.id: x for x in spec.floors[0].walls}
    assert sorted(j.kind.value for j in m.joints if j.kind.value != "splice") == ["corner_cross"] * 4

    # seinän yläpinta = lähin kokonaisluku × 250; kerrat täydellisiä
    n = max(1, int(math.floor(2600 / H + 0.5)))
    assert n == 10
    for wr in m.walls:
        assert wr.top_z_mm == n * H
    # jokainen seinäkerta peittää [-351, L+351] täsmälleen kerran
    for wid, wall in walls.items():
        L = abs(wall.end.x - wall.start.x) + abs(wall.end.y - wall.start.y)
        axis = "x" if abs(wall.end.x - wall.start.x) > 1 else "y"
        phase = 1 if axis == ridge else 0
        slots = expected_slots(n, H, phase)
        courses = wall_courses(m, wid)
        for k, (z0, z1) in enumerate(slots):
            logs = courses[k]
            assert all(abs(l.origin.z - z0) < TOL for l in logs)
            got = merge([(l.start_mm, l.start_mm + l.length_mm) for l in logs])
            assert len(got) == 1
            assert abs(got[0][0] + 351.0) < TOL and abs(got[0][1] - (L + 351.0)) < TOL
            for a, b in zip(logs, logs[1:]):
                assert abs((a.start_mm + a.length_mm) - b.start_mm) < TOL      # ei rakoa, ei päällekkäisyyttä
        # päätykolmio vain harjaa vastaan kohtisuorilla seinillä; kertoja oikea määrä
        gable = [c for c in courses if c >= len(slots)]
        if axis != ridge:
            assert len(gable) == gable_course_count(L + EXT_T, pitch, H), (wid, len(gable))
        else:
            assert gable == []
    # yläpiste = seinän yläpinta + puolikas päätyseinän ulkomitta × tan(kaltevuus) (±1 mm)
    gw = (w if ridge == "y" else d)
    top = max(l.origin.z + l.height_mm for l in m.logs)
    assert abs(top - (n * H + gw / 2 * math.tan(math.radians(pitch)))) < 1.0 or \
        top < n * H + gw / 2 * math.tan(math.radians(pitch))     # katkaistu pienimmän hirren (300 mm) takia
    # kaikki tilavuudet positiivisia, ei ylitä laatikkoa
    for l in m.logs:
        assert 0 < l.volume_m3 <= 202.0 * l.height_mm * l.length_mm / 1e9 + 1e-6


@pytest.mark.parametrize("corner", CORNERS)
@pytest.mark.parametrize("w,d", [(4000, 4000), (7000, 9000)])
def test_corner_types_property(corner, w, d):
    spec = build(w, d, corner=corner)
    m = generate_model(spec, lib())
    assert not [i for i in m.issues if i.severity == Severity.error]
    kinds = {j.kind.value for j in m.joints}
    assert kinds == {f"corner_{corner}"}
    for wall in spec.floors[0].walls:
        L = abs(wall.end.x - wall.start.x) + abs(wall.end.y - wall.start.y)
        base = [l for l in m.logs if l.wall_id == wall.id and l.top_cut is None]
        lo = min(l.start_mm for l in base)
        hi = max(l.start_mm + l.length_mm for l in base)
        assert lo == pytest.approx(-ext_start(corner), abs=TOL)
        assert hi == pytest.approx(L + ext_start(corner), abs=TOL)


def _openings_for(spec: BuildingSpec, seed: int) -> list[Opening]:
    """Deterministiset aukot: yksi ikkuna jokaisen seinän keskelle ja ovi etelään (jos mahtuu)."""
    out = []
    for i, w in enumerate(spec.floors[0].walls):
        L = abs(w.end.x - w.start.x) + abs(w.end.y - w.start.y)
        if L < 2400:
            continue
        off = round(((L - 1200) * (0.3 + 0.1 * ((seed + i) % 5))) / 100) * 100
        out.append(Opening(id=f"O{i + 1}", wall_id=w.id, kind=OpeningKind.window, offset_mm=max(off, 600),
                           width_mm=1200, height_mm=1200, sill_mm=900))
    return out


@pytest.mark.parametrize("w,d", [(5000, 5000), (6000, 8000), (9000, 7000), (14000, 12000)])
@pytest.mark.parametrize("seed", range(5))
def test_openings_property_no_intersection_and_complete_coverage(w, d, seed):
    spec = build(w, d)
    ops = _openings_for(spec, seed)
    spec.floors[0].openings = ops
    m = generate_model(spec, lib())
    errs = [i for i in m.issues if i.severity == Severity.error]
    assert not errs, errs
    for o in ops:
        for l in m.logs:
            if l.wall_id != o.wall_id:
                continue
            dx = min(l.start_mm + l.length_mm, o.offset_mm + o.width_mm) - max(l.start_mm, o.offset_mm)
            dz = min(l.origin.z + l.height_mm, o.sill_mm + o.height_mm) - max(l.origin.z, o.sill_mm)
            assert not (dx > 0.05 and dz > 0.05), (l.id, o.id)
    # täydellisyys: aukon ulkopuolinen osa jokaisesta kerrasta on katettu
    wall_by = {x.id: x for x in spec.floors[0].walls}
    for wid, wall in wall_by.items():
        L = abs(wall.end.x - wall.start.x) + abs(wall.end.y - wall.start.y)
        axis = "x" if abs(wall.end.x - wall.start.x) > 1 else "y"
        slots = expected_slots(10, H, 1 if axis == "y" else 0)
        courses = wall_courses(m, wid)
        for k, (z0, z1) in enumerate(slots):
            cuts = [(o.offset_mm, o.offset_mm + o.width_mm) for o in ops if o.wall_id == wid
                    and min(z1, o.sill_mm + o.height_mm) - max(z0, o.sill_mm) > 1e-6]
            exp = subtract(-351.0, L + 351.0, cuts)
            got = merge([(l.start_mm, l.start_mm + l.length_mm) for l in courses[k]])
            assert len(got) == len(exp) and all(abs(a - c) < TOL and abs(b - e) < TOL
                                                for (a, b), (c, e) in zip(got, exp)), (wid, k, got, exp)


# ---------------------------------------------------------------- jatkokset (R-09)

@pytest.mark.parametrize("w", [12500, 14000, 20000, 26000, 29999])
def test_splices_respect_usable_length_and_stagger(w):
    spec = build(w, 4000)
    m = generate_model(spec, lib())
    assert not [i for i in m.issues if i.severity == Severity.error]
    usable = 12200 - 40
    sp = [j for j in m.joints if j.kind.value == "splice"]
    assert sp, "pitkällä seinällä pitää olla jatkoksia"
    for l in m.logs:
        assert l.length_mm <= usable + 0.05, l.id
        assert l.length_mm >= 300 - 0.05 or l.top_cut is not None, l.id
    # vierekkäisten kertojen jatkoskohdat vähintään 1000 mm päässä toisistaan
    pos: dict[tuple[str, int], list[float]] = {}
    for l in m.logs:
        if l.wall_id == "W1" and l.top_cut is None:
            pos.setdefault(("W1", l.course), []).append(l.start_mm)
    courses = sorted(c for _, c in pos)
    for c in courses[:-1]:
        a = [s for s in pos[("W1", c)][1:]]
        b = [s for s in pos[("W1", c + 1)][1:]] if ("W1", c + 1) in pos else []
        for x in a:
            for y in b:
                assert abs(x - y) >= 1000 - 0.2, (c, x, y)
    # jatkos-liitokset viittaavat olemassa oleviin hirsiin
    jids = {j.id for j in sp}
    used = {jid for l in m.logs for jid in l.joint_ids if "-SP" in jid}
    assert used == jids


# ---------------------------------------------------------------- mittamuutokset

DIMS = [(6000, 8000), (6500, 8000), (6000, 9000), (8000, 10000), (7000, 8000), (6000, 7000), (5200, 8000),
        (4500, 6000), (10000, 12000)]


def _generated(spec):
    return generate_model(spec, lib())


@pytest.mark.parametrize("w,d", DIMS)
def test_update_dimensions_returns_to_exact_geometry_when_restored(w, d):
    from logengine import fixtures as fx
    s0 = fx.test_building()
    # BUG-001: oletus hylkää aukkoja rikkovan mittamuutoksen; relocate siirtää aukot kelvollisiksi
    s1 = apply_tool(s0, "update_building_dimensions", {"width_mm": w, "depth_mm": d, "opening_policy": "relocate"},
                    library=lib()).spec
    assert {o.id for o in s1.floors[0].openings} == {o.id for o in s0.floors[0].openings}
    ext = [x for x in s1.floors[0].walls if x.kind.value == "exterior"]
    xs = [p.x for x in ext for p in (x.start, x.end)]
    ys = [p.y for x in ext for p in (x.start, x.end)]
    assert (max(xs) - min(xs) + 202, max(ys) - min(ys) + 202) == (w, d)
    m = _generated(s1)
    # jokaisen kelvollisen aukon kohdalla ei hirttä; muuten error-issue
    errs = {i.entity_id for i in m.issues if i.severity == Severity.error}
    for o in s1.floors[0].openings:
        if o.id in errs:
            continue
        for l in m.logs:
            if l.wall_id == o.wall_id:
                dx = min(l.start_mm + l.length_mm, o.offset_mm + o.width_mm) - max(l.start_mm, o.offset_mm)
                dz = min(l.origin.z + l.height_mm, o.sill_mm + o.height_mm) - max(l.origin.z, o.sill_mm)
                assert not (dx > 0.05 and dz > 0.05)
    # väliseinä pysyy rakennuksen sisällä
    w5 = next(x for x in s1.floors[0].walls if x.id == "W5")
    assert min(xs) < min(w5.start.x, w5.end.x) + 1 and max(w5.start.x, w5.end.x) <= max(xs) + 1


SHRINKS = [(3000, 8000), (2400, 8000), (2200, 8000), (4000, 5000), (6000, 3000), (2000, 2000)]


@pytest.mark.parametrize("policy", ["reject", "relocate", "remove"])
@pytest.mark.parametrize("w,d", SHRINKS)
def test_shrink_must_not_silently_invalidate_openings(w, d, policy):
    """Odotus: työkalu joko hylkää muutoksen (ToolError) tai tuottaa spekin ilman error-tason issueita."""
    from logengine import fixtures as fx
    try:
        s1 = apply_tool(fx.test_building(), "update_building_dimensions",
                        {"width_mm": w, "depth_mm": d, "opening_policy": policy}, library=lib()).spec
    except ToolError:
        return
    m = _generated(s1)
    assert not [i for i in m.issues if i.severity == Severity.error], [(i.code, i.entity_id) for i in m.issues
                                                                      if i.severity == Severity.error]


def test_shrink_outcome_is_rejected_with_offending_openings_or_reported():
    """BUG-001 korjattu: oletuksena hylkäys (aukot luetellaan); remove-politiikalla poistot kerrotaan yhteenvedossa."""
    from logengine import fixtures as fx
    with pytest.raises(ToolError) as e:
        apply_tool(fx.test_building(), "update_building_dimensions", {"width_mm": 3000}, library=lib())
    assert e.value.code == "VALIDATION_ERROR"
    assert {d["opening_id"] for d in e.value.details} == {"D1", "O3"}
    assert all(d["code"] == "OPENING_AT_JOINT" for d in e.value.details)
    out = apply_tool(fx.test_building(), "update_building_dimensions", {"width_mm": 3000, "opening_policy": "remove"},
                     library=lib())
    assert "rajattu" in out.summary and "D1 poistettiin" in out.summary and "O3 poistettiin" in out.summary
    m = _generated(out.spec)
    assert m.production_blocked
    assert not [i for i in m.issues if i.severity == Severity.error]


def test_dimension_change_is_deterministic_and_idempotent():
    from logengine import fixtures as fx
    args = {"width_mm": 7000, "depth_mm": 9000, "opening_policy": "relocate"}
    a = apply_tool(fx.test_building(), "update_building_dimensions", args, library=lib()).spec
    b = apply_tool(fx.test_building(), "update_building_dimensions", args, library=lib()).spec
    assert a.model_dump_json() == b.model_dump_json()
    again = apply_tool(a, "update_building_dimensions", {"width_mm": 7000, "depth_mm": 9000}, library=lib())
    assert again.changed_paths == []


def test_dimension_roundtrip_grow_then_shrink_back_keeps_exterior():
    from logengine import fixtures as fx
    s0 = fx.test_building()
    s1 = apply_tool(s0, "update_building_dimensions", {"width_mm": 9000, "depth_mm": 11000}, library=lib()).spec
    s2 = apply_tool(s1, "update_building_dimensions", {"width_mm": 6000, "depth_mm": 8000}, library=lib()).spec
    assert [w.model_dump() for w in s2.floors[0].walls] == [w.model_dump() for w in s0.floors[0].walls]


@pytest.mark.parametrize("h", [2000, 2300, 2600, 2750, 3000, 4000])
def test_wall_height_always_integer_courses(h):
    spec = build(6000, 8000, height=h)
    m = generate_model(spec, lib())
    n = max(1, int(math.floor(h / 250.0 + 0.5)))
    assert all(w.top_z_mm == n * 250.0 for w in m.walls)
    assert abs(n * 250 - h) <= 125

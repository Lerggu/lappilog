"""T-002: hirret – aukot, kappaleiden summat, nurkkaulkonemat, T-liitokset, päätykolmiot, jatkokset."""
from collections import defaultdict

from logengine.model import Opening, OpeningKind
from test_generate_helpers import EXT, codes, model_of, rect_spec, wall_logs
from logengine import fixtures as fx
from logengine.generate import generate_model
from test_generate_helpers import lib


def test_no_log_passes_through_opening():
    s = fx.test_building()
    m = model_of(s)
    assert s.floors[0].openings
    for o in s.floors[0].openings:
        for l in wall_logs(m, o.wall_id):
            z0, z1 = l.origin.z, l.origin.z + min(l.height_mm, 250.0)
            a, b = l.start_mm, l.start_mm + l.length_mm
            through_x = min(b, o.offset_mm + o.width_mm) - max(a, o.offset_mm) > 0.05
            through_z = min(z1, o.sill_mm + o.height_mm) - max(z0, o.sill_mm) > 0.05
            assert not (through_x and through_z), (o.id, l.id)


def test_segment_lengths_sum_to_course_extent():
    s = fx.test_building()
    m = model_of(s)
    ops = {o.id: o for o in s.floors[0].openings}
    courses = defaultdict(list)
    for l in m.logs:
        if l.top_cut is None:
            courses[(l.wall_id, l.course)].append(l)
    for (wid, c), logs in courses.items():
        full = max(l.start_mm + l.length_mm for l in logs) - min(l.start_mm for l in logs)
        cut_ids = {op.params["opening_id"] for l in logs for op in l.machining if op.kind.value == "opening_cut"}
        gaps = sum(ops[i].width_mm for i in cut_ids)
        assert abs(sum(l.length_mm for l in logs) + gaps - full) < 0.01, (wid, c)
    # W1 kerta 3: ikkuna O1 ja ovi D1 → 3 kappaletta 851 + 700 + 2749 = 4300 (+1200 +1000 = 6500)
    w1c3 = sorted((l for l in m.logs if l.wall_id == "W1" and l.course == 3), key=lambda l: l.segment)
    assert [l.length_mm for l in w1c3] == [851.0, 700.0, 2749.0]
    assert [l.id for l in w1c3] == ["F0-W1-C03-S1", "F0-W1-C03-S2", "F0-W1-C03-S3"]


def test_opening_courses_and_cuts():
    m = model_of()
    # ovi D1 (0…2100) katkaisee W1:n kerrat 0…8 (2000–2250 osuu); kerta 9 on ehjä
    d1 = sorted({l.course for l in wall_logs(m, "W1")
                 for op in l.machining if op.params.get("opening_id") == "D1"})
    assert d1 == list(range(0, 9))
    top = [l for l in wall_logs(m, "W1", gable=False) if l.course == 9]
    assert len(top) == 1 and top[0].length_mm == 6500.0


def test_cross_corner_overhang():
    m = model_of()
    # W1: keskilinja 5798 + 2 × (101 + 250) = 6500, alkaa -351
    for l in wall_logs(m, "W1", gable=False):
        if l.segment == 1:
            assert l.start_mm == -351.0
            assert l.origin.x == -250.0           # 250 mm ulkopinnan (x=0) ulkopuolella
    w2_full = [l for l in wall_logs(m, "W2", gable=False) if len(l.machining) and l.length_mm == 8500.0]
    assert w2_full
    for l in w2_full:
        notches = [op for op in l.machining if op.kind.value == "corner_notch"]
        assert [(op.position_mm, op.length_mm) for op in notches] == [(250.0, 202.0), (8048.0, 202.0)]
        assert all(op.params["corner_type"] == "cross" for op in notches)
    assert sorted(j.kind.value for j in m.joints if j.kind.value.startswith("corner")) == ["corner_cross"] * 4


def test_t_joint():
    m = model_of()
    tj = [j for j in m.joints if j.kind.value == "t_joint"]
    assert sorted(j.id for j in tj) == ["F0-JT-W2-W5", "F0-JT-W4-W5"]
    w5 = wall_logs(m, "W5")
    assert len(w5) == 12
    for l in w5:
        t = [op for op in l.machining if op.kind.value == "t_notch"]
        assert [(op.position_mm, op.length_mm) for op in t] == [(0.0, 101.0), (5697.0, 101.0)]
        assert set(l.joint_ids) == {"F0-JT-W2-W5", "F0-JT-W4-W5"}
    # isäntäseinän salvos vain kerroksissa, jotka ulottuvat väliseinän korkeudelle (0…2400)
    w2_notched = [l for l in wall_logs(m, "W2") if any(op.kind.value == "t_notch" for op in l.machining)]
    assert w2_notched and all(l.origin.z < 2400.0 for l in w2_notched)
    assert "T_JOINT_COURSE_MISMATCH" in codes(m)


def test_gable_logs_only_on_gable_walls_and_shrink():
    m = model_of()
    gable = [l for l in m.logs if l.top_cut is not None]
    assert {l.wall_id for l in gable} == {"W1", "W3"}       # harja y-suunnassa → x-suuntaiset seinät
    for wid in ("W1", "W3"):
        g = sorted(wall_logs(m, wid, gable=True), key=lambda l: l.course)
        assert len(g) == 7
        lengths = [l.length_mm for l in g]
        assert lengths == sorted(lengths, reverse=True) and lengths[0] == 6000.0
        assert all(l.origin.z >= 2500.0 for l in g)
        assert all({op.kind.value for op in l.machining} == {"gable_cut"} for l in g)
        assert g[-1].top_cut["top_length_mm"] == 0.0        # harjan kolmio
        # tilavuus pienempi kuin suorakaiteella
        assert all(l.volume_m3 < 0.202 * l.height_mm / 1000 * l.length_mm / 1000 for l in g)
    # ei päätykolmioita, jos gable_logs = False
    s = fx.test_building()
    s.roof.gable_logs = False
    assert not any(l.top_cut for l in model_of(s).logs)


def test_gable_volume_exact_trapezoid():
    m = model_of()
    l = next(l for l in m.logs if l.id == "F0-W1-C10-S1")
    tc = l.top_cut
    expected = 0.202 * (tc["bottom_length_mm"] + tc["top_length_mm"]) / 2 / 1000 * tc["cut_height_mm"] / 1000
    assert abs(l.volume_m3 - expected) < 2e-5


def test_splices_on_long_wall():
    s = rect_spec(20000, 6000, sid="long", ridge="x")
    m = generate_model(s, lib())
    raw = next(r for r in lib().raw_materials if r.id == "vaara-raw-210x288")
    usable = max(raw.standard_lengths_mm) - 40
    assert all(l.length_mm <= usable for l in m.logs)
    splices = [j for j in m.joints if j.kind.value == "splice"]
    assert splices and {j.wall_ids[0] for j in splices} == {"W1", "W3"}
    # porrastus: vierekkäisten kertojen jatkokset ≥ 1000 mm erillään
    pos = {}
    for l in wall_logs(m, "W1", gable=False):
        if l.segment == 2:
            pos[l.course] = l.start_mm
    cs = sorted(pos)
    assert len(cs) == 11          # harja x → W1 räystässeinä: puolikas ala- ja ylähirsi
    assert all(abs(pos[c] - pos[c + 1]) >= 1000.0 for c in cs[:-1])
    # kappaleiden summa = koko kerta 19798 + 2 × 351
    for c in cs:
        assert sum(l.length_mm for l in wall_logs(m, "W1") if l.course == c) == 20500.0
    l1 = next(l for l in m.logs if l.id == "F0-W1-C00-S1")
    assert "F0-W1-C00-SP1" in l1.joint_ids
    assert any(op.params.get("splice_joint_id") == "F0-W1-C00-SP1" for op in l1.machining)


def test_short_segment_warning():
    ops = [Opening(id="A", wall_id="W1", kind=OpeningKind.window, offset_mm=1000, width_mm=1000, height_mm=1000, sill_mm=900),
           Opening(id="B", wall_id="W1", kind=OpeningKind.window, offset_mm=2100, width_mm=1000, height_mm=1000, sill_mm=900)]
    m = generate_model(rect_spec(6000, 8000, openings=ops), lib())
    assert "SHORT_LOG_SEGMENT" in codes(m)
    assert m.production_blocked


def test_weight_when_density_present():
    L = lib()
    profs = [p.model_copy(update={"density_kg_m3": p.density_kg_m3.model_copy(update={"value": 450.0, "status": "simulated"})})
             for p in L.profiles]
    m = generate_model(fx.test_building(), L.model_copy(update={"profiles": profs}))
    assert "DENSITY_MISSING" not in codes(m)
    l = m.logs[0]
    assert l.weight_kg == round(l.volume_m3 * 450.0, 1)

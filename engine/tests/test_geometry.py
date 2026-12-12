"""T-002: geometria – topologia (nurkat, T-liitokset) ja kertajako tehollisesta nousukorkeudesta."""
from logengine import fixtures as fx
from logengine.geometry import analyze_topology, build_wall_geoms, compute_layouts
from logengine.geometry.courses import course_slots, nearest_count
from test_generate_helpers import lib, model_of


def _prep():
    s = fx.test_building()
    geoms, issues = build_wall_geoms(s.floors[0], lib())
    topo = analyze_topology(geoms)
    layouts, _ = compute_layouts(geoms, topo, s)
    return s, geoms, topo, layouts


def test_topology_corners_and_t_joints():
    _, geoms, topo, _ = _prep()
    assert not topo.issues
    kinds = sorted((j.kind, j.wall_ids) for j in topo.joints)
    assert kinds == [("corner", ("W1", "W2")), ("corner", ("W1", "W4")), ("corner", ("W2", "W3")),
                     ("corner", ("W3", "W4")), ("t", ("W2", "W5")), ("t", ("W4", "W5"))]
    assert topo.end("W5", "start").kind == "t_stem" and topo.end("W5", "start").other_id == "W4"
    assert topo.end("W5", "end").other_id == "W2"
    # T-isännän salvos väliseinän keskilinjan kohdalla (W2: y=4000 → s=3899)
    t = [n for n in topo.notches["W2"] if n.kind == "t_host"]
    assert len(t) == 1 and t[0].s_center == 3899.0 and t[0].width == 110.0


def test_courses_from_effective_height_not_nominal():
    _, _, _, lay = _prep()
    # 2600 / 250 = 10,4 → 10 kertaa (lähin), yläpinta 2500; nimelliskorkeudella 260 tulisi 10 × 260 = 2600
    assert lay["W1"].n_eff == 10 and lay["W1"].top_z == 2500.0
    assert lay["W2"].top_z == lay["W1"].top_z
    # väliseinä ei nouse ulkoseinää korkeammaksi: floor(2500/200) = 12 → 2400
    assert lay["W5"].n_eff == 12 and lay["W5"].top_z == 2400.0


def test_half_log_interlock():
    _, _, _, lay = _prep()
    # harjan suuntaiset (y) seinät alkavat puolikkaalla alahirrellä, x-seinät täydellä
    assert lay["W1"].phase == 0 and lay["W2"].phase == 1 and lay["W4"].phase == 1
    w2 = lay["W2"].slots
    assert w2[0].kind == "half_bottom" and w2[0].eff_height == 125.0 and w2[0].height_mm == 135.0
    assert w2[1].z_bottom == 125.0 and w2[-1].kind == "half_top" and w2[-1].z_bottom + w2[-1].eff_height == 2500.0
    w1 = lay["W1"].slots
    assert [s.z_bottom for s in w1] == [k * 250.0 for k in range(10)]


def test_nearest_count_rounding():
    assert nearest_count(2600, 250) == 10
    assert nearest_count(2625, 250) == 11   # puolikas pyöristyy ylöspäin
    assert nearest_count(100, 250) == 1
    assert len(course_slots(1, 250, 260, 1)) == 2


def test_wall_results_match_layout():
    m = model_of()
    for w in m.walls:
        logs = [l for l in m.logs if l.wall_id == w.wall_id and l.top_cut is None]
        top = max(l.origin.z for l in logs)
        assert top < w.top_z_mm
        assert len({l.course for l in logs}) == w.courses


def test_ridge_axis_x_swaps_phase():
    s = fx.test_building()
    s.roof.ridge_axis = "x"
    geoms, _ = build_wall_geoms(s.floors[0], lib())
    topo = analyze_topology(geoms)
    lay, _ = compute_layouts(geoms, topo, s)
    assert lay["W1"].phase == 1 and lay["W2"].phase == 0

"""T-002: generate_model – determinismi, hash, numerointi, issuet, virhekäytäntö."""
import json

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model, spec_hash
from logengine.model import CornerType, Opening, OpeningKind, Severity
from logengine.validate import SpecValidationError, validate_spec
from test_generate_helpers import EXT, INT, codes, lib, model_of, rect_spec


def test_deterministic_json():
    a = model_of().model_dump_json()
    b = model_of().model_dump_json()
    assert a == b


def test_spec_hash_stable_and_sensitive():
    s = fx.test_building()
    L = lib()
    h1 = spec_hash(s, L)
    assert h1 == spec_hash(fx.test_building(), L) and len(h1) == 64
    s2 = fx.test_building()
    s2.target_wall_height_mm = 2700
    assert spec_hash(s2, L) != h1
    assert spec_hash(s, L.model_copy(update={"version": "other"})) != h1
    assert model_of().spec_hash == h1


def test_ids_unique_and_numbering():
    m = model_of()
    ids = [l.id for l in m.logs]
    assert len(ids) == len(set(ids))
    assert [l.number for l in m.logs] == list(range(1, len(m.logs) + 1))
    assert all(l.assembly_order == l.number for l in m.logs)
    # asennusjärjestys: alapinnan z ei laske
    zs = [l.origin.z for l in m.logs]
    assert zs == sorted(zs)
    mids = [op.id for l in m.logs for op in l.machining]
    assert len(mids) == len(set(mids))
    jids = [j.id for j in m.joints]
    assert len(jids) == len(set(jids))
    known = set(jids)
    assert all(j in known for l in m.logs for j in l.joint_ids)


def test_log_fields():
    m = model_of()
    for l in m.logs:
        assert l.qr_payload == f"LL1|test-building-17|{l.id}|{int(l.length_mm) if l.length_mm == int(l.length_mm) else l.length_mm}|{l.profile_id}"
        assert l.length_mm > 0 and l.volume_m3 > 0
        assert l.weight_kg is None          # tiheys puuttuu kirjastosta
        assert abs(abs(l.direction.x) + abs(l.direction.y) - 1) < 1e-9
        if l.top_cut is None:
            w = 202 if l.profile_id == EXT else 110
            assert l.volume_m3 == pytest.approx(w * l.height_mm * l.length_mm / 1e9, abs=1e-6)


def test_test_building_key_numbers():
    m = model_of()
    walls = {w.wall_id: w for w in m.walls}
    assert {k: (w.courses, w.top_z_mm) for k, w in walls.items()} == {
        "W1": (10, 2500.0), "W2": (11, 2500.0), "W3": (10, 2500.0), "W4": (11, 2500.0), "W5": (12, 2400.0)}
    assert walls["W1"].effective_course_height_mm == 250.0
    assert walls["W5"].effective_course_height_mm == 200.0


def test_production_blocked_with_simulated_heights():
    m = model_of()
    assert m.production_blocked is True
    sim = [i for i in m.issues if i.code == "EFFECTIVE_HEIGHT_SIMULATED"]
    assert sorted(i.entity_id for i in sim) == [INT, EXT]
    assert all(i.severity == Severity.blocks_production for i in sim)
    assert "DENSITY_MISSING" in codes(m)


def test_verified_heights_still_blocked_by_rules_but_no_height_issue():
    L = lib()
    profs = []
    for p in L.profiles:
        ech = p.effective_course_height.model_copy(update={"status": "verified"})
        profs.append(p.model_copy(update={"effective_course_height": ech}))
    m = generate_model(fx.test_building(), L.model_copy(update={"profiles": profs}))
    assert "EFFECTIVE_HEIGHT_SIMULATED" not in codes(m)
    assert m.production_blocked  # simuloidut liitossäännöt estävät edelleen


def test_unknown_profile_error():
    s = fx.test_building()
    s.floors[0].walls[4].profile_id = "nope"
    issues = validate_spec(s, lib())
    assert any(i.code == "UNKNOWN_PROFILE" and i.entity_id == "W5" and i.severity == Severity.error for i in issues)
    m = generate_model(s, lib())
    assert m.production_blocked and not any(l.wall_id == "W5" for l in m.logs)
    assert any(l.wall_id == "W1" for l in m.logs)
    with pytest.raises(SpecValidationError):
        generate_model(s, lib(), strict=True)


def test_strict_ok_for_valid_spec():
    m = generate_model(fx.test_building(), lib(), strict=True)
    assert not any(i.severity == Severity.error for i in m.issues)


def test_opening_outside_wall():
    s = rect_spec(6000, 8000, openings=[Opening(id="X", wall_id="W1", kind=OpeningKind.window,
                                                offset_mm=5000, width_mm=1200, height_mm=1000, sill_mm=900)])
    assert "OPENING_OUTSIDE_WALL" in codes(validate_spec(s, lib()))
    m = generate_model(s, lib())
    assert m.production_blocked
    assert not any(op.kind.value == "opening_cut" for l in m.logs for op in l.machining)


def test_opening_overlap():
    ops = [Opening(id="A", wall_id="W1", kind=OpeningKind.window, offset_mm=1000, width_mm=1200, height_mm=1000, sill_mm=900),
           Opening(id="B", wall_id="W1", kind=OpeningKind.window, offset_mm=2000, width_mm=1200, height_mm=1000, sill_mm=900)]
    issues = validate_spec(rect_spec(6000, 8000, openings=ops), lib())
    assert [i.entity_id for i in issues if i.code == "OPENING_OVERLAP"] == ["B"]


def test_opening_above_top_and_unknown_wall_and_at_joint():
    ops = [Opening(id="A", wall_id="W1", kind=OpeningKind.window, offset_mm=1000, width_mm=1000, height_mm=1000, sill_mm=1800),
           Opening(id="B", wall_id="W9", kind=OpeningKind.window, offset_mm=1000, width_mm=1000, height_mm=1000, sill_mm=900),
           Opening(id="C", wall_id="W2", kind=OpeningKind.window, offset_mm=0, width_mm=1000, height_mm=1000, sill_mm=900),
           Opening(id="D", wall_id="W2", kind=OpeningKind.window, offset_mm=250, width_mm=1000, height_mm=1000, sill_mm=900)]
    issues = validate_spec(rect_spec(6000, 8000, openings=ops), lib())
    by = {i.entity_id: i.code for i in issues if i.entity_id in "ABCD"}
    assert by == {"A": "OPENING_ABOVE_WALL_TOP", "B": "OPENING_UNKNOWN_WALL", "C": "OPENING_AT_JOINT",
                  "D": "OPENING_NEAR_JOINT"}
    sev = {i.entity_id: i.severity for i in issues if i.entity_id in "ABCD"}
    assert sev["D"] == Severity.warning and sev["A"] == Severity.error


def test_fixture_window_near_t_joint_warns():
    # O4 on 46 mm päässä väliseinän W5 T-liitoksesta (testirakennuksen ominaisuus)
    m = model_of()
    assert any(i.code == "OPENING_NEAR_JOINT" and i.entity_id == "O4" for i in m.issues)


@pytest.mark.parametrize("ct,jk", [(CornerType.short, "corner_short"), (CornerType.miter, "corner_miter")])
def test_short_and_miter_corners(ct, jk):
    s = rect_spec(6000, 8000, corner_type=ct)
    m = generate_model(s, lib())
    assert sorted(j.kind.value for j in m.joints) == [jk] * 4
    assert "CORNER_RULES_PRELIMINARY" in codes(m)
    w1 = [l for l in m.logs if l.wall_id == "W1" and l.top_cut is None]
    # hirsi päättyy risteävän seinän ulkopintaan: -101 … 5899 + 101
    assert all(l.start_mm == -101.0 and l.length_mm == 6000.0 for l in w1)
    assert all(sum(op.kind.value == "corner_notch" for op in l.machining) == 2 for l in w1)
    if ct == CornerType.miter:
        assert all(op.params.get("miter_deg") == 45.0 for l in w1 for op in l.machining)


def test_invalid_wall_geometry():
    s = fx.test_building()
    from logengine.model import Point2
    s.floors[0].walls[4].end = Point2(x=5899.0, y=4500.0)   # vino väliseinä
    m = generate_model(s, lib())
    assert "WALL_NOT_AXIS_ALIGNED" in codes(m) and m.production_blocked
    assert json.loads(m.model_dump_json())  # malli silti sarjallistuu

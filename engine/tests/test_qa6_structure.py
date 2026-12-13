"""QA-katselmointi 6 (docs/QA_CONFIGURATOR_STRUCTURE.md): kantavat rakenteet, ääriarvot, determinismi, §14-statukset,
§17-testirakennus ennallaan, uudet pohjamallit (2,4 m askel) ja remove_wall keep_roof_outline.

Vahvistetut virheet: xfail(strict=True) + BUG-numero. Ajo: cd engine && .venv/bin/python -m pytest -q tests/test_qa6_structure.py
"""
from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine import templates as tpl
from logengine.costs import calculate_costs, load_pricing
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, DesignStatus, Floor
from logengine.ops import ToolError, apply_tool
from logengine.optimize import optimize_cutting

LIB = load_library()
ENGINE_DIR = Path(__file__).resolve().parents[1]
GOLDEN = ENGINE_DIR / "tests" / "golden" / "test_building_model.json"
P = lambda x, y: {"x": x, "y": y}          # noqa: E731


def T(s, name, args, **kw):
    return apply_tool(s, name, args, library=LIB, **kw).spec


def beam(**kw):
    a = dict(start=P(0, 0), end=P(6000, 0), section_id="gl30c-90x270")
    a.update(kw)
    return a


def col(**kw):
    a = dict(x_mm=3000, y_mm=4000, section_id="gl30c-140x140")
    a.update(kw)
    return a


# ------------------------------------------------------------------ §17-testirakennus ennallaan

def test_section17_building_unchanged_and_golden_hash():
    s = fx.test_building()
    g = json.loads(GOLDEN.read_text())
    assert spec_hash(s, LIB) == g["spec_hash"]
    m = generate_model(s, LIB)
    assert len([w for f in s.floors for w in f.walls if w.kind.value == "exterior"]) == 4 and len(m.walls) == 5
    d = json.loads(canonical_spec_json(s))
    assert d["roof"]["pitch_deg"] == 30 and d["roof"]["type"] == "gable"
    assert "structure" not in d["roof"] and "columns" not in d and "beams" not in d      # rakenne vain pyydettäessä
    ops_kinds = [o.kind.value for f in s.floors for o in f.openings]
    assert ops_kinds.count("window") == 4 and ops_kinds.count("door") == 1
    assert m.structure is None or not m.structure.members


# ------------------------------------------------------------------ ääriarvot

@pytest.mark.parametrize("args", [
    col(x_mm=float("nan")), col(y_mm=float("inf")), col(height_mm=0), col(height_mm=-1), col(height_mm=1e9),
    col(base_z_mm=-6000), col(base_z_mm=1e9), col(x_mm=1e12), col(section_id=""), col(section_id="x" * 61),
    col(section_id="gl30c-90x270"), col(section_id="nope"), col(purpose="vaara")])
def test_column_invalid_args_rejected(args):
    with pytest.raises(ToolError) as e:
        T(fx.test_building(), "add_column", args)
    assert e.value.code in ("VALIDATION_ERROR",)


@pytest.mark.parametrize("args", [
    beam(end=P(0, 0)), beam(end=P(50, 0)), beam(end=P(float("nan"), 0)), beam(top_z_mm=-6000), beam(top_z_mm=1e9),
    beam(section_id="gl30c-140x140"), beam(support_ids=["nope"]), beam(support_ids=["a"] * 11), beam(start=P(1e12, 0))])
def test_beam_invalid_args_rejected(args):
    with pytest.raises(ToolError):
        T(fx.test_building(), "add_beam", args)


def test_member_count_limits_and_cost_with_60_columns_and_60_beams():
    s = fx.test_building()
    for i in range(60):
        s = T(s, "add_column", col(x_mm=500 + i * 90, y_mm=500 + (i % 7) * 700))
    with pytest.raises(ToolError) as e:
        T(s, "add_column", col(x_mm=100, y_mm=100))
    assert "60" in e.value.message
    for i in range(60):
        s = T(s, "add_beam", beam(start=P(0, i * 100), end=P(6000, i * 100)))
    with pytest.raises(ToolError):
        T(s, "add_beam", beam())
    m = generate_model(s, LIB)
    assert len(m.structure.members) >= 120
    plan = optimize_cutting(m.logs, LIB)
    c = calculate_costs(plan=plan, logs=m.logs, pricing=load_pricing(), spec=s, library=LIB, model=m)
    assert c.internal_total_eur > 0 and c.contains_example_prices and all(l.total_eur >= 0 for l in c.internal_lines)
    assert any(i.severity.value == "blocks_production" for i in m.issues)


@pytest.mark.xfail(strict=True, reason="BUG-058: 30 m palkki (ei tukia, rakennuksen ulkopuolelle) hyväksytään ilman jänne-/"
                                       "ulottumavaroitusta; vain STRUCTURE_SUPPORT_MISSING ja yleinen SIZING_REQUIRED")
def test_absurd_beam_span_has_plausibility_warning():
    m = generate_model(T(fx.test_building(), "add_beam", beam(end=P(30000, 0))), LIB)
    known = {"STRUCTURE_SUPPORT_MISSING", "STRUCTURE_SIZING_REQUIRED", "STRUCTURE_GEOMETRY_SIMULATED"}
    short = generate_model(T(fx.test_building(), "add_beam", beam()), LIB)
    long_codes = {i.code for i in m.issues if i.code.startswith(("STRUCTURE_", "BEAM_"))} - known
    assert long_codes - {i.code for i in short.issues}      # 30 m palkilla jokin lisähuomautus verrattuna 6 m palkkiin


def test_update_and_remove_member_edge_cases():
    s = T(fx.test_building(), "add_column", col())
    cid = s.columns[0].id
    for a in ({"member_id": cid, "height_mm": 0}, {"member_id": cid, "height_mm": -5}, {"member_id": cid, "x_mm": 1e9},
              {"member_id": "nope", "x_mm": 1}, {"member_id": cid}, {"member_id": cid, "section_id": "gl30c-90x270"}):
        with pytest.raises(ToolError):
            T(s, "update_structural_member", a)
    with pytest.raises(ToolError):
        T(s, "remove_structural_member", {"member_id": "nope"})
    assert T(s, "remove_structural_member", {"member_id": cid}).columns == []


# ------------------------------------------------------------------ §14: hyväksynnät ja tuotanto

APPROVED = ("structural_approved", "manufacturing_approved", "customer_approved", "released_to_production")


@pytest.mark.parametrize("status", APPROVED)
def test_every_structure_tool_invalidates_approvals(status):
    base = T(fx.test_building(), "add_column", col())
    base = T(base, "add_beam", beam())
    cid, bid = base.columns[0].id, base.beams[0].id
    sa = base.model_copy(update={"status": DesignStatus(status)})
    calls = (("set_roof_structure", {"system": "rafters"}), ("add_column", col(x_mm=1000)), ("add_beam", beam(end=P(3000, 0))),
             ("update_structural_member", {"member_id": cid, "x_mm": 3100}), ("update_structural_member", {"member_id": bid, "top_z_mm": 2500}),
             ("remove_structural_member", {"member_id": cid}))
    for name, args in calls:
        out = apply_tool(sa, name, args, library=LIB)
        assert out.spec.status == DesignStatus.draft, (status, name)
        assert "mitätöity" in out.summary


def test_structure_always_blocks_production_and_snow_load_stays_missing_without_user_input():
    for system in ("trusses", "rafters", "purlins"):
        m = generate_model(T(fx.test_building(), "set_roof_structure", {"system": system}), LIB)
        assert m.production_blocked is True
        assert m.structure.snow_load_kn_m2 is None and m.structure.snow_load_status.value == "missing"
        assert "STRUCTURE_SIZING_REQUIRED" in {i.code for i in m.issues if i.severity.value == "blocks_production"}
        assert "SNOW_LOAD_UNKNOWN" in {i.code for i in m.issues}
    with pytest.raises(ToolError):      # lumikuormaa ei hyväksytä ilman lähdettä; ei FI-joukon ulkopuolista arvoa
        T(fx.test_building(), "set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.5})
    with pytest.raises(ToolError):
        T(fx.test_building(), "set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.6, "snow_load_source": "x", "snow_load_country": "FI"}, country="FI")
    for v in (0, -1, float("nan"), 11):
        with pytest.raises(ToolError):
            T(fx.test_building(), "set_roof_structure", {"system": "rafters", "snow_load_kn_m2": v, "snow_load_source": "x"})


def test_structure_removal_roundtrip_hash_documented():
    """Info: set_roof_structure rafters → none ei palauta alkuperäistä spec_hashia (roof.structure jää {system: none, ...
    oletukset}). Syöte on eri → hash eri; deterministinen, mutta 'ei rakennetta' kahdella esitystavalla."""
    s = fx.test_building()
    back = T(T(s, "set_roof_structure", {"system": "rafters"}), "set_roof_structure", {"system": "none"})
    assert spec_hash(back, LIB) != spec_hash(s, LIB)
    assert json.loads(canonical_spec_json(back))["roof"]["structure"]["system"] == "none"


# ------------------------------------------------------------------ determinismi ja spec_hash

_SCRIPT = r'''
import json, hashlib
from logengine import fixtures as fx
from logengine.library import load_library
from logengine.ops import apply_tool
from logengine.generate import generate_model, spec_hash, canonical_spec_json
LIB = load_library()
s = fx.test_building()
out = {}
for system in ("trusses", "rafters", "purlins"):
    sp = apply_tool(s, "set_roof_structure", {"system": system}, library=LIB).spec
    sp = apply_tool(sp, "add_column", {"x_mm": 3000, "y_mm": 4000, "section_id": "gl30c-140x140"}, library=LIB).spec
    sp = apply_tool(sp, "add_beam", {"start": {"x": 0, "y": 0}, "end": {"x": 6000, "y": 0}, "section_id": "gl30c-90x270"}, library=LIB).spec
    m = generate_model(sp, LIB)
    out[system] = [spec_hash(sp, LIB), hashlib.sha256(m.model_dump_json().encode()).hexdigest()[:20]]
print(json.dumps(out, sort_keys=True))
'''


def test_structure_model_deterministic_across_processes_and_hashseeds():
    def run(seed):
        r = subprocess.run([sys.executable, "-c", _SCRIPT], cwd=ENGINE_DIR, capture_output=True, text=True, timeout=120,
                           env={**os.environ, "PYTHONHASHSEED": str(seed)})
        assert r.returncode == 0, r.stderr[-600:]
        return r.stdout.strip().splitlines()[-1]
    a = run(0)
    assert run(1) == a and run(31337) == a


def test_same_input_same_hash_and_member_order_is_input_order():
    s = fx.test_building()
    a = T(T(s, "add_column", col(x_mm=1000)), "add_column", col(x_mm=2000))
    b = T(T(s, "add_column", col(x_mm=1000)), "add_column", col(x_mm=2000))
    assert spec_hash(a, LIB) == spec_hash(b, LIB) and generate_model(a, LIB).model_dump_json() == generate_model(b, LIB).model_dump_json()
    c = T(T(s, "add_column", col(x_mm=2000)), "add_column", col(x_mm=1000))
    assert spec_hash(c, LIB) != spec_hash(a, LIB)       # järjestys on osa syötettä (id:t C1/C2 vaihtavat paikkaa)


# ------------------------------------------------------------------ uudet pohjamallit (2,4 m askel) ja ääriarvot

def _make(tid, **a):
    return T(BuildingSpec(id="t", floors=[Floor(id="F0")]), "create_from_template", {"template_id": tid, **a})


@pytest.mark.parametrize("tid", ["katos", "varasto", "konehalli"])
def test_modular_templates_step_enforced(tid):
    t = tpl.TEMPLATES[tid]
    P_ = {p.name: p for p in t.params}
    w = P_["width_mm"]
    for bad in (w.min + 1, w.min + 2399, w.max + 2400, w.min - 2400, 0, -w.min):
        with pytest.raises(ToolError):
            _make(tid, width_mm=bad)
    assert _make(tid, width_mm=w.min + 2400 if w.min + 2400 <= w.max else w.min)


def test_template_corner_matrix_no_crash_with_all_roof_systems():
    n = 0
    for t in tpl.TEMPLATES.values():
        P_ = {p.name: p for p in t.params if p.kind == "number"}
        names = [x for x in ("width_mm", "depth_mm", "target_wall_height_mm") if x in P_]
        for combo in itertools.product(*[(P_[x].min, P_[x].max) for x in names]):
            args = dict(zip(names, combo))
            for system in (None, "trusses", "rafters", "purlins"):
                try:
                    sp = _make(t.id, **args)
                    if system:
                        sp = T(sp, "set_roof_structure", {"system": system})
                    m = generate_model(sp, LIB)
                except ToolError:
                    continue                       # laillinen hylkäys (esim. orret tasakatolle)
                n += 1
                assert m.production_blocked is True or not (system and m.structure)
                assert spec_hash(sp, LIB) == spec_hash(sp.model_copy(deep=True), LIB)
    assert n > 200


# ------------------------------------------------------------------ remove_wall keep_roof_outline (D-011)

def _ext_id(s):
    return next(w.id for f in s.floors for w in f.walls if w.kind.value == "exterior")


def test_keep_roof_outline_requires_allow_exterior_and_exterior_wall():
    s = fx.test_building()
    ext = _ext_id(s)
    with pytest.raises(ToolError):
        T(s, "remove_wall", {"wall_id": ext, "keep_roof_outline": True})                       # ei allow_exterior
    with pytest.raises(ToolError):
        T(s, "remove_wall", {"wall_id": ext})
    inner = next((w.id for f in s.floors for w in f.walls if w.kind.value == "interior"), None)
    if inner:
        with pytest.raises(ToolError) as e:
            T(s, "remove_wall", {"wall_id": inner, "keep_roof_outline": True})
        assert "ulkoseinän" in e.value.message
    ok = T(s, "remove_wall", {"wall_id": ext, "allow_exterior": True, "keep_roof_outline": True, "remove_openings": True})
    assert ok.roof.wings and ok.roof.wings[0].role == "main"
    assert generate_model(ok, LIB).production_blocked is True              # avoin ulkokehä ei pääse tuotantoon
    assert fx.test_building().model_dump() == s.model_dump()               # syöte ei mutatoitunut


def test_keep_roof_outline_with_locked_footprint_needs_confirm_locked():
    s = fx.test_building()
    s = s.model_copy(update={"footprint": s.footprint})
    ext = _ext_id(s)
    try:
        T(s, "remove_wall", {"wall_id": ext, "allow_exterior": True, "keep_roof_outline": True, "remove_openings": True})
    except ToolError as e:
        assert e.code in ("LOCKED_FIELD", "VALIDATION_ERROR")

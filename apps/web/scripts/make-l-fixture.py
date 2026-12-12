"""Generoi L-muotoisen esittelyfixturen moottorilla (vaihe 2): src/fixtures/l_building.json = {spec, model, materials}.
Aja: cd engine && .venv/bin/python ../apps/web/scripts/make-l-fixture.py  (kutsutaan komennosta npm run fixtures:sync)"""
import json, sys, pathlib
from logengine.ops import apply_tool
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.optimize.cutting import optimize_cutting, material_balance
from logengine.costs.calc import calculate_costs, load_pricing
from logengine.model import BuildingSpec

lib = load_library("vaara")
s = BuildingSpec(id="l-building", name="L-mökki (esimerkki)", floors=[{"id": "F0"}])


def ap(n, a):
    global s
    s = apply_tool(s, n, a, library=lib).spec


ap("create_building", dict(width_mm=10000, depth_mm=8000, shape="L", main_depth_mm=5000, wing_width_mm=4000,
                           wing_position="left", wing_direction="north", roof_pitch_deg=30))
ap("add_door", dict(wall_id="W1", offset_mm=4000))
for wid, off in (("W1", 1000), ("W1", 7000), ("W2", 1500), ("W5", 1200), ("W6", 2500)):
    ap("add_window", dict(wall_id=wid, offset_mm=off))
ap("add_interior_wall", dict(start=dict(x=101, y=2900), end=dict(x=9899, y=2900)))
ap("add_interior_wall", dict(start=dict(x=6500, y=101), end=dict(x=6500, y=4899)))  # ylittää edellisen: X-liitos
ap("create_room", dict(name="Olohuone", function="olohuone", polygon=[dict(x=201, y=201), dict(x=9799, y=201), dict(x=9799, y=2800), dict(x=201, y=2800)]))
ap("create_room", dict(name="Sauna", function="sauna", polygon=[dict(x=201, y=3000), dict(x=9799, y=3000), dict(x=9799, y=4799), dict(x=201, y=4799)]))
ap("add_terrace", dict(x_mm=2000, y_mm=-3000, width_mm=5000, depth_mm=3000))
s = s.model_copy(update={"name": "L-mökki (esimerkki)"})
m = generate_model(s, lib)
plan = optimize_cutting(m.logs, lib)
pricing = load_pricing("vaara")
costs = calculate_costs(m.logs, plan, pricing, spec=s, model=m, library=lib)
out = {"spec": s.model_dump(mode="json"), "model": m.model_dump(mode="json"),
       "materials": {"cutting_plan": plan.model_dump(mode="json"), "costs": costs.model_dump(mode="json")}}
dst = pathlib.Path(__file__).resolve().parent.parent / "src/fixtures/l_building.json"
dst.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
print("kirjoitettu", dst, "hirsiä", len(m.logs), "katto", m.roof.type if m.roof else None, "huoneita", len(m.rooms))

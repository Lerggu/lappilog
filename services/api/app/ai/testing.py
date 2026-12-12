"""Testiapurit AI-moduulille: FakeExecutor ja testirakennuksen (CLAUDE.md §17) spec-sanakirja.

Työkaluskeemat vastaavat T-006-toimeksiannon ja vaiheen 2 rekisterin argumenttinimiä. Todellinen rekisteri on
engine/logengine/ops.py + services/api (backend); simulaattori sopeutuu siihen ajonaikaisesti.
"""
from __future__ import annotations

import copy

NUM = {"type": "number"}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def default_schemas(room_requires_polygon: bool = True, terrace_mode: str = "rect",
                    quotation_pricing: bool = False) -> dict[str, dict]:
    point = _obj({"x": NUM, "y": NUM}, ["x", "y"])
    confirm = {"type": "boolean", "description": "Lukitun ominaisuuden muutoksen hyväksyntä (vain käyttäjä)"}
    room_props = {"name": {"type": "string"}, "function": {"type": "string"},
                  "polygon": {"type": "array", "items": point, "minItems": 3}}
    if terrace_mode == "rect":
        # kuten engine/logengine/ops.py: polygon TAI x_mm, y_mm, width_mm, depth_mm
        terrace = _obj({"polygon": {"type": "array", "items": point, "minItems": 3},
                        "x_mm": NUM, "y_mm": NUM,
                        "width_mm": {"type": "number", "exclusiveMinimum": 0},
                        "depth_mm": {"type": "number", "exclusiveMinimum": 0}, "level_mm": NUM}, [])
    elif terrace_mode == "side":
        terrace = _obj({"width_mm": {"type": "number", "exclusiveMinimum": 0},
                        "depth_mm": {"type": "number", "exclusiveMinimum": 0},
                        "side": {"type": "string", "enum": ["south", "north", "east", "west"]}},
                       ["width_mm", "depth_mm"])
    else:
        terrace = _obj({"polygon": {"type": "array", "items": point, "minItems": 3}, "level_mm": NUM}, ["polygon"])
    quotation = {"customer_name": {"type": "string", "maxLength": 200}, "notes": {"type": "string"},
                 "valid_days": {"type": "integer", "minimum": 1, "maximum": 365}}
    if quotation_pricing:   # vaihe 2 -ehdotus: QuotationCreate-kentät työkalulle (ei vielä rekisterissä)
        quotation.update({"margin_pct": {"type": "number", "minimum": 0, "maximum": 100},
                          "vat_pct": {"type": "number", "minimum": 0, "maximum": 100},
                          "internal_notes": {"type": "string"},
                          "manual_lines": {"type": "array", "items": {"type": "object"}}})
    opening = _obj({"wall_id": {"type": "string"}, "offset_mm": {"type": "number", "minimum": 0},
                    "width_mm": {"type": "number", "exclusiveMinimum": 0},
                    "height_mm": {"type": "number", "exclusiveMinimum": 0},
                    "sill_mm": {"type": "number", "minimum": 0}, "confirm_locked": confirm},
                   ["wall_id", "offset_mm", "width_mm", "height_mm"])
    return {
        "create_building": _obj({
            "width_mm": {"type": "number", "minimum": 2000, "maximum": 30000},
            "depth_mm": {"type": "number", "minimum": 2000, "maximum": 30000},
            "target_wall_height_mm": NUM,
            "exterior_profile_id": {"type": "string", "default": "vaara-stabil-202x260"},
            "shape": {"type": "string", "enum": ["rectangle", "L", "T", "U"], "default": "rectangle"},
            "main_depth_mm": {"type": "number", "minimum": 1500}, "wing_width_mm": {"type": "number", "minimum": 1500},
            "wing_position": {"type": "string", "enum": ["left", "right"]},
            "wing_offset_mm": {"type": "number", "minimum": 0},
            "wing_direction": {"type": "string", "enum": ["north", "south", "east", "west"]},
            "corner_type": {"type": "string", "enum": ["cross", "short", "miter", "dovetail", "city"]},
            "roof_pitch_deg": {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 60},
            "ridge_axis": {"type": "string", "enum": ["x", "y"]}, "confirm_locked": confirm,
        }, ["width_mm", "depth_mm"]),
        "create_room": _obj(room_props, ["name", "polygon"] if room_requires_polygon else ["name"]),
        "add_terrace": terrace,
        "set_roof_pitch": _obj({"pitch_deg": {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 60},
                                "confirm_locked": confirm}, ["pitch_deg"]),
        "add_window": copy.deepcopy(opening),
        "add_door": copy.deepcopy(opening),
        "move_opening": _obj({"opening_id": {"type": "string"}, "offset_mm": {"type": "number", "minimum": 0},
                              "confirm_locked": confirm}, ["opening_id", "offset_mm"]),
        "set_log_profile": _obj({"wall_id": {"type": "string",
                                             "description": "Seinän tunnus tai 'all_exterior' / 'all_interior'"},
                                 "profile_id": {"type": "string"}, "confirm_locked": confirm},
                                ["wall_id", "profile_id"]),
        "set_corner_type": _obj({"corner_type": {"type": "string", "enum": ["cross", "short", "miter", "dovetail", "city"]},
                                 "corner_overhang_mm": {"type": "number", "minimum": 0, "maximum": 1000},
                                 "confirm_locked": confirm}, ["corner_type"]),
        "calculate_materials": _obj({}, []),
        "calculate_costs": _obj({}, []),
        "optimize_raw_material": _obj({}, []),
        "validate_design": _obj({}, []),
        "generate_quotation": _obj(quotation, []),
        "add_interior_wall": _obj({"start": point, "end": point, "profile_id": {"type": "string"},
                                   "snap_mm": {"type": "number", "minimum": 0, "maximum": 1000},
                                   "require_attached": {"type": "boolean"}, "confirm_locked": confirm},
                                  ["start", "end"]),
        "remove_wall": _obj({"wall_id": {"type": "string"}, "remove_openings": {"type": "boolean"},
                             "confirm_locked": confirm}, ["wall_id"]),
        "remove_opening": _obj({"opening_id": {"type": "string"}, "confirm_locked": confirm}, ["opening_id"]),
        "set_roof_type": _obj({"type": {"type": "string", "enum": ["gable", "shed", "flat"]},
                               "ridge_axis": {"type": "string", "enum": ["x", "y"]},
                               "overhang_mm": {"type": "number", "minimum": 0, "maximum": 2000},
                               "shed_high_side": {"type": "string", "enum": ["min", "max"]},
                               "confirm_locked": confirm}, ["type"]),
        "set_roof_overhang": _obj({"overhang_mm": {"type": "number", "minimum": 0, "maximum": 2000},
                                   "confirm_locked": confirm}, ["overhang_mm"]),
        "update_terrace": _obj({"terrace_id": {"type": "string"},
                                "polygon": {"type": "array", "items": point, "minItems": 3},
                                "x_mm": NUM, "y_mm": NUM, "width_mm": {"type": "number", "exclusiveMinimum": 0},
                                "depth_mm": {"type": "number", "exclusiveMinimum": 0}, "level_mm": NUM,
                                "confirm_locked": confirm}, ["terrace_id"]),
        "remove_terrace": _obj({"terrace_id": {"type": "string"}, "confirm_locked": confirm}, ["terrace_id"]),
        "create_purchase_order_draft": _obj({}, []),
        "generate_production_plan": _obj({}, []),
        "export_manufacturing_data": _obj({}, []),
    }


class FakeExecutor:
    """Kirjaa kutsut; palauttaa realistisen muotoisen tuloksen. Ei muuta mitään oikeaa tilaa."""

    def __init__(self, *, room_requires_polygon: bool = True, terrace_mode: str = "rect",
                 drop_tools: set[str] | None = None, locked: set[str] | None = None,
                 fail: dict[str, tuple[str, str]] | None = None, raise_on: set[str] | None = None,
                 quotation_pricing: bool = False):
        self.schemas = default_schemas(room_requires_polygon, terrace_mode, quotation_pricing)
        for t in drop_tools or ():
            self.schemas.pop(t, None)
        self.locked = locked or set()
        self.fail = fail or {}
        self.raise_on = raise_on or set()
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self) -> list[dict]:
        return [{"name": n, "description": f"Työkalu {n}", "input_schema": copy.deepcopy(s)}
                for n, s in self.schemas.items()]

    def call(self, name: str, args: dict) -> dict:
        self.calls.append((name, copy.deepcopy(args)))
        if name in self.raise_on:
            raise RuntimeError("boom")
        if name in self.locked and not args.get("confirm_locked"):
            return {"ok": False, "summary": "", "issues": [],
                    "error": {"code": "LOCKED_FIELD", "message": "Katto on lukittu."}, "data": None}
        if name in self.fail:
            code, msg = self.fail[name]
            return {"ok": False, "summary": "", "issues": [], "error": {"code": code, "message": msg}, "data": None}
        return {"ok": True, "summary": f"{name} tehty.", "error": None, "data": {"event_id": len(self.calls)},
                "issues": [{"code": "EFFECTIVE_HEIGHT_SIMULATED", "severity": "blocks_production",
                            "message": "Tehollinen nousukorkeus on simuloitu."}]}


def sample_spec_dict() -> dict:
    """engine/logengine/fixtures.py:test_building() sanakirjana (ei riippuvuutta engineen)."""
    W, D, h = 6000.0, 8000.0, 101.0
    x0, x1, y0, y1 = h, W - h, h, D - h
    ext, inn = "vaara-stabil-202x260", "vaara-stabil-110x210"

    def wall(i, a, b, kind="exterior", prof=ext):
        return {"id": i, "start": {"x": a[0], "y": a[1]}, "end": {"x": b[0], "y": b[1]},
                "kind": kind, "profile_id": prof, "locked": False}

    def op(i, w, kind, off, wd, ht, sill):
        return {"id": i, "wall_id": w, "kind": kind, "offset_mm": off, "width_mm": wd, "height_mm": ht,
                "sill_mm": sill, "product_ref": None, "locked": False}

    return {
        "schema_version": "1.1", "id": "test-building-17", "name": "Testirakennus §17", "manufacturer": "vaara",
        "status": "draft", "target_wall_height_mm": 2600, "corner_type": "cross", "corner_overhang_mm": 250,
        "floors": [{"id": "F0", "level": 0, "rooms": [], "walls": [
            wall("W1", (x0, y0), (x1, y0)), wall("W2", (x1, y0), (x1, y1)), wall("W3", (x1, y1), (x0, y1)),
            wall("W4", (x0, y1), (x0, y0)), wall("W5", (x0, 4000.0), (x1, 4000.0), "interior", inn)],
            "openings": [op("D1", "W1", "door", 2400, 1000, 2100, 0), op("O1", "W1", "window", 500, 1200, 1200, 900),
                         op("O2", "W2", "window", 2000, 1200, 1200, 900), op("O3", "W3", "window", 2000, 1200, 1200, 900),
                         op("O4", "W4", "window", 4000, 1200, 1200, 900)]}],
        "roof": {"type": "gable", "pitch_deg": 30, "ridge_axis": "y", "overhang_mm": 500, "gable_logs": True,
                 "shed_high_side": "max", "wings": [], "locked": False},
        "foundation": {"type": "plinth"}, "terraces": [], "locked_fields": [],
    }

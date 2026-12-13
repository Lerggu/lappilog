"""Tiivis suunnitelmakonteksti AI:lle.

Backend kutsuu `build_context(spec_dict, model_dict)` (Pydantic-mallien `model_dump(mode="json")`)
ja antaa tuloksen `run_chat`-funktiolle. Konteksti on dataa, ei ohjeita: se annetaan mallille
käyttäjäviestin yhteydessä eikä järjestelmäkehotteessa (järjestelmäkehote pysyy vakiona → välimuisti).

Kaikki luvut tulevat speksistä tai moottorin GeneratedModelista (pinta-alat, katto); konteksti ei laske
uutta geometriaa, vain tiivistää (ulkomitat, monikulmion ala, seinän suunta).

Koordinaatisto (engine/logengine/model.py): x itään, y pohjoiseen, mm.
"""
from __future__ import annotations

import math
import re
from typing import Any

ORIENT_FI = {"north": "pohjoinen", "east": "itä", "south": "etelä", "west": "länsi"}
_PROFILE_RE = re.compile(r"(\d{2,3})x(\d{2,3})")
_TOL = 1.0


def profile_width(profile_id: str | None) -> float | None:
    m = _PROFILE_RE.search(profile_id or "")
    return float(m.group(1)) if m else None


def _pt(p: Any) -> tuple[float, float]:
    if isinstance(p, dict):
        return float(p.get("x", 0) or 0), float(p.get("y", 0) or 0)
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return float(p[0]), float(p[1])
    return 0.0, 0.0


def wall_length(w: dict) -> float:
    (x0, y0), (x1, y1) = _pt(w.get("start")), _pt(w.get("end"))
    return math.hypot(x1 - x0, y1 - y0)


def polygon_area_m2(points: list[Any]) -> float:
    pts = [_pt(p) for p in points or []]
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2e6


def bbox(points: list[Any]) -> list[float] | None:
    pts = [_pt(p) for p in points or []]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]


def is_axis_rect(points: list[Any]) -> bool:
    pts = [_pt(p) for p in points or []]
    if len(pts) != 4:
        return False
    xs = {round(p[0], 1) for p in pts}
    ys = {round(p[1], 1) for p in pts}
    return len(xs) == 2 and len(ys) == 2


def _axis(w: dict) -> str | None:
    (x0, y0), (x1, y1) = _pt(w.get("start")), _pt(w.get("end"))
    if abs(y1 - y0) <= _TOL and abs(x1 - x0) > _TOL:
        return "x"
    if abs(x1 - x0) <= _TOL and abs(y1 - y0) > _TOL:
        return "y"
    return None


def _outward_by_parity(w: dict, ext: list[dict]) -> tuple[float, float] | None:
    """Akselinsuuntaisille ulkoseinille: ulospäin osoittava normaali säteenheitolla (parillinen määrä ulkoseiniä
    normaalin suunnassa → ulkopuoli). Toimii myös L/T/U-muodoille, joissa keskipistesääntö pettää."""
    ax = _axis(w)
    if ax is None:
        return None
    (x0, y0), (x1, y1) = _pt(w["start"]), _pt(w["end"])
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    count = 0
    for o in ext:
        if o is w or _axis(o) != ax:
            continue
        (a0, b0), (a1, b1) = _pt(o["start"]), _pt(o["end"])
        if ax == "x":
            lo, hi = sorted((a0, a1))
            if lo <= mx < hi and b0 > my + _TOL:
                count += 1
        else:
            lo, hi = sorted((b0, b1))
            if lo <= my < hi and a0 > mx + _TOL:
                count += 1
    positive_outside = count % 2 == 0
    if ax == "x":
        return (0.0, 1.0) if positive_outside else (0.0, -1.0)
    return (1.0, 0.0) if positive_outside else (-1.0, 0.0)


def annotate_orientations(walls: list[dict]) -> None:
    """Lisää ulkoseinille `orientation` (north/east/south/west) ja `offset_right_sign`.

    Akselinsuuntaisilla seinillä suunta = ulospäin osoittava normaali (säteenheitto ulkoseinien yli); muuten seinän
    keskipisteen suunta ulkoseinien keskipisteestä. `offset_right_sign` kertoo, kasvaako offset_mm oikealle (+1) vai
    vasemmalle (-1), kun seinää katsotaan ulkopuolelta.
    """
    ext = [w for w in walls if w.get("kind", "exterior") == "exterior" and "start" in w and "end" in w]
    if not ext:
        return
    all_axis = all(_axis(w) is not None for w in ext) and len(ext) >= 4
    mids = []
    for w in ext:
        (x0, y0), (x1, y1) = _pt(w["start"]), _pt(w["end"])
        mids.append(((x0 + x1) / 2, (y0 + y1) / 2))
    cx = sum(m[0] for m in mids) / len(mids)
    cy = sum(m[1] for m in mids) / len(mids)
    for w, (mx, my) in zip(ext, mids):
        n = _outward_by_parity(w, ext) if all_axis else None
        if n is None:
            dx, dy = mx - cx, my - cy
            if abs(dx) < 1e-6 and abs(dy) < 1e-6:
                continue
            if abs(dx) >= abs(dy):
                n = (1.0, 0.0) if dx > 0 else (-1.0, 0.0)
            else:
                n = (0.0, 1.0) if dy > 0 else (0.0, -1.0)
        nx, ny = n
        orient = ("east" if nx > 0 else "west") if abs(nx) >= abs(ny) else ("north" if ny > 0 else "south")
        w.setdefault("orientation", orient)
        (x0, y0), (x1, y1) = _pt(w["start"]), _pt(w["end"])
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        # katsoja ulkona katsoo sisäänpäin (−n); hänen oikea kätensä = (−ny, nx)
        rx, ry = -ny, nx
        w.setdefault("offset_right_sign", 1 if ux * rx + uy * ry >= 0 else -1)


def _side_of(bb: list[float], outer: dict | None) -> str | None:
    """Terassin puoli rakennuksen ulkomittalaatikkoon nähden (north/east/south/west) tai None."""
    if not outer or not bb:
        return None
    x0, y0, x1, y1 = bb
    if y1 <= outer["min"]["y"] + _TOL:
        return "south"
    if y0 >= outer["max"]["y"] - _TOL:
        return "north"
    if x1 <= outer["min"]["x"] + _TOL:
        return "west"
    if x0 >= outer["max"]["x"] - _TOL:
        return "east"
    return None


def _roof(spec_roof: dict | None, model_roof: dict | None, has_model: bool) -> dict | None:
    if not spec_roof:
        return None
    r: dict[str, Any] = {k: spec_roof.get(k) for k in ("type", "pitch_deg", "ridge_axis", "overhang_mm")}
    if spec_roof.get("type") == "shed":
        r["shed_high_side"] = spec_roof.get("shed_high_side")
    wings = spec_roof.get("wings") or []
    if wings:
        r["wings"] = len(wings)
    r["locked"] = bool(spec_roof.get("locked"))
    if model_roof:
        r.update({"area_m2": model_roof.get("area_m2"), "plan_area_m2": model_roof.get("plan_area_m2"),
                  "eave_z_mm": model_roof.get("eave_z_mm"), "ridge_z_mm": model_roof.get("ridge_z_mm"),
                  "geometry_status": model_roof.get("status")})
    elif has_model:
        r["geometry"] = None    # moottori ei muodostanut kattoa (ks. issues, esim. ROOF_SHAPE_UNSUPPORTED)
    return r


def _quotations(items: list[dict] | None, limit: int = 5) -> list[dict]:
    out = []
    for q in (items or [])[:limit]:
        if not isinstance(q, dict):
            continue
        out.append({k: q.get(k) for k in ("number", "status", "revision", "valid_until", "total_incl_vat_eur",
                                          "contains_example_prices") if q.get(k) is not None})
    return out


def build_context(spec: dict | None, model: dict | None = None, *, max_issues: int = 15, max_items: int = 40,
                  quotations: list[dict] | None = None) -> dict:
    """Tiivistää BuildingSpecin (+ GeneratedModelin pinta-alat, katon ja varoitukset) AI:n kontekstiksi.

    `quotations` (valinnainen): projektin tarjoukset uusin ensin (`number, status, revision, valid_until,
    total_incl_vat_eur, contains_example_prices`); vain tila, ei rivejä eikä sisäisiä kustannuksia.
    Listat rajataan `max_items`-määrään (token-raja); ylitys kerrotaan `*_truncated`-kentissä.
    """
    if not spec:
        return {"has_building": False}
    floors = spec.get("floors") or []
    walls: list[dict] = []
    openings: list[dict] = []
    rooms: list[dict] = []
    fixtures: list[dict] = []
    model_rooms = {r.get("room_id"): r for r in (model or {}).get("rooms") or [] if isinstance(r, dict)}
    for f in floors:
        for w in f.get("walls") or []:
            sx, sy = _pt(w.get("start"))
            ex, ey = _pt(w.get("end"))
            walls.append({
                "id": w.get("id"), "floor_id": f.get("id"), "kind": w.get("kind", "exterior"),
                "profile_id": w.get("profile_id"),
                "start": {"x": round(sx, 1), "y": round(sy, 1)}, "end": {"x": round(ex, 1), "y": round(ey, 1)},
                "length_mm": round(math.hypot(ex - sx, ey - sy), 1), "locked": bool(w.get("locked")),
            })
        for o in f.get("openings") or []:
            op = {k: o.get(k) for k in ("id", "wall_id", "kind", "offset_mm", "width_mm", "height_mm", "sill_mm",
                                        "locked")}
            op.update({k: o[k] for k in ("product_ref", "trim_exterior_ref", "trim_interior_ref") if o.get(k)})
            openings.append(op)
        for fx in f.get("fixtures") or []:
            fixtures.append({k: fx.get(k) for k in ("id", "kind", "product_ref", "room_id", "x_mm", "y_mm",
                                                    "rotation_deg", "params", "locked")
                             if fx.get(k) not in (None, {})})
        for r in f.get("rooms") or []:
            mr = model_rooms.get(r.get("id"))
            area = mr.get("area_m2") if mr else polygon_area_m2(r.get("polygon") or [])
            room = {"id": r.get("id"), "name": r.get("name"), "function": r.get("function"),
                    "area_m2": round(float(area), 3) if area is not None else None,
                    "bbox": bbox(r.get("polygon") or [])}
            h = spec.get("target_wall_height_mm")
            if area is not None and isinstance(h, (int, float)) and h > 0:
                room["volume_m3_approx"] = round(float(area) * h / 1000.0, 1)   # pinta-ala × seinäkorkeus (kiukaan mitoitukseen)
            rooms.append(room)
    annotate_orientations(walls)
    for w in walls:
        if w.get("orientation"):
            w["orientation_fi"] = ORIENT_FI[w["orientation"]]

    ext = [w for w in walls if w["kind"] == "exterior"]
    dims: dict[str, Any] = {}
    outer = None
    fp = spec.get("footprint") or None
    if ext:
        xs = [p for w in ext for p in (w["start"]["x"], w["end"]["x"])]
        ys = [p for w in ext for p in (w["start"]["y"], w["end"]["y"])]
        t = profile_width(ext[0].get("profile_id")) or 0.0
        width, depth = max(xs) - min(xs) + t, max(ys) - min(ys) + t
        outer = {"min": {"x": round(min(xs) - t / 2), "y": round(min(ys) - t / 2)},
                 "max": {"x": round(max(xs) + t / 2), "y": round(max(ys) + t / 2)}}
        area = width * depth / 1e6
        if fp and fp.get("outline"):
            area = polygon_area_m2(fp["outline"])
        dims = {"width_mm": round(width), "depth_mm": round(depth), "area_m2_exterior": round(area, 1),
                "outer_min": outer["min"], "outer_max": outer["max"]}

    footprint = {"shape": "rectangle"}
    if fp and fp.get("shape") and fp.get("shape") != "rectangle":
        footprint = {k: fp.get(k) for k in ("shape", "width_mm", "depth_mm", "main_depth_mm", "wing_width_mm",
                                            "wing_direction", "wing_position", "wing_offset_mm")
                     if fp.get(k) is not None}

    model_terraces = {t.get("terrace_id"): t for t in (model or {}).get("terraces") or [] if isinstance(t, dict)}
    terraces = []
    for tr in spec.get("terraces") or []:
        poly = tr.get("polygon") or []
        mt = model_terraces.get(tr.get("id"))
        bb = bbox(poly)
        item = {"id": tr.get("id"),
                "area_m2": round(float(mt["area_m2"]), 3) if mt and mt.get("area_m2") is not None
                else round(polygon_area_m2(poly), 3),
                "level_mm": tr.get("level_mm", 0), "bbox": bb, "rect": is_axis_rect(poly)}
        side = _side_of(bb, outer)
        if side:
            item["side"] = side
        terraces.append(item)

    ctx: dict[str, Any] = {
        "has_building": bool(walls),
        "spec_id": spec.get("id"), "name": spec.get("name"), "status": spec.get("status"),
        "manufacturer": spec.get("manufacturer"),
        "target_wall_height_mm": spec.get("target_wall_height_mm"),
        "corner_type": spec.get("corner_type"),
        "footprint": footprint, "dimensions": dims,
        "walls": walls[:max_items], "openings": openings[:max_items], "rooms": rooms[:max_items],
        "rooms_total_m2": round(sum(r["area_m2"] or 0 for r in rooms), 3) if rooms else 0,
        "terraces": terraces[:max_items],
        "fixtures": fixtures[:max_items],
        "roof": _roof(spec.get("roof"), (model or {}).get("roof"), model is not None),
        "locked_fields": spec.get("locked_fields") or [],
        "locked_items": [w["id"] for w in walls if w["locked"]] + [o["id"] for o in openings if o.get("locked")]
                        + (["roof"] if (spec.get("roof") or {}).get("locked") else []),
    }
    for key, full in (("walls", walls), ("openings", openings), ("rooms", rooms), ("terraces", terraces),
                      ("fixtures", fixtures)):
        if len(full) > max_items:
            ctx[f"{key}_truncated"] = len(full) - max_items
    if quotations is not None:
        ctx["quotations"] = _quotations(quotations)
    if model:
        issues = model.get("issues") or []
        order = {"error": 0, "blocks_production": 1, "warning": 2, "info": 3}
        issues = sorted(issues, key=lambda i: order.get(str(i.get("severity")), 9))
        ctx["issues"] = [{k: i.get(k) for k in ("code", "severity", "message", "entity_id")} for i in issues[:max_issues]]
        ctx["issues_total"] = len(model.get("issues") or [])
        ctx["production_blocked"] = model.get("production_blocked")
        ctx["log_count"] = len(model.get("logs") or [])
    return ctx

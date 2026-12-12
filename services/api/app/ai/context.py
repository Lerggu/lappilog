"""Tiivis suunnitelmakonteksti AI:lle.

Backend kutsuu `build_context(spec_dict, model_dict)` (Pydantic-mallien `model_dump(mode="json")`)
ja antaa tuloksen `run_chat`-funktiolle. Konteksti on dataa, ei ohjeita: se annetaan mallille
käyttäjäviestin yhteydessä eikä järjestelmäkehotteessa (järjestelmäkehote pysyy vakiona → välimuisti).

Koordinaatisto (engine/logengine/model.py): x itään, y pohjoiseen, mm.
"""
from __future__ import annotations

import math
import re
from typing import Any

ORIENT_FI = {"north": "pohjoinen", "east": "itä", "south": "etelä", "west": "länsi"}
_PROFILE_RE = re.compile(r"(\d{2,3})x(\d{2,3})")


def profile_width(profile_id: str | None) -> float | None:
    m = _PROFILE_RE.search(profile_id or "")
    return float(m.group(1)) if m else None


def _pt(p: Any) -> tuple[float, float]:
    if isinstance(p, dict):
        return float(p.get("x", 0)), float(p.get("y", 0))
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        return float(p[0]), float(p[1])
    return 0.0, 0.0


def wall_length(w: dict) -> float:
    (x0, y0), (x1, y1) = _pt(w.get("start")), _pt(w.get("end"))
    return math.hypot(x1 - x0, y1 - y0)


def annotate_orientations(walls: list[dict]) -> None:
    """Lisää ulkoseinille `orientation` (north/east/south/west) ja `offset_right_sign`.

    Suunta = seinän keskipisteen suunta ulkoseinien keskipisteestä. `offset_right_sign` kertoo,
    kasvaako offset_mm oikealle (+1) vai vasemmalle (-1), kun seinää katsotaan ulkopuolelta.
    """
    ext = [w for w in walls if w.get("kind", "exterior") == "exterior" and "start" in w and "end" in w]
    if not ext:
        return
    mids = []
    for w in ext:
        (x0, y0), (x1, y1) = _pt(w["start"]), _pt(w["end"])
        mids.append(((x0 + x1) / 2, (y0 + y1) / 2))
    cx = sum(m[0] for m in mids) / len(mids)
    cy = sum(m[1] for m in mids) / len(mids)
    for w, (mx, my) in zip(ext, mids):
        dx, dy = mx - cx, my - cy
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            continue
        if abs(dx) >= abs(dy):
            orient, nx, ny = ("east", 1.0, 0.0) if dx > 0 else ("west", -1.0, 0.0)
        else:
            orient, nx, ny = ("north", 0.0, 1.0) if dy > 0 else ("south", 0.0, -1.0)
        w.setdefault("orientation", orient)
        (x0, y0), (x1, y1) = _pt(w["start"]), _pt(w["end"])
        L = math.hypot(x1 - x0, y1 - y0) or 1.0
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        # katsoja ulkona katsoo sisäänpäin (−n); hänen oikea kätensä = (−ny, nx)
        rx, ry = -ny, nx
        w.setdefault("offset_right_sign", 1 if ux * rx + uy * ry >= 0 else -1)


def build_context(spec: dict | None, model: dict | None = None, *, max_issues: int = 15) -> dict:
    """Tiivistää BuildingSpecin (+ GeneratedModelin varoitukset) AI:n kontekstiksi."""
    if not spec:
        return {"has_building": False}
    floors = spec.get("floors") or []
    walls: list[dict] = []
    openings: list[dict] = []
    rooms: list[dict] = []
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
            openings.append({k: o.get(k) for k in
                             ("id", "wall_id", "kind", "offset_mm", "width_mm", "height_mm", "sill_mm", "locked")})
        for r in f.get("rooms") or []:
            rooms.append({k: r.get(k) for k in ("id", "name", "function")})
    annotate_orientations(walls)
    for w in walls:
        if w.get("orientation"):
            w["orientation_fi"] = ORIENT_FI[w["orientation"]]

    ext = [w for w in walls if w["kind"] == "exterior"]
    dims: dict[str, Any] = {}
    if ext:
        xs = [p for w in ext for p in (w["start"]["x"], w["end"]["x"])]
        ys = [p for w in ext for p in (w["start"]["y"], w["end"]["y"])]
        t = profile_width(ext[0].get("profile_id")) or 0.0
        width, depth = max(xs) - min(xs) + t, max(ys) - min(ys) + t
        dims = {"width_mm": round(width), "depth_mm": round(depth),
                "area_m2_exterior": round(width * depth / 1e6, 1),
                "outer_min": {"x": round(min(xs) - t / 2), "y": round(min(ys) - t / 2)}}

    terraces = []
    for tr in spec.get("terraces") or []:
        pts = [_pt(p) for p in tr.get("polygon") or []]
        area = 0.0
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            area += x0 * y1 - x1 * y0
        terraces.append({"id": tr.get("id"), "area_m2": round(abs(area) / 2e6, 1)})

    ctx: dict[str, Any] = {
        "has_building": bool(walls),
        "spec_id": spec.get("id"), "name": spec.get("name"), "status": spec.get("status"),
        "manufacturer": spec.get("manufacturer"),
        "target_wall_height_mm": spec.get("target_wall_height_mm"),
        "corner_type": spec.get("corner_type"),
        "dimensions": dims, "walls": walls, "openings": openings, "rooms": rooms, "terraces": terraces,
        "roof": spec.get("roof"), "locked_fields": spec.get("locked_fields") or [],
        "locked_items": [w["id"] for w in walls if w["locked"]] + [o["id"] for o in openings if o.get("locked")]
                        + (["roof"] if (spec.get("roof") or {}).get("locked") else []),
    }
    if model:
        issues = model.get("issues") or []
        order = {"error": 0, "blocks_production": 1, "warning": 2, "info": 3}
        issues = sorted(issues, key=lambda i: order.get(str(i.get("severity")), 9))
        ctx["issues"] = [{k: i.get(k) for k in ("code", "severity", "message", "entity_id")} for i in issues[:max_issues]]
        ctx["issues_total"] = len(model.get("issues") or [])
        ctx["production_blocked"] = model.get("production_blocked")
        ctx["log_count"] = len(model.get("logs") or [])
    return ctx

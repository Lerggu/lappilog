"""QA-apurit (T-008, qa-engineer). Ei omia testejä: riippumaton tarkistuslogiikka, joka EI käytä moottorin
sisäisiä laskentafunktioita (topologia, kertajako) vaan laskee odotukset speksistä uudelleen."""
from __future__ import annotations

import math

from logengine.generate import generate_model
from logengine.library import load_library
from logengine.model import BuildingSpec, GeneratedModel, Library
from logengine.ops import apply_tool

TOL = 0.25  # mm: moottori pyöristää 0,1 mm:iin


def lib() -> Library:
    return load_library()


def build(width, depth, *, pitch=30, ridge="y", corner="cross", profile="vaara-stabil-202x260", height=2600
          ) -> BuildingSpec:
    """Suorakulmainen rakennus virallisen create_building-työkalun kautta."""
    return apply_tool(
        BuildingSpec(id="qa", floors=[]), "create_building",
        {"width_mm": width, "depth_mm": depth, "roof_pitch_deg": pitch, "ridge_axis": ridge,
         "corner_type": corner, "exterior_profile_id": profile, "target_wall_height_mm": height},
        library=lib()).spec


def expected_slots(n: int, H: float, phase: int) -> list[tuple[float, float]]:
    """(z_alku, z_loppu) jokaiselle seinäkerralle. phase 1 = puolikas alahirsi + puolikas ylähirsi."""
    if phase == 0:
        return [(k * H, (k + 1) * H) for k in range(n)]
    return [(0.0, H / 2)] + [((k - 0.5) * H, (k + 0.5) * H) for k in range(1, n)] + [((n - 0.5) * H, n * H)]


def subtract(lo: float, hi: float, cuts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out, cur = [], lo
    for a, b in sorted(cuts):
        if a - cur > 1e-6:
            out.append((cur, min(a, hi)))
        cur = max(cur, b)
    if hi - cur > 1e-6:
        out.append((cur, hi))
    return out


def merge(iv: list[tuple[float, float]], tol=TOL) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(iv):
        if out and a - out[-1][1] <= tol:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def wall_courses(model: GeneratedModel, wall_id: str) -> dict[int, list]:
    d: dict[int, list] = {}
    for l in model.logs:
        if l.wall_id == wall_id:
            d.setdefault(l.course, []).append(l)
    for v in d.values():
        v.sort(key=lambda l: l.start_mm)
    return d


def gable_course_count(width_between_outer: float, pitch_deg: float, H: float, min_len=300.0) -> int:
    t = math.tan(math.radians(pitch_deg))
    j = 0
    while width_between_outer - 2 * j * H / t >= min_len:
        j += 1
    return j

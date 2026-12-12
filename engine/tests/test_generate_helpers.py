"""Apufunktiot geometria-/hirsitesteille (ei omia testejä)."""
from __future__ import annotations

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.model import BuildingSpec, Floor, Opening, Point2, Roof, Wall

EXT = "vaara-stabil-202x260"
INT = "vaara-stabil-110x210"


def lib():
    return load_library()


def model_of(spec: BuildingSpec | None = None, **kw):
    return generate_model(spec or fx.test_building(), lib(), **kw)


def rect_spec(width: float, depth: float, *, openings: list[Opening] | None = None, sid: str = "rect",
              ridge: str = "y", profile: str = EXT, **spec_kw) -> BuildingSpec:
    """Suorakaiderakennus ulkomitoilla width × depth (seinät W1 etelä, W2 itä, W3 pohjoinen, W4 länsi)."""
    h = 101.0 if profile == EXT else 55.0
    x0, x1, y0, y1 = h, width - h, h, depth - h
    walls = [
        Wall(id="W1", start=Point2(x=x0, y=y0), end=Point2(x=x1, y=y0), profile_id=profile),
        Wall(id="W2", start=Point2(x=x1, y=y0), end=Point2(x=x1, y=y1), profile_id=profile),
        Wall(id="W3", start=Point2(x=x1, y=y1), end=Point2(x=x0, y=y1), profile_id=profile),
        Wall(id="W4", start=Point2(x=x0, y=y1), end=Point2(x=x0, y=y0), profile_id=profile),
    ]
    return BuildingSpec(id=sid, floors=[Floor(id="F0", walls=walls, openings=openings or [])],
                        roof=Roof(ridge_axis=ridge), **spec_kw)


def codes(model_or_issues) -> list[str]:
    issues = getattr(model_or_issues, "issues", model_or_issues)
    return [i.code for i in issues]


def wall_logs(model, wall_id, *, gable: bool | None = None):
    out = [l for l in model.logs if l.wall_id == wall_id]
    if gable is not None:
        out = [l for l in out if (l.top_cut is not None) == gable]
    return out

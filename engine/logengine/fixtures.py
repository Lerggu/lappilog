"""Testirakennus (CLAUDE.md §17): 6 000 × 8 000 mm ulkomitat, 1 kerros, harjakatto 30°,
ulkoseinä 202 × 260, väliseinä 110 × 210, ovi 1 000 × 2 100, neljä ikkunaa 1 200 × 1 200.

Ulkomitat = hirsiseinien ulkopinnat (ilman nurkkaulkonemia). Seinien keskilinjat ovat puolen
seinäpaksuuden (101 mm) verran sisempänä.
"""
from .model import BuildingSpec, Floor, Opening, OpeningKind, Point2, Roof, Wall, WallKind

EXT = "vaara-stabil-202x260"
INT = "vaara-stabil-110x210"


def test_building() -> BuildingSpec:
    W, D, t = 6000.0, 8000.0, 202.0
    h = t / 2
    x0, x1, y0, y1 = h, W - h, h, D - h
    walls = [
        Wall(id="W1", start=Point2(x=x0, y=y0), end=Point2(x=x1, y=y0), profile_id=EXT),  # etelä
        Wall(id="W2", start=Point2(x=x1, y=y0), end=Point2(x=x1, y=y1), profile_id=EXT),  # itä
        Wall(id="W3", start=Point2(x=x1, y=y1), end=Point2(x=x0, y=y1), profile_id=EXT),  # pohjoinen
        Wall(id="W4", start=Point2(x=x0, y=y1), end=Point2(x=x0, y=y0), profile_id=EXT),  # länsi
        Wall(id="W5", start=Point2(x=x0, y=4000.0), end=Point2(x=x1, y=4000.0),
             kind=WallKind.interior, profile_id=INT),                                       # väliseinä
    ]
    openings = [
        Opening(id="D1", wall_id="W1", kind=OpeningKind.door, offset_mm=2400, width_mm=1000, height_mm=2100),
        Opening(id="O1", wall_id="W1", kind=OpeningKind.window, offset_mm=500, width_mm=1200, height_mm=1200, sill_mm=900),
        Opening(id="O2", wall_id="W2", kind=OpeningKind.window, offset_mm=2000, width_mm=1200, height_mm=1200, sill_mm=900),
        Opening(id="O3", wall_id="W3", kind=OpeningKind.window, offset_mm=2000, width_mm=1200, height_mm=1200, sill_mm=900),
        Opening(id="O4", wall_id="W4", kind=OpeningKind.window, offset_mm=4000, width_mm=1200, height_mm=1200, sill_mm=900),
    ]
    return BuildingSpec(
        id="test-building-17",
        name="Testirakennus §17",
        target_wall_height_mm=2600,
        floors=[Floor(id="F0", walls=walls, openings=openings)],
        roof=Roof(pitch_deg=30, ridge_axis="y"),
    )

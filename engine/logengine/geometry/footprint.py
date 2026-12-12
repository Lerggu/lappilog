"""Pohjamuodot (vaihe 2): suorakaide, L, T ja U ulkopintojen monikulmiona + katon siivet.

Kaikki puhtaita funktioita (mm). Kanoninen kehys (u, v): päärunko on [0, U] × [0, main_depth] ja siivet ulkonevat
+v-suuntaan päärungon v = main_depth -sivulta. Kehys kuvataan rakennuksen koordinaatteihin suunnan
`wing_direction` mukaan:

| wing_direction | u-akseli | (x, y) |
|---|---|---|
| north | x | (u, v) |
| south | x | (u, D − v) |
| east  | y | (v, u) |
| west  | y | (W − v, u) |

Monikulmio normalisoidaan vastapäivään (ylhäältä katsottuna) ja aloitetaan lounaisimmasta kärjestä (pienin y, sitten
pienin x), joten suorakaiteen seinät ovat samat kuin MVP:ssä (W1 etelä, W2 itä, W3 pohjoinen, W4 länsi).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

Pt = tuple[float, float]

# Mitoitusrajat (suunnittelun järkevyysrajat, EIVÄT valmistajatietoa). Ks. docs/GEOMETRY_ENGINE.md "Pohjamuodot".
MIN_LEG_MM = 1500.0        # päärungon syvyys ja siiven leveys vähintään
MIN_PROTRUSION_MM = 1000.0  # siiven ulkonema päärungosta vähintään
MIN_GAP_MM = 1000.0        # T: päärungon pää siiven ohi / U: siipien väli vähintään


class ShapeError(ValueError):
    """Virheelliset muotoparametrit (selkeä suomenkielinen viesti)."""


@dataclass(frozen=True)
class WingRect:
    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    ridge_axis: Literal["x", "y"]
    role: Literal["main", "wing"]


@dataclass(frozen=True)
class ShapeResult:
    outline: list[Pt]          # ulkopinnat, vastapäivään, alkaa lounaisimmasta kärjestä
    wings: list[WingRect]      # päärunko ensin
    main_ridge_axis: Literal["x", "y"]


def polygon_area(pts: list[Pt]) -> float:
    """Etumerkillinen pinta-ala (mm², positiivinen vastapäivään)."""
    n = len(pts)
    return sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2.0


def polygon_perimeter(pts: list[Pt]) -> float:
    n = len(pts)
    return sum(((pts[(i + 1) % n][0] - pts[i][0]) ** 2 + (pts[(i + 1) % n][1] - pts[i][1]) ** 2) ** 0.5
               for i in range(n))


def normalize_ccw(pts: list[Pt]) -> list[Pt]:
    """Vastapäivään, alkaen pienimmästä (y, x); peräkkäiset samat ja suoralla olevat välipisteet poistetaan."""
    out: list[Pt] = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) > 1e-9 or abs(out[-1][1] - p[1]) > 1e-9:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-9 and abs(out[0][1] - out[-1][1]) < 1e-9:
        out.pop()
    # suoralla olevat välipisteet
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) < 1e-6:
                out.pop(i)
                changed = True
                break
    if polygon_area(out) < 0:
        out.reverse()
    k = min(range(len(out)), key=lambda i: (out[i][1], out[i][0]))
    return out[k:] + out[:k]


def _canonical(shape: str, U: float, V: float, main_depth: Optional[float], wing_w: Optional[float],
               wing_position: str, wing_offset: Optional[float]) -> tuple[list[Pt], list[tuple[float, float, float, float]]]:
    """(monikulmio, siipien suorakaiteet) kanonisessa kehyksessä. Ensimmäinen suorakaide = päärunko."""
    if shape == "rectangle":
        return [(0, 0), (U, 0), (U, V), (0, V)], [(0, 0, U, V)]
    if main_depth is None or wing_w is None:
        raise ShapeError(f"Muoto {shape} vaatii parametrit main_depth_mm (päärungon syvyys) ja wing_width_mm "
                         "(siiven leveys).")
    d, w = main_depth, wing_w
    if d < MIN_LEG_MM:
        raise ShapeError(f"Päärungon syvyys {d:.0f} mm on liian pieni (vähintään {MIN_LEG_MM:.0f} mm).")
    if w < MIN_LEG_MM:
        raise ShapeError(f"Siiven leveys {w:.0f} mm on liian kapea (vähintään {MIN_LEG_MM:.0f} mm).")
    if V - d < MIN_PROTRUSION_MM:
        raise ShapeError(f"Siipi ulkonee päärungosta vain {V - d:.0f} mm (vähintään {MIN_PROTRUSION_MM:.0f} mm); "
                         "kasvata kokonaismittaa siipien suunnassa tai pienennä main_depth_mm.")
    main = (0.0, 0.0, U, d)
    if shape == "L":
        if U - w < MIN_PROTRUSION_MM:
            raise ShapeError(f"L-muodon siipi ({w:.0f} mm) on lähes koko rungon levyinen ({U:.0f} mm); "
                             f"päärungon on jatkuttava siiven ohi vähintään {MIN_PROTRUSION_MM:.0f} mm.")
        if wing_position == "right":
            return [(0, 0), (U, 0), (U, V), (U - w, V), (U - w, d), (0, d)], [main, (U - w, d, U, V)]
        return [(0, 0), (U, 0), (U, d), (w, d), (w, V), (0, V)], [main, (0, d, w, V)]
    if shape == "T":
        a = (U - w) / 2 if wing_offset is None else wing_offset
        if a < MIN_GAP_MM - 1e-6 or U - (a + w) < MIN_GAP_MM - 1e-6:
            raise ShapeError(f"T-muodon siiven ({a:.0f}…{a + w:.0f} mm) molemmille puolille on jäätävä päärunkoa "
                             f"vähintään {MIN_GAP_MM:.0f} mm (rungon pituus {U:.0f} mm); muuten käytä L-muotoa.")
        return ([(0, 0), (U, 0), (U, d), (a + w, d), (a + w, V), (a, V), (a, d), (0, d)],
                [main, (a, d, a + w, V)])
    if shape == "U":
        if U - 2 * w < MIN_GAP_MM - 1e-6:
            raise ShapeError(f"U-muodon siipien väliin jää {U - 2 * w:.0f} mm (vähintään {MIN_GAP_MM:.0f} mm); "
                             "kavenna siipiä (wing_width_mm) tai levennä rakennusta.")
        return ([(0, 0), (U, 0), (U, V), (U - w, V), (U - w, d), (w, d), (w, V), (0, V)],
                [main, (0, d, w, V), (U - w, d, U, V)])
    raise ShapeError(f"Tuntematon muoto {shape} (rectangle, L, T, U).")


def make_shape(shape: str, width: float, depth: float, *, main_depth: Optional[float] = None,
               wing_width: Optional[float] = None, wing_position: str = "left", wing_offset: Optional[float] = None,
               wing_direction: str = "north") -> ShapeResult:
    """Ulkopintojen monikulmio ja katon siivet. width/depth = kokonaismitat x/y."""
    if wing_direction in ("north", "south"):
        U, V = width, depth
    elif wing_direction in ("east", "west"):
        U, V = depth, width
    else:
        raise ShapeError(f"Tuntematon siipien suunta {wing_direction}.")
    poly, rects = _canonical(shape, U, V, main_depth, wing_width, wing_position, wing_offset)

    def tf(u: float, v: float) -> Pt:
        if wing_direction == "north":
            return (u, v)
        if wing_direction == "south":
            return (u, depth - v)
        if wing_direction == "east":
            return (v, u)
        return (width - v, u)

    def tr(r: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        (ax, ay), (bx, by) = tf(r[0], r[1]), tf(r[2], r[3])
        return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))

    outline = normalize_ccw([tf(u, v) for u, v in poly])
    main_axis: Literal["x", "y"] = "x" if wing_direction in ("north", "south") else "y"
    wing_axis: Literal["x", "y"] = "y" if main_axis == "x" else "x"
    if shape == "rectangle":
        return ShapeResult(outline, [], main_axis)
    wings = [WingRect("A", *tr(rects[0]), main_axis, "main")]
    for i, r in enumerate(rects[1:]):
        wings.append(WingRect(chr(ord("B") + i), *tr(r), wing_axis, "wing"))
    return ShapeResult(outline, wings, main_axis)


def centerline_loop(outline: list[Pt], thickness: list[float]) -> list[tuple[Pt, Pt]]:
    """Ulkopintojen monikulmio (vastapäivään, akselinsuuntaiset sivut) → seinien keskilinjat.

    Sivu i (outline[i] → outline[i+1]) siirretään sisäänpäin thickness[i]/2. Kärki = viereisten siirrettyjen suorien
    leikkaus (toimii sekä kupera- että sisänurkissa)."""
    n = len(outline)

    def offset_line(i: int) -> tuple[str, float]:
        (ax, ay), (bx, by) = outline[i], outline[(i + 1) % n]
        h = thickness[i] / 2
        if abs(ay - by) < 1e-9:      # vaakasivu, sisänormaali vastapäivään kierrettäessä = vasen
            return ("y", ay + (h if bx > ax else -h))
        return ("x", ax + (-h if by > ay else h))

    lines = [offset_line(i) for i in range(n)]

    def corner(i: int) -> Pt:     # kärki i = sivujen i-1 ja i leikkaus
        a, b = lines[i - 1], lines[i]
        x = a[1] if a[0] == "x" else b[1]
        y = a[1] if a[0] == "y" else b[1]
        return (x, y)

    pts = [corner(i) for i in range(n)]
    return [(pts[i], pts[(i + 1) % n]) for i in range(n)]


def point_in_polygon(p: Pt, poly: list[Pt]) -> bool:
    """Säteenheitto (+x-suuntaan). Reunalla olevat pisteet eivät ole määriteltyjä; kutsuja käyttää sisäpisteitä."""
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        if (ay > y) != (by > y):
            xi = ax + (y - ay) * (bx - ax) / (by - ay)
            if xi > x:
                inside = not inside
    return inside

"""Monikulmioapurit (vaihe 2, QA BUG-017/018/022): yksinkertaisuus, sisältyminen toleranssilla, päällekkäisyys ja
rakennuksen ulko-/sisäpinnan ääriviivat ulkoseinistä.

Kaikki puhtaita, deterministisiä funktioita (mm). Ei ulkoisia riippuvuuksia (ei shapelyä).
"""
from __future__ import annotations

from typing import Optional

from .footprint import polygon_area

Pt = tuple[float, float]

_EPS = 1e-9


def _cross(o: Pt, a: Pt, b: Pt) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(p: Pt, a: Pt, b: Pt, tol: float = 1e-6) -> bool:
    return dist_point_segment(p, a, b) <= tol


def dist_point_segment(p: Pt, a: Pt, b: Pt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 <= _EPS:
        return ((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    qx, qy = a[0] + t * dx, a[1] + t * dy
    return ((p[0] - qx) ** 2 + (p[1] - qy) ** 2) ** 0.5


def dist_to_boundary(p: Pt, poly: list[Pt]) -> float:
    n = len(poly)
    return min(dist_point_segment(p, poly[i], poly[(i + 1) % n]) for i in range(n))


def _segments_touch(a: Pt, b: Pt, c: Pt, d: Pt) -> bool:
    """Leikkaavatko tai koskettavatko janat ab ja cd (myös kollineaarinen limitys)."""
    d1, d2 = _cross(c, d, a), _cross(c, d, b)
    d3, d4 = _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True
    return (_on_segment(a, c, d) or _on_segment(b, c, d) or _on_segment(c, a, b) or _on_segment(d, a, b))


def dedupe(pts: list[Pt], tol: float = 1e-6) -> list[Pt]:
    """Poistaa peräkkäiset samat pisteet (myös viimeisen = ensimmäinen)."""
    out: list[Pt] = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) > tol or abs(out[-1][1] - p[1]) > tol:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) <= tol and abs(out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def is_simple(pts: list[Pt]) -> bool:
    """Yksinkertainen monikulmio: ≥ 3 eri kärkeä, ei-vierekkäiset sivut eivät kosketa toisiaan eivätkä vierekkäiset
    sivut limity (paluu samaa suoraa pitkin)."""
    p = dedupe(pts)
    n = len(p)
    if n < 3:
        return False
    edges = [(p[i], p[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        a, b = edges[i]
        for j in range(i + 1, n):
            c, d = edges[j]
            if j == i + 1 or (i == 0 and j == n - 1):
                # vierekkäiset: yhteinen kärki; kielletään vain taaksepäin limittyvä sivu
                shared = b if j == i + 1 else a
                other_i = a if j == i + 1 else b
                other_j = d if j == i + 1 else c
                if abs(_cross(shared, other_i, other_j)) <= 1e-6:
                    vx, vy = other_i[0] - shared[0], other_i[1] - shared[1]
                    wx, wy = other_j[0] - shared[0], other_j[1] - shared[1]
                    if vx * wx + vy * wy > 0:
                        return False
                continue
            if _segments_touch(a, b, c, d):
                return False
    return True


def point_in_polygon(p: Pt, poly: list[Pt]) -> bool:
    """Säteenheitto; reunalla olevat pisteet määrittelemättömiä (käytä `inside_tol`)."""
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


def inside_tol(p: Pt, poly: list[Pt], tol: float) -> bool:
    """Piste on monikulmion sisällä tai enintään `tol` päässä sen reunasta."""
    return dist_to_boundary(p, poly) <= tol or point_in_polygon(p, poly)


def polygon_within(inner: list[Pt], region: list[Pt], tol: float) -> bool:
    """Onko `inner` kokonaan alueen `region` sisällä toleranssilla `tol` (mm).

    Kärjet tarkistetaan, ja jokainen sivu pilkotaan alueen reunojen leikkauskohdista; jokaisen osan keskipiste
    tarkistetaan. Näin myös sivu, joka käy alueen ulkopuolella kärkien välissä (esim. U-muodon piha), havaitaan."""
    p = dedupe(inner)
    n, m = len(p), len(region)
    for v in p:
        if not inside_tol(v, region, tol):
            return False
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ts = [0.0, 1.0]
        for j in range(m):
            c, d = region[j], region[(j + 1) % m]
            ex, ey = d[0] - c[0], d[1] - c[1]
            den = dx * ey - dy * ex
            if abs(den) <= _EPS:
                continue
            t = ((c[0] - a[0]) * ey - (c[1] - a[1]) * ex) / den
            u = ((c[0] - a[0]) * dy - (c[1] - a[1]) * dx) / den
            if 0.0 < t < 1.0 and -1e-9 <= u <= 1.0 + 1e-9:
                ts.append(t)
        ts.sort()
        for t0, t1 in zip(ts, ts[1:]):
            if t1 - t0 <= 1e-12:
                continue
            tm = (t0 + t1) / 2
            if not inside_tol((a[0] + tm * dx, a[1] + tm * dy), region, tol):
                return False
    return True


# ---------------------------------------------------------------- päällekkäisyys (alue on akselinsuuntainen)

def _clip_convex(subject: list[Pt], x0: float, y0: float, x1: float, y1: float) -> list[Pt]:
    """Sutherland–Hodgman: mielivaltainen (yksinkertainen) monikulmio leikattuna suorakaiteella."""
    def clip(poly: list[Pt], inside, inter) -> list[Pt]:
        out: list[Pt] = []
        if not poly:
            return out
        prev = poly[-1]
        for cur in poly:
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
            prev = cur
        return out

    def ix(xc):
        return lambda a, b: (xc, a[1] + (b[1] - a[1]) * (xc - a[0]) / (b[0] - a[0]))

    def iy(yc):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (yc - a[1]) / (b[1] - a[1]), yc)

    poly = subject
    poly = clip(poly, lambda p: p[0] >= x0, ix(x0))
    poly = clip(poly, lambda p: p[0] <= x1, ix(x1))
    poly = clip(poly, lambda p: p[1] >= y0, iy(y0))
    poly = clip(poly, lambda p: p[1] <= y1, iy(y1))
    return poly


def overlap_area_orthogonal(poly: list[Pt], region: list[Pt], tol: float) -> float:
    """Monikulmion `poly` ja akselinsuuntaisen alueen `region` (esim. rakennuksen ulkoääriviiva) päällekkäinen ala, mm².

    Alue jaetaan ruudukoksi kärkien x/y-koordinaateista; alueen reunalla olevia ruudun sivuja siirretään `tol` verran
    sisään, joten reunaa vasten oleva tai alle `tol` limittyvä monikulmio ei ole päällekkäin."""
    xs = sorted({q[0] for q in region})
    ys = sorted({q[1] for q in region})
    inside = [[point_in_polygon(((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2), region)
               for j in range(len(ys) - 1)] for i in range(len(xs) - 1)]

    def cell(i: int, j: int) -> bool:
        return 0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1 and inside[i][j]

    total = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            if not inside[i][j]:
                continue
            x0 = xs[i] + (0.0 if cell(i - 1, j) else tol)
            x1 = xs[i + 1] - (0.0 if cell(i + 1, j) else tol)
            y0 = ys[j] + (0.0 if cell(i, j - 1) else tol)
            y1 = ys[j + 1] - (0.0 if cell(i, j + 1) else tol)
            if x1 <= x0 or y1 <= y0:
                continue
            c = _clip_convex(list(poly), x0, y0, x1, y1)
            if len(c) >= 3:
                total += abs(polygon_area(c))
    return total


# ---------------------------------------------------------------- rakennuksen ääriviivat ulkoseinistä

def _offset_loop(center: list[Pt], half: list[float], sign: float) -> list[Pt]:
    """Akselinsuuntainen keskilinjasilmukka (vastapäivään) → sivut siirretty `sign * half[i]` ulospäin."""
    n = len(center)
    lines: list[tuple[str, float]] = []
    for i in range(n):
        (ax, ay), (bx, by) = center[i], center[(i + 1) % n]
        h = sign * half[i]
        if abs(ay - by) < 1e-9:      # vaakasivu; ulkonormaali vastapäivään kierrettäessä = oikea
            lines.append(("y", ay - (h if bx > ax else -h)))
        else:
            lines.append(("x", ax + (h if by > ay else -h)))
    pts: list[Pt] = []
    for i in range(n):
        a, b = lines[i - 1], lines[i]
        x = a[1] if a[0] == "x" else b[1]
        y = a[1] if a[0] == "y" else b[1]
        pts.append((x, y))
    return pts


def exterior_loop(walls: list[tuple[Pt, Pt, float]], tol: float = 1.0) -> Optional[tuple[list[Pt], list[Pt]]]:
    """Ulkoseinien keskilinjoista (alku, loppu, paksuus) rakennuksen (ulkopinta, sisäpinta) -monikulmiot.

    Edellyttää, että akselinsuuntaiset ulkoseinät muodostavat yhden suljetun silmukan (jokaisessa päätepisteessä
    tasan kaksi seinää). Samalla suoralla peräkkäin olevat eri paksuiset seinät tai avoin kehä → None."""
    if len(walls) < 3:
        return None
    for (a, b, _) in walls:
        if abs(a[0] - b[0]) >= tol and abs(a[1] - b[1]) >= tol:
            return None      # vino seinä
    keys: list[Pt] = []

    def key(p: Pt) -> int:
        for i, k in enumerate(keys):
            if abs(k[0] - p[0]) <= tol and abs(k[1] - p[1]) <= tol:
                return i
        keys.append(p)
        return len(keys) - 1

    adj: dict[int, list[tuple[int, int]]] = {}
    for wi, (a, b, _) in enumerate(walls):
        ka, kb = key(a), key(b)
        if ka == kb:
            return None
        adj.setdefault(ka, []).append((wi, kb))
        adj.setdefault(kb, []).append((wi, ka))
    if any(len(v) != 2 for v in adj.values()):
        return None
    # kulje silmukka seinästä 0
    order: list[tuple[int, int]] = []     # (pisteen avain, seinä siitä seuraavaan)
    start = key(walls[0][0])
    cur, used = start, set()
    while True:
        nxt = next(((wi, k) for wi, k in adj[cur] if wi not in used), None)
        if nxt is None:
            break
        used.add(nxt[0])
        order.append((cur, nxt[0]))
        cur = nxt[1]
        if cur == start:
            break
    if len(used) != len(walls) or cur != start:
        return None      # useampi erillinen silmukka
    pts = [keys[k] for k, _ in order]
    half = [walls[wi][2] / 2 for _, wi in order]
    if polygon_area(pts) < 0:
        n = len(pts)
        # käännetyn silmukan sivu k = pts[n-1-k] → pts[n-2-k] = alkuperäinen sivu n-2-k
        half = [half[(n - 2 - k) % n] for k in range(n)]
        pts = pts[::-1]
    # yhdistä suoralla olevat peräkkäiset sivut (sama paksuus); muuten None
    changed = True
    while changed and len(pts) > 3:
        changed = False
        n = len(pts)
        for i in range(n):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
            if abs(_cross(a, b, c)) < 1e-6:
                if abs(half[i - 1] - half[i]) > 1e-6:
                    return None
                pts.pop(i)
                half.pop(i)
                changed = True
                break
    if len(pts) < 4:
        return None
    outer = _offset_loop(pts, half, 1.0)
    inner = _offset_loop(pts, half, -1.0)
    if not is_simple(outer) or not is_simple(inner) or polygon_area(inner) <= 0:
        return None
    return outer, inner

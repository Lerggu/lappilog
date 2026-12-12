"""Simulaattorin deterministinen huonesijoittelu suorakulmaiselle rakennukselle (luonnosoletus).

Tämä EI ole suunnittelusääntö eikä valmistajatietoa: se on dokumentoitu, toistettava oletusjako
(docs/AI_AGENTS.md §6), jonka simulaattori muuntaa validoitujen työkalujen kutsuiksi
(`add_interior_wall`, `create_room`). Moottori validoi seinät ja laskee lopulliset tulokset; käyttäjä voi
muuttaa jakoa. Sama syöte tuottaa saman jaon.

Jako:
- Huoneet (makuuhuoneet, sauna, pesuhuone, WC, eteinen, varasto, työhuone) sijoitetaan "huonekaistaan"
  rakennuksen pitkän sivun viereen (pitkä sivu y-suunnassa → itäsivu, x-suunnassa → pohjoissivu).
  Kaistan syvyys keskilinjoin = round100(clamp(0,45 × lyhyt ulkomitta, 2 400, 3 600)) mm ulkoseinän keskilinjasta;
  jos oleskelutilalle jäisi alle 2 400 mm, kaistaa kavennetaan (vähintään 2 000 mm), muuten jako hylätään.
- Kaista jaetaan tasan huoneiden kesken (keskilinjat 10 mm tarkkuudella). Huoneen keskilinjaleveys ≥ 2 000 mm;
  jos kaikki eivät mahdu, loput sijoitetaan vastakkaisen pitkän sivun kaistaan, jos väliin jää ≥ 2 400 mm
  oleskelutilaa. Muuten sijoittelu hylätään (simulaattori kertoo syyn).
- Loppuosa on oleskelutila (olohuone/keittiö/tupa, jos pyydetty, muuten "oleskelutila").
- Huoneen monikulmio = sisäpinnat (ulkoseinän sisäpinta t, väliseinän pinta ± t_int/2).
"""
from __future__ import annotations

from dataclasses import dataclass, field

LIVING_FUNCTIONS = ("olohuone", "keittiö")
MIN_ROOM_C = 2000.0      # huoneen leveys keskilinjoin vähintään
MIN_LIVING = 2400.0      # oleskelutilan leveys (keskilinjasta ulkoseinän keskilinjaan / kaistojen välissä) vähintään
MIN_BAND = 2000.0        # huonekaistan syvyys keskilinjoin vähintään


def _r10(v: float) -> float:
    return float(int(round(v / 10.0)) * 10)


def _r100(v: float) -> float:
    return float(int(round(v / 100.0)) * 100)


@dataclass
class RoomPlan:
    name: str
    function: str
    polygon: list[tuple[float, float]]

    @property
    def area_m2(self) -> float:
        a = 0.0
        p = self.polygon
        for i in range(len(p)):
            a += p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1]
        return abs(a) / 2e6


@dataclass
class Layout:
    walls: list[tuple[tuple[float, float], tuple[float, float]]] = field(default_factory=list)
    rooms: list[RoomPlan] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def plan_rooms(width: float, depth: float, t_ext: float, t_int: float,
               rooms: list[tuple[str, str]]) -> Layout | str:
    """Palauttaa väliseinät (keskilinjat, alku → loppu) ja huoneet, tai virheviestin (str).

    Ulkopinnat 0..width × 0..depth (kuten create_building), ulkoseinien keskilinjat t_ext/2 sisällä.
    """
    living = [r for r in rooms if r[1] in LIVING_FUNCTIONS]
    band = [r for r in rooms if r[1] not in LIVING_FUNCTIONS]
    if not band:
        return "Pyydetyt tilat ovat oleskelutiloja; erillisiä huoneita ei tarvitse jakaa väliseinillä."
    swap = width > depth          # kanoninen kehys: pitkä sivu v-akselilla (u = lyhyt, v = pitkä)
    U, V = (depth, width) if swap else (width, depth)
    h = t_ext / 2
    span = V - t_ext                                    # pitkän sivun keskilinjaväli
    band_c = _r100(min(max(0.45 * U, 2400.0), 3600.0))  # kaistan syvyys keskilinjoista
    if U - t_ext - band_c < MIN_LIVING:                  # kapea rakennus: kavenna kaistaa (≥ MIN_BAND)
        band_c = float(int((U - t_ext - MIN_LIVING) // 100) * 100)
    per_band = int(span // MIN_ROOM_C)
    if per_band < 1 or band_c < MIN_BAND:
        return (f"Rakennus {width:.0f} × {depth:.0f} mm on liian pieni huonejaolle "
                "(huonekaista ja oleskelutila eivät mahdu).")
    bands = [band[:per_band]]
    if len(band) > per_band:
        rest = band[per_band:]
        if len(rest) > per_band or U - t_ext - 2 * band_c < MIN_LIVING:
            return (f"{len(band)} huonetta ei mahdu rakennukseen {width:.0f} × {depth:.0f} mm "
                    f"(enintään {per_band} huonetta sivua kohden, huoneen leveys ≥ {MIN_ROOM_C:.0f} mm). "
                    "Suurenna rakennusta tai vähennä huoneita.")
        bands.append(rest)

    lay = Layout()
    walls_uv: list[tuple[tuple[float, float], tuple[float, float]]] = []
    rooms_uv: list[tuple[str, str, float, float, float, float]] = []   # name, fn, u0, v0, u1, v1 (sisäpinnat)
    # kaista 1: u:n suurempi pää (itä / pohjoinen), kaista 2: pienempi pää
    u_lines = []
    for bi, members in enumerate(bands):
        if bi == 0:
            uc = _r10(U - h - band_c)
            u_in, u_out = uc + t_int / 2, U - t_ext          # huoneen u-väli
        else:
            uc = _r10(h + band_c)
            u_in, u_out = t_ext, uc - t_int / 2
        u_lines.append(uc)
        walls_uv.append(((uc, h), (uc, V - h)))
        n = len(members)
        cuts = [_r10(h + span * k / n) for k in range(1, n)]
        lo_u, hi_u = (uc, U - h) if bi == 0 else (h, uc)
        for c in cuts:
            walls_uv.append(((lo_u, c), (hi_u, c)))
        edges = [h] + cuts + [V - h]
        for k, (name, fn) in enumerate(members):
            v0 = t_ext if k == 0 else edges[k] + t_int / 2
            v1 = V - t_ext if k == n - 1 else edges[k + 1] - t_int / 2
            rooms_uv.append((name, fn, min(u_in, u_out), v0, max(u_in, u_out), v1))
    # oleskelutila
    lu0 = (u_lines[1] + t_int / 2) if len(u_lines) > 1 else t_ext
    lu1 = u_lines[0] - t_int / 2
    if living:
        lname = " ja ".join(dict.fromkeys(n for n, _ in living))
        lfn = living[0][1]
    else:
        lname, lfn = "oleskelutila", "olohuone"
        lay.notes.append("Muu tila nimettiin oleskelutilaksi.")
    rooms_uv.append((lname, lfn, lu0, t_ext, lu1, V - t_ext))

    def xy(u: float, v: float) -> tuple[float, float]:
        return (v, u) if swap else (u, v)

    for (a, b) in walls_uv:
        lay.walls.append((xy(*a), xy(*b)))
    for name, fn, u0, v0, u1, v1 in rooms_uv:
        pts = [xy(u0, v0), xy(u1, v0), xy(u1, v1), xy(u0, v1)]
        if swap:                       # säilytä vastapäivään-järjestys peilauksen jälkeen
            pts = [pts[0], pts[3], pts[2], pts[1]]
        lay.rooms.append(RoomPlan(name, fn, [(round(x, 1), round(y, 1)) for x, y in pts]))
    side = ("pohjois" if swap else "itä") + ("- ja " + ("etelä" if swap else "länsi") if len(bands) > 1 else "")
    lay.notes.insert(0, f"Huoneet sijoitettiin {side}sivun huonekaistaan (syvyys {band_c:.0f} mm keskilinjoista), "
                        f"väliseinät {t_int:.0f} mm. Jako on simulaattorin luonnosoletus; voit siirtää seiniä.")
    return lay


"""Pakkaus nippuihin asennusjärjestyksessä ja kuormasuunnittelu.

Paino = tilavuus × tiheys; tiheys on null (OQ-V-004), joten paino on None ja suunnitelma `draft`-tilassa
(painorajaa ei voida tarkistaa). Tilavuus on nimellinen valmis tilavuus (ei aihiotilavuus).
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from ..model import Log


class Bundle(BaseModel):
    number: int
    floor_id: str
    log_ids: list[str]
    log_numbers: list[int]
    assembly_from: int
    assembly_to: int
    max_length_mm: float
    volume_m3: float
    weight_kg: Optional[float]       # None, jos jonkin hirren paino puuttuu
    over_limit: bool = False         # BUG-041: nippu ylittää tilavuus-/painorajan jo yksinäänkin (yksittäinen hirsi)


class PackingPlan(BaseModel):
    bundles: list[Bundle]
    logs_total: int
    volume_m3: float
    weight_kg: Optional[float]
    draft: bool                      # True, jos paino puuttuu
    notes: list[str] = []


def plan_bundles(logs: list[Log], *, max_logs_per_bundle: int = 20, max_bundle_volume_m3: Optional[float] = None,
                 max_bundle_weight_kg: Optional[float] = None) -> PackingPlan:
    """Peräkkäinen täyttö asennusjärjestyksessä; uusi nippu kerroksen vaihtuessa tai rajan ylittyessä."""
    if max_logs_per_bundle < 1:
        raise ValueError("max_logs_per_bundle >= 1")
    ordered = sorted(logs, key=lambda l: (l.assembly_order, l.number, l.id))
    bundles: list[Bundle] = []
    cur: list[Log] = []
    notes: list[str] = []

    def vol(ls): return sum(l.volume_m3 for l in ls)

    def wt(ls):
        return None if any(l.weight_kg is None for l in ls) else sum(l.weight_kg for l in ls)

    def _over(ls) -> bool:
        w = wt(ls)
        return bool((max_bundle_volume_m3 is not None and vol(ls) > max_bundle_volume_m3 + 1e-12)
                    or (max_bundle_weight_kg is not None and w is not None and w > max_bundle_weight_kg + 1e-9))

    def flush():
        if not cur:
            return
        bundles.append(Bundle(number=len(bundles) + 1, floor_id=cur[0].floor_id, log_ids=[l.id for l in cur],
                              log_numbers=[l.number for l in cur], assembly_from=cur[0].assembly_order,
                              assembly_to=cur[-1].assembly_order, max_length_mm=max(l.length_mm for l in cur),
                              volume_m3=round(vol(cur), 6), weight_kg=None if wt(cur) is None else round(wt(cur), 3),
                              over_limit=_over(cur)))
        cur.clear()

    for lg in ordered:
        if cur:
            nxt = cur + [lg]
            over = (len(nxt) > max_logs_per_bundle or lg.floor_id != cur[0].floor_id
                    or (max_bundle_volume_m3 is not None and vol(nxt) > max_bundle_volume_m3)
                    or (max_bundle_weight_kg is not None and wt(nxt) is not None and wt(nxt) > max_bundle_weight_kg))
            if over:
                flush()
        cur.append(lg)
    flush()
    over = [b.number for b in bundles if b.over_limit]
    if over:
        notes.append("Nippu ylittää tilavuus- tai painorajan jo yksinäänkin (yksittäinen hirsi ei mahdu rajaan): nipun numerot "
                     + ", ".join(str(n) for n in over[:50]) + (" …" if len(over) > 50 else "") + ".")
    if max_bundle_weight_kg is not None and any(l.weight_kg is None for l in ordered):
        notes.append("Nippujen painorajaa ei voitu tarkistaa: hirsien paino puuttuu (tiheys null, OQ-V-004).")
    tw = None if any(b.weight_kg is None for b in bundles) or not bundles else round(sum(b.weight_kg for b in bundles), 3)
    return PackingPlan(bundles=bundles, logs_total=len(ordered), volume_m3=round(sum(b.volume_m3 for b in bundles), 6),
                       weight_kg=tw, draft=tw is None and bool(bundles), notes=notes)


class LoadLimits(BaseModel):
    max_length_mm: float
    max_weight_kg: float
    max_volume_m3: float


class Load(BaseModel):
    load_no: int
    bundle_numbers: list[int]
    logs_count: int
    max_length_mm: float
    volume_m3: float
    weight_kg: Optional[float]
    over_limit: bool = False         # yksittäinen nippu ylittää rajan yksinäänkin
    notes: list[str] = []


def plan_loads(plan: PackingPlan, limits: LoadLimits) -> tuple[list[Load], list[str]]:
    """Jakaa nipuet kuormiin asennusjärjestyksessä (next-fit; järjestys säilyy: kuorma 1 sisältää ensin tarvittavat).
    Palauttaa (kuormat, huomiot). Paino puuttuu → painoraja tarkistamatta (huomio)."""
    notes: list[str] = []
    loads: list[Load] = []
    cur: list[Bundle] = []

    def tot(bs):
        w = None if any(b.weight_kg is None for b in bs) else sum(b.weight_kg for b in bs)
        return max(b.max_length_mm for b in bs), sum(b.volume_m3 for b in bs), w

    def fits(bs) -> bool:
        ln, v, w = tot(bs)
        return ln <= limits.max_length_mm and v <= limits.max_volume_m3 + 1e-12 and \
            (w is None or w <= limits.max_weight_kg + 1e-9)

    def flush():
        if not cur:
            return
        ln, v, w = tot(cur)
        over = not fits(cur)
        ld = Load(load_no=len(loads) + 1, bundle_numbers=[b.number for b in cur],
                  logs_count=sum(len(b.log_ids) for b in cur), max_length_mm=ln, volume_m3=round(v, 6),
                  weight_kg=None if w is None else round(w, 3), over_limit=over,
                  notes=["Nippu ylittää kuorman rajan yksinäänkin."] if over else [])
        loads.append(ld)
        cur.clear()

    for b in plan.bundles:
        if cur and not fits(cur + [b]):
            flush()
        cur.append(b)
    flush()
    if any(l.weight_kg is None for l in loads):
        notes.append("Painorajaa ei voitu tarkistaa: hirsien paino puuttuu (tiheys null, OQ-V-004). Kuormajako on luonnos.")
    if any(l.over_limit for l in loads):
        notes.append("Vähintään yksi nippu ylittää kuorman rajan: pienennä nippua tai muuta rajoja.")
    return loads, notes

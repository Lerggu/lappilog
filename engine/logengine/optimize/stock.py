"""Katkaisuoptimointi varastopätkillä: varastossa olevat aihiot/ylijäämäpätkät käytetään ennen uusia aihioita.

`optimize_with_inventory` ei muuta `optimize_cutting`-funktiota: varastopätkät täytetään ensin deterministisellä
ahneella haulla (lyhin pätkä ensin, suurin mahtuva hirsi ensin), ja jäljelle jäävät hirret optimoidaan normaalisti
uusille aihioille (`optimize_cutting`). Tyhjä varasto → sama suunnitelma kuin `optimize_cutting`. Sama syöte → sama tulos.
Mitat mm, tilavuudet m³ (kuten cutting.py); varastoerä ei sisällä hintaa, joten säästöä euroina ei lasketa.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from ..library import profile as _profile, raw_material as _raw
from ..model import CutPiece, CuttingParams, CuttingPlan, Library, Log
from .capacity import bar_capacity_units, piece_units
from .cutting import optimize_cutting


class InventoryPiece(BaseModel):
    """Varastoerä: `quantity` samanpituista pätkää samaa aihiota. `profile_id` rajaa käytön yhteen profiiliin."""
    id: str
    raw_material_id: str
    length_mm: float
    quantity: int = 1
    profile_id: Optional[str] = None


class InventoryBar(BaseModel):
    id: str                          # "<item_id>#<n>"
    inventory_item_id: str
    raw_material_id: str
    profile_id: str
    stock_length_mm: float
    pieces: list[CutPiece]
    waste_mm: float
    offcut_mm: float
    offcut_reusable: bool


class StockAwarePlan(BaseModel):
    plan: CuttingPlan                # vain uudet aihiot (ostettavat)
    inventory_bars: list[InventoryBar]
    new_bars: int
    inventory_bars_used: int
    inventory_used: dict[str, int]   # item_id -> käytetyt kappaleet
    pieces_from_inventory: int
    reusable_offcuts: list[dict]     # [{source: "inventory"|"new", bar_id, raw_material_id, length_mm}] palautettavissa varastoon


def optimize_with_inventory(logs: list[Log], library: Library, params: CuttingParams = CuttingParams(),
                            inventory: Optional[list[InventoryPiece]] = None,
                            bar_price_eur: Optional[dict[str, float]] = None,
                            time_limit_s: float = 5.0) -> StockAwarePlan:
    inv = [i for i in (inventory or []) if i.quantity > 0 and i.length_mm > 0]
    inv_bars: list[InventoryBar] = []
    used: dict[str, int] = {}
    placed: set[str] = set()

    groups: dict[str, list[Log]] = {}
    for lg in sorted(logs, key=lambda l: (l.number, l.id)):
        groups.setdefault(lg.profile_id, []).append(lg)

    for prof_id in sorted(groups):
        try:
            prof = _profile(library, prof_id)
            raw = _raw(library, prof.raw_material_id)
        except KeyError:
            continue      # optimize_cutting raportoi UNKNOWN_PROFILE
        cands = [i for i in inv if i.raw_material_id == raw.id and (i.profile_id in (None, prof_id))]
        if not cands:
            continue
        instances: list[tuple[float, str, int]] = []
        for it in cands:
            for n in range(1, it.quantity + 1):
                instances.append((it.length_mm, it.id, n))
        instances.sort()
        remaining = sorted(groups[prof_id], key=lambda l: (-l.length_mm, l.id))
        remaining = [l for l in remaining if l.id not in placed]
        for length, item_id, n in instances:
            if not remaining:
                break
            cap = bar_capacity_units(length, params.end_allowance_mm)
            load = 0
            chosen: list[Log] = []
            for lg in list(remaining):
                w = piece_units(lg.length_mm, params.kerf_mm)
                if load + w <= cap:
                    chosen.append(lg)
                    load += w
            if not chosen:
                continue
            for lg in chosen:
                remaining.remove(lg)
                placed.add(lg.id)
            off = params.end_allowance_mm
            cps = []
            for lg in chosen:
                cps.append(CutPiece(log_id=lg.id, length_mm=lg.length_mm, offset_mm=off))
                off += lg.length_mm + params.kerf_mm
            waste = 2 * params.end_allowance_mm + len(chosen) * params.kerf_mm
            offcut = max(length - waste - sum(l.length_mm for l in chosen), 0.0)
            inv_bars.append(InventoryBar(
                id=f"{item_id}#{n}", inventory_item_id=item_id, raw_material_id=raw.id, profile_id=prof_id,
                stock_length_mm=length, pieces=cps, waste_mm=waste, offcut_mm=offcut,
                offcut_reusable=offcut >= params.min_reusable_offcut_mm))
            used[item_id] = used.get(item_id, 0) + 1

    rest = [lg for lg in logs if lg.id not in placed]
    plan = optimize_cutting(rest, library, params, bar_price_eur, time_limit_s)
    reusable: list[dict] = []
    for b in inv_bars:
        if b.offcut_reusable:
            reusable.append({"source": "inventory", "bar_id": b.id, "raw_material_id": b.raw_material_id,
                             "length_mm": round(b.offcut_mm, 2)})
    for b in plan.bars:
        if b.offcut_reusable:
            reusable.append({"source": "new", "bar_id": b.id, "raw_material_id": b.raw_material_id,
                             "length_mm": round(b.offcut_mm, 2)})
    return StockAwarePlan(plan=plan, inventory_bars=inv_bars, new_bars=len(plan.bars),
                          inventory_bars_used=len(inv_bars), inventory_used=dict(sorted(used.items())),
                          pieces_from_inventory=sum(len(b.pieces) for b in inv_bars), reusable_offcuts=reusable)

"""Komponenttikirjasto (ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, lauteet) – docs/API.md, docs/COMPONENTS.md.

Kirjasto on julkista tuotetietoa kaikille kirjautuneille. `price_eur` on lähteen julkinen vähittäishinta
(`price_status` kertoo lähteen); null = ei julkinen. Sisäisiä hinnastoja ei palauteta. Haku ja suodatus tehdään
engine-paketissa (`logengine.components.list_components`); tämä reitti vain sivuttaa.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from logengine.components import CATEGORIES, FINISH_SUBCATEGORIES, find_component, list_components, components_of
from logengine.ops import run_list_templates, ToolError

from ..auth import Ctx, get_ctx
from ..errors import ApiError, not_found
from ..services import engine as eng

router = APIRouter(prefix="/api", tags=["components"])

# Kategoriat suoraan moottorista; wall_stain / interior_stain = finishes + alikategoria (kuten list_components-työkalussa).
CATEGORY_NAMES = tuple(CATEGORIES) + tuple(FINISH_SUBCATEGORIES)


def library_info(manufacturer: str = "vaara") -> dict[str, Any]:
    comps = components_of(eng.library(manufacturer))
    return {"manufacturer": manufacturer, "version": comps.version, "digest": comps.digest,
            "catalogs": [c.model_dump(mode="json") for c in comps.catalogs],
            "load_issues": len(comps.load_issues)}


@router.get("/components")
def get_components(category: Optional[str] = Query(None, max_length=40, description="Kategoria; puuttuessa kaikki"),
                   type: Optional[str] = Query(None, max_length=40),
                   manufacturer: Optional[str] = Query(None, max_length=100),
                   status: Optional[str] = Query(None, max_length=40),
                   use: Optional[str] = Query(None, max_length=40),
                   min_power_kw: Optional[float] = Query(None, ge=0, le=100),
                   max_power_kw: Optional[float] = Query(None, ge=0, le=100),
                   room_volume_m3: Optional[float] = Query(None, ge=0, le=1000),
                   width_mm: Optional[float] = Query(None, ge=100, le=10000),
                   height_mm: Optional[float] = Query(None, ge=100, le=10000),
                   subcategory: Optional[str] = Query(None, max_length=40, description="finishes: wall_stain | interior_stain"),
                   pitch_deg: Optional[float] = Query(None, ge=0, le=90, description="roofing: sallii kattokaltevuuden"),
                   color: Optional[str] = Query(None, min_length=1, max_length=60, description="väri (koodi tai nimi, osa)"),
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=100000),
                   ctx: Ctx = Depends(get_ctx)):
    if category is not None and category not in CATEGORY_NAMES:
        raise ApiError(422, "VALIDATION_ERROR", f"Tuntematon kategoria '{category}' (sallitut: "
                                                f"{', '.join(CATEGORY_NAMES)}).")
    lib = eng.library()
    cats = [category] if category else list(CATEGORIES)
    items: list[dict] = []
    for c in cats:
        r = list_components(lib, c, type=type, manufacturer=manufacturer, status=status, use=use,
                            min_power_kw=min_power_kw, max_power_kw=max_power_kw, room_volume_m3=room_volume_m3,
                            width_mm=width_mm, height_mm=height_mm, subcategory=subcategory, pitch_deg=pitch_deg,
                            color=color, limit=100000)
        items += [{"library_category": r["category"], **it} for it in r["items"]]
    total = len(items)
    return {"library": library_info(), "total": total, "limit": limit, "offset": offset,
            "items": items[offset: offset + limit]}


@router.get("/components/{component_id}")
def get_component(component_id: str, ctx: Ctx = Depends(get_ctx)):
    lib = eng.library()
    cat, item = find_component(lib, component_id)
    if item is None:
        raise not_found("Komponenttia")
    return {"library": library_info(), "library_category": cat, "item": item.model_dump(mode="json")}


@router.get("/templates")
def get_templates(category: Optional[str] = Query(None, max_length=40), ctx: Ctx = Depends(get_ctx)):
    """Pohjamallit (moottorin list_templates): `{total, items: [{id, name, description, category, defaults, params,
    preview}], unsupported}`. Uusi projekti pohjamallista: POST /api/projects {from_template}."""
    try:
        return run_list_templates({"category": category} if category else {})
    except ToolError as e:
        raise ApiError(422, "VALIDATION_ERROR", e.message) from None

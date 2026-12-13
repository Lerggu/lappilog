"""Moottorin kutsut ja välimuistit. Laskenta tehdään aina engine-paketissa (logengine), ei täällä.

Välimuistit ovat prosessikohtaisia ja avaimena on spec_hash (spec + kirjastoversio), joten ne eivät voi
palauttaa vanhentunutta tulosta: sama hash → sama malli (determinismi, docs/GEOMETRY_ENGINE.md).
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from collections import OrderedDict
from functools import lru_cache
from typing import Any, Optional

from logengine.countries import standard_vat_pct
from logengine.costs import MissingPriceError, bar_prices, calculate_costs, load_pricing
from logengine.generate import generate_model, spec_hash
from logengine.library import DEFAULT_DIR, load_library
from logengine.model import BuildingSpec, CuttingParams, GeneratedModel, Library, OpeningKind, Severity
from logengine.optimize import material_balance, optimize_cutting
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import PriceList
from ..errors import ApiError
from ..ratelimit import heavy_compute

_MANUF_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")


class _LRU:
    def __init__(self, size: int):
        self.size = size
        self.d: OrderedDict = OrderedDict()
        self.lock = threading.Lock()

    def get(self, k):
        with self.lock:
            if k in self.d:
                self.d.move_to_end(k)
                return self.d[k]
        return None

    def put(self, k, v):
        with self.lock:
            self.d[k] = v
            self.d.move_to_end(k)
            while len(self.d) > self.size:
                self.d.popitem(last=False)


_models = _LRU(128)
_materials = _LRU(64)


def _check_manufacturer(manufacturer: str) -> None:
    if not _MANUF_RE.match(manufacturer) or not (DEFAULT_DIR / manufacturer / "profiles.json").is_file():
        raise ApiError(404, "NOT_FOUND", f"Valmistajan kirjastoa '{manufacturer}' ei löydy.")


@lru_cache(maxsize=8)
def library(manufacturer: str = "vaara") -> Library:
    _check_manufacturer(manufacturer)
    return load_library(manufacturer)


@lru_cache(maxsize=8)
def library_raw(manufacturer: str = "vaara") -> dict[str, Any]:
    """Kirjasto lähdemetatietoineen (_meta, _sources) käyttöliittymälle."""
    _check_manufacturer(manufacturer)
    root = DEFAULT_DIR / manufacturer
    prof = json.loads((root / "profiles.json").read_text(encoding="utf-8"))
    raw = json.loads((root / "raw_materials.json").read_text(encoding="utf-8"))
    return {
        "manufacturer": manufacturer,
        "version": str(prof.get("library_version", "unknown")),
        "profiles": prof["profiles"],
        "raw_materials": raw["raw_materials"],
        "_meta": {"profiles": prof.get("_meta"), "raw_materials": raw.get("_meta")},
    }


@lru_cache(maxsize=8)
def file_pricing(manufacturer: str) -> dict:
    return load_pricing(manufacturer)


def pricing(db: Session, org_id: Optional[uuid.UUID], manufacturer: str, country: Optional[str] = None) -> dict:
    """Hinnasto: organisaation oma (uusin) → yleinen tietokannassa (uusin) → manufacturers/<id>/pricing.json.
    Vaihe 5: `country` annettaessa ALV-kanta on maaprofiilin vakiokanta (jos profiili tuntee sen), muuten hinnaston."""
    q = (select(PriceList).where(PriceList.manufacturer == manufacturer,
                                 or_(PriceList.organization_id == org_id, PriceList.organization_id.is_(None)))
         .order_by(PriceList.organization_id.is_(None), PriceList.created_at.desc()))
    pl = db.scalars(q).first()
    data = pl.data if pl is not None else file_pricing(manufacturer)
    vat = standard_vat_pct(country) if country else None
    if vat is not None:
        data = {**data, "vat_pct": float(vat)}
    return data


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def hash_of(spec: BuildingSpec) -> str:
    return spec_hash(spec, library(spec.manufacturer))


def model_for(spec: BuildingSpec) -> GeneratedModel:
    lib = library(spec.manufacturer)
    h = spec_hash(spec, lib)
    m = _models.get(h)
    if m is None:
        m = generate_model(spec, lib)
        _models.put(h, m)
    return m


def valid_opening_ids(spec: BuildingSpec, model: GeneratedModel) -> set[str]:
    """Aukot, jotka ovat mallissa: moottori pudottaa aukon, jolla on error-tason issue (BUG-009)."""
    bad = {i.entity_id for i in model.issues if i.severity == Severity.error and i.entity_id}
    return {o.id for f in spec.floors for o in f.openings if o.id not in bad}


def openings_count(spec: BuildingSpec, model: Optional[GeneratedModel] = None) -> dict[str, int]:
    """Ikkunat ja ovet kustannuksiin. Mallin kanssa vain mallissa olevat (kelvolliset) aukot (BUG-009)."""
    ok = valid_opening_ids(spec, model) if model is not None else None
    out = {"window": 0, "door": 0}
    for f in spec.floors:
        for o in f.openings:
            if ok is None or o.id in ok:
                out["window" if o.kind == OpeningKind.window else "door"] += 1
    return out


# Optimointiparametrien kvantisointi (SEC-007): jokainen mielivaltainen liukuluku ohittaisi välimuistin ja käynnistäisi
# uuden CP-SAT-ajon. Arvot pyöristetään askeleisiin; käytetyt arvot näkyvät vastauksen cutting_plan.params-kentässä.
PARAM_STEPS_MM = {"kerf_mm": 0.5, "end_allowance_mm": 1.0, "min_reusable_offcut_mm": 50.0, "stock_length_mm": 100.0}


def quantize(name: str, v: float) -> float:
    step = PARAM_STEPS_MM.get(name)
    if step is None:
        return v
    q = round(round(float(v) / step) * step, 3)
    return 0.0 if q == 0 else q


def cutting_params(overrides: Optional[dict] = None) -> CuttingParams:
    return CuttingParams(**{k: quantize(k, v) for k, v in (overrides or {}).items() if v is not None})


def materials_for(spec: BuildingSpec, model: GeneratedModel, price: dict, *, params: Optional[CuttingParams] = None,
                  extras: Optional[dict] = None, time_limit_s: Optional[float] = None) -> dict[str, Any]:
    """Katkaisusuunnitelma + kustannukset + materiaalitase. Palauttaa JSON-valmiin dictin.
    `time_limit_s`: CP-SAT:n deterministinen aikaraja (oletus MATERIALS_TIME_LIMIT_S); konfiguraattorin hinta-arvio käyttää
    lyhyempää rajaa nopeuden vuoksi (sama syöte → sama tulos; avaimessa mukana)."""
    params = params or CuttingParams()
    lib = library(spec.manufacturer)
    tl = get_settings().MATERIALS_TIME_LIMIT_S if time_limit_s is None else time_limit_s
    key = (model.spec_hash, params.model_dump_json(), _hash(price), _hash(extras or {}), tl)
    hit = _materials.get(key)
    if hit is not None:
        return hit
    try:
        bp = bar_prices(price, lib, params.stock_length_mm)
    except (KeyError, MissingPriceError):
        bp = None
    with heavy_compute():
        hit = _materials.get(key)     # rinnakkainen pyyntö on voinut laskea saman odottaessamme
        if hit is not None:
            return hit
        plan = optimize_cutting(model.logs, lib, params, bar_price_eur=bp,
                                time_limit_s=tl)
    balance = material_balance(plan, model.logs, lib)
    cost_error = None
    try:
        costs = calculate_costs(model.logs, plan, price, openings_count=openings_count(spec, model), extras=extras,
                                library=lib, model=model).model_dump(mode="json")
    except MissingPriceError as e:
        costs, cost_error = None, f"Hinta puuttuu: {e}"
    out = {
        "cutting_plan": plan.model_dump(mode="json"),
        "costs": costs,
        "material_balance": balance,
        "cost_error": cost_error,
        "pricing": {"version": price.get("pricing_version"), "is_example": bool(price.get("is_example", True)),
                    "warning": price.get("_warning")},
        "spec_hash": model.spec_hash,
    }
    _materials.put(key, out)
    return out

"""Tarjouksen pyyntöskeemat (Pydantic). Vastaukset ovat dictejä (ks. app/services/quotations.py:view_json)."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, Optional

from logengine.ops import validate_args
from pydantic import Field, StringConstraints, field_validator, model_validator

from .services.quotation_calc import CATEGORIES
from .validation import In

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Pct = Annotated[Decimal, Field(ge=0, le=1000, max_digits=7, decimal_places=2)]
LinePct = Annotated[Decimal, Field(ge=0, le=300, max_digits=7, decimal_places=2)]   # rivin kate ≤ 300 %
VatPct = Annotated[Decimal, Field(ge=0, le=100, max_digits=6, decimal_places=2)]
FxRate = Annotated[Decimal, Field(gt=0, le=100_000, max_digits=14, decimal_places=6)]
Qty = Annotated[Decimal, Field(gt=0, le=100_000, max_digits=14, decimal_places=4)]
Money = Annotated[Decimal, Field(ge=0, le=10_000_000, max_digits=14, decimal_places=4)]
Category = Literal[CATEGORIES]  # type: ignore[valid-type]


class DeliveryScope(In):
    """Toimitussisältö. Ei oletettua valikoimaa: omistaja määrittelee. `code` on vapaa tunniste
    (esim. log_package / weathertight / turnkey), `includes`/`excludes` vapaata tekstiä."""
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")]
    label: Short
    description: Optional[Text] = None
    includes: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(
        default_factory=list, max_length=50)
    excludes: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(
        default_factory=list, max_length=50)


class ManualLine(In):
    category: Category
    description: Short
    quantity: Qty
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    unit_cost_eur: Money                 # sisäinen yksikkökustannus (ei sis. katetta, ALV 0 %)
    margin_pct: Optional[LinePct] = None     # None = yleinen kate; ≤ 300 %
    vat_pct: Optional[VatPct] = None     # None = tarjouksen ALV
    is_example_price: bool = False


def _check_extras(v: Optional[dict]) -> Optional[dict]:
    if v is None:
        return v
    validate_args("calculate_costs", {"extras": v})   # sama validointi kuin työkalulla (ToolError → 422)
    return v


class QuotationCreate(In):
    customer_name: Optional[Short] = None
    notes: Optional[Text] = None             # asiakkaalle näkyvä
    internal_notes: Optional[Text] = None    # vain sisäinen
    valid_days: int = Field(30, ge=1, le=365)
    terms: Optional[Text] = None
    delivery_scope: Optional[DeliveryScope] = None
    vat_pct: Optional[VatPct] = None         # None = hinnaston ALV (esimerkkihinnastossa 25,5)
    margin_pct: Optional[Pct] = None         # yleinen kate; None = hinnaston kate
    display_currency: Optional[Literal["EUR", "SEK", "NOK"]] = Field(
        None, description="Näyttövaluutta (vaihe 5). Tarjous lasketaan aina EUR:na; SEK/NOK vaatii käsin syötetyn fx_rate-kurssin.")
    fx_rate: Optional[FxRate] = Field(None, description="Näyttövaluutan yksikköä per 1 EUR (käsin syötetty, ei ulkoista kurssia)")
    fx_source: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        None, description="Kurssin lähde/päiväys vapaana tekstinä (esim. 'ECB 2026-12-12')")
    extras: Optional[dict[str, Any]] = None
    manual_lines: list[ManualLine] = Field(default_factory=list, max_length=50)
    supersedes_id: Optional[uuid.UUID] = None
    customer_org_id: Optional[uuid.UUID] = Field(
        None, description="Asiakasorganisaatio, jolle tarjous osoitetaan (oltava projektin aktiivinen jako). "
                          "Oletus: projektin ainoa aktiivinen jako; usean jaon projektilla annettava viimeistään lähetyksessä.")

    @field_validator("extras")
    @classmethod
    def _extras_ok(cls, v):
        return _check_extras(v)


class QuotationPatch(In):
    """Vain draft-tilaiselle. manual_lines korvaa kaikki käsin lisätyt rivit; line_margins asettaa
    moottoririvien (tai käsinrivien) katteen id:llä (null = takaisin yleiseen)."""
    customer_name: Optional[Short] = None
    notes: Optional[Text] = None
    internal_notes: Optional[Text] = None
    terms: Optional[Text] = None
    delivery_scope: Optional[DeliveryScope] = None
    valid_until: Optional[date] = None
    valid_days: Optional[int] = Field(None, ge=1, le=365)
    vat_pct: Optional[VatPct] = None
    margin_pct: Optional[Pct] = None
    display_currency: Optional[Literal["EUR", "SEK", "NOK"]] = None
    fx_rate: Optional[FxRate] = None
    fx_source: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = None
    line_margins: Optional[dict[Annotated[str, StringConstraints(pattern=r"^[EM][0-9]{1,4}$")], Optional[LinePct]]] = None
    manual_lines: Optional[list[ManualLine]] = Field(None, max_length=50)

    @model_validator(mode="after")
    def _one_validity(self):
        if self.valid_until is not None and self.valid_days is not None:
            raise ValueError("anna joko valid_until tai valid_days")
        return self


class DecisionIn(In):
    acknowledge_example_prices: bool = False     # pakollinen true, jos tarjous sisältää esimerkkihintoja (accept)
    note: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]] = None

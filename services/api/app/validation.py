"""Yhteiset syötevalidaattorit API:n omille pyyntömalleille (BUG-006).

Työkalujen argumentit validoidaan moottorissa (`logengine.ops`, sama ohjausmerkkisääntö). Tämä moduuli kattaa
muut rungot (projekti, asiakas, kirjautuminen, chat): ei NUL- tai muita ohjausmerkkejä, ei NaN/Infinity-lukuja,
nimet trimmataan eivätkä saa olla tyhjiä.
"""
from __future__ import annotations

import math
from typing import Annotated, Any

from logengine.ops import has_control_chars
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class In(BaseModel):
    """Pyyntörungon pohja: ei ylimääräisiä kenttiä, ei ohjausmerkkejä, ei NaN/Infinity-lukuja."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @field_validator("*", mode="after")
    @classmethod
    def _no_control_chars(cls, v: Any) -> Any:
        if has_control_chars(v):
            raise ValueError("teksti sisältää kiellettyjä ohjausmerkkejä (esim. NUL)")
        return v


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

ADDRESS_MAX_KEYS = 20
ADDRESS_MAX_VALUE = 300


def check_address(v: Any) -> Any:
    """Asiakkaan osoite: litteä objekti (enintään 20 avainta), arvot tekstiä (≤ 300), äärellisiä lukuja tai null."""
    if v is None:
        return v
    if not isinstance(v, dict) or len(v) > ADDRESS_MAX_KEYS:
        raise ValueError(f"osoitteen on oltava objekti, jossa enintään {ADDRESS_MAX_KEYS} kenttää")
    for k, x in v.items():
        if not isinstance(k, str) or not 1 <= len(k) <= 50:
            raise ValueError("osoitekentän nimi 1–50 merkkiä")
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, str):
            if len(x) > ADDRESS_MAX_VALUE:
                raise ValueError(f"osoitekenttä {k} on liian pitkä (enintään {ADDRESS_MAX_VALUE} merkkiä)")
        elif isinstance(x, (int, float)):
            if not math.isfinite(float(x)):
                raise ValueError(f"osoitekenttä {k}: luvun on oltava äärellinen")
        else:
            raise ValueError(f"osoitekenttä {k}: sallitut arvot ovat teksti, luku tai null")
    return v


__all__ = ["In", "Name", "Field", "check_address"]

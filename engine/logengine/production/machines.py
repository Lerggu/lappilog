"""Yleinen koneprofiili ja abstrakti adapterirajapinta (CLAUDE.md §9).

Konekohtaisia adaptereita (Hundegger, WEINMANN, Krüsi, BTL/BTLx) ei toteuteta ennen kuin koneen rajapinta on varmistettu
valmistajalta. `registered_adapters()` on siksi tyhjä; adapteri rekisteröidään vasta erillisellä päätöksellä
(project-memory/OPEN_QUESTIONS.md). Koneprofiili on `unverified`, kunnes ihminen on vahvistanut rajat lähteineen.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..model import MachiningKind


class MachineKind(str, Enum):
    saw = "saw"                    # katkaisu
    planer = "planer"              # höyläys
    joinery_cnc = "joinery_cnc"    # työstökeskus (salvokset, aukot)
    packing = "packing"            # pakkaus/lastaus
    other = "other"


class MachineProfileSpec(BaseModel):
    """Yleinen koneprofiili. Puuttuva raja on None (ei keksittyjä arvoja); None-raja ei koskaan hyväksy mitään."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    kind: MachineKind
    max_length_mm: Optional[float] = Field(None, gt=0)
    max_width_mm: Optional[float] = Field(None, gt=0)     # poikkileikkaus
    max_height_mm: Optional[float] = Field(None, gt=0)
    supported_operations: list[MachiningKind] = []
    status: Literal["unverified", "verified"] = "unverified"


class AdapterNotAvailable(RuntimeError):
    """Konekohtaista adapteria ei ole (rajapintaa ei ole varmistettu)."""


class MachineAdapter(ABC):
    """Abstrakti konekohtainen adapteri. EI toteutuksia tässä repossa (docs/PRODUCTION.md "Adapterirajapinta").

    Adapteri saisi muuntaa vain *vapautetun* työn (hyväksytty validointi, ks. API:n release-portti) konekohtaiseen
    tiedostoon eikä koskaan lähetä mitään ulkoiseen järjestelmään itse: `export_job` palauttaa tiedoston tavut."""

    #: koneperheen tunniste, esim. "hundegger" (vasta kun rajapinta on varmistettu)
    family: str = ""
    #: tuetut tiedostomuodot, esim. ("btlx",)
    formats: tuple[str, ...] = ()

    @abstractmethod
    def describe(self) -> dict[str, Any]:
        """Adapterin kuvaus ja varmistettu rajapintaversio."""

    @abstractmethod
    def check_machine(self, machine: MachineProfileSpec) -> list[str]:
        """Palauttaa koneprofiilin ja adapterin yhteensopivuusongelmat (tyhjä = ei ongelmia)."""

    @abstractmethod
    def export_job(self, job: dict[str, Any], fmt: str) -> bytes:
        """Muodostaa valmistustiedoston vapautetulle työlle."""


_REGISTRY: dict[str, type[MachineAdapter]] = {}     # tarkoituksella tyhjä


def registered_adapters() -> list[str]:
    return sorted(_REGISTRY)


def get_adapter(family: str) -> MachineAdapter:
    cls = _REGISTRY.get(family)
    if cls is None:
        raise AdapterNotAvailable(
            f"Koneadapteria '{family}' ei ole: koneen rajapintaa ei ole varmistettu (CLAUDE.md §9).")
    return cls()

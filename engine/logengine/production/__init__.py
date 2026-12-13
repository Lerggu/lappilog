"""Teollinen valmistus (vaihe 4): koneprofiilit, valmistusvalidointi, pakkaus/kuormat, laadunvalvonta, kokoonpanojärjestys.

Puhdasta, deterministista laskentaa ilman tietokantaa. Konekohtaisia adaptereita (Hundegger, WEINMANN, Krüsi) EI ole:
vain abstrakti `MachineAdapter` (CLAUDE.md §9, docs/PRODUCTION.md). Kaikki arviot (kestot, painot) on merkitty simulated
tai null, kunnes valmistaja vahvistaa tiedot.
"""
from .assembly import assembly_sequence
from .machines import (
    AdapterNotAvailable, MachineAdapter, MachineKind, MachineProfileSpec, get_adapter, registered_adapters,
)
from .packing import Bundle, Load, LoadLimits, PackingPlan, plan_bundles, plan_loads
from .qc import CHECKLISTS, STEP_KINDS, Tolerances, evaluate_inspection, load_tolerances
from .validation import Check, ValidationReport, validate_for_production
from .estimate import SIMULATED_RULES, estimate_step_minutes
from .labels import label_lines

__all__ = [
    "assembly_sequence", "AdapterNotAvailable", "MachineAdapter", "MachineKind", "MachineProfileSpec", "get_adapter",
    "registered_adapters", "Bundle", "Load", "LoadLimits", "PackingPlan", "plan_bundles", "plan_loads", "CHECKLISTS",
    "STEP_KINDS", "Tolerances", "evaluate_inspection", "load_tolerances", "Check", "ValidationReport",
    "validate_for_production", "SIMULATED_RULES", "estimate_step_minutes", "label_lines",
]

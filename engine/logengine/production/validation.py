"""Valmistusvalidointi (CLAUDE.md §9, §14): mitat, toleranssit, työstöt, koneen rajoitukset, törmäykset.

Tulos: failed (jokin tarkistus epäonnistui) > incomplete (jokin tieto puuttuu/vahvistamatta) > passed. Törmäystarkastusta
ei ole toteutettu: se on `manual`-tarkistus, jonka ihminen kuittaa hyväksyessään validoinnin (ei estä `passed`-tilaa, mutta
hyväksyntä vaatii kuittauksen). Puuttuva toleranssi ja vahvistamaton kone → `unverified` → incomplete.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel

from ..model import GeneratedModel, Library
from .machines import MachineProfileSpec
from .qc import Tolerances

CheckStatus = Literal["ok", "failed", "unverified", "manual"]
MACHINING_KINDS = ("joinery_cnc", "other")      # BUG-035: työstövalidoinnin sallitut konelajit


class Check(BaseModel):
    code: str
    status: CheckStatus
    message: str
    details: dict[str, Any] = {}


class ValidationReport(BaseModel):
    status: Literal["passed", "incomplete", "failed"]
    spec_hash: str
    checks: list[Check]

    @property
    def manual_checks(self) -> list[str]:
        return [c.code for c in self.checks if c.status == "manual"]


def _raw_for(library: Library, profile_id: str):
    prof = next((p for p in library.profiles if p.id == profile_id), None)
    if prof is None:
        return None
    return next((r for r in library.raw_materials if r.id == prof.raw_material_id), None)


def validate_for_production(model: GeneratedModel, library: Library, machine: Optional[MachineProfileSpec],
                            tolerances: Optional[Tolerances], *,
                            blocking_reasons: Optional[list[dict[str, Any]]] = None) -> ValidationReport:
    """`blocking_reasons`: syyt, joiden vuoksi malli on production_blocked (API antaa ne; oletus: mallin issuet)."""
    checks: list[Check] = []
    if blocking_reasons is None:
        blocking_reasons = [{"code": i.code, "message": i.message, "entity_id": i.entity_id}
                            for i in model.issues if i.severity.value in ("error", "blocks_production")]
    checks.append(Check(code="MODEL_NOT_BLOCKED", status="failed" if blocking_reasons else "ok",
                        message=(f"Malli on production_blocked ({len(blocking_reasons)} estävää huomiota: simuloidut tai "
                                 "puuttuvat tekniset tiedot)." if blocking_reasons else "Mallissa ei ole tuotannon estäviä huomioita."),
                        details={"reasons": blocking_reasons[:20], "total": len(blocking_reasons)}))
    # --- mitat ja profiilit
    bad_dim, bad_prof, bad_ops = [], [], []
    ops_kinds: set[str] = set()
    for lg in model.logs:
        raw = _raw_for(library, lg.profile_id)
        if raw is None:
            bad_prof.append(lg.id)
        if lg.length_mm <= 0 or lg.height_mm <= 0:
            bad_dim.append(lg.id)
        for op in lg.machining:
            ops_kinds.add(op.kind.value)
            if op.position_mm < 0 or op.position_mm > lg.length_mm + 1e-6 or \
                    (op.length_mm is not None and op.position_mm + op.length_mm > lg.length_mm + 1e-6):
                bad_ops.append(f"{lg.id}:{op.id}")
    checks.append(Check(code="DIMENSIONS", status="failed" if bad_dim or bad_prof else "ok",
                        message=("Hirsiä ilman kelvollisia mittoja tai tunnettua profiilia." if bad_dim or bad_prof
                                 else f"{len(model.logs)} hirren mitat ja profiilit kunnossa."),
                        details={"invalid_dimensions": bad_dim[:20], "unknown_profile": bad_prof[:20]}))
    checks.append(Check(code="MACHINING_POSITIONS", status="failed" if bad_ops else "ok",
                        message=("Työstöjä hirren ulkopuolella." if bad_ops else "Kaikki työstöt ovat hirren sisällä."),
                        details={"operations": bad_ops[:20]}))
    # --- toleranssit
    if tolerances is None or not tolerances.confirmed:
        checks.append(Check(code="TOLERANCES_CONFIRMED", status="unverified",
                            message="Toleranssit puuttuvat/vahvistamatta (OQ-V-006): mittatarkastusta ei voida arvioida."))
    else:
        checks.append(Check(code="TOLERANCES_CONFIRMED", status="ok", message="Toleranssit vahvistettu.",
                            details={"source": tolerances.source}))
    # --- kone
    if machine is None:
        checks.append(Check(code="MACHINE_PROFILE", status="unverified",
                            message="Koneprofiilia ei valittu: koneen rajoituksia ei voitu tarkistaa."))
    else:
        if machine.status != "verified":
            checks.append(Check(code="MACHINE_PROFILE", status="unverified",
                                message=f"Koneprofiili '{machine.name}' on vahvistamaton: rajoja ei voi pitää luotettavina."))
        else:
            checks.append(Check(code="MACHINE_PROFILE", status="ok", message=f"Koneprofiili '{machine.name}' vahvistettu."))
        # konelaji (BUG-035): työstövalidointi vaatii työstökoneen; pakkaus-, katkaisu- ja höylauskone ei kelpaa
        if machine.kind in MACHINING_KINDS:
            checks.append(Check(code="MACHINE_KIND", status="ok", message=f"Koneen laji '{machine.kind}' sopii työstövalidointiin."))
        else:
            checks.append(Check(code="MACHINE_KIND", status="failed",
                                message=f"Koneen laji '{machine.kind}' ei sovellu työstövalidointiin (sallitut: "
                                        f"{', '.join(MACHINING_KINDS)})."))
        # pituus
        if machine.max_length_mm is None:
            checks.append(Check(code="MACHINE_MAX_LENGTH", status="unverified", message="Koneen maksimipituus puuttuu."))
        else:
            over = [lg.id for lg in model.logs if lg.length_mm > machine.max_length_mm]
            checks.append(Check(code="MACHINE_MAX_LENGTH", status="failed" if over else "ok",
                                message=(f"{len(over)} hirttä ylittää koneen maksimipituuden {machine.max_length_mm:g} mm."
                                         if over else "Kaikki hirret mahtuvat koneen pituusrajaan."),
                                details={"logs": over[:20]}))
        # poikkileikkaus (aihion mitat)
        if machine.max_width_mm is None or machine.max_height_mm is None:
            checks.append(Check(code="MACHINE_CROSS_SECTION", status="unverified",
                                message="Koneen poikkileikkausrajat puuttuvat."))
        else:
            over = []
            for lg in model.logs:
                raw = _raw_for(library, lg.profile_id)
                if raw and (raw.width_mm > machine.max_width_mm or raw.height_mm > machine.max_height_mm):
                    over.append(lg.id)
            checks.append(Check(code="MACHINE_CROSS_SECTION", status="failed" if over else "ok",
                                message=(f"{len(over)} hirren aihio ylittää koneen poikkileikkausrajan." if over
                                         else "Kaikki aihiot mahtuvat koneen poikkileikkausrajaan."),
                                details={"logs": over[:20]}))
        # työstöt
        if ops_kinds:
            if not machine.supported_operations:
                checks.append(Check(code="MACHINE_OPERATIONS", status="unverified",
                                    message="Koneprofiilissa ei ole tuettuja työstöjä."))
            else:
                sup = {o.value for o in machine.supported_operations}
                missing = sorted(ops_kinds - sup)
                checks.append(Check(code="MACHINE_OPERATIONS", status="failed" if missing else "ok",
                                    message=(f"Kone ei tue työstöjä: {', '.join(missing)}." if missing
                                             else "Kone tukee kaikkia mallin työstöjä."),
                                    details={"unsupported": missing}))
    # --- törmäykset: ei toteutettu → ihmisen kuitattava
    checks.append(Check(code="COLLISIONS", status="manual",
                        message="Törmäystarkastusta ei ole toteutettu: valmistusteknisen hyväksyjän on tarkistettava käsin."))
    if any(c.status == "failed" for c in checks):
        status = "failed"
    elif any(c.status == "unverified" for c in checks):
        status = "incomplete"
    else:
        status = "passed"
    return ValidationReport(status=status, spec_hash=model.spec_hash, checks=checks)

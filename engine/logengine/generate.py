"""Deterministinen generointi: BuildingSpec + Library → GeneratedModel.

Julkinen rajapinta:
- generate_model(spec, library, *, strict=False) -> GeneratedModel
- spec_hash(spec, library) -> str
Ks. docs/GEOMETRY_ENGINE.md.
"""
from __future__ import annotations

import hashlib
import json

from . import ENGINE_VERSION
from .geometry import r1
from .geometry.areas import room_results, terrace_results
from .logs.builder import BuiltLog, build_floor
from .logs.params import DEFAULT_PARAMS, LogRuleParams
from .model import BuildingSpec, CuttingParams, GeneratedModel, Issue, Joint, Library, Severity, WallResult
from .validate import SpecValidationError, has_blocking, prepare

__all__ = ["generate_model", "spec_hash", "canonical_spec_json", "SpecValidationError"]


def canonical_spec_json(spec: BuildingSpec) -> str:
    """Kanoninen JSON: avaimet järjestyksessä, ei välilyöntejä, UTF-8 sellaisenaan."""
    return json.dumps(spec.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def spec_hash(spec: BuildingSpec, library: Library) -> str:
    """sha256( kanoninen spec-JSON + "|" + kirjaston versio ), heksana."""
    payload = canonical_spec_json(spec) + "|" + library.version
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen: set[tuple] = set()
    out: list[Issue] = []
    for i in issues:
        key = (i.code, i.severity.value, i.message, i.entity_id)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out


def generate_model(spec: BuildingSpec, library: Library, *, strict: bool = False,
                   params: LogRuleParams = DEFAULT_PARAMS,
                   cutting: CuttingParams | None = None) -> GeneratedModel:
    """Generoi hirsimallin. Virheelliset kohteet ohitetaan ja raportoidaan (error-issue,
    production_blocked = True). strict=True: error-issue nostaa SpecValidationErrorin.

    `cutting`: katkaisuparametrit (terä, päätyvara, aihion pituus), joiden mukaan pitkät hirret jatketaan
    (R-09). Oletus = `params.cutting` = CuttingParams(). Kun katkaisusuunnitelma lasketaan muilla kuin
    oletusparametreilla, generoi malli samoilla, jotta jokainen hirsi mahtuu aihioon (BUG-002).
    spec_hash ei riipu katkaisuparametreista."""
    params = params.with_cutting(cutting)
    prep = prepare(spec, library, params)
    if strict and any(i.severity == Severity.error for i in prep.issues):
        raise SpecValidationError(prep.issues)

    issues = list(prep.issues)
    built: list[BuiltLog] = []
    joints: list[Joint] = []
    walls: list[WallResult] = []
    for fi, fp in enumerate(prep.floors):
        b, j, iss = build_floor(spec, fp, library, params, fi)
        built += b
        joints += j
        issues += iss
        for g in fp.geoms:
            lay = fp.layouts[g.id]
            ech = g.profile.effective_course_height
            walls.append(WallResult(wall_id=g.id, length_mm=r1(g.length), courses=len(lay.slots),
                                    top_z_mm=r1(lay.top_z), effective_course_height_mm=r1(lay.course_height),
                                    effective_course_height_status=ech.status))

    # Asennusjärjestys: alapinnan z, kerros, seinän järjestys, paikka seinällä, kerta, osa.
    built.sort(key=lambda bl: bl.sort_key)
    logs = [bl.log.model_copy(update={"number": n, "assembly_order": n}) for n, bl in enumerate(built, start=1)]

    issues = _dedupe(issues)
    return GeneratedModel(
        engine_version=ENGINE_VERSION,
        spec_id=spec.id,
        spec_hash=spec_hash(spec, library),
        library_version=library.version,
        walls=walls,
        logs=logs,
        joints=joints,
        issues=issues,
        production_blocked=has_blocking(issues),
        roof=prep.roof.result if prep.roof is not None else None,
        rooms=room_results(spec),
        terraces=terrace_results(spec),
    )

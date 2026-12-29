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
from .components import components_of
from .fittings import uses_components
from .finishes import uses_finish
from .structure import structural_of, structural_tag, uses_structure
from .geometry.site import analyze_site
from .loft import uses_loft
from .foundation import compute_foundation
from .model import (COMPONENTS_SCHEMA_VERSION, FINISH_SCHEMA_VERSION, LEGACY_SCHEMA_VERSION, LOFT_SCHEMA_VERSION,
                    SCHEMA_VERSION,
                    SITE_SCHEMA_VERSION, BuildingSpec, CuttingParams, GeneratedModel, Issue, Joint,
                    Library, Severity, WallResult)
from .validate import SpecValidationError, has_blocking, prepare

__all__ = ["generate_model", "spec_hash", "canonical_spec_json", "SpecValidationError"]


def effective_schema_version(spec: BuildingSpec) -> str:
    """Speksin käyttämien ominaisuuksien mukainen versio: 1.6 (parvi / polviseinä / terassikatos), 1.5 (tontti),
    1.4 (kantavat rakenteet), 1.3 (finish), 1.2 (komponentit) tai 1.1."""
    if uses_loft(spec):
        return LOFT_SCHEMA_VERSION
    if uses_site(spec):
        return SITE_SCHEMA_VERSION
    if uses_structure(spec):
        return SCHEMA_VERSION
    if uses_finish(spec):
        return FINISH_SCHEMA_VERSION
    if uses_components(spec):
        return COMPONENTS_SCHEMA_VERSION
    return LEGACY_SCHEMA_VERSION


def uses_site(spec: BuildingSpec) -> bool:
    """Schema 1.5: speksissä on tontti (myös tyhjä Site-olio: käyttäjä on avannut tonttinäkymän työkalulla)."""
    return spec.site is not None


_NORMALIZED_VERSIONS = (LOFT_SCHEMA_VERSION, SITE_SCHEMA_VERSION, SCHEMA_VERSION, FINISH_SCHEMA_VERSION, COMPONENTS_SCHEMA_VERSION)


def _canonical_dict(spec: BuildingSpec) -> dict:
    """Speksi JSON-sanakirjana. Käyttämättömät uudet kentät poistetaan ja schema_version (1.2/1.3/1.4) normalisoidaan
    käytettyjen ominaisuuksien tasolle, jolloin hash on sama kuin ennen uutta versiota:
    - ei 1.4:n kantavia rakenteita → `roof.structure` (None), tyhjät `columns` ja `beams` pois,
    - ei 1.3:n finish-kenttää → `finish` pois (1.2- tai 1.1-hash ennallaan),
    - ei 1.2:n komponentteja → tyhjä `fixtures` ja tyhjät `trim_*_ref` pois, versio 1.1."""
    d = spec.model_dump(mode="json")
    if d.get("site") is None:
        d.pop("site", None)                      # schema 1.5: ei tonttia → hash ennallaan
    for k in ("loft", "knee_wall_mm"):           # schema 1.6: ei parvea / polviseinää → hash ennallaan
        if d.get(k) is None:
            d.pop(k, None)
    fd = d.get("foundation")
    if isinstance(fd, dict):
        for k in ("system", "height_mm"):        # perustusta ei valittu → hash ennallaan
            if fd.get(k) is None:
                fd.pop(k, None)
    for t in d.get("terraces", []):
        if isinstance(t, dict) and t.get("roof") is None:
            t.pop("roof", None)                  # schema 1.6: kattamaton terassi → hash ennallaan
    eff = effective_schema_version(spec)
    if d.get("schema_version") in _NORMALIZED_VERSIONS:
        d["schema_version"] = eff
    st = d.get("roof", {}).get("structure") if isinstance(d.get("roof"), dict) else None
    if isinstance(st, dict) and st.get("snow_load_country") is None:
        st.pop("snow_load_country", None)        # lumikuorman maakoodi (myöhempi lisäys): None → hash ennallaan
    if isinstance(st, dict) and st.get("wind_terrain") is None:
        st.pop("wind_terrain", None)             # tuulen maastoluokka (alustava mitoitus): None → hash ennallaan
    if not uses_structure(spec):
        if isinstance(d.get("roof"), dict) and d["roof"].get("structure") is None:
            d["roof"].pop("structure", None)
        for k in ("columns", "beams"):
            if not d.get(k):
                d.pop(k, None)
    if not uses_finish(spec):
        d.pop("finish", None)
    if uses_components(spec):
        return d
    for f in d.get("floors", []):
        if not f.get("fixtures"):
            f.pop("fixtures", None)
        for o in f.get("openings", []):
            for k in ("trim_exterior_ref", "trim_interior_ref"):
                if o.get(k) is None:
                    o.pop(k, None)
    return d


def canonical_spec_json(spec: BuildingSpec) -> str:
    """Kanoninen JSON: avaimet järjestyksessä, ei välilyöntejä, UTF-8 sellaisenaan (ks. `_canonical_dict`)."""
    return json.dumps(_canonical_dict(spec), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def component_catalog_tag(library: Library) -> str:
    """Komponenttikirjaston tunniste spec_hashiin: versiot + sisällön tiiviste (muuttuu, jos tuotetiedot muuttuvat)."""
    c = components_of(library)
    return f"{c.version}#{c.digest[:16]}"


def spec_hash(spec: BuildingSpec, library: Library) -> str:
    """sha256( kanoninen spec-JSON + "|" + kirjaston versio [+ "|components:" + komponenttikirjaston tunniste] ).
    Komponenttikirjasto otetaan mukaan vain, jos speksi käyttää komponentteja (1.2) tai pintakäsittelyä (1.3);
    rakennekirjasto ("|structural:" + versio#tiiviste) vain, jos speksi käyttää kantavia rakenteita (1.4)."""
    payload = canonical_spec_json(spec) + "|" + library.version
    if uses_components(spec) or uses_finish(spec):
        payload += "|components:" + component_catalog_tag(library)
    if uses_structure(spec):
        payload += "|structural:" + structural_tag(library)
        if spec.roof.structure is not None and spec.roof.structure.wind_terrain is not None:
            payload += "|design:" + structural_of(library).design_digest[:16]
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
    v12 = uses_components(spec) or uses_finish(spec)
    fit = prep.fittings
    fin = prep.finish
    site = None
    if spec.site is not None:
        site, site_issues = analyze_site(spec, library, prep.roof.result if prep.roof is not None else None,
                                         [w.top_z_mm for w in walls],
                                         sum(1 for fp in prep.floors if fp.geoms))
        issues = _dedupe(issues + site_issues)
    foundation, fd_issues = compute_foundation(spec, library)
    issues = _dedupe(issues + fd_issues)
    return GeneratedModel(
        schema_version=effective_schema_version(spec),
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
        fixtures=fit.fixtures if fit is not None else [],
        opening_details=fit.opening_details if fit is not None else [],
        component_catalog=component_catalog_tag(library) if v12 else None,
        finish=fin.result if fin is not None else None,
        structure=prep.structure.result if prep.structure is not None else None,
        site=site,
        loft=prep.loft.result if prep.loft is not None else None,
        terrace_roofs=prep.loft.terrace_roofs if prep.loft is not None else [],
        foundation=foundation,
    )

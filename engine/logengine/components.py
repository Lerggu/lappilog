"""Komponenttikirjasto (schema 1.2–1.3): ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, laudemallit sekä (1.3)
pintakäsittelyt (kuullotteet) ja katemateriaalit.

Tiedostot `manufacturers/components/{windows,doors,trims,chimneys,sauna_heaters,sauna_benches,finishes,roofing}.json`,
muoto
`{"catalog", "catalog_version", "checked", "items": [...]}`. Lataus on salliva (lenient):
- puuttuva tiedosto → tyhjä kategoria; rikkinäinen JSON tai väärä rakenne → kategoria tyhjä + `load_issues`,
- tuntemattomat kentät ohitetaan, numerokentän epäkelpo arvo → None (+ `load_issues`),
- rivi ilman merkkijono-id:tä tai toistuva id (kaikkien kategorioiden yli) ohitetaan (+ `load_issues`).
Moottori ei koskaan täydennä puuttuvia arvoja (None); validointi raportoi ne (COMPONENT_DATA_MISSING).

Statussanasto (tuotedata): "verified" ja "verified_from_source" = vahvistettu lähteestä (ei COMPONENT_DATA_UNVERIFIED
-infoa); "guideline" = yleinen mitoitusohje (oma info COMPONENT_DATA_GUIDELINE); "unverified", "missing", muu tai puuttuva
= vahvistamaton (COMPONENT_DATA_UNVERIFIED).

Julkinen rajapinta: `load_components`, `find_component`, `component_category`, `list_components`,
`CATEGORIES`, `FIXTURE_CATEGORY`. Ks. docs/GEOMETRY_ENGINE.md "Komponentit".
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from .model import (ChimneyProduct, ComponentBase, ComponentCatalogInfo, ComponentLibrary, DoorProduct, FinishProduct,
                    FixtureKind, Library, RoofingProduct, SaunaBenchProduct, SaunaHeaterProduct, SizeRange,
                    TrimProduct, WindowProduct)

CATEGORIES: dict[str, type[ComponentBase]] = {
    "windows": WindowProduct,
    "doors": DoorProduct,
    "trims": TrimProduct,
    "chimneys": ChimneyProduct,
    "sauna_heaters": SaunaHeaterProduct,
    "sauna_benches": SaunaBenchProduct,
    "finishes": FinishProduct,       # schema 1.3: item.category wall_stain | interior_stain
    "roofing": RoofingProduct,       # schema 1.3
}
V13_CATEGORIES = ("finishes", "roofing")
FINISH_SUBCATEGORIES = ("wall_stain", "interior_stain")
VERIFIED_STATUSES = ("verified", "verified_from_source")
GUIDELINE_STATUS = "guideline"
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
FIXTURE_CATEGORY: dict[FixtureKind, str] = {
    FixtureKind.chimney: "chimneys",
    FixtureKind.sauna_heater: "sauna_heaters",
    FixtureKind.sauna_bench: "sauna_benches",
}
OPENING_CATEGORY = {"window": "windows", "door": "doors"}
EMPTY = ComponentLibrary()


def _num_fields(model: type[BaseModel]) -> list[str]:
    """Skalaarit numerokentät (float / Optional[float]); listat käsitellään erikseen."""
    out = []
    for name, f in model.model_fields.items():
        ann = str(f.annotation)
        if "float" in ann and "list" not in ann and name != "id":
            out.append(name)
    return out


def _num_or_none(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if isinstance(v, str):
        try:
            fv = float(v.replace(",", "."))
        except ValueError:
            return None
        return fv if math.isfinite(fv) else None
    return None


def _clean_num_list(d: dict, key: str, issues: list[str], where: str, *, pair: bool = False) -> None:
    """Numerolista (esim. pack_sizes_l, tier_rise_range_mm): epäkelvot alkiot pois; pair=True vaatii [min, max]."""
    if key not in d or d[key] is None:
        return
    v = d[key]
    if not isinstance(v, list):
        issues.append(f"{where}: kenttä {key} ei ole lista ({v!r}); käsitellään puuttuvana (null).")
        d[key] = None
        return
    nums = [_num_or_none(x) for x in v]
    good = [x for x in nums if x is not None and x > 0]
    if len(good) != len(v):
        issues.append(f"{where}: kentän {key} epäkelvot alkiot ohitettiin.")
    if pair:
        if len(good) != 2 or good[0] > good[1]:
            if v:
                issues.append(f"{where}: kenttä {key} ei ole [min, max]; käsitellään puuttuvana (null).")
            d[key] = None
            return
    d[key] = good or None


def _pair(v: Any) -> Optional[list[float]]:
    if isinstance(v, (list, tuple)) and len(v) == 2:
        a, b = _num_or_none(v[0]), _num_or_none(v[1])
        if a is not None and b is not None and 0 < a <= b:
            return [a, b]
    return None


def _clean_coverage(d: dict, issues: list[str], where: str) -> None:
    """Riittoisuus numerona tai välinä {"min", "max", "planed_or_log": [a, b]}. Väli → alaraja laskentaan (varovainen),
    väli talteen. Hirsi on höylätty/hirsipinta, joten planed_or_log-väli on ensisijainen."""
    v = d.get("coverage_m2_per_l")
    if isinstance(v, dict):
        rng = _pair(v.get("planed_or_log"))
        basis = "planed_or_log"
        if rng is None:
            rng = _pair([v.get("min"), v.get("max")])
            basis = "min_max"
        if rng is None:
            issues.append(f"{where}: coverage_m2_per_l-väliä ei voitu tulkita; käsitellään puuttuvana (null).")
            d["coverage_m2_per_l"] = None
            return
        d["coverage_m2_per_l"] = rng[0]
        d["coverage_range_m2_per_l"] = rng
        d["coverage_basis"] = basis
    elif v is not None:
        d["coverage_basis"] = "number"
        d.pop("coverage_range_m2_per_l", None)


def _clean_hex(d: dict, issues: list[str], where: str) -> None:
    h = d.get("hex")
    if h is None:
        return
    if not isinstance(h, str) or not HEX_RE.match(h.strip()):
        issues.append(f"{where}: hex {h!r} ei ole muotoa #RRGGBB; käsitellään puuttuvana (null).")
        d["hex"] = None
    else:
        d["hex"] = h.strip().upper()


def _clean_colors(d: dict, issues: list[str], where: str) -> None:
    cols = d.get("colors")
    if cols is None:
        d["colors"] = []
        return
    if not isinstance(cols, list):
        issues.append(f"{where}: colors ei ole lista; ohitetaan.")
        d["colors"] = []
        return
    out, seen = [], set()
    for i, c in enumerate(cols):
        w = f"{where}.colors[{i}]"
        if not isinstance(c, dict):
            issues.append(f"{w}: väri ei ole objekti; ohitetaan.")
            continue
        c = {k: v for k, v in c.items() if k in ("code", "name", "hex", "hex_status", "color_family")}
        if not isinstance(c.get("code"), str) or not c["code"].strip():
            # valmistajan koodi puuttuu: valintatunnisteeksi värin nimi (ei keksitä koodia)
            if isinstance(c.get("name"), str) and c["name"].strip():
                c["code"] = c["name"].strip()
                c["code_from_name"] = True
            else:
                issues.append(f"{w}: värillä ei ole koodia eikä nimeä; ohitetaan.")
                continue
        if c["code"] in seen:
            issues.append(f"{w}: värikoodi {c['code']} toistuu; ohitetaan.")
            continue
        seen.add(c["code"])
        for k in ("name", "hex_status", "color_family"):
            if c.get(k) is not None and not isinstance(c[k], str):
                c[k] = str(c[k])
        _clean_hex(c, issues, w)
        out.append(c)
    d["colors"] = out


def _clean_item(raw: dict, model: type[ComponentBase], issues: list[str], where: str) -> dict:
    """Numerokentät: epäkelpo (ei luku, bool, NaN) → None. size_range: epäkelpo → None."""
    d = {k: v for k, v in raw.items() if not str(k).startswith("_")}
    if "coverage_range_m2_per_l" in model.model_fields:
        _clean_coverage(d, issues, where)     # ennen numerokenttiä: väli → luku + väli
    for k in _num_fields(model):
        if k not in d or d[k] is None:
            continue
        v = d[k]
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")
        if not ok:
            if isinstance(v, str):
                try:
                    fv = float(v.replace(",", "."))
                    if fv == fv and abs(fv) != float("inf"):
                        d[k] = fv
                        continue
                except ValueError:
                    pass
            issues.append(f"{where}: kenttä {k} ei ole luku ({v!r}); käsitellään puuttuvana (null).")
            d[k] = None
    if "size_range" in d and d["size_range"] is not None:
        sr = d["size_range"]
        if not isinstance(sr, dict):
            issues.append(f"{where}: size_range ei ole objekti; ohitetaan.")
            d["size_range"] = None
        else:
            d["size_range"] = _clean_item(sr, SizeRange, issues, where + ".size_range")  # type: ignore[arg-type]
    if "parametric" in d and not isinstance(d.get("parametric"), (bool, type(None))):
        d["parametric"] = None
    for k in ("tier_rise_range_mm", "step_rise_range_mm"):
        if k in model.model_fields:
            _clean_num_list(d, k, issues, where, pair=True)
    if "pack_sizes_l" in model.model_fields:
        _clean_num_list(d, "pack_sizes_l", issues, where)

    if "hex" in model.model_fields:
        _clean_hex(d, issues, where)
    if "colors" in model.model_fields:
        _clean_colors(d, issues, where)
    for k in ("status", "price_status", "price_unit", "type", "use", "manufacturer", "model", "category",
              "profile", "wood", "temp_class", "flue_connection", "color_code", "color_name", "hex_status"):
        if k in d and d[k] is not None and not isinstance(d[k], str):
            d[k] = str(d[k])
    return d


def load_components(base_dir: Path) -> ComponentLibrary:
    """Lukee komponenttikirjaston hakemistosta `base_dir` (puuttuva hakemisto → tyhjä kirjasto)."""
    issues: list[str] = []
    catalogs: list[ComponentCatalogInfo] = []
    lists: dict[str, list] = {c: [] for c in CATEGORIES}
    seen: set[str] = set()
    versions: list[str] = []
    for cat, model in CATEGORIES.items():
        path = Path(base_dir) / f"{cat}.json"
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            issues.append(f"{cat}.json: tiedostoa ei voitu lukea ({type(e).__name__}); kategoria ohitetaan.")
            continue
        if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
            issues.append(f"{cat}.json: odotettiin objektia, jossa items-lista; kategoria ohitetaan.")
            continue
        items = data.get("items", [])
        n = 0
        for i, raw in enumerate(items):
            where = f"{cat}.json items[{i}]"
            if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip():
                issues.append(f"{where}: rivillä ei ole id-merkkijonoa; ohitetaan.")
                continue
            if raw["id"] in seen:
                issues.append(f"{where}: id {raw['id']} on jo käytössä; ohitetaan.")
                continue
            try:
                item = model.model_validate(_clean_item(raw, model, issues, where))
            except ValidationError as e:
                issues.append(f"{where} ({raw['id']}): virheellinen rivi ({e.error_count()} virhettä); ohitetaan.")
                continue
            seen.add(item.id)
            lists[cat].append(item)
            n += 1
        ver = data.get("catalog_version")
        ver = None if ver is None else str(ver)
        catalogs.append(ComponentCatalogInfo(category=cat, catalog=None if data.get("catalog") is None
                                             else str(data.get("catalog")),
                                             catalog_version=ver, checked=None if data.get("checked") is None
                                             else str(data.get("checked")), item_count=n))
        versions.append(f"{cat}={ver or 'unknown'}")
    # 1.3-kategoriat mukaan vain ei-tyhjinä: 1.2-kirjaston tiiviste (ja komponenttispeksien spec_hash) ennallaan.
    payload = json.dumps({c: [x.model_dump(mode="json") for x in lists[c]] for c in CATEGORIES
                          if c not in V13_CATEGORIES or lists[c]},
                         sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return ComponentLibrary(version=";".join(versions) or "none", digest=digest, catalogs=catalogs,
                            load_issues=issues, **lists)


def components_of(lib: Library) -> ComponentLibrary:
    return lib.components if lib.components is not None else EMPTY


def find_component(lib: Library, ref: Optional[str]) -> tuple[Optional[str], Optional[ComponentBase]]:
    """(kategoria, tuote) id:llä; tuntematon → (None, None)."""
    if not ref:
        return None, None
    comps = components_of(lib)
    for cat in CATEGORIES:
        for it in getattr(comps, cat):
            if it.id == ref:
                return cat, it
    return None, None


def component_category(lib: Library, ref: Optional[str]) -> Optional[str]:
    return find_component(lib, ref)[0]


def is_verified(item: ComponentBase) -> bool:
    """Vahvistettu lähteestä: status "verified" tai "verified_from_source"."""
    return (item.status or "").lower() in VERIFIED_STATUSES


def is_guideline(item: ComponentBase) -> bool:
    """Yleinen mitoitusohje (esim. parametriset laudetyypit), ei tuotekohtainen tieto."""
    return (item.status or "").lower() == GUIDELINE_STATUS


def find_roofing_color(item: RoofingProduct, code: Optional[str]):
    if code is None:
        return None
    return next((c for c in item.colors if c.code == code), None)


# ------------------------------------------------------------------ haku (list_components-työkalu)

def _fits(v: Optional[float], fixed: Optional[float], lo: Optional[float], hi: Optional[float], tol: float) -> bool:
    if v is None:
        return True
    if fixed is not None:
        return abs(fixed - v) <= tol
    if lo is None and hi is None:
        return False
    return (lo is None or v >= lo - tol) and (hi is None or v <= hi + tol)


# BUG-031: moottorin tarkistuksiin tarvittavat kentät per kategoria; null-arvoinen kenttä listataan riville
# (`fields_missing`), jotta status (esim. verified_from_source) ei näytä kattavan puuttuvia tietoja.
KEY_FIELDS: dict[str, tuple[str, ...]] = {
    "sauna_heaters": ("power_kw", "room_min_m3", "room_max_m3", "height_mm", "clearance_front_mm", "clearance_back_mm",
                      "clearance_side_mm", "clearance_ceiling_mm"),
    "chimneys": ("clearance_combustible_mm",),
    "finishes": ("coverage_m2_per_l", "pack_sizes_l"),
    "roofing": ("min_pitch_deg",),
}


def fields_missing(category: str, d: dict[str, Any]) -> list[str]:
    """Null-arvoiset tarkistuksiin tarvittavat kentät (tyhjä lista = ei tiedossa olevia puutteita)."""
    out = [k for k in KEY_FIELDS.get(category, ()) if d.get(k) in (None, [])]
    if category == "sauna_heaters":
        if not ((d.get("width_mm") or 0) > 0 and (d.get("depth_mm") or 0) > 0) and not (d.get("outer_diameter_mm") or 0) > 0:
            out += ["width_mm/depth_mm tai outer_diameter_mm"]
    elif category == "chimneys":
        if not ((d.get("outer_w_mm") or 0) > 0 and (d.get("outer_d_mm") or 0) > 0) and not (d.get("outer_diameter_mm") or 0) > 0:
            out += ["outer_w_mm/outer_d_mm tai outer_diameter_mm"]
    elif category in ("windows", "doors"):
        if not (d.get("width_mm") and d.get("height_mm")) and not d.get("size_range"):
            out += ["width_mm/height_mm tai size_range"]
    return out


def list_components(lib: Library, category: str, *, type: Optional[str] = None, manufacturer: Optional[str] = None,
                    status: Optional[str] = None, min_power_kw: Optional[float] = None,
                    max_power_kw: Optional[float] = None, room_volume_m3: Optional[float] = None,
                    width_mm: Optional[float] = None, height_mm: Optional[float] = None,
                    use: Optional[str] = None, subcategory: Optional[str] = None,
                    pitch_deg: Optional[float] = None, color: Optional[str] = None,
                    limit: int = 50) -> dict[str, Any]:
    """Suodattaa kategorian tuotteet (kirjaston järjestyksessä). Ehto, jonka arvo tuotteelta puuttuu (null), ei täyty:
    esim. room_volume_m3-haku palauttaa vain kiukaat, joilla room_min_m3 ja room_max_m3 ovat tiedossa.

    Schema 1.3: category "wall_stain" / "interior_stain" = finishes + subcategory. subcategory suodattaa tuotteen
    category-kentällä; pitch_deg palauttaa katteet, joiden min-kaltevuus on tiedossa ja sallii kulman (max vain, jos
    tiedossa);
    color hakee värikoodista tai -nimestä (kirjainkoosta riippumaton osamerkkijono)."""
    if category in FINISH_SUBCATEGORIES:
        subcategory, category = category, "finishes"
    if category not in CATEGORIES:
        raise ValueError(f"Tuntematon kategoria: {category}")
    comps = components_of(lib)
    out = []
    for it in getattr(comps, category):
        d = it.model_dump(mode="json")
        if subcategory is not None and (it.category or "").lower() != subcategory.lower():
            continue
        if pitch_deg is not None:
            # min_pitch_deg on pakollinen; puuttuva max = lähde ei ilmoita ylärajaa (ei rajaa pois)
            lo, hi = d.get("min_pitch_deg"), d.get("max_pitch_deg")
            if lo is None or pitch_deg < lo - 1e-9 or (hi is not None and pitch_deg > hi + 1e-9):
                continue
        if color is not None:
            q = color.lower()
            names = [(d.get("color_code") or ""), (d.get("color_name") or "")]
            for c in d.get("colors") or []:
                names += [c.get("code") or "", c.get("name") or ""]
            if not any(q in n.lower() for n in names):
                continue
        if type is not None and (d.get("type") or "").lower() != type.lower():
            continue
        if manufacturer is not None and (it.manufacturer or "").lower() != manufacturer.lower():
            continue
        if status is not None and (it.status or "").lower() != status.lower():
            continue
        if use is not None and (d.get("use") or "").lower() != use.lower():
            continue
        p = d.get("power_kw")
        if min_power_kw is not None and (p is None or p < min_power_kw):
            continue
        if max_power_kw is not None and (p is None or p > max_power_kw):
            continue
        if room_volume_m3 is not None:
            lo, hi = d.get("room_min_m3"), d.get("room_max_m3")
            if lo is None or hi is None or not (lo <= room_volume_m3 <= hi):
                continue
        if width_mm is not None or height_mm is not None:
            if "width_mm" not in d:
                continue
            sr = d.get("size_range") or {}
            if not _fits(width_mm, d.get("width_mm"), sr.get("min_w"), sr.get("max_w"), 1.0):
                continue
            if not _fits(height_mm, d.get("height_mm"), sr.get("min_h"), sr.get("max_h"), 1.0):
                continue
        d["fields_missing"] = fields_missing(category, d)
        out.append(d)
    total = len(out)
    info = next((c.model_dump(mode="json") for c in comps.catalogs if c.category == category), None)
    return {"category": category, "catalog": info, "total": total, "items": out[:limit],
            "truncated": total > limit}

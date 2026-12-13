"""Valmistajakirjaston lataus (manufacturers/<id>/profiles.json + raw_materials.json).

`_meta`-kentät (lähde, versio, tarkastaja, päivämäärä) säilytetään JSONissa, mutta moottori käyttää vain mallin kenttiä.
"""
from __future__ import annotations

import json
from pathlib import Path

from .model import Library, LogProfile, RawMaterialProfile

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = REPO_ROOT / "manufacturers"


def _strip_meta(d: dict, model: type | None = None) -> dict:
    """Poistaa `_`-metakentät. Jos `model` annetaan, myös kentät, joita moottorin malli ei tunne (esim. kirjastoon
    lisätyt poikkileikkaus- tai lähdetiedot): ne säilyvät JSONissa ja hallintapaneelissa, mutta moottori ei käytä niitä.
    Näin kirjaston laajentaminen ei kaada generointia (vaihe 2)."""
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    if model is not None:
        out = {k: v for k, v in out.items() if k in model.model_fields}
    return out


def load_library(manufacturer: str = "vaara", base_dir: Path | None = None,
                 components_dir: Path | None = None, structural_dir: Path | None = None) -> Library:
    """Valmistajan hirsikirjasto + komponenttikirjasto (schema 1.2) + rakennekirjasto (schema 1.4).
    `components_dir` oletus `<base_dir>/components` (manufacturers/components/), `structural_dir` oletus
    `<base_dir>/structural`; puuttuva hakemisto → tyhjä kirjasto."""
    from .components import load_components   # kiertävän importin välttämiseksi
    from .structure import load_structural
    root = (base_dir or DEFAULT_DIR) / manufacturer
    prof = json.loads((root / "profiles.json").read_text(encoding="utf-8"))
    raw = json.loads((root / "raw_materials.json").read_text(encoding="utf-8"))
    return Library(
        manufacturer=manufacturer,
        version=str(prof.get("library_version", "unknown")),
        profiles=[LogProfile(**_strip_meta(p, LogProfile)) for p in prof["profiles"]],
        raw_materials=[RawMaterialProfile(**_strip_meta(r, RawMaterialProfile)) for r in raw["raw_materials"]],
        components=load_components(components_dir or (base_dir or DEFAULT_DIR) / "components"),
        structural=load_structural(structural_dir or (base_dir or DEFAULT_DIR) / "structural"),
    )


def profile(lib: Library, profile_id: str) -> LogProfile:
    for p in lib.profiles:
        if p.id == profile_id:
            return p
    raise KeyError(f"Tuntematon hirsiprofiili: {profile_id}")


def raw_material(lib: Library, raw_id: str) -> RawMaterialProfile:
    for r in lib.raw_materials:
        if r.id == raw_id:
            return r
    raise KeyError(f"Tuntematon aihio: {raw_id}")

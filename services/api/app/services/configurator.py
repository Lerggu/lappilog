"""Kuluttajakonfiguraattori (docs/CONFIGURATOR.md): valinnat → determinististen validoitujen työkalukutsujen jono →
sama tietomalli ja moottori kuin muualla → asiakashinta-arvio.

Periaatteet:
- Konfiguraatio (`config`) on pieni JSON: pohjamalli + sen parametrit + tuotevalinnat. Spesifikaatio rakennetaan AINA
  samoilla neljällä työkalulla (CONFIGURATOR_TOOLS) `logengine.ops.apply_tool`-kutsuina; moottori ei saa uutta geometriaa
  ohi. Sama konfiguraatio → sama speksi → sama hinta. Mitään `confirm_*`-argumenttia ei koskaan anneta (lukittuja
  ominaisuuksia ei voi muuttaa; konfiguraattori ei käytä set_lock-työkalua).
- Laskenta: `logengine`-kustannuslaskenta (`calculate_costs`) + `quotation_calc` (kate, ALV, pyöristys) = sama kuin
  tarjouksessa. Vastaus on asiakastasoinen: ryhmäsummat, ei rivejä, aihiohintoja, katetta, yleiskuluja eikä sisäisiä
  huomautuksia (D-011). Puuttuva hinta = `null` + `quote_only` ("tarjouksella"), ei nolla.
- Välimuistit ovat prosessikohtaisia ja avaimena on sisältötiiviste (konfiguraatio / spec_hash + hinnaston tiiviste).
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from logengine import ops, templates as tpl
from logengine.foundation import DEFAULT_HEIGHT_MM, SYSTEM_NAMES_FI
from logengine.components import components_of, find_component, is_verified
from logengine.countries import ground_snow_load_source, ground_snow_load_values
from logengine.model import BuildingSpec, Floor, GeneratedModel, OpeningKind, PreliminaryDesign, WallKind
from logengine.ops import ToolError
from logengine.sizing import sizing_calls
from logengine.structure import KIND_NAMES_FI
from logengine.validate import prepare
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai import policy
from ..config import get_settings
from ..db.models import ConfiguratorShare, EmbedSession, OrgConfiguratorSettings, Organization, Project
from ..errors import ApiError
from ..ratelimit import too_many
from . import embed as esvc
from . import engine as eng
from . import projects as svc
from . import quotation_calc as qc
from .audit import audit

SESSION_PREFIX = "cs_"
SESSION_HEADER = "X-Configurator-Session"
MANUFACTURER = "vaara"
DEFAULT_TEMPLATE = "vierasmaja"
CANON_ID, CANON_NAME = "configurator", "Konfiguraattori"
HISTORY_MAX = 20
SHARE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"       # ei sekoitettavia merkkejä (i, l, o, 0, 1)
SHARE_LEN = 12                                            # 31^12 ≈ 2^59
CONFIGURATOR_TOOLS = frozenset({"create_from_template", "set_roof_material", "set_wall_finish", "set_opening_product",
                                "set_roof_structure", "set_sauna_bench", "remove_opening", "place_window",
                                "set_corner_type", "set_foundation", "set_terrace_roof", "set_loft", "update_structural_member"})
# Työkalukohtaiset sallitut argumentit (puolustava): kattorakenteesta vain järjestelmä (ei vapaita parametreja, ei
# lumikuormaa); pilarit/palkit eivät kuulu konfiguraattoriin. Saunasta vain lauteen muoto ja tasot; ikkunoista vain
# automaattinen sijoitus (seinä, laudeikkuna, kiinteä koko) ja ikkunan poisto (ovet ja seinät eivät).
# Poikkileikkaukset, k-jaon ja kuormat asettaa vain palvelin (alustava mitoitus, logengine.sizing); asiakas valitsee
# järjestelmän, lumikuorman arvojoukosta ja maaston. Pyyntörunko ei hyväksy muita kenttiä.
CONFIGURATOR_ARG_ALLOWLIST = {"set_roof_structure": frozenset({"system", "member_section", "ridge_section",
                                                              "purlin_section", "spacing_mm", "snow_load_kn_m2",
                                                              "snow_load_source", "snow_load_country", "wind_terrain"}),
                              "set_terrace_roof": frozenset({"terrace_id", "type", "post_section", "beam_section",
                                                             "rafter_section", "rafter_spacing_mm"}),
                              "set_loft": frozenset({"joist_section"}),
                              "update_structural_member": frozenset({"member_id", "section_id"}),
                              "set_corner_type": frozenset({"corner_type"}),      # ei ulkonemaa (corner_overhang_mm)
                              "set_foundation": frozenset({"system", "height_mm"}),
                              "set_sauna_bench": frozenset({"room_id", "shape", "tiers"}),
                              "remove_opening": frozenset({"opening_id"}),
                              "place_window": frozenset({"id", "wall_id", "bench_window", "width_mm", "height_mm"})}
# Hirsinurkan tyyppi (D-007, moottorin CornerType). Oletus = ristinurkka (moottorin oletus). Vain hirsimalleille.
CORNER_TYPES = ("cross", "short", "miter", "dovetail", "city")
DEFAULT_CORNER = "cross"
CORNER_LABELS = {"cross": "Ristinurkka", "short": "Lyhytnurkka", "miter": "Jiirinurkka",
                 "dovetail": "Lohenpyrstönurkka", "city": "Citynurkka"}
CORNER_DESCRIPTIONS = {
    "cross": "Hirren päät ulkonevat nurkan yli.", "short": "Lyhyt ristinurkka: päät päättyvät ulkopintaan.",
    "miter": "Tasanurkka 45° jiirillä.", "dovetail": "Tasanurkka, päätypuu näkyvissä.",
    "city": "Tasanurkka, liitos piilossa rakenteen sisällä.",
}
# Perustus (moottorin FoundationSystem). null = ei valittu → ei hinnassa.
FOUNDATIONS = ("slab", "strip", "crawl_space", "piers", "screw_piles")
FOUNDATION_DESCRIPTIONS = {
    "slab": "Eristetty betonilaatta suoraan maan varassa; lattia sisältyy.",
    "strip": "Antura ja sokkeli, sisällä maanvarainen laatta; lattia sisältyy.",
    "crawl_space": "Antura ja sokkeli, tuulettuva ryömintätila. Alapohja ei sisälly hintaan.",
    "piers": "Betonipilarit seinälinjoilla. Alapohja ei sisälly hintaan.",
    "screw_piles": "Teräksiset ruuvipaalut seinälinjoilla. Alapohja ei sisälly hintaan.",
}
FOUNDATION_HEIGHT = (100.0, 1500.0)
BENCH_SHAPES = ("straight", "l_shape", "u_shape", "stepped")
BENCH_SHAPE_LABELS = {"straight": "Suora laude", "l_shape": "L-laude (kulma)", "u_shape": "U-laude",
                      "stepped": "Porraslaude askelmalla"}
BENCH_SHAPE_DESCRIPTIONS = {
    "straight": "Lauteet yhdellä seinällä.", "l_shape": "Lauteet kahdella seinällä kulmassa.",
    "u_shape": "Lauteet kolmella seinällä.", "stepped": "Ylälaude ja askelma (porraslaude).",
}
BENCH_TIERS = (1, 2, 3)
# Pohjamallin vaihdossa säilyvät vain yleiset valinnat; tilojen mitat (sauna_width_mm …) palaavat uuden mallin oletuksiin.
# (corner_type on konfiguraation ylätason kenttä, ei pohjamallin parametri → säilyy pohjamallin vaihdossa, jos uusi malli on hirsimalli.)
CARRY_PARAMS = frozenset({"profile_id", "roof_type", "roof_pitch_deg", "target_wall_height_mm", "heater_type", "size"})
MAX_ADDED_WINDOWS = 6
ADDED_WINDOW = (900.0, 900.0)       # lisätyn ikkunan luonnoskoko (rajataan tuotteen mittasarjaan, jos tuote valittu)
BENCH_WINDOW = (1000.0, 400.0)      # laudeikkunan luonnoskoko
_WALL_ID = re.compile(r"^W[0-9]{1,3}$")
_OPENING_ID = re.compile(r"^[A-Z]{1,2}[0-9]{1,3}$")
ROOF_STRUCTURES = ("trusses", "rafters", "purlins")
STRUCTURE_LABELS = {"trusses": "Kattoristikot (NR)", "rafters": "Kattoparret ja harjapalkki", "purlins": "Orsikatto"}
STRUCTURE_DESCRIPTIONS = {
    "trusses": "Tehdasvalmisteiset NR-kattoristikot; ristikkovalmistaja mitoittaa. Avoin ullakko ei ole mahdollinen.",
    "rafters": "Kattoparret harjapalkin varassa; mahdollistaa avoimen, korkean sisäkaton. Tasakatossa vasat.",
    "purlins": "Perinteinen hirsirakennuksen orsikatto: orret (luonnoksessa liimapuuta) päätykolmioiden varassa "
                "(harja- ja pulpettikatto).",
}
# Rakennuspaikka (alustava mitoitus). Lumikuorma maan kansallisen liitteen arvojoukosta; "unknown" = joukon suurin arvo.
SITE_COUNTRY = "FI"
SITE_UNKNOWN = "unknown"
SITE_TERRAINS = {"0": "Meren ranta tai saaristo", "I": "Järven ranta tai laaja aukea", "II": "Pelto tai harva maaseutu",
                 "III": "Metsä tai asutusalue"}
SIZING_ROUNDS = 4
assert CONFIGURATOR_TOOLS <= policy.DESIGN_TOOLS          # vain suunnittelutyökaluja; ei laskenta-, tarjous- eikä tuotantotyökaluja

DELIVERY_LEVELS = ("log_package", "shell", "turnkey")
LEVEL_INFO = {
    "log_package": {"label": "Hirsipaketti",
                    "includes": ["Hirsirunko (hirret, höyläys, katkaisu, työstöt)", "Ikkunat ja ovet", "Katto", "Valitut varusteet ja terassi"],
                    "price_supported": True},
    "shell": {"label": "Runkovalmis",
              "includes": ["Hirsipaketti", "Asennus ja runkovaiheen työt"], "price_supported": False},
    "turnkey": {"label": "Avaimet käteen",
                "includes": ["Hirsipaketti", "Perustus, lattia, eristys, asennus ja viimeistely"], "price_supported": False},
}
GROUPS = (("foundation", "Perustukset"), ("log_frame", "Hirsirunko"), ("windows_doors", "Ikkunat ja ovet"), ("roof", "Katto"),
          ("roof_structure", "Kattorakenne"), ("loft", "Parvi"),
          ("surface_treatment", "Pintakäsittely"), ("fixtures", "Varusteet ja terassi"), ("delivery", "Toimitus"))
GROUP_LABEL = dict(GROUPS)
OPTIONAL_GROUPS = {"loft", "foundation"}   # schema 1.6 ja perustus: ryhmä listataan vain, kun sille on hintarivejä
SOURCE_GROUP = {
    "raw_material": "log_frame", "planing": "log_frame", "cross_cutting": "log_frame", "cnc": "log_frame",
    "floor": "log_frame", "foundation": "foundation", "insulation": "log_frame",
    "windows_doors": "windows_doors", "windows": "windows_doors", "doors": "windows_doors", "openings": "windows_doors",
    "trims": "windows_doors", "roof": "roof", "roofing": "roof", "finishes": "surface_treatment",
    "roof_structure": "roof_structure", "structural_members": "roof_structure",
    "loft_structure": "loft", "terrace_roof": "fixtures",          # schema 1.6: parvi, terassikatos
    "terrace": "fixtures", "chimney": "fixtures", "sauna": "fixtures", "accessories": "fixtures",
    "hvac_electrical": "fixtures", "transport": "delivery", "packaging": "delivery", "labour": "delivery",
}
COMPONENT_GROUP = {"windows": "windows_doors", "doors": "windows_doors", "trims": "windows_doors", "roofing": "roof",
                   "finishes": "surface_treatment", "chimneys": "fixtures", "sauna_heaters": "fixtures",
                   "sauna_benches": "fixtures"}
COMPONENT_LABEL = {"windows": "Ikkuna", "doors": "Ovi", "trims": "Vuorilauta", "roofing": "Kate",
                   "finishes": "Kuullote", "chimneys": "Savupiippu", "sauna_heaters": "Kiuas", "sauna_benches": "Laude"}
PARAM_STEP = {  # parametri → vaihe (UI-ryhmittely)
    "width_mm": "size", "depth_mm": "size", "target_wall_height_mm": "size", "profile_id": "profile",
    "roof_type": "roof", "roof_pitch_deg": "roof", "terrace_depth_mm": "extras", "heater_type": "sauna",
    "size": "size", "own_entrance": "layout",
    "loft": "extras", "terrace_roof": "extras", "knee_wall_mm": "size"}   # schema 1.6
CHOICE_LABELS = {"gable": "Harjakatto", "shed": "Pulpettikatto", "flat": "Tasakatto", "wood": "Puukiuas",
                 "electric": "Sähkökiuas", "S": "S", "M": "M", "L": "L", "XL": "XL", "XXL": "XXL",
                 "no": "Ei", "yes": "Kyllä", "none": "Ei katosta", "extension": "Katon jatke"}
STEPS = [("template", "Pohjamalli"), ("site", "Rakennuspaikka"), ("size", "Mitat"), ("foundation", "Perustukset"),
         ("layout", "Tilat"), ("sauna", "Sauna"),
         ("profile", "Hirsiprofiili"),
         ("roof", "Katto"), ("windows_doors", "Ikkunat ja ovet"), ("surface_treatment", "Pintakäsittely"),
         ("extras", "Lisävarusteet"), ("delivery", "Toimitussisältö")]

DISCLAIMER_TEXT = {
    "ESTIMATE_NOT_BINDING": {"fi": "Hinta on suuntaa-antava arvio eikä sitova tarjous. Lopullinen hinta ja toimitussisältö vahvistetaan tarjouksessa.",
                             "en": "The price is an indicative estimate, not a binding offer. The final price and scope are confirmed in the quotation."},
    "NOT_STRUCTURAL_APPROVAL": {"fi": "Konfiguraatio ei ole rakennesuunnittelijan hyväksymä eikä väitä määräystenmukaisuutta.",
                                "en": "The configuration is not approved by a structural engineer and makes no claim of regulatory compliance."},
    "EXAMPLE_PRICES": {"fi": "Hinnasto on esimerkkihinnasto, ei valmistajan vahvistettu hinnasto.",
                       "en": "The price list is an example list, not a manufacturer-confirmed price list."},
    "QUOTE_ONLY_ITEMS": {"fi": "Hintaan eivät sisälly tarjouksella hinnoiteltavat osat.",
                         "en": "The price excludes items that are priced by quotation."},
    "VAT_PROVISIONAL": {"fi": "ALV-kanta on alustava (ei vahvistettu viranomaislähteestä).",
                        "en": "The VAT rate is provisional (not confirmed from an official source)."},
}


# ------------------------------------------------------------------ yleistä

class _LRU:
    def __init__(self, size: int):
        self.size, self.d, self.lock = size, OrderedDict(), threading.Lock()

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

    def clear(self):
        with self.lock:
            self.d.clear()


_spec_cache = _LRU(256)       # config_hash → (kanoninen speksi, työkalukutsut)
_price_cache = _LRU(1024)     # (spec_hash, hinnaston tiiviste, maa) → asiakashinta (ilman show_prices-käsittelyä)
_delta_cache = _LRU(512)
_structural_cache = _LRU(512)  # config_hash → asiakkaan alustava mitoitus


def clear_caches() -> None:
    for c in (_spec_cache, _price_cache, _delta_cache, _structural_cache):
        c.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def lib():
    return eng.library(MANUFACTURER)


def cfg_error(code: str, message: str, status: int = 422, **extra: Any) -> ApiError:
    return ApiError(status, code, message, **extra)


# ------------------------------------------------------------------ konfiguraatio

def default_config(template_id: str = DEFAULT_TEMPLATE) -> dict[str, Any]:
    t = _template(template_id)
    return {"template_id": t.id, "params": _resolve_params(t, {}),
            "windows": {"product_ref": None, "added": [], "removed": []},
            "doors": {"product_ref": None}, "roof": {"material_ref": None, "color_code": None, "structure": None},
            "finish": {"exterior_ref": None, "interior_ref": None}, "delivery_level": "log_package",
            "sauna": {"bench_shape": None, "bench_tiers": None}, "corner_type": DEFAULT_CORNER,
            "site": {"snow_load": None, "terrain": None},
            "foundation": {"system": None, "height_mm": None}}


def snow_values() -> list[float]:
    return ground_snow_load_values(SITE_COUNTRY) or []


def snow_options() -> list[str]:
    return [f"{v:g}" for v in snow_values()]


def has_log_corners(t: tpl.Template) -> bool:
    """BR: nurkkatyyppi koskee hirsirakennuksia. Kaikki nykyiset pohjamallit ovat hirsimalleja; moduuli-/elementtimallit
    (ilman hirsinurkkia) merkitään pohjamallin `log_corners = False`."""
    return getattr(t, "log_corners", True)


def has_sauna(t: tpl.Template) -> bool:
    return "laude" in t.features


def _normalize(cfg: dict[str, Any]) -> dict[str, Any]:
    """Vanhat (tallennetut) konfiguraatiot ilman saunan ja ikkunoiden lisä-/poistokenttiä → nykyinen muoto."""
    w = cfg.setdefault("windows", {"product_ref": None})
    w.setdefault("added", [])
    w.setdefault("removed", [])
    cfg.setdefault("sauna", {"bench_shape": None, "bench_tiers": None})
    cfg.setdefault("corner_type", DEFAULT_CORNER)
    cfg.setdefault("site", {"snow_load": None, "terrain": None})
    cfg.setdefault("foundation", {"system": None, "height_mm": None})
    return cfg


def _template(template_id: Any) -> tpl.Template:
    t = tpl.TEMPLATES.get(template_id) if isinstance(template_id, str) else None
    if t is None:
        raise cfg_error("CONFIG_INVALID", f"Tuntematon pohjamalli: {template_id}.", loc="template_id")
    return t


def _ok_param(p: tpl.TemplateParam, v: Any) -> bool:
    if p.kind == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool) and (p.min is None or v >= p.min) \
            and (p.max is None or v <= p.max) and tpl.on_step(p, float(v))
    if p.kind == "choice":
        return v in p.choices
    return isinstance(v, str)


def _resolve_params(t: tpl.Template, given: dict[str, Any]) -> dict[str, Any]:
    try:
        out = tpl.resolve_params(t, given, lib())
    except tpl.TemplateError as e:
        raise cfg_error("CONFIG_INVALID", str(e), loc=e.loc or "params") from None
    kinds = {p.name: p.kind for p in t.params}
    return {k: (float(v) if kinds.get(k) == "number" else v) for k, v in out.items()}   # kanoninen muoto (hash)


def _offered(cat: str, ref: Optional[str], *, sub: Optional[str] = None):
    """Tuote kirjastosta, jos se on tarjolla konfiguraattorissa (vahvistettu, oikea laji); muuten CONFIG_OPTION_UNAVAILABLE."""
    c, item = find_component(lib(), ref)
    ok = item is not None and c == cat and is_verified(item)
    if ok and cat == "windows":
        ok = _window_offered(item)
    elif ok and cat == "doors":
        ok = _door_offered(item)
    elif ok and cat == "finishes":
        ok = item.category == sub
    if not ok:
        raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Valinta {ref} ei ole tarjolla.", loc=cat)
    return item


def _window_offered(w) -> bool:
    return w.size_range is not None and w.type in ("side_hung", "fixed", "other", None)


def _door_offered(d) -> bool:
    return d.size_range is not None and d.type in ("exterior", "terrace")


def apply_change(cfg: dict[str, Any], ch: dict[str, Any]) -> dict[str, Any]:
    """Uusi konfiguraatio = nykyinen + muutos (`ch` = pyynnön asetetut kentät). Validoi kaiken; ei sivuvaikutuksia."""
    new = _normalize(json.loads(json.dumps(cfg)))
    given = dict(ch.get("params") or {})
    if "template_id" in ch and ch["template_id"] != cfg["template_id"]:
        t = _template(ch["template_id"])
        carry = {k: v for k, v in cfg["params"].items()
                 if k in CARRY_PARAMS and any(p.name == k and _ok_param(p, v) for p in t.params)}
        new["template_id"], new["params"] = t.id, _resolve_params(t, {**carry, **given})
        # seinien ja aukkojen tunnisteet ovat mallikohtaisia → ikkunoiden lisäykset/poistot nollataan
        new["windows"]["added"], new["windows"]["removed"] = [], []
        if not has_sauna(t):
            new["sauna"] = {"bench_shape": None, "bench_tiers": None}
    else:
        t = _template(cfg["template_id"])
        cur = dict(cfg["params"])
        if "size" in given and given["size"] != cur.get("size"):
            for k in ("width_mm", "depth_mm"):       # kokovariantti asettaa mitat, ellei niitä anneta samassa muutoksessa
                if k not in given:
                    cur.pop(k, None)
        new["params"] = _resolve_params(t, {**cur, **given})
    if "corner_type" in ch:
        ct = ch["corner_type"]
        if ct not in CORNER_TYPES:
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Nurkkatyyppi {ct} ei ole tarjolla.", loc="corner_type")
        if ct != DEFAULT_CORNER and not has_log_corners(t):
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", "Pohjamallissa ei ole hirsinurkkia.", loc="corner_type")
        new["corner_type"] = ct
    elif not has_log_corners(t):
        new["corner_type"] = DEFAULT_CORNER
    if "windows" in ch:
        w = dict(new["windows"])
        w.update(ch["windows"])
        ref = w.get("product_ref")
        if ref is not None:
            _offered("windows", ref)
        new["windows"] = {"product_ref": ref, "added": _added_windows(w.get("added")),
                          "removed": _removed_windows(w.get("removed"))}
    if "sauna" in ch:
        sa = {**new["sauna"], **ch["sauna"]}
        if (sa.get("bench_shape") is not None or sa.get("bench_tiers") is not None) and not has_sauna(t):
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", "Pohjamallissa ei ole saunaa.", loc="sauna")
        if sa.get("bench_shape") is not None and sa["bench_shape"] not in BENCH_SHAPES:
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Laudemuoto {sa['bench_shape']} ei ole tarjolla.",
                            loc="sauna.bench_shape")
        if sa.get("bench_tiers") is not None and sa["bench_tiers"] not in BENCH_TIERS:
            raise cfg_error("CONFIG_INVALID", "Lauteen tasojen määrä on 1–3.", loc="sauna.bench_tiers")
        new["sauna"] = {"bench_shape": sa.get("bench_shape"), "bench_tiers": sa.get("bench_tiers")}
    if "doors" in ch:
        ref = ch["doors"].get("product_ref")
        if ref is not None:
            _offered("doors", ref)
        new["doors"] = {"product_ref": ref}
    if "roof" in ch:
        r = dict(new["roof"])
        r.setdefault("structure", None)
        r.update(ch["roof"])
        if r["material_ref"] is None:
            if ch["roof"].get("color_code") is not None:
                raise cfg_error("CONFIG_INVALID", "Katteen väri vaatii katemateriaalin.", loc="roof.color_code")
            r["color_code"] = None
        else:
            item = _offered("roofing", r["material_ref"])
            if r["color_code"] is not None and r["color_code"] not in {c.code for c in item.colors}:
                if "color_code" in ch["roof"]:
                    raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Katteella {item.id} ei ole väriä {r['color_code']}.",
                                    loc="roof.color_code")
                r["color_code"] = None      # vaihdettaessa katetta vanha väri putoaa, jos se ei kuulu uudelle (kuten moottorissa)
        if r.get("structure") is not None and r["structure"] not in ROOF_STRUCTURES:
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Kattorakenne {r['structure']} ei ole tarjolla.",
                            loc="roof.structure")
        new["roof"] = {"material_ref": r["material_ref"], "color_code": r["color_code"], "structure": r.get("structure")}
    new["roof"].setdefault("structure", None)
    if new["roof"]["structure"] == "purlins" and new["params"].get("roof_type") == "flat":
        # orret vaativat harja-/pulpettikaton: suora valinta hylätään, kattotyypin vaihto palauttaa mallin oletukseen
        if "structure" in (ch.get("roof") or {}):
            raise cfg_error("CONFIG_INVALID", "Orsirakenne vaatii harja- tai pulpettikaton.", loc="roof.structure")
        new["roof"]["structure"] = None
    if "finish" in ch:
        f = dict(new["finish"])
        f.update(ch["finish"])
        for k, sub in (("exterior_ref", "wall_stain"), ("interior_ref", "interior_stain")):
            if f[k] is not None:
                _offered("finishes", f[k], sub=sub)
        new["finish"] = {"exterior_ref": f["exterior_ref"], "interior_ref": f["interior_ref"]}
    if "site" in ch:
        si = {**new["site"], **ch["site"]}
        for k, allowed in (("snow_load", snow_options()), ("terrain", list(SITE_TERRAINS))):
            if si.get(k) is not None and si[k] != SITE_UNKNOWN and si[k] not in allowed:
                raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Rakennuspaikan arvo {si[k]} ei ole tarjolla.", loc="site")
        new["site"] = {"snow_load": si.get("snow_load"), "terrain": si.get("terrain")}
    if "foundation" in ch:
        fd = {**new["foundation"], **ch["foundation"]}
        if fd["system"] is not None and fd["system"] not in FOUNDATIONS:
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", f"Perustus {fd['system']} ei ole tarjolla.", loc="foundation")
        if fd["system"] != new["foundation"]["system"] and "height_mm" not in ch["foundation"]:
            fd["height_mm"] = None          # perustustavan vaihto palauttaa sen oletuskorkeuden
        h = fd["height_mm"]
        if h is not None and (fd["system"] is None or isinstance(h, bool) or not isinstance(h, (int, float))
                              or not FOUNDATION_HEIGHT[0] <= h <= FOUNDATION_HEIGHT[1]):
            raise cfg_error("CONFIG_INVALID", "Perustuksen korkeus on 100–1 500 mm ja vaatii perustustavan.",
                            loc="foundation.height_mm")
        new["foundation"] = {"system": fd["system"], "height_mm": float(h) if h is not None else None}
    if "delivery_level" in ch:
        if ch["delivery_level"] not in DELIVERY_LEVELS:
            raise cfg_error("CONFIG_INVALID", "Tuntematon toimitussisältötaso.", loc="delivery_level")
        new["delivery_level"] = ch["delivery_level"]
    return new


def _added_windows(v: Any) -> list[dict[str, Any]]:
    """Lisätyt ikkunat: [{wall_id, bench_window, product_ref}] (kanoninen muoto). Seinä tarkistetaan moottorissa."""
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > MAX_ADDED_WINDOWS:
        raise cfg_error("CONFIG_INVALID", f"Ikkunoita voi lisätä enintään {MAX_ADDED_WINDOWS}.", loc="windows.added")
    out = []
    for it in v:
        if not isinstance(it, dict) or set(it) - {"wall_id", "bench_window", "product_ref"} \
                or not isinstance(it.get("wall_id"), str) or not _WALL_ID.match(it["wall_id"]) \
                or not isinstance(it.get("bench_window", False), bool):
            raise cfg_error("CONFIG_INVALID", "Virheellinen lisätty ikkuna.", loc="windows.added")
        ref = it.get("product_ref")
        if ref is not None:
            _offered("windows", ref)
        out.append({"wall_id": it["wall_id"], "bench_window": bool(it.get("bench_window", False)), "product_ref": ref})
    return out


def _removed_windows(v: Any) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > 20 or not all(isinstance(x, str) and _OPENING_ID.match(x) for x in v):
        raise cfg_error("CONFIG_INVALID", "Virheellinen poistettavien ikkunoiden luettelo.", loc="windows.removed")
    return sorted(set(v))


def validate_stored_config(cfg: Any) -> dict[str, Any]:
    """Jaetun linkin / luottamattoman lähteen konfiguraatio → kanoninen konfiguraatio (virhe → CONFIG_INVALID)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("template_id"), str):
        raise cfg_error("CONFIG_INVALID", "Virheellinen konfiguraatio.", loc="config")
    base = default_config(cfg["template_id"])
    params = cfg.get("params")
    ch: dict[str, Any] = {"params": params if isinstance(params, dict) else {}}
    for k in ("windows", "doors", "roof", "finish", "sauna", "site", "foundation"):
        if isinstance(cfg.get(k), dict):
            ch[k] = {kk: vv for kk, vv in cfg[k].items() if kk in base[k]}
    if "delivery_level" in cfg:
        ch["delivery_level"] = cfg["delivery_level"]
    if "corner_type" in cfg:
        ch["corner_type"] = cfg["corner_type"]
    for _ in range(6):         # tuote, jota ei enää tarjota (katalogi muuttunut), pudotetaan pois; muu virhe nostetaan
        try:
            return apply_change(base, ch)
        except ApiError as e:
            loc = (e.detail or {}).get("loc") if isinstance(e.detail, dict) else None
            key = {"windows": "windows", "doors": "doors", "roofing": "roof", "roof.color_code": "roof",
                   "finishes": "finish", "sauna": "sauna", "corner_type": "corner_type", "site": "site",
                   "foundation": "foundation"}.get(loc)
            if (e.detail or {}).get("code") != "CONFIG_OPTION_UNAVAILABLE" or key is None or key not in ch:
                raise
            ch.pop(key)
    raise cfg_error("CONFIG_INVALID", "Virheellinen konfiguraatio.", loc="config")


# ------------------------------------------------------------------ spesifikaation rakennus (työkalukutsut)

def config_hash(cfg: dict[str, Any]) -> str:
    return _hash([cfg, lib().version, components_digest()])[:32]


def components_digest() -> str:
    return components_of(lib()).digest[:16]


def _run(spec: BuildingSpec, calls: list, name: str, args: dict) -> BuildingSpec:
    allow = CONFIGURATOR_ARG_ALLOWLIST.get(name)
    if name not in CONFIGURATOR_TOOLS or set(args) & set(policy.APPROVAL_ARGS) or (allow is not None and set(args) - allow):
        raise ToolError("FORBIDDEN", f"Työkalu {name} ei ole sallittu konfiguraattorissa.")   # puolustava
    if name == "remove_opening":     # vain ikkunat; ovia ei poisteta (puolustava, myös apply-tasolla)
        o = next((o for fl in spec.floors for o in fl.openings if o.id == args.get("opening_id")), None)
        if o is None or o.kind != OpeningKind.window:
            raise ToolError("FORBIDDEN", "Konfiguraattorissa voi poistaa vain ikkunoita.")
    out = ops.apply_tool(spec, name, args, library=lib())
    calls.append({"tool": name, "args": args})
    return out.spec


def build_canon_spec(cfg: dict[str, Any]) -> tuple[BuildingSpec, list[dict[str, Any]]]:
    """Konfiguraatiosta kanoninen speksi (kiinteä id/nimi → jaetut välimuistit) ja käytetyt työkalukutsut."""
    key = config_hash(cfg)
    hit = _spec_cache.get(key)
    if hit is not None:
        return hit[0].model_copy(deep=True), [dict(c) for c in hit[1]]
    calls: list[dict[str, Any]] = []
    try:
        spec = BuildingSpec(id=CANON_ID, name=CANON_NAME, floors=[Floor(id="F0")])
        args = {k: v for k, v in sorted(cfg["params"].items())}
        spec = _run(spec, calls, "create_from_template", {"template_id": cfg["template_id"], "name": CANON_NAME, **args})
        rs = (cfg.get("roof") or {}).get("structure")
        if rs is not None and (spec.roof.structure is None or spec.roof.structure.system.value != rs):
            spec = _run(spec, calls, "set_roof_structure", {"system": rs})
        ct = cfg.get("corner_type", DEFAULT_CORNER)
        if ct != spec.corner_type.value:
            spec = _run(spec, calls, "set_corner_type", {"corner_type": ct})
        fd = cfg.get("foundation") or {}
        if fd.get("system") is not None:
            spec = _run(spec, calls, "set_foundation", {"system": fd["system"], "height_mm": fd.get("height_mm")})
        spec = _apply_sauna_and_windows(spec, calls, cfg)
        if cfg["roof"]["material_ref"] is not None:
            spec = _run(spec, calls, "set_roof_material", {"roof_material_ref": cfg["roof"]["material_ref"],
                                                            "color_code": cfg["roof"]["color_code"]})
        f = cfg["finish"]
        if f["exterior_ref"] is not None or f["interior_ref"] is not None:
            spec = _run(spec, calls, "set_wall_finish", {k: v for k, v in (
                ("exterior_stain_ref", f["exterior_ref"]), ("interior_stain_ref", f["interior_ref"])) if v is not None})
        walls = {w.id: w for fl in spec.floors for w in fl.walls}
        own = {f"OX{i + 1}": a["product_ref"] for i, a in enumerate(cfg["windows"].get("added") or [])
               if a.get("product_ref")}
        for o in sorted((o for fl in spec.floors for o in fl.openings), key=lambda o: o.id):
            if o.kind == OpeningKind.window and (own.get(o.id) or cfg["windows"]["product_ref"]):
                ref = own.get(o.id) or cfg["windows"]["product_ref"]
            elif o.kind == OpeningKind.door and cfg["doors"]["product_ref"] \
                    and walls[o.wall_id].kind == WallKind.exterior:
                ref = cfg["doors"]["product_ref"]
            else:
                continue
            spec = _run(spec, calls, "set_opening_product", {"opening_id": o.id, "product_ref": ref, "resize": True})
        spec = _apply_site(spec, calls, cfg)
    except ToolError as e:
        raise cfg_error("CONFIG_INVALID", e.message, tool_code=e.code, details=e.details) from None
    except tpl.TemplateError as e:                                   # pragma: no cover - ops muuntaa ToolErroriksi
        raise cfg_error("CONFIG_INVALID", str(e), loc=e.loc) from None
    _spec_cache.put(key, (spec.model_copy(deep=True), [dict(c) for c in calls]))
    return spec, calls


def _apply_site(spec: BuildingSpec, calls: list, cfg: dict[str, Any]) -> BuildingSpec:
    """Rakennuspaikan kuormat ja alustava mitoitus: moottorin ehdottamat koot otetaan käyttöön, kunnes ehdotus ei muutu.
    Ei tehdä mitään ennen kuin asiakas on valinnut lumikuorman."""
    si = cfg.get("site") or {}
    snow = si.get("snow_load")
    if snow is None or spec.roof.structure is None or not snow_values():
        return spec
    unknown = snow == SITE_UNKNOWN
    terrain = si.get("terrain")
    spec = _run(spec, calls, "set_roof_structure", {
        "system": spec.roof.structure.system.value, "snow_load_country": SITE_COUNTRY,
        "snow_load_kn_m2": max(snow_values()) if unknown else float(snow),
        "snow_load_source": "Asiakas ei tiennyt arvoa: käytetty arvojoukon suurinta" if unknown
        else "Asiakkaan valinta konfiguraattorissa; tarkistettava asetuksen kartasta",
        "wind_terrain": terrain if terrain in SITE_TERRAINS else "0"})
    for _ in range(SIZING_ROUNDS):
        d = preliminary_of(spec)
        todo = sizing_calls(spec, lib(), d) if d is not None else []
        if not todo:
            break
        for name, args in todo:
            spec = _run(spec, calls, name, args)
    return spec


def preliminary_of(spec: BuildingSpec) -> Optional[PreliminaryDesign]:
    st = prepare(spec, lib()).structure
    return st.result.preliminary if st is not None and st.result is not None else None


def design_status(d: PreliminaryDesign) -> str:
    """exceeds = jokin osa tai aukko ei riitä, partial = jotain jäi laskematta, ok = kaikki laskettu ja riittää."""
    if any(k.ok is False for k in d.checks) or any(not o.lintel_section_id and not o.note for o in d.openings):
        return "exceeds"
    return "partial" if any(k.ok is None for k in d.checks) or any(o.note for o in d.openings) else "ok"


def site_available(org: Organization) -> bool:
    """Rakennuspaikka-vaihe vain maassa, jonka lumi- ja tuuliarvot tunnetaan."""
    return (org.country or SITE_COUNTRY) == SITE_COUNTRY and bool(snow_values())


def check_site(org: Organization, cfg: dict[str, Any]) -> None:
    if (cfg.get("site") or {}).get("snow_load") is not None and not site_available(org):
        raise cfg_error("CONFIG_OPTION_UNAVAILABLE", "Rakennuspaikan mitoitus ei ole käytössä tässä maassa.", loc="site")


def _alternatives(cfg: dict[str, Any], d: PreliminaryDesign) -> list[dict[str, Any]]:
    """Vaihtoehdot liian suurelle jännevälille. Jokainen on laskettu samalla moottorilla ja todettu riittäväksi."""
    def works(ch: dict[str, Any]) -> bool:
        try:
            new = apply_change(cfg, ch)
            spec, _ = build_canon_spec(new)
            d2 = preliminary_of(spec)
            return d2 is not None and design_status(d2) == "ok"
        except ApiError:
            return False

    out: list[dict[str, Any]] = []
    t = _template(cfg["template_id"])
    cur = (cfg.get("roof") or {}).get("structure") or t.roof_structure
    out += [{"kind": "roof_structure", "id": x, "patch": {"roof": {"structure": x}}} for x in ROOF_STRUCTURES
            if x != cur and works({"roof": {"structure": x}})]
    for p in t.params:
        if p.name not in ("width_mm", "depth_mm"):
            continue
        step, lo, now = float(p.step or 100), float(p.min), float(cfg["params"][p.name])
        a, b = 0, int(round((now - lo) / step)) - 1         # suurin toimiva mitta puolitushaulla
        if b < 0 or not works({"params": {p.name: lo}}):
            continue
        while a < b:
            mid = (a + b + 1) // 2
            a, b = (mid, b) if works({"params": {p.name: lo + mid * step}}) else (a, mid - 1)
        out.append({"kind": "param", "id": p.name, "value": lo + a * step, "patch": {"params": {p.name: lo + a * step}}})
    return out


def structural_json(cfg: dict[str, Any], spec: BuildingSpec) -> Optional[dict[str, Any]]:
    """Asiakkaalle näytettävä alustava mitoitus. None, kun rakennuspaikkaa ei ole valittu."""
    if (cfg.get("site") or {}).get("snow_load") is None:
        return None
    key = config_hash(cfg)
    hit = _structural_cache.get(key)
    if hit is None:
        d = preliminary_of(spec)
        if d is None:
            return None
        status = design_status(d)
        names = {s.id: s.name for s in lib().structural.sections}
        members: dict[tuple, dict[str, Any]] = {}
        for k in d.checks:
            row = {"kind": k.member_kind, "section": names.get(k.section_id, k.section_id), "span_mm": k.span_mm,
                   "spacing_mm": k.spacing_mm, "ok": k.ok, "max_span_mm": k.max_span_mm}
            old = members.get((k.member_kind, k.section_id, k.ok))
            if old is None or (k.span_mm or 0) > (old["span_mm"] or 0):
                members[(k.member_kind, k.section_id, k.ok)] = row
        st = prepare(spec, lib()).structure.result
        hit = {"status": status, "snow_unknown": cfg["site"]["snow_load"] == SITE_UNKNOWN,
               "terrain_assumed": cfg["site"].get("terrain") not in SITE_TERRAINS,
               "loads": d.loads.model_dump(mode="json"), "members": list(members.values()),
               "trusses": [{"span_mm": x.span_mm, "count": x.count} for x in st.trusses],
               "openings": [{"id": o.opening_id, "width_mm": o.width_mm, "max_width_mm": o.max_width_mm,
                             "lintel": names.get(o.lintel_section_id), "calculated": not o.note} for o in d.openings],
               "alternatives": _alternatives(cfg, d) if status == "exceeds" else []}
        _structural_cache.put(key, hit)
    return json.loads(json.dumps(hit))


def sauna_room_id(spec: BuildingSpec) -> Optional[str]:
    return next((r.id for fl in spec.floors for r in fl.rooms if (r.function or "") == "sauna"), None)


def _apply_sauna_and_windows(spec: BuildingSpec, calls: list, cfg: dict[str, Any]) -> BuildingSpec:
    """Saunan lauteet (set_sauna_bench), poistetut ikkunat (remove_opening, vain ikkunat) ja lisätyt ikkunat
    (place_window, automaattinen sijainti) – samassa kiinteässä järjestyksessä aina."""
    cfg = _normalize(json.loads(json.dumps(cfg)))
    sa = cfg["sauna"]
    if sa["bench_shape"] is not None or sa["bench_tiers"] is not None:
        rid = sauna_room_id(spec)
        if rid is None:
            raise cfg_error("CONFIG_OPTION_UNAVAILABLE", "Pohjamallissa ei ole saunaa.", loc="sauna")
        args: dict[str, Any] = {"room_id": rid, "shape": sa["bench_shape"] or "straight"}
        if sa["bench_tiers"] is not None:
            args["tiers"] = sa["bench_tiers"]
        spec = _run(spec, calls, "set_sauna_bench", args)
    ops_by_id = {o.id: o for fl in spec.floors for o in fl.openings}
    for oid in cfg["windows"]["removed"]:
        o = ops_by_id.get(oid)
        if o is None or o.kind != OpeningKind.window:
            raise cfg_error("CONFIG_INVALID", "Vain pohjamallin ikkunoita voi poistaa (ei ovia).",
                            loc="windows.removed")
        spec = _run(spec, calls, "remove_opening", {"opening_id": oid})
    for i, a in enumerate(cfg["windows"]["added"]):
        w, h = BENCH_WINDOW if a["bench_window"] else ADDED_WINDOW
        spec = _run(spec, calls, "place_window", {"id": f"OX{i + 1}", "wall_id": a["wall_id"],
                                                  "bench_window": a["bench_window"], "width_mm": w, "height_mm": h})
    return spec


def model_of(spec: BuildingSpec) -> GeneratedModel:
    return eng.model_for(spec)


# ------------------------------------------------------------------ hinta (asiakastaso)

def _allocate(total: int, weights: list[int]) -> list[int]:
    """Jakaa kokonaisluvun painojen suhteessa suurimman jäännöksen menetelmällä (summa täsmää, deterministinen)."""
    s = sum(weights)
    if not weights:
        return []
    if s <= 0:
        return [total] + [0] * (len(weights) - 1)
    base = [total * w // s for w in weights]
    rest = total - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % s), i))
    for i in order[:rest]:
        base[i] += 1
    return base


def _quote_only_items(spec: BuildingSpec, costs: dict) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    smat: Optional[dict[str, Any]] = None
    for i in costs.get("issues") or []:
        if i.get("code") == "STRUCTURE_PRICE_MISSING" and i.get("entity_id"):
            if smat is None:
                st = eng.model_for(spec).structure
                smat = {m.key: m for m in (st.materials if st is not None else [])}
            m = smat.get(i["entity_id"])
            if m is not None and m.key not in seen:
                seen[m.key] = {"id": m.key, "group": "roof_structure",
                               "label": f"{'Kattorakenne' if m.group == 'roof' else 'Pilarit ja palkit'}: {m.description}"}
            continue
        if i.get("code") == "FOUNDATION_PRICE_MISSING" and i.get("entity_id"):
            fd = eng.model_for(spec).foundation
            seen.setdefault(i["entity_id"], {"id": i["entity_id"], "group": "foundation",
                                             "label": f"Perustukset: {fd.name if fd else ''}"})
            continue
        if i.get("code") != "COMPONENT_PRICE_MISSING" or not i.get("entity_id"):
            continue
        cat, item = find_component(lib(), i["entity_id"])
        if item is None or item.id in seen:
            continue
        name = f"{item.manufacturer or ''} {item.model or ''}".strip() or item.id
        seen[item.id] = {"id": item.id, "group": COMPONENT_GROUP.get(cat, "fixtures"),
                         "label": f"{COMPONENT_LABEL.get(cat, 'Tuote')}: {name}"}
    st = eng.model_for(spec).structure
    d = st.preliminary if st is not None else None
    if d is not None:      # liian heikkoa osaa tai hinnoittelematonta ylityspalkkia ei esitetä valmiina hintana
        for k in d.checks:
            if k.ok is not True:
                seen[f"prelim:{k.target}"] = {
                    "id": f"prelim:{k.target}", "group": "roof_structure",
                    "label": f"{'Vahvempi rakenne' if k.ok is False else 'Mitoitus avoin'}: {KIND_NAMES_FI.get(k.member_kind, k.member_kind)} {k.target}"}
        for o in d.openings:
            seen[f"prelim:{o.opening_id}"] = {"id": f"prelim:{o.opening_id}", "group": "roof_structure",
                                              "label": f"Ylityspalkki aukon {o.opening_id} yläpuolelle"}
    return [seen[k] for k in sorted(seen)]


def _compute_price(db: Session, org: Organization, spec: BuildingSpec) -> dict[str, Any]:
    """Asiakashinta kanoniselle speksille (ei show_prices-käsittelyä, ei toimitustasoa). Välimuistissa."""
    price = eng.pricing(db, org.id, MANUFACTURER, org.country)
    key = (eng.hash_of(spec), _hash(price)[:24], org.country, get_settings().CONFIGURATOR_CUTTING_TIME_LIMIT_S)
    hit = _price_cache.get(key)
    if hit is not None:
        return hit
    model = eng.model_for(spec)
    m = eng.materials_for(spec, model, price, time_limit_s=get_settings().CONFIGURATOR_CUTTING_TIME_LIMIT_S)
    costs = m["costs"]
    if costs is None:
        out = {"available": False, "reason": "PRICE_UNAVAILABLE"}
        _price_cache.put(key, out)
        return out
    vat, vat_source, vat_status = _vat(org.country, costs["vat_pct"])
    lines = qc.engine_lines(costs)
    priced, tot = qc.recompute(lines, qc.D(costs["margin_pct"]), vat)
    quote_items = _quote_only_items(spec, costs)
    # ryhmäsummat (kate sisältyy jo riveihin); yleiskulurivi jaetaan ryhmille suhteessa, jotta sitä ei paljasteta
    sums = {g: 0 for g, _ in GROUPS}
    present: set[str] = set()
    overhead = 0
    for l in priced:
        if l.get("source_category") == "overhead" or l["category"] == "overhead":
            overhead += l["price_cents"]
        else:
            g = SOURCE_GROUP.get(l.get("source_category") or l["category"], "fixtures")
            sums[g] += l["price_cents"]
            present.add(g)
    ids = [g for g, _ in GROUPS if g != "delivery"]
    alloc = _allocate(overhead, [sums[g] for g in ids])
    for g, a in zip(ids, alloc):
        sums[g] += a
    net_total = tot["net_cents"]
    gross_total = tot["gross_cents"]
    gross_alloc = dict(zip(ids, _allocate(gross_total, [sums[g] for g in ids])))
    quote_groups = {q["group"] for q in quote_items}
    groups = []
    for gid, label in GROUPS:
        if gid == "delivery":      # kuljetus riippuu osoitteesta; hinnastossa ei etäisyyttä → aina tarjouksella
            groups.append({"id": gid, "label": label, "net_cents": None, "gross_cents": None, "price_status": "quote"})
            continue
        if gid in OPTIONAL_GROUPS and gid not in present and gid not in quote_groups:
            continue               # valinnainen ryhmä (parvi) näytetään vain, kun mallissa on sitä
        status = "partial" if gid in quote_groups else ("priced" if gid in present else "none")   # none = ei valintaa
        groups.append({"id": gid, "label": label, "net_cents": sums[gid], "gross_cents": gross_alloc[gid],
                       "price_status": status})
    is_example = bool(price.get("is_example", True)) or bool(costs.get("contains_example_prices"))
    out = {"available": True, "currency": "EUR", "is_example": is_example,
           "totals": {"net_cents": net_total, "vat_cents": tot["vat_cents"], "gross_cents": gross_total,
                      "vat_pct": qc.pct_str(vat), "vat_source": vat_source, "vat_status": vat_status},
           "groups": groups, "quote_only_items": quote_items, "partial": bool(quote_items)}
    _price_cache.put(key, out)
    return out


def _vat(country: Optional[str], price_list_vat: Any) -> tuple[Decimal, str, Optional[str]]:
    from .quotations import resolve_vat
    return resolve_vat(country, None, price_list_vat)


def disclaimers(p: dict[str, Any], lang: str) -> list[dict[str, str]]:
    codes = ["ESTIMATE_NOT_BINDING", "NOT_STRUCTURAL_APPROVAL"]
    if p.get("is_example"):
        codes.append("EXAMPLE_PRICES")
    if p.get("partial") or p.get("level_quote_only"):
        codes.append("QUOTE_ONLY_ITEMS")
    if (p.get("totals") or {}).get("vat_status") not in (None, "verified"):
        codes.append("VAT_PROVISIONAL")
    k = "fi" if lang == "fi" else "en"
    return [{"code": c, "text": DISCLAIMER_TEXT[c][k]} for c in codes]


def price_json(db: Session, org: Organization, cfg: dict[str, Any], spec: BuildingSpec, *, show_prices: bool,
               lang: str = "fi") -> dict[str, Any]:
    """Vastauksen `price`-kenttä. show_prices=false → ei summia lainkaan."""
    if not show_prices:
        return {"show_prices": False, "available": False, "reason": "PRICES_HIDDEN"}
    base = _compute_price(db, org, spec)
    if not base["available"]:
        return {"show_prices": True, **base}
    level = cfg["delivery_level"]
    info = LEVEL_INFO[level]
    out = {"show_prices": True, **json.loads(json.dumps(base))}
    out["delivery_level"] = {"id": level, "label": info["label"],
                             "price_status": "priced" if info["price_supported"] else "quote"}
    out["level_quote_only"] = not info["price_supported"]
    out["partial"] = bool(base["partial"]) or not info["price_supported"]
    out["disclaimers"] = disclaimers(out, lang)
    return out


def gross_of(p: dict[str, Any]) -> Optional[int]:
    return p["totals"]["gross_cents"] if p.get("available") else None


# ------------------------------------------------------------------ hintavaikutus (delta)

def _candidates(step: str, cfg: dict[str, Any]) -> list[tuple[str, Optional[str], dict[str, Any], Optional[Any]]]:
    """(valinnan id, tuote-id, muutos, tuote) – tuote annetaan vain komponenttivalinnoille (hinnan tunnistus)."""
    L = lib()
    comps = components_of(L)
    out: list[tuple[str, Optional[str], dict[str, Any], Optional[Any]]] = []
    t = _template(cfg["template_id"])
    P = {p.name: p for p in t.params}
    if step == "template":
        out = [(tid, None, {"template_id": tid}, None) for tid in tpl.TEMPLATES]
    elif step == "profile":
        if "profile_id" in P:
            out = [(p.id, None, {"params": {"profile_id": p.id}}, None) for p in L.profiles]
        if has_log_corners(t):
            out += [(f"corner_type:{c}", None, {"corner_type": c}, None) for c in CORNER_TYPES]
    elif step == "foundation":
        out = [("foundation:none", None, {"foundation": {"system": None}}, None)]
        out += [(f"foundation:{x}", None, {"foundation": {"system": x}}, None) for x in FOUNDATIONS]
    elif step == "roof":
        if "roof_type" in P:
            out += [(f"roof_type:{c}", None, {"params": {"roof_type": c}}, None) for c in P["roof_type"].choices]
        out += [(f"roof_structure:{x}", None, {"roof": {"structure": x}}, None) for x in ROOF_STRUCTURES]
        out.append(("roof_material:none", None, {"roof": {"material_ref": None}}, None))
        out += [(f"roof_material:{r.id}", r.id, {"roof": {"material_ref": r.id}}, r) for r in comps.roofing
                if is_verified(r)]
    elif step == "windows_doors":
        out.append(("windows:none", None, {"windows": {"product_ref": None}}, None))
        out += [(f"windows:{w.id}", w.id, {"windows": {"product_ref": w.id}}, w) for w in comps.windows
                if is_verified(w) and _window_offered(w)]
        out.append(("doors:none", None, {"doors": {"product_ref": None}}, None))
        out += [(f"doors:{d.id}", d.id, {"doors": {"product_ref": d.id}}, d) for d in comps.doors
                if is_verified(d) and _door_offered(d)]
        # ikkunan poisto ja lisäys (vakiokoko, automaattinen sijainti) nykyisen speksin seinille/ikkunoille
        w = _normalize(json.loads(json.dumps(cfg)))["windows"]
        try:
            spec, _ = build_canon_spec(cfg)
        except ApiError:
            spec = None
        if spec is not None:
            added = w["added"]
            for o in sorted((o for fl in spec.floors for o in fl.openings if o.kind == OpeningKind.window),
                            key=lambda o: o.id):
                if o.id.startswith("OX") and o.id[2:].isdigit() and int(o.id[2:]) <= len(added):
                    k = int(o.id[2:]) - 1
                    chg = {"windows": {"added": added[:k] + added[k + 1:]}}
                else:
                    chg = {"windows": {"removed": w["removed"] + [o.id]}}
                out.append((f"window_remove:{o.id}", None, chg, None))
            if len(added) < MAX_ADDED_WINDOWS:
                for wl in sorted((x for fl in spec.floors for x in fl.walls if x.kind == WallKind.exterior),
                                 key=lambda x: x.id):
                    out.append((f"window_add:{wl.id}", None, {"windows": {"added": added + [
                        {"wall_id": wl.id, "bench_window": False, "product_ref": None}]}}, None))
    elif step == "surface_treatment":
        out.append(("finish_exterior:none", None, {"finish": {"exterior_ref": None}}, None))
        out += [(f"finish_exterior:{f.id}", f.id, {"finish": {"exterior_ref": f.id}}, f) for f in comps.finishes
                if is_verified(f) and f.category == "wall_stain"]
        out.append(("finish_interior:none", None, {"finish": {"interior_ref": None}}, None))
        out += [(f"finish_interior:{f.id}", f.id, {"finish": {"interior_ref": f.id}}, f) for f in comps.finishes
                if is_verified(f) and f.category == "interior_stain"]
    elif step == "sauna":
        if has_sauna(t):
            out += [(f"bench_shape:{x}", None, {"sauna": {"bench_shape": x}}, None) for x in BENCH_SHAPES]
            out += [(f"bench_tiers:{n}", None, {"sauna": {"bench_tiers": n}}, None) for n in BENCH_TIERS]
            p = P.get("heater_type")
            if p is not None:
                out += [(f"heater_type:{v}", None, {"params": {"heater_type": v}}, None) for v in p.choices]
    elif step == "extras":
        for name in ("terrace_depth_mm", "heater_type", "terrace_roof", "loft"):
            p = P.get(name)
            if p is None:
                continue
            if p.kind == "choice":
                vals = list(p.choices)
            else:
                vals = sorted({float(p.min), float(p.default), float(p.max)})
            out += [(f"{name}:{v:g}" if isinstance(v, float) else f"{name}:{v}", None, {"params": {name: v}}, None)
                    for v in vals]
    elif step == "delivery":
        out = [(f"delivery:{lv}", None, {"delivery_level": lv}, None) for lv in DELIVERY_LEVELS]
    else:
        raise cfg_error("CONFIG_INVALID", f"Tuntematon vaihe: {step}.", loc="step")
    return out


DELTA_STEPS = ("template", "foundation", "profile", "roof", "sauna", "windows_doors", "surface_treatment", "extras", "delivery")


def _finish_key(f) -> tuple:
    return (f.price_eur, f.price_unit, tuple(f.pack_sizes_l or ()), f.coverage_m2_per_l, f.category)


def deltas_for(db: Session, org: Organization, cfg: dict[str, Any], step: str, lang: str = "fi") -> dict[str, Any]:
    """Jokaisen vaihtoehdon hintavaikutus nykyiseen valintaan nähden (asiakashinta, sentit): `delta_net_cents`,
    `delta_gross_cents`, `total_gross_cents`. Vaihtoehto, jonka hinta puuttuu tai joka tekee osan hinnasta "tarjouksella",
    palauttaa delta = null ja `status` = "quote". Kelvoton vaihtoehto: `status` = "unavailable" (delta null)."""
    if step not in DELTA_STEPS:
        raise cfg_error("CONFIG_INVALID", f"Tuntematon vaihe: {step}.", loc="step")
    cands = _candidates(step, cfg)
    if len(cands) > get_settings().CONFIGURATOR_DELTA_MAX_CANDIDATES + 40:   # puolustava: katalogi kasvanut yli rajan
        cands = cands[: get_settings().CONFIGURATOR_DELTA_MAX_CANDIDATES + 40]
    cur_spec, _ = build_canon_spec(cfg)
    cur = _compute_price(db, org, cur_spec)
    base_hash = eng.hash_of(cur_spec)
    price_h = _hash(eng.pricing(db, org.id, MANUFACTURER, org.country))[:24]
    ckey = (base_hash, price_h, org.country, config_hash(cfg), step)
    hit = _delta_cache.get(ckey)
    if hit is not None:
        return json.loads(json.dumps(hit))
    items: list[dict[str, Any]] = []
    memo: dict[Any, dict[str, Any]] = {}
    cur_total = cur["totals"] if cur.get("available") else None
    cur_quote = {q["id"] for q in cur.get("quote_only_items", [])} if cur.get("available") else set()
    for opt_id, prod_id, change, prod in cands:
        item: dict[str, Any] = {"option_id": opt_id, "delta_net_cents": None, "delta_gross_cents": None,
                                "total_gross_cents": None, "status": "priced"}
        items.append(item)
        if prod is not None and prod.price_eur is None:          # hinta puuttuu kirjastosta: ei keksitä, ei lasketa
            item["status"] = "quote"
            continue
        try:
            new_cfg = apply_change(cfg, change)
        except ApiError:
            item["status"] = "unavailable"
            continue
        if new_cfg == cfg:
            item.update(delta_net_cents=0, delta_gross_cents=0, total_gross_cents=cur_total["gross_cents"] if cur_total else None)
            continue
        if step == "delivery":
            if not LEVEL_INFO[new_cfg["delivery_level"]]["price_supported"]:
                item["status"] = "quote"
            else:
                item.update(delta_net_cents=0, delta_gross_cents=0,
                            total_gross_cents=cur_total["gross_cents"] if cur_total else None)
            continue
        mk = (_finish_key(prod) if step == "surface_treatment" and prod is not None else None)
        if mk is not None and mk in memo:
            item.update({k: memo[mk][k] for k in ("delta_net_cents", "delta_gross_cents", "total_gross_cents", "status")})
            continue
        try:
            spec, _ = build_canon_spec(new_cfg)
        except ApiError:
            item["status"] = "unavailable"
            continue
        p = _compute_price(db, org, spec)
        if not p.get("available") or cur_total is None:
            item["status"] = "quote"
        else:
            new_quote = {q["id"] for q in p["quote_only_items"]}
            if new_quote - cur_quote:
                item["status"] = "quote"
            else:
                item.update(delta_net_cents=p["totals"]["net_cents"] - cur_total["net_cents"],
                            delta_gross_cents=p["totals"]["gross_cents"] - cur_total["gross_cents"],
                            total_gross_cents=p["totals"]["gross_cents"])
        if mk is not None:
            memo[mk] = item
    out = {"step": step, "currency": "EUR", "base_gross_cents": cur_total["gross_cents"] if cur_total else None,
           "base_net_cents": cur_total["net_cents"] if cur_total else None,
           "is_example": bool(cur.get("is_example", True)), "items": items}
    _delta_cache.put(ckey, out)
    return json.loads(json.dumps(out))


# ------------------------------------------------------------------ vaihtoehtokatalogi

def _label(item) -> str:
    return f"{item.manufacturer or ''} {item.model or ''}".strip() or item.id


def _price_known(item) -> bool:
    return item.price_eur is not None


def _param_json(p: tpl.TemplateParam) -> dict[str, Any]:
    d = p.describe()
    d["step_id"] = PARAM_STEP.get(p.name, "layout")
    if p.kind == "number":
        d["step"] = p.step if p.step is not None else (1 if p.unit == "deg" else 100)   # moduulijako (2 400 mm)
    elif p.kind == "choice":
        d["choices"] = [{"id": c, "label": CHOICE_LABELS.get(c, c)} for c in p.choices]
    return d


def template_prices(db: Session, org: Organization) -> dict[str, Optional[dict[str, Any]]]:
    """Pohjamallien lähtöhinta oletusparametreilla (välimuistissa; ensimmäinen laskenta kuumentaa välimuistin)."""
    out: dict[str, Optional[dict[str, Any]]] = {}
    for tid in tpl.TEMPLATES:
        try:
            spec, _ = build_canon_spec(default_config(tid))
            p = _compute_price(db, org, spec)
        except ApiError:                                            # pragma: no cover
            out[tid] = None
            continue
        out[tid] = ({"net_cents": p["totals"]["net_cents"], "gross_cents": p["totals"]["gross_cents"],
                     "partial": p["partial"]} if p.get("available") else None)
    return out


def options_json(db: Session, org: Organization, settings: OrgConfiguratorSettings) -> dict[str, Any]:
    L = lib()
    comps = components_of(L)
    show = settings.configurator_show_prices
    prices = template_prices(db, org) if show else {}
    templates = []
    for t in tpl.TEMPLATES.values():
        item = {"id": t.id, "name": t.name, "description": t.description, "category": t.category,
                "shape": t.shape, "rooms": list(t.rooms), "features": list(t.features),
                "preview": t.preview(), "params": [_param_json(p) for p in t.params],
                "roof_structure_default": t.roof_structure, "has_sauna": has_sauna(t),
                "has_log_corners": has_log_corners(t),
                "price_from": prices.get(t.id) if show else None}
        if t.reference:
            item["reference"] = t.reference
        if t.variants:
            item["variants"] = [v.describe() for v in t.variants]
        templates.append(item)
    profiles = [{"id": p.id, "name": p.name, "width_mm": p.width_mm, "height_mm": p.height_mm,
                 "species": list(p.species), "status": p.status.value} for p in L.profiles]
    roofing = [{"id": r.id, "label": _label(r), "type": r.type, "min_pitch_deg": r.min_pitch_deg,
                "max_pitch_deg": r.max_pitch_deg, "price_known": _price_known(r),
                "colors": [{"code": c.code, "name": c.name, "hex": c.hex, "hex_status": c.hex_status} for c in r.colors]}
               for r in comps.roofing if is_verified(r)]
    stains = lambda cat: [{"id": f.id, "label": f"{f.model} {f.color_code} {f.color_name or ''}".strip(),
                           "color_code": f.color_code, "color_name": f.color_name, "hex": f.hex,
                           "hex_status": f.hex_status, "price_known": _price_known(f)}
                          for f in comps.finishes if is_verified(f) and f.category == cat]
    windows = [{"id": w.id, "label": _label(w), "type": w.type, "u_value": w.u_value, "price_known": _price_known(w),
                "size_range": w.size_range.model_dump() if w.size_range else None}
               for w in comps.windows if is_verified(w) and _window_offered(w)]
    doors = [{"id": d.id, "label": _label(d), "type": d.type, "u_value": d.u_value, "price_known": _price_known(d),
              "size_range": d.size_range.model_dump() if d.size_range else None}
             for d in comps.doors if is_verified(d) and _door_offered(d)]
    levels = [{"id": lv, "label": LEVEL_INFO[lv]["label"], "includes": LEVEL_INFO[lv]["includes"],
               "price_status": "priced" if LEVEL_INFO[lv]["price_supported"] else "quote"} for lv in DELIVERY_LEVELS]
    return {"manufacturer": MANUFACTURER, "currency": "EUR", "show_prices": show,
            "default_template_id": DEFAULT_TEMPLATE,
            "steps": [{"id": i, "label": l} for i, l in STEPS if i != "site" or site_available(org)],
            "price_groups": [{"id": g, "label": l} for g, l in GROUPS],
            "templates": templates, "profiles": profiles,
            "roof": {"types": [{"id": k, "label": CHOICE_LABELS[k]} for k in ("gable", "shed", "flat")],
                     "pitch": {"min": 10, "max": 45, "step": 1, "unit": "deg",
                               "note": "Mallikohtaiset rajat: templates[].params"},
                     "materials": roofing,
                     "structures": [{"id": x, "label": STRUCTURE_LABELS[x], "description": STRUCTURE_DESCRIPTIONS[x],
                                     "roof_types": ["gable", "shed"] if x == "purlins" else ["gable", "shed", "flat"]}
                                    for x in ROOF_STRUCTURES]},
            "corner_types": {"default": DEFAULT_CORNER, "step": "profile",
                             "items": [{"id": c, "label": CORNER_LABELS[c], "description": CORNER_DESCRIPTIONS[c]}
                                       for c in CORNER_TYPES],
                             "note": "Salvosmitat ovat simuloituja; Vaara ei ole vahvistanut nurkkaliitoksia (OQ-V-009)."},
            "site": None if not site_available(org) else {"snow_loads": snow_options() + [SITE_UNKNOWN],
                     "terrains": [{"id": k, "label": v} for k, v in SITE_TERRAINS.items()]
                     + [{"id": SITE_UNKNOWN, "label": "En tiedä"}],
                     "source": (ground_snow_load_source(SITE_COUNTRY) or {}).get("title")},
            "foundation": {"items": [{"id": x, "label": SYSTEM_NAMES_FI[x], "description": FOUNDATION_DESCRIPTIONS[x],
                                      "default_height_mm": DEFAULT_HEIGHT_MM[x]} for x in FOUNDATIONS],
                           "height": {"min": FOUNDATION_HEIGHT[0], "max": FOUNDATION_HEIGHT[1], "step": 50, "unit": "mm"},
                           "note": "Luonnosmäärät ja esimerkkihinnat; ei sisällä maanrakennusta. Mitoitus vaatii "
                                   "pohjatutkimuksen ja rakennesuunnittelijan."},
            "windows": windows, "doors": doors,
            "window_edit": {"max_added": MAX_ADDED_WINDOWS,
                            "added_size_mm": {"width": ADDED_WINDOW[0], "height": ADDED_WINDOW[1]},
                            "bench_window_size_mm": {"width": BENCH_WINDOW[0], "height": BENCH_WINDOW[1]},
                            "note": "Sijainti automaattisesti seinän vapaaseen kohtaan; ovia ja seiniä ei voi poistaa."},
            "sauna": {"bench_shapes": [{"id": x, "label": BENCH_SHAPE_LABELS[x],
                                        "description": BENCH_SHAPE_DESCRIPTIONS[x]} for x in BENCH_SHAPES],
                      "bench_tiers": list(BENCH_TIERS),
                      "note": "Lauteiden muodot ja mitat ovat luonnoksia; turvaetäisyys kiukaaseen kiuastuotteen "
                              "tiedoista."},
            "finishes": {"exterior": stains("wall_stain"), "interior": stains("interior_stain")},
            "delivery_levels": levels,
            "delta_steps": list(DELTA_STEPS),
            "disclaimers": [{"code": c, "text": DISCLAIMER_TEXT[c]["fi"]}
                            for c in ("ESTIMATE_NOT_BINDING", "NOT_STRUCTURAL_APPROVAL")]}


# ------------------------------------------------------------------ asetukset

def get_settings_row(db: Session, org_id) -> Optional[OrgConfiguratorSettings]:
    return db.get(OrgConfiguratorSettings, org_id)


def settings_json(org: Organization, s: Optional[OrgConfiguratorSettings]) -> dict[str, Any]:
    return {"slug": org.slug, "enabled": bool(s and s.enabled and org.kind == "manufacturer"),
            "configurator_show_prices": True if s is None else s.configurator_show_prices,
            "allowed_origins": list(s.allowed_origins) if s else []}


def origins_for_slug(db: Session, slug: str) -> list[str]:
    """CORS-/session-allowlist: org:n lisäoriginit + globaali CORS_ORIGINS (vain jos konfiguraattori on käytössä)."""
    row = db.execute(select(OrgConfiguratorSettings.enabled, OrgConfiguratorSettings.allowed_origins, Organization.kind)
                     .join(Organization, Organization.id == OrgConfiguratorSettings.organization_id)
                     .where(Organization.slug == slug.lower())).first()
    if row is None or not row[0] or row[2] != "manufacturer":
        return []
    return list(dict.fromkeys(list(row[1] or []) + get_settings().cors_origins))


def default_slug(db: Session) -> Optional[str]:
    """Pääsivun valmistaja: CONFIGURATOR_DEFAULT_SLUG tai (ei-tuotannossa) bootstrap-organisaation tunnus. Vain jos käytössä."""
    from ..bootstrap import ORG_SLUG
    s = get_settings()
    slug = s.CONFIGURATOR_DEFAULT_SLUG or (ORG_SLUG if s.APP_ENV != "production" else "")
    if not slug:
        return None
    row = db.execute(select(OrgConfiguratorSettings.enabled, Organization.kind).join(
        Organization, Organization.id == OrgConfiguratorSettings.organization_id).where(Organization.slug == slug)).first()
    return slug if row is not None and row[0] and row[1] == "manufacturer" else None


# ------------------------------------------------------------------ sessio

def create_session(db: Session, org: Organization, *, ip: str, origin: str, lang: str,
                   cfg: dict[str, Any]) -> tuple[EmbedSession, str]:
    from ..ratelimit import check_embed_org_ip_rate
    s = get_settings()
    start = esvc._day_start()
    for col, lim, msg in ((EmbedSession.origin == origin, s.CONFIGURATOR_SESSIONS_PER_DAY_PER_ORIGIN,
                           "Tämän sivuston päiväkiintiö konfiguraattorille on täynnä. Yritä huomenna uudelleen."),
                          (None, s.CONFIGURATOR_SESSIONS_PER_DAY_PER_ORG,
                           "Konfiguraattorin päiväkiintiö on täynnä. Yritä huomenna uudelleen.")):
        if lim > 0:
            q = select(func.count()).select_from(EmbedSession).where(
                EmbedSession.organization_id == org.id, EmbedSession.kind == "configurator",
                EmbedSession.created_at >= start)
            if col is not None:
                q = q.where(col)
            if (db.scalar(q) or 0) >= lim:
                raise too_many(msg, (start + timedelta(days=1) - _now()).total_seconds(), code="EMBED_LIMIT")
    check_embed_org_ip_rate(str(org.id), ip)
    ctx = esvc.embed_ctx(org, lang)
    p, _ = svc.create_project(db, ctx, "Konfiguraattori", "empty", None)
    p.source = "embed"
    token = SESSION_PREFIX + secrets.token_urlsafe(32)
    sess = EmbedSession(organization_id=org.id, project_id=p.id, token_hash=esvc.hash_token(token), origin=origin,
                        ip_hash=esvc.hash_ip(ip), language=lang, kind="configurator", config=None,
                        config_history={"undo": [], "redo": []},
                        expires_at=_now() + timedelta(minutes=s.EMBED_SESSION_TTL_MINUTES))
    db.add(sess)
    db.flush()
    audit(db, ctx, "configurator.session_create", "embed_session", str(sess.id), {"project_id": str(p.id), "lang": lang})
    _apply(db, org, sess, cfg, count=False, history=None)
    return sess, token


def load_session(db: Session, org: Organization, token: Optional[str], *, lock: bool = False) -> EmbedSession:
    if not token or not token.startswith(SESSION_PREFIX) or len(token) > 100:
        raise ApiError(401, "EMBED_SESSION_INVALID", "Konfiguraattorisessio puuttuu tai on virheellinen.")
    q = select(EmbedSession).where(EmbedSession.token_hash == esvc.hash_token(token),
                                   EmbedSession.organization_id == org.id, EmbedSession.kind == "configurator")
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    sess = db.scalar(q)
    if sess is None:
        raise ApiError(401, "EMBED_SESSION_INVALID", "Konfiguraattorisessio puuttuu tai on virheellinen.")
    if sess.expires_at <= _now():
        raise ApiError(401, "EMBED_SESSION_EXPIRED", "Konfiguraattorisessio on vanhentunut. Aloita uusi sessio.")
    return sess


def _apply(db: Session, org: Organization, sess: EmbedSession, new_cfg: dict[str, Any], *, count: bool,
           history: Optional[str]) -> None:
    """Rakentaa speksin työkalukutsuilla ja tallentaa uuden version + tapahtuman + audit-rivin yhdessä transaktiossa.
    history: "push" (uusi muutos: nykyinen → undo, redo tyhjennetään) | "undo" | "redo" | None (ensimmäinen asetus)."""
    if count:
        s = get_settings()
        if s.EMBED_TOOL_CALLS_PER_SESSION > 0 and sess.tool_calls >= s.EMBED_TOOL_CALLS_PER_SESSION:
            raise ApiError(429, "EMBED_LIMIT", f"Session muutoskatto ({s.EMBED_TOOL_CALLS_PER_SESSION}) on täynnä.")
        from ..ratelimit import check_embed_tool_rate
        check_embed_tool_rate(str(sess.id))
        sess.tool_calls += 1
    ctx = esvc.embed_ctx(org, sess.language)
    canon, calls = build_canon_spec(new_cfg)
    p = svc.get_project(db, ctx, str(sess.project_id), for_update=True)
    pv = svc.version_row(db, p)
    stored = canon.model_copy(update={"id": str(p.id), "name": p.name})
    new_hash = eng.hash_of(stored)
    if new_hash != pv.spec_hash:
        paths = ops.changed_paths(svc.spec_of(pv), stored)
        ev = svc._event(db, ctx, p, tool="configurator_apply", kind="mutate", source="ui",
                        args={"config": new_cfg, "tool_calls": calls}, result_summary="Konfiguraatio päivitettiin.",
                        changed_paths=paths[:200], version_before=pv.version, version_after=pv.version + 1)
        svc._new_version(db, ctx, p, stored, ev)
        audit(db, ctx, "configurator.apply", "embed_session", str(sess.id),
              {"event_id": str(ev.id), "version": p.current_version, "tools": [c["tool"] for c in calls][:30]})
    h = {"undo": list((sess.config_history or {}).get("undo", [])), "redo": list((sess.config_history or {}).get("redo", []))}
    if history == "push" and sess.config is not None:
        h["undo"] = (h["undo"] + [sess.config])[-HISTORY_MAX:]
        h["redo"] = []
    sess.config, sess.config_history = new_cfg, h
    db.flush()


def change(db: Session, org: Organization, sess: EmbedSession, ch: dict[str, Any]) -> None:
    if sess.locked_at is not None:
        raise ApiError(409, "EMBED_SESSION_LOCKED", "Sessio on lukittu, koska tarjouspyyntö on jo lähetetty.")
    new = apply_change(sess.config, ch)
    if "site" in ch:
        check_site(org, new)
    if new == sess.config:
        return
    _apply(db, org, sess, new, count=True, history="push")


def undo_redo(db: Session, org: Organization, sess: EmbedSession, kind: str) -> None:
    if sess.locked_at is not None:
        raise ApiError(409, "EMBED_SESSION_LOCKED", "Sessio on lukittu, koska tarjouspyyntö on jo lähetetty.")
    h = {"undo": list((sess.config_history or {}).get("undo", [])), "redo": list((sess.config_history or {}).get("redo", []))}
    src, dst = ("undo", "redo") if kind == "undo" else ("redo", "undo")
    if not h[src]:
        raise ApiError(409, "NOTHING_TO_UNDO" if kind == "undo" else "NOTHING_TO_REDO",
                       "Ei kumottavaa." if kind == "undo" else "Ei palautettavaa.")
    target = h[src].pop()
    h[dst] = (h[dst] + [sess.config])[-HISTORY_MAX:]
    sess.config_history = h
    _apply(db, org, sess, target, count=True, history=None)


def state(db: Session, org: Organization, sess: EmbedSession, *, show_prices: bool) -> dict[str, Any]:
    ctx = esvc.embed_ctx(org, sess.language)
    p = svc.get_project(db, ctx, str(sess.project_id))
    pv = svc.version_row(db, p)
    spec = svc.spec_of(pv)
    canon = spec.model_copy(update={"id": CANON_ID, "name": CANON_NAME})
    model = eng.model_for(canon)
    st = svc.state_json(db, p, canon, model)
    h = sess.config_history or {}
    cfg = _normalize(json.loads(json.dumps(sess.config)))
    return {"config": cfg, "config_hash": config_hash(sess.config), "version": st["version"], "spec": st["spec"],
            "model": esvc._scrub_model(st["model"]), "issues": st["issues"],
            "can_undo": bool(h.get("undo")), "can_redo": bool(h.get("redo")), "locked": sess.locked_at is not None,
            "structural": structural_json(cfg, canon),
            "price": price_json(db, org, sess.config, canon, show_prices=show_prices, lang=sess.language),
            "limits": esvc._limits(sess)}


def current_price(db: Session, org: Organization, sess: EmbedSession, *, show_prices: bool) -> dict[str, Any]:
    ctx = esvc.embed_ctx(org, sess.language)
    p = svc.get_project(db, ctx, str(sess.project_id))
    canon = svc.spec_of(svc.version_row(db, p)).model_copy(update={"id": CANON_ID, "name": CANON_NAME})
    return price_json(db, org, sess.config, canon, show_prices=show_prices, lang=sess.language)


# ------------------------------------------------------------------ jaettava linkki

def _code_hash(code: str) -> str:
    return hashlib.sha256(("cfg-share:" + code).encode()).hexdigest()


def valid_code(code: Any) -> bool:
    return isinstance(code, str) and len(code) == SHARE_LEN and all(c in SHARE_ALPHABET for c in code)


def create_share(db: Session, org: Organization, sess: EmbedSession, ip: str) -> tuple[str, ConfiguratorShare]:
    from ..ratelimit import check_configurator_share_rate
    s = get_settings()
    if s.CONFIGURATOR_SHARES_PER_SESSION > 0:
        n = db.scalar(select(func.count()).select_from(ConfiguratorShare).where(ConfiguratorShare.session_id == sess.id)) or 0
        if n >= s.CONFIGURATOR_SHARES_PER_SESSION:
            raise too_many("Tästä sessiosta on jaettu jo enimmäismäärä linkkejä.", 3600, code="EMBED_LIMIT")
    if s.CONFIGURATOR_SHARES_PER_DAY_PER_ORG > 0:
        n = db.scalar(select(func.count()).select_from(ConfiguratorShare).where(
            ConfiguratorShare.organization_id == org.id, ConfiguratorShare.created_at >= esvc._day_start())) or 0
        if n >= s.CONFIGURATOR_SHARES_PER_DAY_PER_ORG:
            raise too_many("Jaettujen linkkien päiväkiintiö on täynnä.", 3600, code="EMBED_LIMIT")
    check_configurator_share_rate(ip)
    code = "".join(secrets.choice(SHARE_ALPHABET) for _ in range(SHARE_LEN))
    row = ConfiguratorShare(organization_id=org.id, session_id=sess.id, code_hash=_code_hash(code), config=sess.config,
                            expires_at=_now() + timedelta(days=s.CONFIGURATOR_SHARE_TTL_DAYS))
    db.add(row)
    db.flush()
    audit(db, esvc.embed_ctx(org, sess.language), "configurator.share_create", "configurator_share", str(row.id), {})
    return code, row


def load_share(db: Session, org: Organization, code: Any) -> ConfiguratorShare:
    if not valid_code(code):
        raise ApiError(404, "NOT_FOUND", "Jaettua konfiguraatiota ei löydy.")
    row = db.scalar(select(ConfiguratorShare).where(ConfiguratorShare.code_hash == _code_hash(code),
                                                    ConfiguratorShare.organization_id == org.id))
    if row is None or row.expires_at <= _now():
        raise ApiError(404, "NOT_FOUND", "Jaettua konfiguraatiota ei löydy.")
    return row


def purge_expired_shares(db: Session, *, limit: int = 1000) -> int:
    ids = db.scalars(select(ConfiguratorShare.id).where(ConfiguratorShare.expires_at < _now()).limit(limit)).all()
    if not ids:
        return 0
    from sqlalchemy import delete
    db.execute(delete(ConfiguratorShare).where(ConfiguratorShare.id.in_(ids)))
    db.commit()
    return len(ids)


# ------------------------------------------------------------------ tarjouspyyntö

def config_summary(cfg: dict[str, Any]) -> dict[str, Any]:
    """Liidille tallennettava, asiakkaan näkemä valintayhteenveto (ei sisäistä tietoa)."""
    t = tpl.TEMPLATES.get(cfg["template_id"])
    out = {"template_id": cfg["template_id"], "template_name": t.name if t else None, "config": cfg}
    try:                               # yhteenvedon lisätieto ei saa estää tarjouspyyntöä
        st = structural_json(cfg, build_canon_spec(cfg)[0])
    except ApiError:
        st = None
    if st is not None:
        out["structural"] = st
    return out


def price_snapshot(p: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Asiakkaan näkemä hinta-arvio liidille (vain asiakastason kentät)."""
    if not p.get("available"):
        return None
    keep = ("currency", "is_example", "totals", "groups", "quote_only_items", "partial", "delivery_level")
    return {**{k: p[k] for k in keep if k in p}, "captured_at": _now().isoformat()}


def purge_orphans(db: Session) -> None:    # pragma: no cover - paikanvaraaja siivousajolle
    purge_expired_shares(db)


def prewarm() -> None:
    """Laskee pohjamallien lähtöhinnat välimuistiin (taustasäie käynnistyksessä, `CONFIGURATOR_PREWARM`). Virheet nielaistaan:
    esilämmitys on vain nopeutus, ei toiminnallisuutta. Ei sivun latauksessa (SCALING §3)."""
    import logging
    from ..db import SessionLocal
    db = SessionLocal()
    try:
        slug = default_slug(db)
        org = db.scalar(select(Organization).where(Organization.slug == slug)) if slug else None
        if org is not None:
            template_prices(db, org)
    except Exception:       # pragma: no cover
        logging.getLogger("app").warning("Konfiguraattorin esilämmitys epäonnistui", exc_info=True)
    finally:
        db.close()

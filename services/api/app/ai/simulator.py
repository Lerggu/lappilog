"""Sääntöpohjainen simulaattori ("simulaattoritila"), kun ANTHROPIC_API_KEY puuttuu.

Tulkitsee yleisimmät suomenkieliset komennot deterministisesti työkalukutsuiksi samaa executoria
käyttäen. Jokainen kutsu validoidaan executorin `list_tools()`-skeemaa vasten: jos työkalua tai
argumenttia ei ole, simulaattori kertoo sen rehellisesti eikä arvaa.

Simulaattori ei keksi rakennetta: se muuntaa käyttäjän antamat luvut millimetreiksi ja käyttää
dokumentoituja oletuksia (docs/AI_AGENTS.md §6, huonejako layout.py), joista se kertoo vastauksessa.
Moottori validoi jokaisen muutoksen; hinnat, pinta-alat ja katon geometria tulevat työkaluista tai
kontekstista (GeneratedModel).
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any

from . import policy
from .common import (error_result, is_locked, normalize_result, schema_props, stored_history,
                     summarize_result, tool_index, validate_args)
from .config import AISettings
from .context import ORIENT_FI, annotate_orientations, profile_width, wall_length
from . import sim_components
from .layout import plan_rooms
from . import sim_i18n

log = logging.getLogger("app.ai.simulator")

PREFIX = "(Simulaattoritila – kielimalli ei ole käytössä, komennot tulkitaan säännöillä.)"

HELP = (
    "En tunnistanut komentoa. Simulaattoritilassa ymmärrän esimerkiksi:\n"
    "- suunnittele 6 x 8 m mökki\n"
    "- suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260\n"
    "- tee L-mallinen 10 × 8 m talo, siipi 4 m / T-mallinen 12 x 9 m talo / U-muotoinen 14 x 10 m talo\n"
    "- lisää väliseinä x=4000 kohdalle pohjois–eteläsuunnassa / poista seinä W7\n"
    "- muuta katon kaltevuudeksi 25 astetta / räystäs 600 mm / pulpettikatto / harjakatto\n"
    "- terassi 4 × 6 m etelään / laajenna terassia 2 m / poista terassi T1\n"
    "- lisää ikkuna 1200 x 1200 itäseinään / lisää ovi länsiseinään / poista ikkuna O2\n"
    "- siirrä ikkunaa O1 300 mm oikealle\n"
    "- vaihda ulkoseinien profiiliksi 240 × 260\n"
    "- vaihda nurkat citynurkiksi / lohenpyrstönurkka / ristinurkka / jiirinurkka / lyhytnurkka\n"
    "- lisää puukiuas saunaan / valitse kiuas 10 m³ saunaan / lisää savupiippu kiukaan viereen / lisää lauteet saunaan kaksi tasoa\n"
    "- vaihda ikkuna O1 Pihlan 12x12 / vuorilaudat ikkunoihin / poista kiuas\n"
    "- maalaa seinät Valtti Color Mesi / peltikatto mustana / tiilikatto / huopakatto\n"
    "- näytä saunamallit / aloita rantasauna-mallista / tee aitta (pohjamalli tyhjään suunnitelmaan)\n"
    "- laske materiaalit / optimoi katkaisu / paljonko maksaa / tee tarjous / pinta-alat / tarkista suunnitelma"
)

ROOF_STRUCTURE_RE = re.compile(r"kattoristik|ristikko|kattopar|kattorakenn|kattotuol|harjapalk|hirsiors|orsikat|"
                               r"\borret\b|\borsi\b|\borsia\b|\bpilari(?!perust)|\bpalkki|\bpalkit\b|kannatinrakent")

STRUCTURAL_REPLY = (
    "AI ei korvaa pätevää rakennesuunnittelijaa. Kantavuus, lumi- ja tuulikuormat, jäykistys, palo- ja "
    "energiavaatimukset (Eurokoodit) vaativat erillisen rakennelaskennan ja rakennesuunnittelijan hyväksynnän. "
    "Suunnitelma on luonnos, kunnes se on tarkastettu ja hyväksytty."
)

ORDER_REPLY = (
    "En lähetä tilauksia enkä vapauta suunnitelmaa tuotantoon. Tilausluonnos tehdään ja hyväksytään "
    "erikseen käyttöliittymässä, ja tuotantoon vapautus vaatii hyväksytyn tarkastuksen."
)

QUOTE_STATE_REPLY = (
    "Tarjouksen tila etenee käyttöliittymässä, ei chatissa: luonnos (draft) → tarkastettu (reviewed, "
    "omistajan sisäinen tarkastus) → lähetetty (sent; pelkkä tilamerkintä, mitään ei lähetetä automaattisesti) → "
    "hyväksytty tai hylätty. Mallin muutos vanhentaa avoimen tarjouksen (stale), voimassaolon päättyminen tekee "
    "siitä vanhentuneen (expired) ja uusi revisio korvaa vanhan (superseded). En voi tarkastaa, lähettää, "
    "hyväksyä enkä hylätä tarjousta puolestasi. Voin tehdä uuden tarjousluonnoksen: sano \"tee tarjous\"."
)

PRICING_CUSTOMER_REPLY = (
    "Katteen ja arvonlisäveron asettaa myyjä; asiakkaan chatissa niitä ei voi muuttaa. Voin tehdä "
    "tarjousluonnoksen hinnaston oletuksilla: sano \"tee tarjous\"."
)

# Etumerkki säilytetään (BUG-010): "-5 astetta" → -5, jolloin työkalun validointi hylkää arvon eikä merkki katoa.
# Miinus hyväksytään vain sanan alussa (ei esim. "6-8 m" -välin keskeltä).
NUM = r"((?:(?<![\w.,])[-−–])?\d+(?:[.,]\d+)?)"
PAIR_RE = re.compile(NUM + r"\s*(?:x|\*)\s*" + NUM + r"(?:\s*(mm|cm|m)(?![²2a-zäö]))?")
AREA_RE = re.compile(NUM + r"\s*(?:m²|m2|neliö\w*)")
ANGLE_RE = re.compile(NUM + r"\s*(?:°|astee\w*|astet\w*|deg)")
LEN_RE = re.compile(r"(?<![\w.,])" + NUM + r"\s*(mm|cm|m)(?![²2a-zäö])")
OPENING_ID_RE = re.compile(r"\b([od]\d+)\b")
WALL_ID_RE = re.compile(r"\b(w\d+)\b")
TERRACE_ID_RE = re.compile(r"\b(t\d+)\b")
HEIGHT_RE = re.compile(r"seinäkorkeu\w*\s*(?:on\s*)?" + NUM + r"\s*(mm|cm|m)?")
SHAPE_RE = re.compile(r"(?<![\w-])([ltu])[- ]?(?:malli\w*|muot\w*|kirjaim\w*)")
WING_RE = re.compile(r"siiv\w*\s*(?:leveys\s*|leveydeltään\s*|on\s*)*" + NUM + r"\s*(mm|cm|m)?(?![²2\w])")
WING_RE2 = re.compile(r"siipi\s*(?:on\s*)?" + NUM + r"\s*(mm|cm|m)?(?![²2\w])")
MAIN_RE = re.compile(r"(?:päärun\w*|runko\w*|runon)\s*(?:syvyys\s*|syvyydeltään\s*|on\s*)*" + NUM
                     + r"\s*(mm|cm|m)?(?![²2\w])")
WING_OFFSET_RE = re.compile(r"(?:siiven\s+(?:etäisyys|paikka|sijainti)|siirtymä\w*)\s*(?:on\s*)?" + NUM
                            + r"\s*(mm|cm|m)?")
COORD_RE = re.compile(r"(?<![\w])([xy])\s*(?:=|:|-?koordinaat\w*)\s*" + NUM + r"\s*(mm|cm|m)?")
DIST_FROM_RE = re.compile(NUM + r"\s*(mm|cm|m)?\s*(?::n\s*)?(?:päähän|etäisyydelle)?\s*"
                          r"(itä|läns|länn|länt|etelä|pohjois)\w*?\s*(?:seinä|päädy|pääty|reuna|ulkoseinä)\w*st[aä]")
NS_RE = re.compile(r"pohjois\w*\s*[-–—/]?\s*etelä|etelä\w*\s*[-–—/]?\s*pohjoi|\bp-e\b|\be-p\b|y-suun|pystysuun")
EW_RE = re.compile(r"itä\w*\s*[-–—/]?\s*län[stn]|län[stn]\w*\s*[-–—/]?\s*itä|\bi-l\b|\bl-i\b|x-suun|vaakasuun")
ROOF_OVERHANG_RE = re.compile(r"räystä\w*\D{0,25}?" + NUM + r"\s*(mm|cm|m)?")
MARGIN_RE = re.compile(r"kat(?:e|tee)\w*\s*(?:on\s*|olisi\s*)?" + NUM + r"\s*(?:%|prosent\w*)|"
                       + NUM + r"\s*(?:%|prosent\w*)\s*(?::n\s*|n\s*)?kat(?:e|tee)")
VAT_RE = re.compile(r"\balv\w*\s*(?:on\s*)?" + NUM + r"\s*(?:%|prosent\w*)")
VALID_RE = re.compile(r"voimassa\w*\s*(?:olo\w*\s*)?" + NUM + r"\s*(?:päiv|pv|vrk)")
CUSTOMER_RE = re.compile(r"asiak\w*\s+(?:on\s+|nimi\s+|nimellä\s+)?([A-ZÅÄÖ][\w'-]*(?:\s+[A-ZÅÄÖ][\w'-]*){0,3})")

PROFILE_WIDTHS = {110, 134, 202, 240, 270}
PROFILE_HEIGHTS = {210, 260}
DEFAULT_INTERIOR_PROFILE = "vaara-stabil-110x210"   # CLAUDE.md §17 väliseinä 110 × 210

# Ilmansuunnat sanan alusta (ei esim. "mitä" → "itä").
ORIENT_RES = {
    "east": re.compile(r"\b(?:itä|itää|idä|itään)\w*"),
    "west": re.compile(r"\blän[stn]\w*"),
    "south": re.compile(r"\betel\w*"),
    "north": re.compile(r"\bpohjoi\w*"),
}
NUMBER_WORDS = {"yksi": 1, "yhden": 1, "kaksi": 2, "kahden": 2, "kolme": 3, "kolmen": 3, "neljä": 4,
                "neljän": 4, "viisi": 5, "viiden": 5, "kuusi": 6, "kuuden": 6}
ROOM_WORDS = [
    ("makuuhuone", "makuuhuone", "makuuhuone"), ("sauna", "sauna", "sauna"),
    ("pesuhuone", "pesuhuone", "pesuhuone"), ("kylpyhuone", "kylpyhuone", "pesuhuone"),
    ("olohuone", "olohuone", "olohuone"), ("tupa", "tupa", "olohuone"), ("keittiö", "keittiö", "keittiö"),
    ("eteinen", "eteinen", "eteinen"), ("wc", "WC", "wc"), ("työhuone", "työhuone", "työhuone"),
    ("vaatehuone", "vaatehuone", "varasto"), ("varasto", "varasto", "varasto"),
]
BUILDING_RE = re.compile(r"mökki|mökin|talo|sauna|rakennu|huvila|vierasmaja|aitta|autotalli|varasto|toimisto|"
                         r"majoitus|vapaa-ajan")
DIR_FI = {"north": "pohjoiseen", "south": "etelään", "east": "itään", "west": "länteen"}
SIDE_FI = {"north": "pohjois", "east": "itä", "south": "etelä", "west": "länsi"}   # + "sivulla"/"sivulle"
SHAPE_FI = {"rectangle": "suorakulmainen", "L": "L-muotoinen", "T": "T-muotoinen", "U": "U-muotoinen"}
ROOF_FI = {"gable": "harjakatto", "shed": "pulpettikatto", "flat": "tasakatto"}

# Virheiden korjausvihjeet (VALIDATION_ERROR), kerrotaan käyttäjälle.
VALIDATION_HINTS = {
    "create_building": "Tarkista mitat: L/T/U-muodossa siiven leveys saa harjakatolla olla enintään päärungon syvyys, "
                       "siiven ulkoneman pitää olla vähintään 1 000 mm ja pulpettikatto ei käy L/T/U-muodolle.",
    "add_interior_wall": "Väliseinän päiden pitää osua kohtisuoriin seiniin, eikä se saa olla toisen seinän päällä.",
    "set_roof_overhang": "Räystään ulottuma voi olla 0–2 000 mm.",
    "add_terrace": "Tarkista terassin mitat (pinta-alan pitää olla positiivinen).",
    "update_terrace": "Tarkista terassin uudet mitat.",
    "update_building_dimensions": "L/T/U-muodon mittoja ei voi muuttaa; luo rakennus uudelleen uusilla mitoilla.",
}


def _f(s: str) -> float:
    return float(s.replace(",", ".").replace("−", "-").replace("–", "-"))


def _to_mm(v: float, unit: str | None, default_unit: str) -> float:
    u = unit or default_unit
    return v * {"mm": 1, "cm": 10, "m": 1000}[u]


def _len_mm(v: float, unit: str | None, metre_below: float = 100) -> float:
    """Pituus: yksikkö voittaa; ilman yksikköä luku < metre_below tulkitaan metreiksi, muuten millimetreiksi."""
    return _to_mm(v, unit, "m" if abs(v) < metre_below else "mm")


def _round100(v: float) -> float:
    return float(int(round(v / 100.0)) * 100)


def _round10(v: float) -> float:
    return float(int(round(v / 10.0)) * 10)


def _m(v: float) -> str:
    """Millimetrit metreinä suomalaisittain (6700 → '6,7')."""
    return f"{v / 1000:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _m2(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


@dataclass
class Step:
    name: str
    args: dict
    note: str = ""


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reply: str | None = None          # suora vastaus ilman työkaluja
    stop_on_error: bool = True
    summary: list[str] = field(default_factory=list)   # näytetään vain, jos kaikki vaiheet onnistuivat
    ok_notes: list[str] = field(default_factory=list)  # huomautukset, jotka koskevat vain onnistunutta muutosta


# Nurkkatyypit (D-007): suomenkieliset ilmaisut → CornerType. Järjestys ratkaisee (tarkin ensin).
CORNER_PATTERNS: list[tuple[str, str, str]] = [
    (r"city[ -]?nurk|citynurk|\bcity\b|nollanurk", "city", "citynurkka"),
    (r"lohenpyrst|lohipyrst|dovetail", "dovetail", "lohenpyrstönurkka"),
    (r"jiiri|\bmiter|neo[ -]?nurk", "miter", "jiirinurkka"),
    (r"lyhy\w*[ -]?nurk|lyhyt[ -]?risti|mininurk", "short", "lyhytnurkka"),
    (r"risti[ -]?nurk|ristinurk|ristikulm|pitkä\w*[ -]?nurk|pitki\w*[ -]?nurk|ulkonev\w* nurk", "cross", "ristinurkka"),
]
OVERHANG_RE = re.compile(r"ulkonem\w*\D{0,15}?(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\b")


def corner_type_in(t: str) -> tuple[str, str] | None:
    for pat, value, name in CORNER_PATTERNS:
        if re.search(pat, t):
            return value, name
    return None


def orient_in(t: str) -> str | None:
    """Ensimmäinen ilmansuunta tekstissä (sijainnin mukaan)."""
    best: tuple[int, str] | None = None
    for orient, rx in ORIENT_RES.items():
        m = rx.search(t)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), orient)
    return best[1] if best else None


def _is_create(t: str, shape: str | None) -> bool:
    if re.search(r"\b(ikkun|ovi\b|oven\b)|välisein|sisäsein", t):
        return False
    if shape:
        return bool(re.search(r"\b(suunnittele|luo|tee|aloita|muuta|vaihda|piirrä)\b", t)
                    and (BUILDING_RE.search(t) or PAIR_RE.search(t) or re.search(r"pohja|muoto", t)))
    if not re.search(r"\b(suunnittele|luo|tee|aloita|piirrä)\b", t):
        return False
    if not (PAIR_RE.search(t) or AREA_RE.search(t)):
        return False
    b = BUILDING_RE.search(t)
    ter = re.search(r"terass", t)
    if b:
        return not (ter and ter.start() < b.start())
    # "suunnittele 48 m² ..." ilman rakennussanaa: rakennus, ellei kyse ole terassista
    return bool(AREA_RE.search(t)) and not ter


class Simulator:
    def __init__(self, executor: Any, context: dict | None, cfg: AISettings):
        self.executor = executor
        self.ctx = context or {}
        self.cfg = cfg
        self.tools = tool_index(executor.list_tools() or [])
        self.walls = [dict(w) for w in self.ctx.get("walls") or []]
        annotate_orientations(self.walls)
        self.raw = ""
        self.lang = cfg.lang if cfg.lang in sim_i18n.PREFIX else "fi"          # vaihe 5
        self.fixed_replies = sim_i18n.localized_replies(self.lang, {
            "HELP": HELP, "ORDER": ORDER_REPLY, "QUOTE_STATE": QUOTE_STATE_REPLY, "STRUCTURAL": STRUCTURAL_REPLY,
            "PRICING_CUSTOMER": PRICING_CUSTOMER_REPLY})
        self.pre_calls: list[dict] = []   # hakutyökalukutsut (list_components), jotka tehtiin suunnittelun aikana

    # ------------------------------------------------------------ apurit
    def has(self, tool: str, *args: str) -> bool:
        t = self.tools.get(tool)
        if not t:
            return False
        props = schema_props(t.get("input_schema"))
        return all(a in props for a in args)

    def prop(self, tool: str, arg: str) -> dict:
        return schema_props((self.tools.get(tool) or {}).get("input_schema")).get(arg) or {}

    def required(self, tool: str) -> set[str]:
        return set(((self.tools.get(tool) or {}).get("input_schema") or {}).get("required") or [])

    def fit_args(self, tool: str, args: dict) -> dict:
        """Pudottaa valinnaiset argumentit, joita skeema ei tunne (rekisteri kehittyy rinnakkain)."""
        props = schema_props((self.tools.get(tool) or {}).get("input_schema"))
        if not props:
            return args
        req = self.required(tool)
        return {k: v for k, v in args.items() if k in props or k in req}

    def opening(self, oid: str) -> dict | None:
        for o in self.ctx.get("openings") or []:
            if str(o.get("id", "")).lower() == oid.lower():
                return o
        return None

    def wall(self, wid: str) -> dict | None:
        for w in self.walls:
            if str(w.get("id", "")).lower() == wid.lower():
                return w
        return None

    def terrace(self, tid: str) -> dict | None:
        for tr in self.ctx.get("terraces") or []:
            if str(tr.get("id", "")).lower() == tid.lower():
                return tr
        return None

    def wall_by_orientation(self, orient: str) -> dict | None:
        cands = [w for w in self.walls if w.get("orientation") == orient and w.get("kind", "exterior") == "exterior"]
        if not cands:
            return None
        return max(cands, key=lambda w: (wall_length(w), str(w.get("id"))))

    def outer_box(self) -> tuple[float, float, float, float] | None:
        d = self.ctx.get("dimensions") or {}
        lo, hi = d.get("outer_min"), d.get("outer_max")
        if lo and hi:
            return float(lo["x"]), float(lo["y"]), float(hi["x"]), float(hi["y"])
        if lo and d.get("width_mm") and d.get("depth_mm"):
            return float(lo["x"]), float(lo["y"]), float(lo["x"]) + d["width_mm"], float(lo["y"]) + d["depth_mm"]
        return None

    def orientation_in(self, t: str) -> str | None:
        return orient_in(t)

    def profile_in(self, t: str) -> str | None | bool:
        """VAARA-profiili tekstistä: id, None (ei paria) tai False (pari, jota ei ole kirjastossa)."""
        m = PAIR_RE.search(t)
        if not m:
            return None
        a, b = _f(m.group(1)), _f(m.group(2))
        if a.is_integer() and b.is_integer() and int(a) in PROFILE_WIDTHS and int(b) in PROFILE_HEIGHTS:
            return f"vaara-stabil-{int(a)}x{int(b)}"
        return False

    # ------------------------------------------------------------ tulkinta
    def plan(self, text: str) -> Plan:
        text = sim_i18n.normalize_command(text or "", self.lang)      # vaihe 5: en/sv/de → kanoninen suomi
        self.raw = text or ""
        t = text.lower().replace("×", "x").replace(" ", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            return Plan(reply=HELP)
        if re.search(r"lähetä\w* tilau|tilaa (?:hirre|materiaal|paketti)|vapauta\w* tuotantoon|tuotantoon vapaut", t):
            return Plan(reply=ORDER_REPLY)
        if re.search(r"\b(lähet|hyväks|hylkä|hylkää|tarkast|tarkist|kuittaa)\w*\s+(?:\w+\s+){0,2}tarjou", t):
            return Plan(reply=QUOTE_STATE_REPLY)
        if re.search(r"kestä|kantavuu|lumikuorm|tuulikuorm|rakennelask|rakenteellis|turvallinen|eurokoodi|jäykist", t):
            return Plan(reply=STRUCTURAL_REPLY)
        sm = SHAPE_RE.search(t)
        shape = sm.group(1).upper() if sm else None
        if not AREA_RE.search(t) and not re.search(r"makuuhuone|terass|väliseinä", t):
            tp = sim_components.try_template(self, t, min_score=2)    # "tee aitta 3 x 3,5 m" = pohjamalli mitoin
            if tp is not None:
                return tp
        if _is_create(t, shape):
            return self.plan_create(t, shape)
        if ROOF_STRUCTURE_RE.search(t):
            return self.plan_roof_structure(t)
        ck = sim_components.handles(t)
        if ck:
            return sim_components.plan(self, t, ck)
        if corner_type_in(t) or (re.search(r"\bnurk", t) and OVERHANG_RE.search(t)):
            return self.plan_corner(t)
        if re.search(r"välisein|sisäsein", t) and re.search(r"\b(lisää|lisaa|tee|uusi|laita|rakenna)\b", t) \
                and not re.search(r"\b(vaihda|muuta)\b", t):
            return self.plan_interior_wall(t)
        if re.search(r"\bpoist\w*|\bpura\b", t):
            return self.plan_remove(t)
        if re.search(r"terass", t):
            return self.plan_terrace(t)
        if re.search(r"kalte|katon kulma|kattokulm|räystä|pulpetti|harjakat|satulakat|tasakat|aumakat|kattotyyp|"
                     r"kattomuo", t) or (re.search(r"\bkat(to|on)\b", t) and ANGLE_RE.search(t)):
            return self.plan_roof(t)
        if re.search(r"\b(siirrä|siirra|liikuta)\b", t):
            return self.plan_move(t)
        if re.search(r"\b(lisää|lisaa|tee|uusi|laita)\b", t) and re.search(r"ikkun|\bov(i|en)\b|ulko-ov", t):
            return self.plan_add_opening(t)
        if re.search(r"profiil", t):
            return self.plan_profile(t)
        if re.search(r"pinta-al|neliö|yhteenveto|kuinka (?:iso|suuri)|montako neliö", t):
            return self.plan_summary()
        if re.search(r"optimoi|katkaisu", t):
            return self.simple("optimize_raw_material", "katkaisun optimointi")
        if re.search(r"materiaal|hirsilist|hirsimäär|kuutio", t):
            return self.simple("calculate_materials", "materiaalilaskenta")
        if re.search(r"tarjou", t):
            return self.plan_quote(t)
        if re.search(r"maksa|hinta|hinnan|kustann|budjet|paljonko", t):
            return self.simple("calculate_costs", "kustannuslaskenta")
        if re.search(r"tarkista|validoi|tarkasta|onko .*kunnossa", t):
            return self.simple("validate_design", "suunnitelman tarkistus")
        tp = sim_components.try_template(self, t)
        if tp is not None:
            return tp
        return Plan(reply=HELP)

    def simple(self, tool: str, label: str) -> Plan:
        return Plan(steps=[Step(tool, {}, label)])

    # ------------------------------------------------------------ rakennus
    def plan_create(self, t: str, shape: str | None = None) -> Plan:
        p = Plan()
        profile_id = None
        dims: tuple[float, float] | None = None
        for m in PAIR_RE.finditer(t):
            a, b, unit = _f(m.group(1)), _f(m.group(2)), m.group(3)
            before = t[max(0, m.start() - 20): m.start()]
            is_profile = (a.is_integer() and b.is_integer() and int(a) in PROFILE_WIDTHS and int(b) in PROFILE_HEIGHTS
                          and (unit in (None, "mm")) and (re.search(r"vaara|profiil|hirs", before) or unit == "mm"))
            if is_profile and profile_id is None:
                profile_id = f"vaara-stabil-{int(a)}x{int(b)}"
            elif dims is None and not is_profile:
                default_unit = "m" if max(a, b) < 100 else "mm"
                dims = (_to_mm(a, unit, default_unit), _to_mm(b, unit, default_unit))
        building_area = terrace_area = None
        for m in AREA_RE.finditer(t):
            after = t[m.end(): m.end() + 14]
            before = t[max(0, m.start() - 12): m.start()]
            if "terass" in after or "terass" in before:
                terrace_area = _f(m.group(1))
            elif building_area is None:
                building_area = _f(m.group(1))
        if dims is None and building_area is not None and building_area <= 0:
            return Plan(reply=f"Pinta-ala {building_area:g} m² ei kelpaa. Anna positiivinen pinta-ala (esim. 60 m²).")
        if shape and shape != "rectangle" and dims is None:
            cur = self.ctx.get("dimensions") or {}
            if building_area or not (cur.get("width_mm") and cur.get("depth_mm")):
                return Plan(reply=f"Kerro {shape}-muotoisen rakennuksen kokonaismitat, esim. \"tee {shape}-mallinen "
                                  "10 × 8 m talo, siipi 4 m\".")
            dims = (float(cur["width_mm"]), float(cur["depth_mm"]))
            p.notes.append(f"Kokonaismitoiksi otettiin nykyiset ulkomitat {dims[0]:.0f} × {dims[1]:.0f} mm.")
        if dims is None and building_area:
            # Suorakaide 3:4, ulkomitat 100 mm tarkkuudella (dokumentoitu oletus).
            w = _round100(math.sqrt(building_area * 1e6 * 0.75))
            d = _round100(building_area * 1e6 / w)
            dims = (w, d)
            p.notes.append(f"Pinta-alasta {building_area:g} m² johdettiin suorakaide {w:.0f} × {d:.0f} mm "
                           f"(ulkomitat, sivusuhde noin 3:4, {_m2(w * d / 1e6)} m²). Voit muuttaa mittoja.")
        if dims is None:
            return Plan(reply="Kerro rakennuksen mitat (esim. 6 x 8 m) tai pinta-ala (esim. 60 m²).")
        if not (2000 <= dims[0] <= 30000 and 2000 <= dims[1] <= 30000):
            return Plan(reply=f"Mitat {dims[0]:.0f} × {dims[1]:.0f} mm vaikuttavat virheellisiltä. "
                              "Anna mitat metreinä (esim. 6 x 8 m) tai millimetreinä.")
        args: dict[str, Any] = {"width_mm": dims[0], "depth_mm": dims[1]}
        if shape:
            if not self.has("create_building", "shape"):
                return Plan(reply="L-, T- ja U-muotoiset rakennukset eivät ole käytettävissä tässä ympäristössä.")
            sa = self.shape_args(t, shape, dims)
            if isinstance(sa, str):
                return Plan(reply=sa)
            args.update(sa[0])
            p.ok_notes += sa[1]
        if profile_id:
            args["exterior_profile_id"] = profile_id
        hm = HEIGHT_RE.search(t)
        if hm:
            v = _f(hm.group(1))
            args["target_wall_height_mm"] = _to_mm(v, hm.group(2), "m" if v < 10 else "mm")
        am = ANGLE_RE.search(t)
        if am and re.search(r"kat(to|on)|kalte", t):
            args["roof_pitch_deg"] = _f(am.group(1))
        ct = corner_type_in(t)
        if ct:
            enum = self.prop("create_building", "corner_type").get("enum")
            if enum and ct[0] not in enum:
                p.notes.append(f"Nurkkatyyppiä {ct[1]} ei tueta tässä rekisterissä; käytetään oletusnurkkaa.")
            else:
                args["corner_type"] = ct[0]
        label = "rakennuksen luonti" if not shape else f"{SHAPE_FI[shape]} rakennus"
        p.steps.append(Step("create_building", args, label))
        if self.ctx.get("has_building"):
            p.ok_notes.append("Uusi rakennus korvasi aiemman pohjan (seinät, aukot, huoneet ja terassit). "
                           "Voit palauttaa edellisen version kumoa-toiminnolla.")
        if dims and not shape:
            p.summary.append(f"Rakennus {_m(dims[0])} × {_m(dims[1])} m, {_m2(dims[0] * dims[1] / 1e6)} m² ulkomitoin.")

        rooms = self.parse_rooms(t)
        if rooms:
            self.room_steps(p, rooms, dims, args, shape)
        if terrace_area:
            step = self.terrace_step(terrace_area, dims)
            if isinstance(step, Step):
                p.steps.append(step)
                p.summary.append(f"Terassi eteläsivulla {_m2(step.args.get('_area_m2', terrace_area))} m² "
                                 "(terassin materiaalit ovat simuloitu luonnos).")
                step.args.pop("_area_m2", None)
            else:
                p.notes.append(step)
        p.stop_on_error = True
        return p

    def shape_args(self, t: str, shape: str, dims: tuple[float, float]) -> tuple[dict, list[str]] | str:
        notes: list[str] = []
        W, D = dims
        sm = re.search(r"siiv\w*|siip\w*", t)
        direction = orient_in(t[sm.start(): sm.start() + 40]) if sm else None
        along, across = (W, D) if (direction or "north") in ("north", "south") else (D, W)
        wm = WING_RE.search(t) or WING_RE2.search(t)
        mm_ = MAIN_RE.search(t)
        main = _len_mm(_f(mm_.group(1)), mm_.group(2)) if mm_ else None
        wing = _len_mm(_f(wm.group(1)), wm.group(2)) if wm else None
        if main is None:
            main = min(max(_round100(across / 2), wing or 0.0, 1500.0), across - 1000)
            notes.append(f"Päärungon syvyydeksi oletettiin {main:.0f} mm.")
        if wing is None:
            frac = {"L": 0.4, "T": 1 / 3, "U": 0.25}[shape]
            wing = min(max(_round100(along * frac), 1500.0), main)
            notes.append(f"Siiven leveydeksi oletettiin {wing:.0f} mm.")
        a: dict[str, Any] = {"shape": shape, "main_depth_mm": main, "wing_width_mm": wing}
        if direction:
            a["wing_direction"] = direction
        if shape == "L":
            if re.search(r"\boikea\w*", t):
                a["wing_position"] = "right"
            elif re.search(r"\bvasem\w*", t):
                a["wing_position"] = "left"
        if shape == "T":
            om = WING_OFFSET_RE.search(t)
            if om:
                a["wing_offset_mm"] = _len_mm(_f(om.group(1)), om.group(2))
        notes.append(f"Siipi ulkonee {DIR_FI[direction or 'north']}"
                     f"{'' if direction else ' (oletus)'}. L/T/U-muodon mittoja ei voi myöhemmin skaalata; "
                     "muutos tehdään luomalla rakennus uudelleen.")
        return a, notes

    def parse_rooms(self, t: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for word, label, function in ROOM_WORDS:
            for m in re.finditer(r"(?:(\d+|" + "|".join(NUMBER_WORDS) + r")\s+)?" + word + r"\w*", t):
                n_raw = m.group(1)
                n = 1
                if n_raw:
                    n = int(n_raw) if n_raw.isdigit() else NUMBER_WORDS.get(n_raw, 1)
                n = max(1, min(n, 6))
                for i in range(n):
                    out.append((f"{label} {i + 1}" if n > 1 else label, function))
                break
        # "suunnittele sauna 3 x 4 m" → rakennustyyppi, ei huone
        if re.match(r"\s*(suunnittele|luo|tee)\s+(\S+\s+){0,3}sauna\b", t) and not re.search(r"mökki|talo|huvila", t):
            out = [r for r in out if r[1] != "sauna"]
        # "suunnittele 3 x 4 m varasto" → rakennustyyppi
        if re.match(r"\s*(suunnittele|luo|tee)\s+(\S+\s+){0,4}varasto\b", t) and not re.search(r"mökki|talo|huvila", t):
            out = [r for r in out if r[0] != "varasto"]
        return out

    def room_steps(self, p: Plan, rooms: list[tuple[str, str]], dims: tuple[float, float], cb_args: dict,
                   shape: str | None) -> None:
        names = ", ".join(n for n, _ in rooms)
        room_schema = (self.tools.get("create_room") or {}).get("input_schema") or {}
        room_props = schema_props(room_schema)
        if shape and shape != "rectangle":
            p.notes.append(f"Huoneiden ({names}) automaattinen sijoittelu tukee vain suorakulmaista rakennusta; "
                           "lisää väliseinät ja huoneet pohjakuvaan tai pyydä väliseinät koordinaatein.")
            return
        if "add_interior_wall" in self.tools and "polygon" in room_props:
            pid = cb_args.get("exterior_profile_id") or self.prop("create_building", "exterior_profile_id").get("default")
            t_ext = profile_width(pid)
            if not t_ext:
                p.notes.append("Ulkoseinän profiilia ei tunneta, joten huoneita ei sijoiteltu. Kerro profiili "
                               "(esim. VAARA 202 × 260).")
                return
            lay = plan_rooms(dims[0], dims[1], t_ext, profile_width(DEFAULT_INTERIOR_PROFILE) or 110.0, rooms)
            if isinstance(lay, str):
                p.notes.append(f"Huoneita ({names}) ei sijoiteltu: {lay}")
                return
            iw_args = {"profile_id": DEFAULT_INTERIOR_PROFILE} if self.has("add_interior_wall", "profile_id") else {}
            for (a, b) in lay.walls:
                p.steps.append(Step("add_interior_wall", {"start": {"x": a[0], "y": a[1]}, "end": {"x": b[0], "y": b[1]},
                                                          **iw_args}, "väliseinä"))
            total = 0.0
            parts = []
            for r in lay.rooms:
                a = {"name": r.name, "polygon": [{"x": x, "y": y} for x, y in r.polygon]}
                if "function" in room_props:
                    a["function"] = r.function
                p.steps.append(Step("create_room", a, f"huone {r.name}"))
                total += r.area_m2
                parts.append(f"{r.name} {_m2(r.area_m2)} m²")
            p.summary.append("Huoneet (sisäpinnoista): " + ", ".join(parts) + f"; yhteensä {_m2(total)} m².")
            p.ok_notes += lay.notes
            return
        req = set(room_schema.get("required") or [])
        if "create_room" in self.tools and req <= {"name", "function"} and "name" in room_props:
            for name, function in rooms:
                a = {"name": name}
                if "function" in room_props:
                    a["function"] = function
                p.steps.append(Step("create_room", a, "huone"))
            return
        p.notes.append("Huoneiden sijoittelu (" + names + ") ei onnistu simulaattorissa; lisää huoneet pohjakuvaan "
                       "käyttöliittymässä.")

    # ------------------------------------------------------------ terassit
    def terrace_args(self, x: float, y: float, w: float, d: float, side: str = "south") -> dict | str:
        """Suorakaiteen terassi rekisterin muodossa: x_mm/y_mm/width_mm/depth_mm, side tai polygon."""
        tool = "add_terrace"
        if self.has(tool, "width_mm", "depth_mm"):
            if self.has(tool, "x_mm", "y_mm"):
                return {"x_mm": x, "y_mm": y, "width_mm": w, "depth_mm": d}
            sp = self.prop(tool, "side")
            if sp:
                enum = sp.get("enum") or []
                pick = next((e for e in enum if str(e).lower() == side), None)
                return {"width_mm": w, "depth_mm": d, "side": pick if pick is not None else (enum[0] if enum else side)}
        if self.has(tool, "polygon"):
            item = (self.prop(tool, "polygon").get("items") or {})
            pts = [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]
            if item.get("type") == "array":
                return {"polygon": [[px, py] for px, py in pts]}
            return {"polygon": [{"x": px, "y": py} for px, py in pts]}
        return "Terassityökalun argumentit eivät vastaa simulaattorin tuntemia (width_mm/depth_mm tai polygon)."

    def terrace_step(self, area_m2: float, dims: tuple[float, float]) -> Step | str:
        if "add_terrace" not in self.tools:
            return "Terassin lisäys ei ole vielä käytettävissä."
        if area_m2 <= 0:
            return f"Terassin pinta-ala {area_m2:g} m² ei kelpaa."
        W = dims[0]
        want = area_m2 * 1e6 / W
        depth = _round100(want)
        for step in (50.0, 10.0, 1.0):      # BUG-019: ala ±1 % pyydetystä, karkein riittävä pyöristys
            if abs(W * depth - area_m2 * 1e6) <= 0.01 * area_m2 * 1e6:
                break
            depth = round(want / step) * step
        args = self.terrace_args(0.0, -depth, W, depth, "south")
        if isinstance(args, str):
            return args
        args["_area_m2"] = W * depth / 1e6
        return Step("add_terrace", args, f"terassi {W:.0f} × {depth:.0f} mm eteläsivulle ({_m2(W * depth / 1e6)} m²)")

    def plan_terrace(self, t: str) -> Plan:
        if re.search(r"laajen|suurenn|piden|syven|leven|kaven|pienen|lyhen|kasvat", t):
            return self.plan_update_terrace(t)
        return self.plan_add_terrace(t)

    def plan_add_terrace(self, t: str) -> Plan:
        if "add_terrace" not in self.tools:
            return Plan(reply="Terassin lisäys ei ole käytettävissä tässä ympäristössä.")
        box = self.outer_box()
        if not box or not self.ctx.get("has_building"):
            return Plan(reply="Luo ensin rakennus, niin sijoitan terassin sen viereen (esim. \"suunnittele 6 x 8 m mökki\").")
        x0, y0, x1, y1 = box
        notes = []
        side = orient_in(t)
        if side is None:
            side = "south"
            notes.append("Ilmansuuntaa ei annettu; terassi sijoitettiin eteläsivulle.")
        side_len = (x1 - x0) if side in ("south", "north") else (y1 - y0)
        pm = PAIR_RE.search(t)
        am = AREA_RE.search(t)
        if pm:
            a, b, unit = _f(pm.group(1)), _f(pm.group(2)), pm.group(3)
            du = "m" if max(abs(a), abs(b)) < 100 else "mm"
            along, out = _to_mm(a, unit, du), _to_mm(b, unit, du)
        elif am:
            area = _f(am.group(1))
            if area <= 0:
                return Plan(reply=f"Terassin pinta-ala {area:g} m² ei kelpaa.")
            along, out = side_len, _round100(area * 1e6 / side_len)
            notes.append(f"Terassi koko sivun levyinen ({along:.0f} mm), syvyys {out:.0f} mm.")
        else:
            return Plan(reply="Kerro terassin koko, esim. \"terassi 4 × 6 m etelään\" tai \"25 m² terassi länteen\".")
        if along <= 0 or out <= 0:
            return Plan(reply="Terassin mittojen pitää olla positiivisia.")
        start = _round10((x0 if side in ("south", "north") else y0) + max(0.0, (side_len - along) / 2))
        if side == "south":
            x, y, w, d = start, y0 - out, along, out
        elif side == "north":
            x, y, w, d = start, y1, along, out
        elif side == "east":
            x, y, w, d = x1, start, out, along
        else:
            x, y, w, d = x0 - out, start, out, along
        args = self.terrace_args(x, y, w, d, side)
        if isinstance(args, str):
            return Plan(reply=args)
        notes.append(f"Terassi {_m(along)} m sivun suuntaan × {_m(out)} m ulospäin ({_m2(w * d / 1e6)} m²), "
                     f"{SIDE_FI[side]}sivulle keskelle. Terassin materiaalit ovat simuloitu luonnos.")
        if along > side_len:
            notes.append("Terassi on pidempi kuin rakennuksen sivu.")
        return Plan(steps=[Step("add_terrace", args, "terassi")], notes=notes)

    def plan_update_terrace(self, t: str) -> Plan:
        if "update_terrace" not in self.tools:
            return Plan(reply="Terassin muokkaus ei ole käytettävissä tässä ympäristössä.")
        terraces = self.ctx.get("terraces") or []
        m = TERRACE_ID_RE.search(t)
        if m:
            tr = self.terrace(m.group(1))
            if tr is None:
                return Plan(reply=f"Terassia {m.group(1).upper()} ei löydy suunnitelmasta.")
        elif len(terraces) == 1:
            tr = terraces[0]
        elif not terraces:
            return Plan(reply="Suunnitelmassa ei ole terassia. Lisää ensin terassi, esim. \"terassi 4 × 6 m etelään\".")
        else:
            return Plan(reply="Mitä terassia muutetaan? Suunnitelmassa on " + ", ".join(str(x["id"]) for x in terraces)
                              + ".")
        if not tr.get("rect") or not tr.get("bbox"):
            return Plan(reply=f"Terassi {tr['id']} ei ole suorakaide; muuta sen muotoa pohjakuvassa.")
        lm = LEN_RE.search(t)
        if not lm:
            return Plan(reply="Kerro muutoksen määrä, esim. \"laajenna terassia 2 m\".")
        amount = _to_mm(_f(lm.group(1)), lm.group(2), "mm")
        if amount <= 0:
            return Plan(reply="Muutoksen määrän pitää olla positiivinen.")
        shrink = bool(re.search(r"kaven|pienen|lyhen", t))
        widen = bool(re.search(r"leven|kaven", t))
        side = tr.get("side")
        direction = orient_in(t) or side
        x0, y0, x1, y1 = (float(v) for v in tr["bbox"])
        old = (x1 - x0) * (y1 - y0) / 1e6
        a = -amount if shrink else amount
        if widen:
            if side in ("south", "north"):
                x0, x1 = x0 - a / 2, x1 + a / 2
            elif side in ("east", "west"):
                y0, y1 = y0 - a / 2, y1 + a / 2
            else:
                return Plan(reply="En tunnista, minkä sivun vieressä terassi on; kerro suunta (esim. itään).")
            how = f"{'kavennettiin' if shrink else 'levennettiin'} {amount:.0f} mm rakennuksen sivun suunnassa"
        else:
            if direction is None:
                return Plan(reply="Mihin suuntaan terassia muutetaan? Kerro ilmansuunta, esim. \"laajenna terassia 2 m etelään\".")
            if direction == "south":
                y0 -= a
            elif direction == "north":
                y1 += a
            elif direction == "east":
                x1 += a
            else:
                x0 -= a
            how = f"{'pienennettiin' if shrink else 'laajennettiin'} {amount:.0f} mm {DIR_FI[direction]}"
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            return Plan(reply="Muutoksen jälkeen terassille ei jäisi pinta-alaa.")
        new = (x1 - x0) * (y1 - y0) / 1e6
        if self.has("update_terrace", "x_mm", "y_mm", "width_mm", "depth_mm"):
            args: dict[str, Any] = {"terrace_id": tr["id"], "x_mm": x0, "y_mm": y0, "width_mm": x1 - x0,
                                    "depth_mm": y1 - y0}
        else:
            args = {"terrace_id": tr["id"], "polygon": [{"x": x0, "y": y0}, {"x": x1, "y": y0}, {"x": x1, "y": y1},
                                                        {"x": x0, "y": y1}]}
        return Plan(steps=[Step("update_terrace", args, f"terassi {tr['id']}")],
                    notes=[f"Terassi {tr['id']} {how}: {_m2(old)} → {_m2(new)} m²."])

    # ------------------------------------------------------------ väliseinät ja poistot
    def plan_interior_wall(self, t: str) -> Plan:
        if "add_interior_wall" not in self.tools:
            return Plan(reply="Väliseinän lisäys ei ole käytettävissä tässä ympäristössä.")
        ext = [w for w in self.walls if w.get("kind", "exterior") == "exterior"]
        if not ext:
            return Plan(reply="Suunnitelmassa ei ole rakennusta. Luo ensin rakennus, esim. \"suunnittele 6 x 8 m mökki\".")
        prof = self.profile_in(t)
        if prof is False:
            return Plan(reply="Profiilia ei ole VAARA-kirjastossa. Väliseinälle sopivat esim. 110×210, 134×210.")
        along_y = bool(NS_RE.search(t))
        along_x = bool(EW_RE.search(t))
        axis = coord = None
        how = ""
        cm = COORD_RE.search(t)
        dm = DIST_FROM_RE.search(t)
        box = self.outer_box()
        if cm:
            var, v = cm.group(1), _f(cm.group(2))
            coord = _len_mm(v, cm.group(3), metre_below=50)
            axis = "y" if var == "x" else "x"        # x = vakio → seinä kulkee y-suunnassa
            how = f"{var} = {coord:.0f} mm"
        elif dm and box:
            d = _len_mm(_f(dm.group(1)), dm.group(2))
            o = dm.group(3)
            x0, y0, x1, y1 = box
            if o.startswith("itä"):
                coord, axis, how = x1 - d, "y", f"{d:.0f} mm itäseinän ulkopinnasta"
            elif o.startswith("län"):
                coord, axis, how = x0 + d, "y", f"{d:.0f} mm länsiseinän ulkopinnasta"
            elif o.startswith("etelä"):
                coord, axis, how = y0 + d, "x", f"{d:.0f} mm eteläseinän ulkopinnasta"
            else:
                coord, axis, how = y1 - d, "x", f"{d:.0f} mm pohjoisseinän ulkopinnasta"
        if coord is None:
            return Plan(reply="Kerro väliseinän paikka, esim. \"lisää väliseinä x=4000 kohdalle pohjois–eteläsuunnassa\" "
                              "tai \"lisää väliseinä 3 m päähän länsiseinästä\".")
        if (axis == "y" and along_x and not along_y) or (axis == "x" and along_y and not along_x):
            return Plan(reply="Paikka ja suunta ovat ristiriidassa: x-koordinaatti tarkoittaa pohjois–eteläsuuntaista ja "
                              "y-koordinaatti itä–länsisuuntaista seinää.")
        # päät: kohtisuorat ulkoseinät, jotka leikkaavat linjan (keskilinjat)
        hits = []
        for w in ext:
            (sx, sy), (ex_, ey) = (w["start"]["x"], w["start"]["y"]), (w["end"]["x"], w["end"]["y"])
            if axis == "y" and abs(sy - ey) < 1 and min(sx, ex_) - 1 <= coord <= max(sx, ex_) + 1:
                hits.append(sy)
            if axis == "x" and abs(sx - ex_) < 1 and min(sy, ey) - 1 <= coord <= max(sy, ey) + 1:
                hits.append(sx)
        if len(hits) < 2:
            return Plan(reply=f"Kohta {how} ei ole rakennuksen sisällä; väliseinää ei voi sijoittaa sinne.")
        lo, hi = min(hits), max(hits)
        if axis == "y":
            args: dict[str, Any] = {"start": {"x": coord, "y": lo}, "end": {"x": coord, "y": hi}}
        else:
            args = {"start": {"x": lo, "y": coord}, "end": {"x": hi, "y": coord}}
        if prof:
            args["profile_id"] = prof
        dir_fi = "pohjois–eteläsuuntainen" if axis == "y" else "itä–länsisuuntainen"
        return Plan(steps=[Step("add_interior_wall", args, "väliseinä")],
                    notes=[f"{dir_fi.capitalize()} väliseinä keskilinjalla {how}, ulkoseinästä ulkoseinään "
                           f"({hi - lo:.0f} mm keskilinjoin), profiili {prof or 'oletus (110 × 210)'}."])

    def plan_remove(self, t: str) -> Plan:
        tm = TERRACE_ID_RE.search(t)
        if re.search(r"terass", t) or tm:
            if "remove_terrace" not in self.tools:
                return Plan(reply="Terassin poisto ei ole käytettävissä tässä ympäristössä.")
            terraces = self.ctx.get("terraces") or []
            if tm:
                tr = self.terrace(tm.group(1))
                if tr is None and self.ctx.get("has_building"):
                    return Plan(reply=f"Terassia {tm.group(1).upper()} ei löydy suunnitelmasta.")
                tid = tr["id"] if tr else tm.group(1).upper()
            elif len(terraces) == 1:
                tid = terraces[0]["id"]
            elif not terraces:
                return Plan(reply="Suunnitelmassa ei ole terassia.")
            else:
                return Plan(reply="Mikä terassi poistetaan? Suunnitelmassa on " + ", ".join(x["id"] for x in terraces) + ".")
            return Plan(steps=[Step("remove_terrace", {"terrace_id": tid}, f"terassin {tid} poisto")])
        om = OPENING_ID_RE.search(t)
        if re.search(r"ikkun|\bov(i|en)\b", t) or (om and not WALL_ID_RE.search(t)):
            if not om:
                return Plan(reply="Kerro poistettavan aukon tunnus, esim. \"poista ikkuna O2\".")
            o = self.opening(om.group(1))
            if o is None:
                return Plan(reply=f"Aukkoa {om.group(1).upper()} ei löydy suunnitelmasta.")
            return Plan(steps=[Step("remove_opening", {"opening_id": o["id"]}, f"aukon {o['id']} poisto")])
        if "remove_wall" not in self.tools:
            return Plan(reply="Seinän poisto ei ole käytettävissä tässä ympäristössä.")
        wm = WALL_ID_RE.search(t)
        if wm:
            w = self.wall(wm.group(1))
            if w is None:
                return Plan(reply=f"Seinää {wm.group(1).upper()} ei löydy suunnitelmasta.")
        else:
            inner = [w for w in self.walls if w.get("kind") == "interior"]
            if re.search(r"välisein|sisäsein", t) and len(inner) == 1:
                w = inner[0]
            elif re.search(r"välisein|sisäsein|seinä", t):
                ids = ", ".join(str(x["id"]) for x in (inner or self.walls)) or "–"
                return Plan(reply=f"Mikä seinä poistetaan? Kerro tunnus ({ids}).")
            else:
                return Plan(reply="Mitä poistetaan? Esim. \"poista seinä W7\", \"poista terassi T1\" tai \"poista ikkuna O2\".")
        notes = []
        ops = [o["id"] for o in self.ctx.get("openings") or [] if o.get("wall_id") == w["id"]]
        if ops:
            notes.append(f"Seinän aukot ({', '.join(ops)}) poistuvat samalla.")
        if w.get("kind", "exterior") == "exterior":
            return Plan(reply=f"{w['id']} on ulkoseinä. Ulkoseinää en poista keskustelussa, koska se muuttaa "
                              "rakennuksen muodon ja voi poistaa katon. Muuta muotoa tai mittoja, tai poista seinä "
                              "pohjakuvasta vahvistuksen kanssa.")
        args: dict[str, Any] = {"wall_id": w["id"]}
        return Plan(steps=[Step("remove_wall", args, f"seinän {w['id']} poisto")], notes=notes)

    # ------------------------------------------------------------ katto
    def plan_roof(self, t: str) -> Plan:
        if re.search(r"aumakat|auma", t):
            return Plan(reply="Aumakattoa ei ole vielä tuettu. Vaihtoehdot: harjakatto, pulpettikatto (vain "
                              "suorakulmainen rakennus) ja tasakatto.")
        roof = self.ctx.get("roof") or {}
        steps: list[Step] = []
        notes: list[str] = []
        ok_notes: list[str] = []
        rtype = None
        if re.search(r"pulpetti", t):
            rtype = "shed"
        elif re.search(r"harjakat|satulakat", t):
            rtype = "gable"
        elif re.search(r"tasakat", t):
            rtype = "flat"
        high = None
        hm = re.search(r"korke\w*", t)
        if hm and (rtype == "shed" or (rtype is None and roof.get("type") == "shed")):
            high = orient_in(t[hm.start(): hm.start() + 40])
        if rtype or high:
            a: dict[str, Any] = {"type": rtype or "shed"}
            if high:
                ridge = "x" if high in ("north", "south") else "y"
                a["shed_high_side"] = "max" if high in ("north", "east") else "min"
                if ridge != (roof.get("ridge_axis") or "y"):
                    a["ridge_axis"] = ridge
                ok_notes.append(f"Pulpettikaton korkea räystäs {SIDE_FI[high]}sivulla.")
            label = f"kattotyyppi: {ROOF_FI[a['type']]}"
            steps.append(Step("set_roof_type", a, label))
        am = ANGLE_RE.search(t) or (re.search(r"kalte\w*\D{0,25}?" + NUM, t) if re.search(r"kalte", t) else None)
        if am:
            steps.append(Step("set_roof_pitch", {"pitch_deg": _f(am.group(1))}, "katon kaltevuus"))
        om = ROOF_OVERHANG_RE.search(t)
        if om:
            v = _f(om.group(1))
            mm = _to_mm(v, om.group(2), "m" if abs(v) < 10 else "mm")
            steps.append(Step("set_roof_overhang", {"overhang_mm": mm}, "räystään ulottuma"))
        if not steps:
            if re.search(r"räystä", t):
                return Plan(reply="Kerro räystään ulottuma, esim. \"räystäs 600 mm\".")
            return Plan(reply="Kerro katon kaltevuus asteina, esim. \"muuta katon kaltevuudeksi 25 astetta\", "
                              "tai kattotyyppi (harjakatto, pulpettikatto, tasakatto).")
        return Plan(steps=steps, notes=notes, ok_notes=ok_notes)

    def plan_roof_structure(self, t: str) -> Plan:
        """Kattorakenteen valinta (set_roof_structure). Pilarit ja palkit vaativat sijainnin: ohjataan käyttöliittymään."""
        if re.search(r"\bpilar|\bpalk(?!kikenk)", t) and not re.search(r"harjapalk", t):
            return Plan(reply="Pilarit ja palkit lisätään suunnittelunäkymässä (työkalut add_column ja add_beam: sijainti, "
                              "poikkileikkaus rakennekirjastosta ja tuet). Ne ovat luonnoksia ja vaativat "
                              "rakennesuunnittelijan mitoituksen.")
        system = None
        if re.search(r"ristik", t):
            system = "trusses"
        elif re.search(r"kattopar|parru|parre|parsi|harjapalk", t):
            system = "rafters"
        elif re.search(r"\borsi|\borr(et|ia|ien)\b|orsikat|hirsiors", t):
            system = "purlins"
        elif re.search(r"ilman kattorakenn|ei kattorakenn", t):
            system = "none"
        if system is None:
            return Plan(reply="Valitse kattorakenne: kattoristikot (NR, ristikkovalmistaja mitoittaa), kattoparret ja "
                              "harjapalkki tai orret päätykolmioiden varassa. Esim. \"käytä kattoristikoita k900\".")
        if not self.has("set_roof_structure"):
            return Plan(reply="Tätä en osaa vielä tehdä: työkalu set_roof_structure ei ole käytettävissä.")
        args: dict[str, Any] = {"system": system}
        m = re.search(r"\bk\s?-?\s?(\d{3,4})\b|jako\D{0,12}(\d{3,4})\s?mm", t)
        if m and system != "none":
            args["spacing_mm"] = float(m.group(1) or m.group(2))
        names = {"trusses": "kattoristikot", "rafters": "kattoparret ja harjapalkki", "purlins": "orret",
                 "none": "ei kattorakennetta"}
        return Plan(steps=[Step("set_roof_structure", args, f"kattorakenne: {names[system]}")],
                    notes=["Kattorakenne on luonnos: määrät ja hinta-arvio ovat alustavia. Mitoitus vaatii "
                           "rakennesuunnittelijan (ristikot mitoittaa ristikkovalmistaja)."])

    # ------------------------------------------------------------ yhteenveto ja tarjous
    def plan_summary(self) -> Plan:
        c = self.ctx
        if not c.get("has_building"):
            return Plan(reply="Suunnitelmassa ei ole vielä rakennusta.")
        d = c.get("dimensions") or {}
        fp = c.get("footprint") or {}
        lines = [f"Rakennus: {SHAPE_FI.get(fp.get('shape', 'rectangle'), 'suorakulmainen')}, ulkomitat "
                 f"{_m(d.get('width_mm', 0))} × {_m(d.get('depth_mm', 0))} m, {_m2(d.get('area_m2_exterior', 0))} m² "
                 "ulkomitoin."]
        rooms = c.get("rooms") or []
        if rooms:
            lines.append("Huoneet: " + ", ".join(f"{r.get('name')} {_m2(r.get('area_m2') or 0)} m²" for r in rooms)
                         + f"; yhteensä {_m2(c.get('rooms_total_m2') or 0)} m² (sisäpinnoista).")
        else:
            lines.append("Huoneita ei ole määritelty.")
        for tr in c.get("terraces") or []:
            side = SIDE_FI.get(tr.get("side") or "", "")
            lines.append(f"Terassi {tr.get('id')}: {_m2(tr.get('area_m2') or 0)} m²" + (f", {side}sivulla" if side else "")
                         + ".")
        r = c.get("roof") or {}
        if r:
            s = (f"Katto: {ROOF_FI.get(r.get('type'), r.get('type'))} {float(r.get('pitch_deg') or 0):g}°, "
                 f"räystäs {float(r.get('overhang_mm') or 0):g} mm")
            if r.get("area_m2") is not None:
                s += f", lappeiden pinta-ala {_m2(r['area_m2'])} m² (luonnos, simuloitu)"
            elif "geometry" in r:
                s += ", katon geometriaa ei voitu muodostaa (ks. varoitukset)"
            lines.append(s + ".")
        return Plan(reply="Suunnitelman pinta-alat (moottorin laskemat):\n" + "\n".join(f"- {x}" for x in lines))

    def plan_quote(self, t: str) -> Plan:
        tool = "generate_quotation"
        args: dict[str, Any] = {}
        pricing: dict[str, float] = {}
        mm_ = MARGIN_RE.search(t)
        if mm_:
            pricing["margin_pct"] = _f(mm_.group(1) or mm_.group(2))
        vm = VAT_RE.search(t)
        if vm:
            pricing["vat_pct"] = _f(vm.group(1))
        if pricing and self.cfg.channel != "internal":
            return Plan(reply=PRICING_CUSTOMER_REPLY)
        for k, v in pricing.items():
            if not self.has(tool, k):
                label = "katetta" if k == "margin_pct" else "arvonlisäveroa"
                return Plan(reply=f"Tarjoustyökalu ei vielä ota vastaan {label}, joten en tee luonnosta eri "
                                  "arvolla kuin pyysit. Luonnos tehdään hinnaston oletuksilla, ja katetta voi muuttaa "
                                  "luonnostilassa tarjouksen muokkauksessa. Sano \"tee tarjous\", jos luonnos "
                                  "tehdään oletuksilla.")
            if not (0 <= v <= 100):
                return Plan(reply=f"Prosentti {v:g} % ei kelpaa (0–100 %).")
            ptype = self.prop(tool, k).get("type")
            args[k] = f"{v:.2f}" if ptype == "string" else v
        vd = VALID_RE.search(t)
        if vd and self.has(tool, "valid_days"):
            args["valid_days"] = int(_f(vd.group(1)))
        cm = CUSTOMER_RE.search(self.raw)
        if cm and self.has(tool, "customer_name"):
            args["customer_name"] = cm.group(1).strip()
        notes = ["Tarjous on luonnos: tarkastus, lähetys ja hyväksyntä tehdään käyttöliittymässä."]
        if "margin_pct" in args:
            notes.append(f"Yleinen kate {pricing['margin_pct']:g} % (käyttäjän antama).")
        return Plan(steps=[Step(tool, args, "tarjousluonnos")], notes=notes)

    def plan_corner(self, t: str) -> Plan:
        if not self.has("set_corner_type", "corner_type"):
            return Plan(reply="Nurkkatyypin vaihto ei ole käytettävissä tässä ympäristössä.")
        ct = corner_type_in(t)
        cur = self.ctx.get("corner_type")
        args: dict[str, Any] = {}
        if ct:
            enum = self.prop("set_corner_type", "corner_type").get("enum")
            if enum and ct[0] not in enum:
                return Plan(reply=f"Nurkkatyyppiä {ct[1]} ei tueta. Vaihtoehdot: {', '.join(enum)}.")
            args["corner_type"] = ct[0]
        elif cur:
            args["corner_type"] = cur
        else:
            return Plan(reply="Kerro nurkkatyyppi: ristinurkka, lyhytnurkka, jiirinurkka, lohenpyrstönurkka tai citynurkka.")
        om = OVERHANG_RE.search(t)
        if om and args["corner_type"] == "cross":
            v = _f(om.group(1))
            args["corner_overhang_mm"] = _to_mm(v, om.group(2), "mm")
        notes = []
        if args["corner_type"] != "cross":
            notes.append("Nurkkasalvoksen mitat ovat simuloituja; Vaara ei ole vahvistanut nurkkatyyppiä VAARA Stabil "
                         "-hirrelle (tuotanto estetty, luonnostelu sallittu).")
        name = ct[1] if ct else "nykyinen nurkkatyyppi"
        return Plan(steps=[Step("set_corner_type", self.fit_args("set_corner_type", args), f"nurkkatyyppi: {name}")],
                    notes=notes)


    def plan_add_opening(self, t: str) -> Plan:
        is_door = bool(re.search(r"\bov(i|en)\b|ulko-ov", t)) and not re.search(r"ikkun", t)
        kind = "door" if is_door else "window"
        tool = "add_door" if is_door else "add_window"
        label = "ovi" if is_door else "ikkuna"
        notes = []
        m = PAIR_RE.search(t)
        if m:
            a, b, unit = _f(m.group(1)), _f(m.group(2)), m.group(3)
            du = "m" if max(a, b) < 10 else ("cm" if max(a, b) < 300 else "mm")
            width, height = _to_mm(a, unit, du), _to_mm(b, unit, du)
        else:
            width, height = (1000.0, 2100.0) if is_door else (1200.0, 1200.0)
            notes.append(f"Koko puuttui; käytettiin oletusta {width:.0f} × {height:.0f} mm.")
        wall = None
        wm = WALL_ID_RE.search(t)
        if wm:
            wall = self.wall(wm.group(1))
        else:
            orient = self.orientation_in(t)
            if orient:
                wall = self.wall_by_orientation(orient)
                if wall is None:
                    return Plan(reply=f"En löydä suunnitelmasta seinää suuntaan {ORIENT_FI[orient]}. "
                                      "Luo ensin rakennus tai kerro seinän tunnus (esim. W2).")
            else:
                return Plan(reply=f"Mihin seinään {label} lisätään? Kerro ilmansuunta (esim. itäseinään) tai seinän tunnus.")
        if wall is None:
            return Plan(reply="Seinää ei löydy suunnitelmasta.")
        L = wall_length(wall)
        offset = self.free_offset(wall, L, width)
        if offset is None:
            return Plan(reply=f"Seinällä {wall['id']} ({L:.0f} mm) ei ole tilaa {width:.0f} mm leveälle aukolle "
                              "nykyisten aukkojen ja reunavarojen kanssa.")
        args: dict[str, Any] = {"wall_id": wall["id"], "offset_mm": offset, "width_mm": width, "height_mm": height}
        sm = re.search(r"(?:alareun|kynnyskork|ikkunalauda|sill)\w*\s*" + NUM + r"\s*(mm|cm|m)?", t)
        if sm:
            v = _f(sm.group(1))
            args["sill_mm"] = _to_mm(v, sm.group(2), "m" if v < 10 else "mm")
        elif kind == "window":
            args["sill_mm"] = 900.0
            notes.append("Ikkunan alareuna oletuksena 900 mm.")
        where = ORIENT_FI.get(wall.get("orientation", ""), "")
        notes.append(f"Sijainti: seinä {wall['id']}{' (' + where + ')' if where else ''}, "
                     f"{offset:.0f} mm seinän alusta.")
        return Plan(steps=[Step(tool, args, label)], notes=notes)

    def free_offset(self, wall: dict, L: float, width: float, end_margin: float = 500.0,
                    gap: float = 300.0) -> float | None:
        taken = sorted((float(o.get("offset_mm") or 0), float(o.get("offset_mm") or 0) + float(o.get("width_mm") or 0))
                       for o in self.ctx.get("openings") or [] if o.get("wall_id") == wall.get("id"))

        def ok(x: float) -> bool:
            if x < end_margin or x + width > L - end_margin:
                return False
            return all(x + width + gap <= a or x >= b + gap for a, b in taken)

        center = _round100((L - width) / 2)
        if ok(center):
            return center
        x = end_margin
        best = None
        while x + width <= L - end_margin:
            if ok(x) and (best is None or abs(x - center) < abs(best - center)):
                best = x
            x += 100.0
        return best

    def plan_move(self, t: str) -> Plan:
        m = OPENING_ID_RE.search(t)
        if not m:
            return Plan(reply="Kerro siirrettävän aukon tunnus, esim. \"siirrä ikkunaa O1 300 mm oikealle\".")
        o = self.opening(m.group(1))
        if not o:
            return Plan(reply=f"Aukkoa {m.group(1).upper()} ei löydy suunnitelmasta.")
        lm = None
        for cand in LEN_RE.finditer(t):
            lm = cand
            break
        if not lm:
            return Plan(reply="Kerro siirron määrä, esim. 300 mm.")
        amount = _to_mm(_f(lm.group(1)), lm.group(2), "mm")
        cur = float(o.get("offset_mm") or 0)
        wall = self.wall(str(o.get("wall_id")))
        if re.search(r"kohtaan|kohdalle|alusta", t):
            new = amount
            how = f"kohtaan {amount:.0f} mm seinän alusta"
        else:
            if re.search(r"oikea", t):
                sign = 1
            elif re.search(r"vasem", t):
                sign = -1
            else:
                return Plan(reply="Kumpaan suuntaan aukkoa siirretään (oikealle vai vasemmalle)?")
            sign *= int((wall or {}).get("offset_right_sign", 1))
            new = cur + sign * amount
            how = f"{amount:.0f} mm {'oikealle' if re.search(r'oikea', t) else 'vasemmalle'} (ulkoa katsottuna)"
        if wall:
            L = wall_length(wall)
            if new < 0 or new + float(o.get("width_mm") or 0) > L:
                return Plan(reply=f"Siirto veisi aukon {o['id']} seinän {wall['id']} ulkopuolelle "
                                  f"(seinän pituus {L:.0f} mm, uusi offset {new:.0f} mm).")
        return Plan(steps=[Step("move_opening", {"opening_id": o["id"], "offset_mm": new},
                                f"aukon {o['id']} siirto {how}")],
                    notes=[f"Aukko {o['id']}: offset {cur:.0f} → {new:.0f} mm."])

    def plan_profile(self, t: str) -> Plan:
        m = PAIR_RE.search(t)
        if not m:
            return Plan(reply="Kerro profiili, esim. \"vaihda ulkoseinien profiiliksi 240 × 260\".")
        a, b = _f(m.group(1)), _f(m.group(2))
        if not (a.is_integer() and b.is_integer() and int(a) in PROFILE_WIDTHS and int(b) in PROFILE_HEIGHTS):
            return Plan(reply=f"Profiilia {a:g} × {b:g} ei ole VAARA-kirjastossa. Saatavilla: 110×210, 110×260, "
                              "134×210, 134×260, 202×260, 240×260, 270×260.")
        pid = f"vaara-stabil-{int(a)}x{int(b)}"
        wm = WALL_ID_RE.search(t)
        if wm:
            w = self.wall(wm.group(1))
            if not w:
                return Plan(reply=f"Seinää {wm.group(1).upper()} ei löydy.")
            return Plan(steps=[Step("set_log_profile", {"wall_id": w["id"], "profile_id": pid}, "profiili")])
        if re.search(r"välisein|sisäsein", t):
            enum = self.prop("set_log_profile", "wall_id").get("enum") or []
            desc = str(self.prop("set_log_profile", "wall_id").get("description") or "")
            if "all_interior" in enum or "all_interior" in desc:
                return Plan(steps=[Step("set_log_profile", {"wall_id": "all_interior", "profile_id": pid}, "profiili")])
            inner = [w for w in self.walls if w.get("kind") == "interior"]
            if not inner:
                return Plan(reply="Suunnitelmassa ei ole väliseiniä.")
            return Plan(steps=[Step("set_log_profile", {"wall_id": w["id"], "profile_id": pid}, "profiili")
                               for w in inner], stop_on_error=False)
        return Plan(steps=[Step("set_log_profile", {"wall_id": "all_exterior", "profile_id": pid},
                                "ulkoseinien profiili")])

    # ------------------------------------------------------------ suoritus
    def run(self, message: str) -> tuple[str, list[dict], list[dict]]:
        plan = self.plan(message)
        prefix = sim_i18n.PREFIX.get(self.lang, PREFIX)
        note = sim_i18n.DETAIL_NOTE.get(self.lang)            # vain muille kielille kuin suomi
        if plan.reply:
            loc = self.fixed_replies.get(plan.reply) if self.lang != "fi" else None
            if loc is not None:
                return f"{prefix}\n\n{loc}", list(self.pre_calls), []
            tail = f"\n\n{note}" if note else ""
            return f"{prefix}\n\n{plan.reply}{tail}", list(self.pre_calls), []
        lines: list[str] = []
        calls: list[dict] = list(self.pre_calls)
        pending: list[dict] = []
        failed = False
        for i, step in enumerate(plan.steps):
            res = self.execute(step)
            summary = summarize_result(res)
            calls.append({"name": step.name, "args": step.args, "ok": res["ok"], "result_summary": summary})
            if res["ok"]:
                lines.append(f"- {step.note or step.name}: {summary}")
                lines += self.issue_lines(res)
                continue
            failed = True
            code = (res.get("error") or {}).get("code")
            msg = (res.get("error") or {}).get("message", "")
            if is_locked(res):
                pending.append({"name": step.name, "args": step.args, "reason": msg})
                lines.append(f"- {step.note or step.name}: muutos koskee lukittua ominaisuutta ({msg}). En muuta sitä "
                             "ilman hyväksyntääsi. Hyväksytkö muutoksen? Voit hyväksyä sen käyttöliittymän "
                             "hyväksyntäpainikkeella.")
            elif code in ("UNKNOWN_TOOL", "UNSUPPORTED_ARGS"):
                lines.append(f"- {step.note or step.name}: {msg}")
            elif code == "VALIDATION_ERROR":
                hint = VALIDATION_HINTS.get(step.name, "")
                lines.append(f"- {step.note or step.name} epäonnistui: {summary} Suunnitelmaa ei muutettu tältä osin."
                             + (f" {hint}" if hint else ""))
            elif code == "NOT_FOUND":
                lines.append(f"- {step.note or step.name} epäonnistui: {summary} Tarkista tunnus.")
            else:
                lines.append(f"- {step.note or step.name} epäonnistui: {summary}")
            if plan.stop_on_error:
                if any(c["ok"] for c in calls[len(self.pre_calls):]):
                    lines.append("Aiemmat vaiheet tehtiin; voit kumota ne kumoa-toiminnolla.")
                if i + 1 < len(plan.steps):
                    lines.append(f"Loput {len(plan.steps) - i - 1} vaihetta jätettiin tekemättä.")
                break
        body = "\n".join(lines)
        if plan.summary and not failed:
            body += "\n\nYhteenveto:\n" + "\n".join(f"- {s}" for s in plan.summary)
        notes = plan.notes + ([] if failed else plan.ok_notes)
        if notes:
            body += "\n\n" + "\n".join(notes)
        if note:
            body += f"\n\n{note}"
        return f"{prefix}\n\n{body}".strip(), calls, pending

    @staticmethod
    def issue_lines(res: dict, limit: int = 3) -> list[str]:
        order = {"error": 0, "blocks_production": 1, "warning": 2}
        iss = sorted((i for i in res.get("issues") or [] if i.get("severity") in order),
                     key=lambda i: order[i["severity"]])
        return [f"  - {i.get('severity')}: {i.get('message', i.get('code', ''))}" for i in iss[:limit]]

    def execute(self, step: Step) -> dict:
        blocked = policy.check_call(step.name, step.args, self.cfg.channel)
        if blocked:
            return error_result(blocked["code"], blocked["message"])
        tool = self.tools.get(step.name)
        if tool is None:
            return error_result("UNKNOWN_TOOL", f"Tätä en osaa vielä tehdä: työkalu {step.name} ei ole käytettävissä.")
        args = self.fit_args(step.name, step.args)
        dropped = sorted(set(step.args) - set(args))
        errs = validate_args(tool.get("input_schema"), args)
        if errs:
            if self.required(step.name) - set(args):
                return error_result("UNSUPPORTED_ARGS",
                                    f"Tätä en osaa vielä tehdä: työkalu {step.name} ei hyväksy annettuja tietoja "
                                    f"({'; '.join(errs)}).")
            return error_result("VALIDATION_ERROR", f"Arvo ei kelpaa ({'; '.join(errs)}).")
        if dropped:
            log.info("Simulaattori pudotti tuntemattomat argumentit %s työkalulta %s", dropped, step.name)
        step.args = args
        try:
            return normalize_result(self.executor.call(step.name, args))
        except Exception as exc:  # noqa: BLE001
            log.exception("Työkalu %s kaatui", step.name)
            return error_result("TOOL_FAILED", f"Työkalun suoritus epäonnistui ({type(exc).__name__}).")


def run_simulator(message: str, history: list[dict], context: dict, executor: Any, cfg: AISettings) -> dict:
    reply, calls, pending = Simulator(executor, context, cfg).run(message)
    log.info("Simulaattorivuoro: työkaluja=%d", len(calls))
    return {
        "reply": reply,
        "tool_calls": calls,
        "messages": stored_history(history, message, reply, calls, cfg.history_max_messages,
                                   cfg.history_max_chars, cfg.message_max_chars),
        "mode": "simulator",
        "pending_approvals": pending,
    }

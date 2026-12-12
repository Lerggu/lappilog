"""Sääntöpohjainen simulaattori ("simulaattoritila"), kun ANTHROPIC_API_KEY puuttuu.

Tulkitsee yleisimmät suomenkieliset komennot deterministisesti työkalukutsuiksi samaa executoria
käyttäen. Jokainen kutsu validoidaan executorin `list_tools()`-skeemaa vasten: jos työkalua tai
argumenttia ei ole, simulaattori kertoo sen rehellisesti eikä arvaa.

Simulaattori ei keksi rakennetta: se muuntaa käyttäjän antamat luvut millimetreiksi ja käyttää
dokumentoituja oletuksia (docs/AI_AGENTS.md), joista se kertoo vastauksessa.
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
from .context import ORIENT_FI, annotate_orientations, wall_length

log = logging.getLogger("app.ai.simulator")

PREFIX = "(Simulaattoritila – kielimalli ei ole käytössä, komennot tulkitaan säännöillä.)"

HELP = (
    "En tunnistanut komentoa. Simulaattoritilassa ymmärrän esimerkiksi:\n"
    "- suunnittele 6 x 8 m mökki\n"
    "- suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260\n"
    "- muuta katon kaltevuudeksi 25 astetta\n"
    "- lisää ikkuna 1200 x 1200 itäseinään / lisää ovi länsiseinään\n"
    "- siirrä ikkunaa O1 300 mm oikealle\n"
    "- vaihda ulkoseinien profiiliksi 240 × 260\n"
    "- vaihda nurkat citynurkiksi / lohenpyrstönurkka / ristinurkka / jiirinurkka / lyhytnurkka\n"
    "- laske materiaalit / optimoi katkaisu / paljonko maksaa / tarkista suunnitelma"
)

STRUCTURAL_REPLY = (
    "AI ei korvaa pätevää rakennesuunnittelijaa. Kantavuus, lumi- ja tuulikuormat, jäykistys, palo- ja "
    "energiavaatimukset (Eurokoodit) vaativat erillisen rakennelaskennan ja rakennesuunnittelijan hyväksynnän. "
    "Suunnitelma on luonnos, kunnes se on tarkastettu ja hyväksytty."
)

ORDER_REPLY = (
    "En lähetä tilauksia enkä vapauta suunnitelmaa tuotantoon. Tilausluonnos tehdään ja hyväksytään "
    "erikseen käyttöliittymässä, ja tuotantoon vapautus vaatii hyväksytyn tarkastuksen."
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
HEIGHT_RE = re.compile(r"seinäkorkeu\w*\s*(?:on\s*)?" + NUM + r"\s*(mm|cm|m)?")

PROFILE_WIDTHS = {110, 134, 202, 240, 270}
PROFILE_HEIGHTS = {210, 260}

ORIENT_WORDS = {
    "east": ("itä", "itäinen", "itäse"),
    "west": ("länsi", "läntinen", "länsise", "länte"),
    "south": ("etelä", "eteläinen"),
    "north": ("pohjoi", "pohjois"),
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


def _f(s: str) -> float:
    return float(s.replace(",", ".").replace("−", "-").replace("–", "-"))


def _to_mm(v: float, unit: str | None, default_unit: str) -> float:
    u = unit or default_unit
    return v * {"mm": 1, "cm": 10, "m": 1000}[u]


def _round100(v: float) -> float:
    return float(int(round(v / 100.0)) * 100)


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


class Simulator:
    def __init__(self, executor: Any, context: dict | None, cfg: AISettings):
        self.executor = executor
        self.ctx = context or {}
        self.cfg = cfg
        self.tools = tool_index(executor.list_tools() or [])
        self.walls = [dict(w) for w in self.ctx.get("walls") or []]
        annotate_orientations(self.walls)

    # ------------------------------------------------------------ apurit
    def has(self, tool: str, *args: str) -> bool:
        t = self.tools.get(tool)
        if not t:
            return False
        props = schema_props(t.get("input_schema"))
        return all(a in props for a in args)

    def prop(self, tool: str, arg: str) -> dict:
        return schema_props((self.tools.get(tool) or {}).get("input_schema")).get(arg) or {}

    def fit_args(self, tool: str, args: dict) -> dict:
        """Pudottaa valinnaiset argumentit, joita skeema ei tunne (rekisteri kehittyy rinnakkain)."""
        props = schema_props((self.tools.get(tool) or {}).get("input_schema"))
        if not props:
            return args
        req = set((self.tools[tool].get("input_schema") or {}).get("required") or [])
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

    def wall_by_orientation(self, orient: str) -> dict | None:
        cands = [w for w in self.walls if w.get("orientation") == orient and w.get("kind", "exterior") == "exterior"]
        if not cands:
            return None
        return max(cands, key=lambda w: (wall_length(w), str(w.get("id"))))

    # ------------------------------------------------------------ tulkinta
    def plan(self, text: str) -> Plan:
        t = text.lower().replace("×", "x").replace(" ", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            return Plan(reply=HELP)
        if re.search(r"lähetä\w* tilau|tilaa (?:hirre|materiaal|paketti)|vapauta\w* tuotantoon|tuotantoon vapaut", t):
            return Plan(reply=ORDER_REPLY)
        if re.search(r"kestä|kantavuu|lumikuorm|tuulikuorm|rakennelask|rakenteellis|turvallinen|eurokoodi|jäykist", t):
            return Plan(reply=STRUCTURAL_REPLY)
        if re.search(r"\b(suunnittele|luo|tee|aloita)\b", t) and (PAIR_RE.search(t) or AREA_RE.search(t)) \
                and re.search(r"mökki|talo|sauna|rakennu|huvila|vierasmaja|aitta|autotalli|varasto|toimisto|majoitus|\bm²|\bm2", t) \
                and not re.search(r"\b(ikkun|ovi\b|oven\b)", t):
            return self.plan_create(t)
        if corner_type_in(t) or (re.search(r"\bnurk", t) and OVERHANG_RE.search(t)):
            return self.plan_corner(t)
        if re.search(r"kalte|katon kulma|kattokulm", t) or (re.search(r"\bkat(to|on)\b", t) and ANGLE_RE.search(t)):
            return self.plan_roof(t)
        if re.search(r"\b(siirrä|siirra|liikuta)\b", t):
            return self.plan_move(t)
        if re.search(r"\b(lisää|lisaa|tee|uusi|laita)\b", t) and re.search(r"ikkun|\bov(i|en)\b|ulko-ov", t):
            return self.plan_add_opening(t)
        if re.search(r"profiil", t):
            return self.plan_profile(t)
        if re.search(r"optimoi|katkaisu", t):
            return self.simple("optimize_raw_material", "katkaisun optimointi")
        if re.search(r"materiaal|hirsilist|hirsimäär|kuutio", t):
            return self.simple("calculate_materials", "materiaalilaskenta")
        if re.search(r"maksa|hinta|hinnan|kustann|budjet|paljonko", t):
            return self.simple("calculate_costs", "kustannuslaskenta")
        if re.search(r"tarjous", t):
            return self.simple("generate_quotation", "tarjousluonnos")
        if re.search(r"tarkista|validoi|tarkasta|onko .*kunnossa", t):
            return self.simple("validate_design", "suunnitelman tarkistus")
        return Plan(reply=HELP)

    def simple(self, tool: str, label: str) -> Plan:
        return Plan(steps=[Step(tool, {}, label)])

    def plan_create(self, t: str) -> Plan:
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
        if dims is None and building_area:
            # Suorakaide 3:4, ulkomitat 100 mm tarkkuudella (dokumentoitu oletus).
            w = _round100(math.sqrt(building_area * 1e6 * 0.75))
            d = _round100(building_area * 1e6 / w)
            dims = (w, d)
            p.notes.append(f"Pinta-alasta {building_area:g} m² johdettiin suorakaide {w:.0f} × {d:.0f} mm "
                           f"(ulkomitat, sivusuhde noin 3:4, {w * d / 1e6:.1f} m²). Voit muuttaa mittoja.")
        if dims is None:
            return Plan(reply="Kerro rakennuksen mitat (esim. 6 x 8 m) tai pinta-ala (esim. 60 m²).")
        if not (2000 <= dims[0] <= 30000 and 2000 <= dims[1] <= 30000):
            return Plan(reply=f"Mitat {dims[0]:.0f} × {dims[1]:.0f} mm vaikuttavat virheellisiltä. "
                              "Anna mitat metreinä (esim. 6 x 8 m) tai millimetreinä.")
        args: dict[str, Any] = {"width_mm": dims[0], "depth_mm": dims[1]}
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
        p.steps.append(Step("create_building", args, "rakennuksen luonti"))

        # Huoneet: vain jos rekisteri hyväksyy huoneen ilman geometriaa (simulaattori ei sijoittele huoneita).
        rooms = self.parse_rooms(t)
        if rooms:
            schema = (self.tools.get("create_room") or {}).get("input_schema") or {}
            req = set(schema.get("required") or [])
            if "create_room" in self.tools and req <= {"name", "function"} and "name" in schema_props(schema):
                for name, function in rooms:
                    a = {"name": name}
                    if "function" in schema_props(schema):
                        a["function"] = function
                    p.steps.append(Step("create_room", a, "huone"))
            else:
                p.notes.append("Huoneiden sijoittelu (" + ", ".join(n for n, _ in rooms) + ") ei onnistu "
                               "simulaattorissa; lisää huoneet pohjakuvaan käyttöliittymässä.")
        if terrace_area:
            step = self.terrace_step(terrace_area, dims)
            if isinstance(step, Step):
                p.steps.append(step)
            else:
                p.notes.append(step)
        p.stop_on_error = True
        return p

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
        return out

    def terrace_step(self, area_m2: float, dims: tuple[float, float]) -> Step | str:
        if "add_terrace" not in self.tools:
            return "Terassin lisäys ei ole vielä käytettävissä."
        W = dims[0]
        depth = _round100(area_m2 * 1e6 / W)
        if self.has("add_terrace", "width_mm", "depth_mm"):
            args: dict[str, Any] = {}
            if self.has("add_terrace", "x_mm", "y_mm"):
                # Rakennuksen ulkopinnat ovat create_buildingin jälkeen välillä x 0..W, y 0..D.
                args.update(x_mm=0.0, y_mm=-depth)
            args.update(width_mm=W, depth_mm=depth)
            side = self.prop("add_terrace", "side")
            if side and "x_mm" not in args:
                enum = side.get("enum") or []
                pick = next((e for e in enum if str(e).lower() in ("south", "etelä", "s")), None)
                args["side"] = pick if pick is not None else ("south" if not enum else enum[0])
            note = f"terassi {W:.0f} × {depth:.0f} mm eteläsivulle"
            return Step("add_terrace", args, note)
        if self.has("add_terrace", "polygon"):
            item = (self.prop("add_terrace", "polygon").get("items") or {})
            pts = [(0.0, -depth), (W, -depth), (W, 0.0), (0.0, 0.0)]
            if item.get("type") == "array":
                poly: list[Any] = [[x, y] for x, y in pts]
            else:
                poly = [{"x": x, "y": y} for x, y in pts]
            return Step("add_terrace", {"polygon": poly},
                        f"terassi {W:.0f} × {depth:.0f} mm eteläsivulle ({W * depth / 1e6:.1f} m²)")
        return "Terassityökalun argumentit eivät vastaa simulaattorin tuntemia (width_mm/depth_mm tai polygon)."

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

    def plan_roof(self, t: str) -> Plan:
        m = ANGLE_RE.search(t) or re.search(r"kalte\w*\D{0,25}?" + NUM, t)
        if not m:
            return Plan(reply="Kerro katon kaltevuus asteina, esim. \"muuta katon kaltevuudeksi 25 astetta\".")
        return Plan(steps=[Step("set_roof_pitch", {"pitch_deg": _f(m.group(1))}, "katon kaltevuus")])

    def orientation_in(self, t: str) -> str | None:
        for orient, words in ORIENT_WORDS.items():
            if any(w in t for w in words):
                return orient
        return None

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
        if plan.reply:
            return f"{PREFIX}\n\n{plan.reply}", [], []
        lines: list[str] = []
        calls: list[dict] = []
        pending: list[dict] = []
        for step in plan.steps:
            res = self.execute(step)
            summary = summarize_result(res)
            calls.append({"name": step.name, "args": step.args, "ok": res["ok"], "result_summary": summary})
            if res["ok"]:
                lines.append(f"- {step.note or step.name}: {summary}")
                lines += self.issue_lines(res)
            elif is_locked(res):
                pending.append({"name": step.name, "args": step.args, "reason": res["error"].get("message", "")})
                lines.append(f"- {step.note or step.name}: muutos koskee lukittua ominaisuutta "
                             f"({res['error'].get('message', '')}). En muuta sitä ilman hyväksyntääsi. "
                             "Hyväksytkö muutoksen? Voit hyväksyä sen käyttöliittymän hyväksyntäpainikkeella.")
                if plan.stop_on_error:
                    break
            else:
                code = (res.get("error") or {}).get("code")
                if code in ("UNKNOWN_TOOL", "UNSUPPORTED_ARGS"):
                    lines.append(f"- {step.note or step.name}: {res['error']['message']}")
                else:
                    lines.append(f"- {step.note or step.name} epäonnistui: {summary}")
                if plan.stop_on_error:
                    break
        body = "\n".join(lines)
        if plan.notes:
            body += "\n\n" + "\n".join(plan.notes)
        return f"{PREFIX}\n\n{body}".strip(), calls, pending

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
            return error_result("UNSUPPORTED_ARGS",
                                f"Tätä en osaa vielä tehdä: työkalu {step.name} ei hyväksy annettuja tietoja "
                                f"({'; '.join(errs)}).")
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

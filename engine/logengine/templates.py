"""Pohjamallit (muokattavat lähtöpohjat): saunat, piharakennukset, mökit, autotalli, varasto ja työhuonemaja.

Malli rakennetaan AINOASTAAN olemassa olevilla validoiduilla työkaluilla (create_building, set_roof_type,
set_roof_structure, add_interior_wall, create_room, add_door, add_window, add_terrace, add_fixture) deterministisesti: sama malli, samat
parametrit ja sama kirjasto → sama speksi. Tulos on tavallinen luonnosspeksi, jota muokataan normaalein työkaluin.

Kalusteet: kiuas, savupiippu ja laude valitaan VAIN ladatusta komponenttikirjastosta (manufacturers/components/)
deterministisellä säännöllä (kirjaston järjestys, ks. `select_heater`). Jos sopivaa tuotetta ei ole, kalustetta ei
lisätä (kiuas, savupiippu) tai laude jää parametriseksi; tästä kerrotaan yhteenvedossa. Moottori ei keksi tuotteita.

Rajoitus: moottori tukee vain akselinsuuntaisia seiniä, joten 6-/8-kulmaista grillikotaa ei ole mallina
(UNSUPPORTED_TEMPLATES). Ks. docs/GEOMETRY_ENGINE.md "Pohjamallit".

Julkinen rajapinta: `TEMPLATES`, `UNSUPPORTED_TEMPLATES`, `list_templates`, `instantiate`, `TemplateError`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

from .components import components_of
from .fittings import DEFAULT_RULES
from .model import BuildingSpec, ChimneyProduct, Library, SaunaHeaterProduct, StructuralSection, Wall
from .structure import structural_of

M = 5.0   # mm, kalusteiden etäisyys huoneen pinnasta (lauteen huonetoleranssi on 10 mm)


class TemplateError(ValueError):
    """Virheellinen pohjamalli tai parametri (ops muuntaa VALIDATION_ERRORiksi)."""

    def __init__(self, message: str, loc: Optional[str] = None):
        super().__init__(message)
        self.loc = loc


@dataclass(frozen=True)
class TemplateParam:
    name: str
    label: str                               # suomeksi
    kind: Literal["number", "choice", "profile"] = "number"
    default: Any = None
    min: Optional[float] = None
    max: Optional[float] = None
    choices: tuple[str, ...] = ()
    unit: str = "mm"
    step: Optional[float] = None             # moduulijako: arvo = min + k · step (esim. 2 400 mm)

    def describe(self) -> dict:
        d: dict[str, Any] = {"name": self.name, "label": self.label, "kind": self.kind, "default": self.default}
        if self.kind == "number":
            d.update(min=self.min, max=self.max, unit=self.unit)
            if self.step is not None:
                d["step"] = self.step
        elif self.kind == "choice":
            d["choices"] = list(self.choices)
        else:
            d["choices"] = "library_profiles"
        return d


@dataclass(frozen=True)
class SizeVariant:
    """Kokovariantti (2026-12-13, vertailumallisto). Leveys ja syvyys ovat JOHDETTUJA luonnosmittoja (status
    preliminary): syvyys = lähteen runkosyvyys tai oletettu syvyys, leveys = vertailumallin pinta-ala / syvyys
    pyöristettynä 100 mm:iin. Vertailumallin ala on valmistajan ilmoittama (ei tiedetä, onko se ulko- vai
    lattiapinta-ala, OPEN_QUESTIONS OQ-TPL-001)."""
    id: str
    width_mm: float
    depth_mm: float
    reference_model: str
    reference_area_m2: float
    depth_source: str                      # "lähde: …" tai "oletus: …"

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "width_mm": self.width_mm, "depth_mm": self.depth_mm,
                "area_m2": round(self.width_mm * self.depth_mm / 1e6, 1), "reference_model": self.reference_model,
                "reference_area_m2": self.reference_area_m2, "depth_source": self.depth_source,
                "status": "preliminary"}


def _variants(model: str, depth_source: str, rows: list[tuple[str, float, float]]) -> tuple[SizeVariant, ...]:
    """(koko, vertailuala m², syvyys mm) → kokovariantit; leveys = ala / syvyys pyöristettynä 100 mm:iin."""
    out = []
    for sid, area, depth in rows:
        width = math.floor(area * 1e6 / depth / 100.0 + 0.5) * 100.0
        out.append(SizeVariant(sid, width, depth, f"{model} {sid}", area, depth_source))
    return tuple(out)


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    description: str
    category: Literal["sauna", "outbuilding", "cottage", "garage", "storage", "office"]
    params: tuple[TemplateParam, ...]
    rooms: tuple[str, ...]
    build: Callable[[dict, "Builder"], None] = field(repr=False, compare=False)
    shape: Literal["rectangle", "L"] = "rectangle"
    features: tuple[str, ...] = ()
    # schema 1.4: kattorakenteen LUONNOSoletus (set_roof_structure). Orret vain harja-/pulpettikatolle; tasakatolla
    # orsioletus vaihtuu parsiin (vasat). Oletus ei ole mitoitus (vaatii rakennesuunnittelijan mitoituksen).
    roof_structure: Literal["trusses", "rafters", "purlins"] = "rafters"
    # Vertailumalli (julkinen lähde) ja kokovariantit; omat parametriset mallit, ei valmistajan piirustuksia tai hintoja.
    reference: str = ""
    variants: tuple[SizeVariant, ...] = ()

    def variant(self, sid: Any) -> Optional[SizeVariant]:
        return next((v for v in self.variants if v.id == sid), None)

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.params}

    def preview(self) -> dict[str, Any]:
        p = self.defaults()
        W, D = float(p["width_mm"]), float(p["depth_mm"])
        if self.shape == "L":
            area = (W * float(p["main_depth_mm"]) + float(p["wing_width_mm"]) * (D - float(p["main_depth_mm"]))) / 1e6
        else:
            area = W * D / 1e6
        out = {"area_m2": round(area, 1), "area_basis": "ulkomitat (oletusmitoilla)", "rooms": list(self.rooms),
               "width_mm": W, "depth_mm": D, "shape": self.shape, "features": list(self.features)}
        if p.get("terrace_depth_mm"):
            out["terrace_m2"] = round(W * float(p["terrace_depth_mm"]) / 1e6, 1)
        return out


# ------------------------------------------------------------------ yhteiset parametrit

def _num(name: str, label: str, default: float, lo: float, hi: float, unit: str = "mm",
         step: Optional[float] = None) -> TemplateParam:
    return TemplateParam(name, label, "number", default, lo, hi, unit=unit, step=step)


MODULE_MM = 2400.0   # moduulijako (Vieskan Elementin hallien tapaan 2,4 m); vain pohjamallien mittaparametreille


def _mod(name: str, label: str, default: float, lo: float, hi: float) -> TemplateParam:
    """Moduulimitta: min, max ja oletus ovat moduulin monikertoja; arvo = min + k · 2 400 mm."""
    return _num(name, f"{label}, moduuli 2 400 mm", default, lo, hi, step=MODULE_MM)


P_PROFILE = TemplateParam("profile_id", "Ulkoseinän hirsiprofiili (kirjaston id)", "profile", "vaara-stabil-202x260")
P_PROFILE_SMALL = TemplateParam("profile_id", "Ulkoseinän hirsiprofiili (kirjaston id)", "profile",
                                "vaara-stabil-134x210")
P_HEATER = TemplateParam("heater_type", "Kiukaan tyyppi", "choice", "wood", choices=("wood", "electric"))


def P_ROOF(default: str = "gable", choices: tuple[str, ...] = ("gable", "shed", "flat")) -> TemplateParam:
    return TemplateParam("roof_type", "Kattotyyppi (gable = harja, shed = pulpetti, flat = tasakatto)", "choice",
                         default, choices=choices)


def P_PITCH(default: float = 30, lo: float = 10, hi: float = 45) -> TemplateParam:
    return _num("roof_pitch_deg", "Kattokaltevuus", default, lo, hi, unit="deg")


# schema 1.6: terassin katos (lisätään automaattisesti malleihin, joissa on terassiparametri) ja parvi
P_TERRACE_ROOF = TemplateParam("terrace_roof", "Terassin katos", "choice", "none",
                               choices=("none", "extension", "shed", "gable"))
P_LOFT = TemplateParam("loft", "Parvi", "choice", "yes", choices=("yes", "no"))
P_KNEE = TemplateParam("knee_wall_mm", "Polviseinä (ulkoseinien korotus parven kohdalla)", "number", 0, 0, 1200,
                       step=100)


def P_HEIGHT(default: float = 2600, lo: float = 2200, hi: float = 3200) -> TemplateParam:
    return _num("target_wall_height_mm", "Tavoiteseinäkorkeus", default, lo, hi)


def P_TERRACE(default: float, lo: float = 0, hi: float = 3500) -> TemplateParam:
    return _num("terrace_depth_mm", "Terassin/kuistin syvyys etusivulla (0 = ei terassia)", default, lo, hi)


# ------------------------------------------------------------------ rakentaja

class Builder:
    """Ajaa työkaluja (ops.apply_tool) peräkkäin ja tarjoaa geometria-apurit. `run` asetetaan ops-moduulissa."""

    def __init__(self, spec: BuildingSpec, lib: Library, run: Callable[[BuildingSpec, str, dict], BuildingSpec]):
        self.spec = spec
        self.lib = lib
        self._run = run
        self.notes: list[str] = []
        self.steps: list[str] = []
        self.heater_explicit = False   # käyttäjä antoi heater_type-parametrin (BUG-029)
        self.t = 0.0      # ulkoseinän paksuus
        self.ti = 0.0     # väliseinän paksuus

    def tool(self, name: str, args: dict) -> None:
        self.spec = self._run(self.spec, name, args)
        self.steps.append(name)

    def profile_width(self, pid: str) -> float:
        for p in self.lib.profiles:
            if p.id == pid:
                return float(p.width_mm)
        raise TemplateError(f"Hirsiprofiilia '{pid}' ei löydy kirjastosta {self.lib.manufacturer} "
                            f"{self.lib.version}.", "profile_id")

    # --- seinät ja aukot

    def wall(self, axis: str, coord: float, at: float) -> Wall:
        """Kerroksen F0 seinä, jonka keskilinja on akselin `axis` suuntainen kohdassa `coord` ja kattaa kohdan `at`."""
        for w in self.spec.floors[0].walls:
            if axis == "x" and abs(w.start.y - w.end.y) < 1 and abs(w.start.y - coord) < 1 \
                    and min(w.start.x, w.end.x) - 1 <= at <= max(w.start.x, w.end.x) + 1:
                return w
            if axis == "y" and abs(w.start.x - w.end.x) < 1 and abs(w.start.x - coord) < 1 \
                    and min(w.start.y, w.end.y) - 1 <= at <= max(w.start.y, w.end.y) + 1:
                return w
        raise TemplateError(f"Pohjamallin seinää ei löytynyt ({axis}={coord:.0f}, kohta {at:.0f}).")  # pragma: no cover

    @staticmethod
    def offset(w: Wall, center: float, width: float) -> float:
        if abs(w.start.y - w.end.y) < 1:     # x-suuntainen
            s = center - w.start.x if w.end.x > w.start.x else w.start.x - center
        else:
            s = center - w.start.y if w.end.y > w.start.y else w.start.y - center
        return round(s - width / 2, 1)

    def door(self, oid: str, axis: str, coord: float, center: float, width: float, height: float) -> None:
        w = self.wall(axis, coord, center)
        self.tool("add_door", {"id": oid, "wall_id": w.id, "offset_mm": self.offset(w, center, width),
                               "width_mm": width, "height_mm": height})

    def window(self, oid: str, axis: str, coord: float, center: float, width: float, height: float,
               sill: float) -> None:
        w = self.wall(axis, coord, center)
        self.tool("add_window", {"id": oid, "wall_id": w.id, "offset_mm": self.offset(w, center, width),
                                 "width_mm": width, "height_mm": height, "sill_mm": sill})

    def interior_wall(self, wid: str, x0: float, y0: float, x1: float, y1: float) -> None:
        self.tool("add_interior_wall", {"id": wid, "start": {"x": round(x0, 1), "y": round(y0, 1)},
                                        "end": {"x": round(x1, 1), "y": round(y1, 1)}})

    def room(self, rid: str, name: str, function: str, pts: list[tuple[float, float]]) -> None:
        self.tool("create_room", {"id": rid, "name": name, "function": function,
                                  "polygon": [{"x": round(x, 1), "y": round(y, 1)} for x, y in pts]})

    def rect_room(self, rid: str, name: str, function: str, x0: float, y0: float, x1: float, y1: float) -> None:
        self.room(rid, name, function, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

    def ceiling(self) -> float:
        """Sisäkorkeuden oletus kuten kiukaan tarkistuksessa: kerroksen seinien matalin yläpinta (simuloitu)."""
        from .validate import prepare
        prep = prepare(self.spec, self.lib)
        tops = [fp.layouts[g.id].top_z for fp in prep.floors[:1] for g in fp.geoms]
        return min(tops) if tops else float(self.spec.target_wall_height_mm)


# ------------------------------------------------------------------ kalusteiden valinta (vain kirjastosta)

def _heater_dims(h: SaunaHeaterProduct) -> Optional[tuple[float, float, float]]:
    if (h.width_mm or 0) > 0 and (h.depth_mm or 0) > 0:
        w, d = float(h.width_mm), float(h.depth_mm)
    elif (h.outer_diameter_mm or 0) > 0:
        w = d = float(h.outer_diameter_mm)
    else:
        return None
    if not (h.height_mm or 0) > 0:
        return None
    return w, d, float(h.height_mm)


def _chimney_ok(c: ChimneyProduct) -> bool:
    has_dims = ((c.outer_w_mm or 0) > 0 and (c.outer_d_mm or 0) > 0) or (c.outer_diameter_mm or 0) > 0
    return has_dims and c.clearance_combustible_mm is not None and (c.type or "").lower() == "steel"


def select_chimney(lib: Library, heater: SaunaHeaterProduct) -> tuple[Optional[ChimneyProduct], int]:
    """Kiukaan päälle asennettava teräspiippu: (tuote, sopivuusluokka). 0 = hormin halkaisija sama kuin kiukaan
    savuliitäntä, 1 = kiukaan liitännän halkaisija ei tiedossa, 2 = ei samaa halkaisijaa. Kirjaston järjestys."""
    cands = [c for c in components_of(lib).chimneys if _chimney_ok(c)]
    if not cands:
        return None, 3
    if heater.flue_diameter_mm:
        same = [c for c in cands if c.flue_diameter_mm and abs(c.flue_diameter_mm - heater.flue_diameter_mm) <= 1.0]
        if same:
            return same[0], 0
        return cands[0], 2
    return cands[0], 1


def select_heater(lib: Library, kind: str, eff_volume_m3: float, room_w: float, room_d: float,
                  bench_depth: float) -> Optional[tuple[SaunaHeaterProduct, Optional[ChimneyProduct]]]:
    """Deterministinen kiuasvalinta komponenttikirjastosta. Ehdot: tyyppi (wood/electric), mitat ja kaikki
    suojaetäisyydet tiedossa, mitoitustilavuus tuotteen room_min_m3…room_max_m3 -alueella ja kiuas mahtuu
    nurkkaan suojaetäisyyksineen (sivuilla lauteeseen ja seinään, edessä vastakkaiseen seinään). Puukiukaalle
    valitaan myös savupiippu (select_chimney); ensisijaisesti kiuas, jolle löytyy saman halkaisijan hormi.
    Tasatilanteessa kirjaston järjestys. room_w = huoneen leveys lauteen suuntaan nähden kohtisuoraan (x),
    room_d = syvyys (y)."""
    best: Optional[tuple[tuple, SaunaHeaterProduct, Optional[ChimneyProduct]]] = None
    for i, h in enumerate(components_of(lib).sauna_heaters):
        if (h.type or "").lower() != kind:
            continue
        dims = _heater_dims(h)
        cl = (h.clearance_side_mm, h.clearance_front_mm, h.clearance_back_mm, h.clearance_ceiling_mm)
        if dims is None or any(v is None for v in cl) or h.room_min_m3 is None or h.room_max_m3 is None:
            continue
        if not (h.room_min_m3 <= eff_volume_m3 <= h.room_max_m3):
            continue
        w, d, _ = dims
        side, front, back, _ = (float(v) for v in cl)
        if 2 * M + 2 * side + w + bench_depth > room_w or M + back + d + front > room_d:
            continue
        chim, rank = (None, 0)
        if kind == "wood":
            chim, rank = select_chimney(lib, h)
            if chim is None:
                continue
        key = (rank, i)
        if best is None or key < best[0]:
            best = (key, h, chim)
    return None if best is None else (best[1], best[2])


def furnish_sauna(b: Builder, room_id: str, rect: tuple[float, float, float, float], *, heater_back: str,
                  bench_wall: str, heater_type: str, glass_m2: float) -> None:
    """Kiuas nurkkaan (takapuoli seinää `heater_back` ∈ {s, n} vasten, sivu lauteen vastakkaista seinää vasten),
    laude seinälle `bench_wall` ∈ {e, w} koko seinän pituudelta, puukiukaalle savupiippu kiukaan päälle."""
    rx0, ry0, rx1, ry1 = rect
    lib = b.lib
    bench_ref = "generic-straight" if any(x.id == "generic-straight" for x in components_of(lib).sauna_benches) \
        else None
    tiers, depth, lower = DEFAULT_RULES.bench_tiers, DEFAULT_RULES.bench_top_depth_mm, DEFAULT_RULES.bench_lower_depth_mm
    if bench_ref:
        it = next(x for x in components_of(lib).sauna_benches if x.id == bench_ref)
        tiers = int(it.tiers or tiers)
        depth = float(it.depth_mm or depth)
    dt = depth + (tiers - 1) * lower
    length = round(ry1 - ry0 - 2 * M, 1)
    bx = rx1 - dt / 2 - M if bench_wall == "e" else rx0 + dt / 2 + M
    bargs: dict[str, Any] = {"id": "FX3", "kind": "sauna_bench", "room_id": room_id, "x_mm": round(bx, 1),
                             "y_mm": round((ry0 + ry1) / 2, 1), "rotation_deg": 270 if bench_wall == "e" else 90,
                             "params": {"length_mm": length}}
    if bench_ref:
        bargs["product_ref"] = bench_ref
    else:
        b.notes.append("laude parametrinen (kirjastossa ei laudemallia generic-straight)")
    ceil = b.ceiling()
    gross = (rx1 - rx0) * (ry1 - ry0) / 1e6 * ceil / 1000.0
    eff = gross * DEFAULT_RULES.log_wall_volume_factor + glass_m2 * DEFAULT_RULES.glass_m3_per_m2
    sel = select_heater(lib, heater_type, eff, rx1 - rx0, ry1 - ry0, dt)
    if sel is None and heater_type == "electric":
        if b.heater_explicit:
            # BUG-029: käyttäjän nimenomaista sähkökiukaan valintaa ei vaihdeta hiljaa puukiuaksi
            raise TemplateError(
                f"Komponenttikirjastossa ei ole sähkökiuasta, joka sopii mitoitustilavuuteen {eff:.1f} m³ ja mahtuu "
                "suojaetäisyyksineen löylyhuoneeseen (kirjaston sähkökiukaiden tilavuusalueet ja suojaetäisyydet "
                "eivät kata tätä kokoa tai tiedot puuttuvat). Pienennä löylyhuonetta (sauna_width_mm/sauna_depth_mm), "
                "valitse heater_type=wood tai jätä heater_type antamatta (oletus wood).", "heater_type")
        b.notes.append("sähkökiuasta ei löytynyt kirjastosta tälle tilavuudelle; kokeillaan puukiuasta")
        heater_type = "wood"
        sel = select_heater(lib, heater_type, eff, rx1 - rx0, ry1 - ry0, dt)
    if sel is None:
        b.notes.append(f"kiuasta ei lisätty: komponenttikirjastossa ei ole {heater_type}-kiuasta, joka sopii "
                       f"mitoitustilavuuteen {eff:.1f} m³ ja mahtuu suojaetäisyyksineen")
    else:
        h, chim = sel
        w, d, _ = _heater_dims(h)  # type: ignore[misc]
        side, back = float(h.clearance_side_mm), float(h.clearance_back_mm)
        hx = rx0 + M + side + w / 2 if bench_wall == "e" else rx1 - M - side - w / 2
        hy = ry0 + M + back + d / 2 if heater_back == "s" else ry1 - M - back - d / 2
        hx, hy = round(hx, 1), round(hy, 1)
        b.tool("add_fixture", {"id": "FX1", "kind": "sauna_heater", "product_ref": h.id, "room_id": room_id,
                               "x_mm": hx, "y_mm": hy, "rotation_deg": 180 if heater_back == "s" else 0})
        b.notes.append(f"kiuas {h.id} (mitoitustilavuus {eff:.1f} m³)")
        if chim is not None:
            b.tool("add_fixture", {"id": "FX2", "kind": "chimney", "product_ref": chim.id, "room_id": room_id,
                                   "x_mm": hx, "y_mm": hy})
            b.notes.append(f"savupiippu {chim.id} kiukaan päällä")
    b.tool("add_fixture", bargs)


# ------------------------------------------------------------------ yhteiset vaiheet

def _create(b: Builder, p: dict, *, ridge: str, shape: Optional[dict] = None) -> None:
    pid = str(p["profile_id"])
    b.t = b.profile_width(pid)
    b.ti = b.profile_width("vaara-stabil-110x210") if any(x.id == "vaara-stabil-110x210" for x in b.lib.profiles) \
        else b.t
    args: dict[str, Any] = {"width_mm": p["width_mm"], "depth_mm": p["depth_mm"], "exterior_profile_id": pid,
                            "target_wall_height_mm": p["target_wall_height_mm"],
                            "roof_pitch_deg": p["roof_pitch_deg"]}
    if shape:
        args.update(shape)
    else:
        args["ridge_axis"] = ridge
    if p.get("_name"):
        args["name"] = p["_name"]
    b.tool("create_building", args)
    rt = p.get("roof_type", "gable")
    if rt != "gable":
        ra: dict[str, Any] = {"type": rt}
        if rt == "shed":
            ra.update(ridge_axis="x", shed_high_side="min")   # korkea räystäs etelään (etusivu)
        b.tool("set_roof_type", ra)
    system = p.get("_roof_structure")
    if system:
        if system == "purlins" and rt == "flat":
            system = "rafters"
        b.tool("set_roof_structure", {"system": system})


def _front_terrace(b: Builder, p: dict) -> None:
    td = float(p.get("terrace_depth_mm") or 0)
    if td > 0:
        b.tool("add_terrace", {"id": "T1", "x_mm": 0, "y_mm": -td, "width_mm": p["width_mm"], "depth_mm": td})


def _box(b: Builder, p: dict) -> tuple[float, float, float, float, float, float, float, float]:
    """(X0, Y0, X1, Y1, x0, y0, x1, y1): sisäpinnat ja ulkoseinien keskilinjat."""
    W, D, t = float(p["width_mm"]), float(p["depth_mm"]), b.t
    return t, t, W - t, D - t, t / 2, t / 2, W - t / 2, D - t / 2


def _require(cond: bool, msg: str, loc: str) -> None:
    if not cond:
        raise TemplateError(msg, loc)


# ------------------------------------------------------------------ mallit

def _two_room_sauna(p: dict, b: Builder) -> None:
    """Pukuhuone (länsi) + löylyhuone (itä); ovi etelään pukuhuoneeseen, saunan ovi väliseinässä pohjoispäässä."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    sw = float(p["sauna_width_mm"])
    xs = X1 - sw - b.ti / 2
    puku = xs - b.ti / 2 - X0
    _require(puku >= 1400, f"Pukuhuoneen sisäleveys olisi {puku:.0f} mm (vähintään 1 400 mm): kasvata leveyttä "
                           "(width_mm) tai pienennä löylyhuonetta (sauna_width_mm).", "sauna_width_mm")
    _require(Y1 - Y0 >= 1900, "Löylyhuoneen sisäsyvyys alle 1 900 mm: kasvata syvyyttä (depth_mm).", "depth_mm")
    b.interior_wall("W5", xs, y0, xs, y1)
    b.rect_room("R1", "Pukuhuone", "pukuhuone", X0, Y0, xs - b.ti / 2, Y1)
    b.rect_room("R2", "Löylyhuone", "sauna", xs + b.ti / 2, Y0, X1, Y1)
    b.door("D1", "x", y0, (X0 + xs - b.ti / 2) / 2, 800, 1900)
    b.door("D2", "y", xs, Y1 - 300 - 350, 700, 1900)
    win_w, win_h = 800.0, 500.0
    b.window("O1", "y", x1, (Y0 + Y1) / 2, win_w, win_h, 1500)
    b.window("O2", "y", x0, (Y0 + Y1) / 2, 600, 600, 1200)
    _front_terrace(b, p)
    furnish_sauna(b, "R2", (xs + b.ti / 2, Y0, X1, Y1), heater_back="s", bench_wall="e",
                  heater_type=str(p["heater_type"]), glass_m2=win_w * win_h / 1e6)


def _sauna_cottage(p: dict, b: Builder) -> None:
    """Tupa (länsi) + märkätilat (itä): pesuhuone etelässä, löylyhuone pohjoisessa."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ww, sd = float(p["wet_width_mm"]), float(p["sauna_depth_mm"])
    xs = X1 - ww - b.ti / 2
    ys = Y1 - sd - b.ti / 2
    tupa = xs - b.ti / 2 - X0
    pesu = ys - b.ti / 2 - Y0
    _require(tupa >= 3000, f"Tuvan sisäleveys olisi {tupa:.0f} mm (vähintään 3 000 mm): kasvata leveyttä tai "
                           "kavenna märkätiloja (wet_width_mm).", "wet_width_mm")
    _require(pesu >= 1400, f"Pesuhuoneen sisäsyvyys olisi {pesu:.0f} mm (vähintään 1 400 mm): kasvata syvyyttä tai "
                           "pienennä löylyhuonetta (sauna_depth_mm).", "sauna_depth_mm")
    b.interior_wall("W5", xs, y0, xs, y1)
    b.interior_wall("W6", xs, ys, x1, ys)
    b.rect_room("R1", "Tupa", "oleskelu", X0, Y0, xs - b.ti / 2, Y1)
    b.rect_room("R2", "Pesuhuone", "pesuhuone", xs + b.ti / 2, Y0, X1, ys - b.ti / 2)
    b.rect_room("R3", "Löylyhuone", "sauna", xs + b.ti / 2, ys + b.ti / 2, X1, Y1)
    b.door("D1", "x", y0, X0 + 950, 900, 2000)
    b.door("D2", "y", xs, (Y0 + ys - b.ti / 2) / 2, 800, 2000)
    b.door("D3", "x", ys, (xs + b.ti / 2 + X1) / 2, 700, 1900)
    b.window("O1", "x", y0, (X0 + 1400 + xs - b.ti / 2) / 2, 1200, 1200, 900)
    b.window("O2", "y", x0, (Y0 + Y1) / 2, 1200, 1200, 900)
    b.window("O3", "x", y1, (X0 + xs - b.ti / 2) / 2, 900, 900, 1200)
    b.window("O4", "y", x1, (Y0 + ys - b.ti / 2) / 2, 600, 600, 1400)
    b.window("O5", "y", x1, (ys + b.ti / 2 + Y1) / 2, 800, 500, 1500)
    _front_terrace(b, p)
    furnish_sauna(b, "R3", (xs + b.ti / 2, ys + b.ti / 2, X1, Y1), heater_back="n", bench_wall="e",
                  heater_type=str(p["heater_type"]), glass_m2=0.8 * 0.5)


def _sauna_l(p: dict, b: Builder) -> None:
    """L-runko: päärunko (x-suunta) + siipi länsipäässä pohjoiseen; terassi sisänurkassa."""
    W, D = float(p["width_mm"]), float(p["depth_mm"])
    md, wwid = float(p["main_depth_mm"]), float(p["wing_width_mm"])
    _require(md <= D - 2000, "Päärungon syvyys (main_depth_mm) on oltava vähintään 2 000 mm kokonaissyvyyttä "
                             "pienempi.", "main_depth_mm")
    _require(wwid <= md, "Siiven leveys (wing_width_mm) ei saa ylittää päärungon syvyyttä (harjakatto).",
             "wing_width_mm")
    _create(b, p, ridge="x", shape={"shape": "L", "main_depth_mm": md, "wing_width_mm": wwid,
                                    "wing_position": "left", "wing_direction": "north"})
    t, ti = b.t, b.ti
    X0, Y0, X1 = t, t, W - t
    x0, y0, x1 = t / 2, t / 2, W - t / 2
    ym = md - t / 2           # päärungon pohjoisseinän keskilinja
    Ym = md - t               # päärungon sisäpinta pohjoisessa
    xw = wwid - t / 2         # siiven itäseinän keskilinja
    sw, pw = float(p["sauna_width_mm"]), float(p["wash_width_mm"])
    xs2 = X1 - sw - ti / 2
    xs1 = xs2 - ti - pw
    _require(xs1 - ti / 2 >= wwid + 300, "Oleskelutila jäisi liian pieneksi: kasvata leveyttä (width_mm) tai "
                                         "pienennä löyly- tai pesuhuonetta.", "width_mm")
    _require(Ym - Y0 >= 1900, "Päärungon sisäsyvyys alle 1 900 mm.", "main_depth_mm")
    b.interior_wall("W7", xs1, y0, xs1, ym)
    b.interior_wall("W8", xs2, y0, xs2, ym)
    b.room("R1", "Oleskelu ja pukuhuone", "oleskelu",
           [(X0, Y0), (xs1 - ti / 2, Y0), (xs1 - ti / 2, Ym), (wwid - t, Ym), (wwid - t, D - t), (X0, D - t)])
    b.rect_room("R2", "Pesuhuone", "pesuhuone", xs1 + ti / 2, Y0, xs2 - ti / 2, Ym)
    b.rect_room("R3", "Löylyhuone", "sauna", xs2 + ti / 2, Y0, X1, Ym)
    b.door("D1", "y", xw, (md + D) / 2, 900, 2000)
    b.door("D2", "y", xs1, (Y0 + Ym) / 2, 800, 2000)
    b.door("D3", "y", xs2, Ym - 300 - 350, 700, 1900)
    b.window("O1", "y", x1, (Y0 + Ym) / 2, 800, 500, 1500)
    b.window("O2", "x", y0, (xs1 + xs2) / 2, 600, 600, 1400)
    b.window("O3", "y", x0, (Y0 + D - t) / 2, 1200, 1200, 900)
    b.window("O4", "x", D - t / 2, wwid / 2, 1200, 1200, 900)
    b.tool("add_terrace", {"id": "T1", "x_mm": wwid, "y_mm": md, "width_mm": W - wwid, "depth_mm": D - md})
    furnish_sauna(b, "R3", (xs2 + ti / 2, Y0, X1, Ym), heater_back="s", bench_wall="e",
                  heater_type=str(p["heater_type"]), glass_m2=0.8 * 0.5)


def _aitta(p: dict, b: Builder) -> None:
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    b.rect_room("R1", "Aitta", "varasto", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, float(p["width_mm"]) / 2, 800, 1800)
    b.window("O1", "y", x1, float(p["depth_mm"]) / 2, 500, 400, 1300)


def _guest_cabin(p: dict, b: Builder) -> None:
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    bw = float(p["bedroom_width_mm"])
    xs = X1 - bw - b.ti / 2
    ol = xs - b.ti / 2 - X0
    _require(ol >= 1800, f"Oleskelutilan sisäleveys olisi {ol:.0f} mm (vähintään 1 800 mm).", "bedroom_width_mm")
    b.interior_wall("W5", xs, y0, xs, y1)
    b.rect_room("R1", "Oleskelu", "oleskelu", X0, Y0, xs - b.ti / 2, Y1)
    b.rect_room("R2", "Makuuhuone", "makuuhuone", xs + b.ti / 2, Y0, X1, Y1)
    b.door("D1", "x", y0, (X0 + xs - b.ti / 2) / 2, 900, 2000)
    b.door("D2", "y", xs, Y1 - 300 - 400, 800, 2000)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1200, 1200, 900)
    b.window("O2", "y", x1, (Y0 + Y1) / 2, 1000, 1000, 1000)
    b.window("O3", "x", y0, (xs + b.ti / 2 + X1) / 2, 900, 900, 1100)
    _front_terrace(b, p)


def _woodshed(p: dict, b: Builder) -> None:
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    dw = float(p["door_width_mm"])
    _require(dw <= X1 - X0 - 600, f"Oven leveys {dw:.0f} mm ei mahdu etuseinään (sisäleveys {X1 - X0:.0f} mm, "
                                  "300 mm molemmin puolin).", "door_width_mm")
    b.rect_room("R1", "Varasto", "varasto", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, float(p["width_mm"]) / 2, dw, 2000)


def _garage(p: dict, b: Builder) -> None:
    _create(b, p, ridge="y")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    dw = float(p["door_width_mm"])
    _require(dw <= X1 - X0 - 600, f"Autotallin oven leveys {dw:.0f} mm ei mahdu päätyseinään (sisäleveys "
                                  f"{X1 - X0:.0f} mm, 300 mm molemmin puolin).", "door_width_mm")
    b.rect_room("R1", "Autotalli", "autotalli", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, float(p["width_mm"]) / 2, dw, 2100)
    b.door("D2", "y", x1, Y0 + 300 + 450 + 300, 900, 2000)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 600, 1300)


def _office(p: dict, b: Builder) -> None:
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    _require(X1 - X0 >= 2300, "Työhuoneen sisäleveys alle 2 300 mm.", "width_mm")
    b.rect_room("R1", "Työhuone", "toimisto", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, X0 + 300 + 450 + 50, 900, 2000)
    b.window("O1", "x", y0, (X0 + 1100 + X1) / 2, min(1500.0, X1 - X0 - 1100 - 700), 1200, 800)
    b.window("O2", "y", x1, (Y0 + Y1) / 2, 1200, 1200, 800)
    b.window("O3", "y", x0, (Y0 + Y1) / 2, 1200, 1200, 800)
    _front_terrace(b, p)


def _open_side_defaults(b: Builder) -> tuple[StructuralSection, StructuralSection, float]:
    """Katoksen avoimen sivun pilari- ja palkkipoikkileikkaus sekä pilariväli rakennekirjastosta
    (system_defaults.open_side, luonnosoletus). Puuttuva → TemplateError (ei keksitä)."""
    sl = structural_of(b.lib)
    d = sl.system_defaults.get("open_side") or {}
    secs = {x.id: x for x in sl.sections}
    cs, bs, sp = d.get("column_section"), d.get("beam_section"), d.get("column_spacing_mm")
    if cs not in secs or bs not in secs or not isinstance(sp, (int, float)) or sp <= 0:
        raise TemplateError("Rakennekirjastossa ei ole katoksen avoimen sivun luonnosoletuksia "
                            "(system_defaults.open_side: column_section, beam_section, column_spacing_mm).",
                            "template_id")
    return secs[cs], secs[bs], float(sp)


def _katos(p: dict, b: Builder) -> None:
    """Katos: hirsinen takaseinä (pohjoinen), avoin etusivu ja päädyt. Katto alkuperäisen suorakaiteen mukaan
    (remove_wall keep_roof_outline), etusivulla pilarit moduulijaolla ja yhtenäinen palkki (purpose open_space);
    ristikot tai parret tukeutuvat takaseinään ja palkkiin."""
    csec, bsec, sp = _open_side_defaults(b)
    W, D = float(p["width_mm"]), float(p["depth_mm"])
    _require(p.get("roof_type") != "flat" or D <= W,
             "Tasakattoisen katoksen syvyys ei saa ylittää leveyttä: tasakaton ristikot/vasat kulkevat lyhyemmän sivun "
             "suuntaan, ja niiden on tukeuduttava takaseinään ja etupalkkiin.", "depth_mm")
    _create(b, p, ridge="x")
    b.tool("set_roof_type", {"type": p.get("roof_type", "gable"), "gable_logs": False})   # avoimet päädyt
    t = b.t
    for axis, coord, at in (("x", t / 2, W / 2), ("y", W - t / 2, D / 2), ("y", t / 2, D / 2)):
        w = b.wall(axis, coord, at)
        b.tool("remove_wall", {"wall_id": w.id, "allow_exterior": True, "keep_roof_outline": True})
    back = b.wall("x", D - t / 2, W / 2)
    # takaseinä koko leveydelle (vapaat päät ulkomittaan asti, katon siiven reunaan)
    b.tool("update_wall", {"wall_id": back.id, "start": {"x": W, "y": D - t / 2}, "end": {"x": 0.0, "y": D - t / 2}})
    n = max(1, int(math.ceil(W / sp - 1e-9)))
    cw = float(csec.width_mm)
    yc = round(max(cw, float(bsec.width_mm)) / 2, 1)
    ids = []
    for k in range(n + 1):
        x = min(max(W * k / n, cw / 2), W - cw / 2)
        cid = f"C{k + 1}"
        b.tool("add_column", {"id": cid, "x_mm": round(x, 1), "y_mm": yc, "section_id": csec.id,
                              "purpose": "open_space"})
        ids.append(cid)
    b.tool("add_beam", {"id": "B1", "start": {"x": 0.0, "y": yc}, "end": {"x": W, "y": yc}, "section_id": bsec.id,
                        "support_ids": ids, "purpose": "open_space"})
    b.rect_room("R1", "Katos", "katos", 0.0, 0.0, W, D - t)
    b.notes.append(f"avoin etusivu: {len(ids)} pilaria ({csec.id}) ja palkki B1 ({bsec.id}) rakennekirjaston "
                   "luonnosoletuksilla; jäykistys ja mitoitus rakennesuunnittelijalta")


def _hall(p: dict, b: Builder) -> None:
    """Pieni konehalli / autotallihalli: hirsirunko, harja syvyyssuunnassa (päädyt edessä ja takana), leveä nosto-
    tai liukuovi etupäädyssä, sivuovi ja kaksi ikkunaa. Ovituotetta ei valita (kirjastossa ei halliovia)."""
    _create(b, p, ridge="y")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    dw, dh = float(p["door_width_mm"]), float(p["door_height_mm"])
    _require(dw <= X1 - X0 - 1200, f"Hallin oven leveys {dw:.0f} mm ei mahdu päätyseinään (sisäleveys "
                                   f"{X1 - X0:.0f} mm, 600 mm molemmin puolin).", "door_width_mm")
    _require(dh <= float(p["target_wall_height_mm"]) - 400,
             f"Hallin oven korkeus {dh:.0f} mm on liian suuri seinäkorkeudelle "
             f"{float(p['target_wall_height_mm']):.0f} mm (vähintään 400 mm oven yläpuolelle); nosta seinää "
             "(target_wall_height_mm) tai madalla ovea.", "door_height_mm")
    b.rect_room("R1", "Halli", "autotalli", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, float(p["width_mm"]) / 2, dw, dh)
    b.door("D2", "y", x1, Y0 + 300 + 450 + 300, 900, 2000)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1200, 600, 1500)
    b.window("O2", "y", x1, Y0 + (Y1 - Y0) * 2 / 3, 1200, 600, 1500)



# ------------------------------------------------------------------ vertailumalliston mukaiset mallit (2026-12-13)
# Omat parametriset mallit, jotka vastaavat kokoluokaltaan ja tilaohjelmaltaan julkisen vertailumalliston
# (Tervas, tervas.fi, haettu 2026-12-13) piharakennuksia. Ei valmistajan piirustuksia, kuvia, nimiä eikä hintoja.
# Huoneiden jako, aukkojen paikat ja sisämitat ovat omia luonnosratkaisuja.

REF_SRC = "tervas.fi, haettu 2026-12-13"
REF_BROCHURE = "Tervas piharakennusesite 11/2023 (tervas.fi)"
DOOR_H = 1900.0          # pienten piharakennusten ovikorkeus (luonnos; mahtuu 2 200 mm seinään)


def P_SIZE(variants: tuple[SizeVariant, ...], default: str) -> TemplateParam:
    return TemplateParam("size", "Kokovariantti (asettaa leveyden ja syvyyden; johdetut luonnosmitat)", "choice",
                         default, choices=tuple(v.id for v in variants))


P_OWN_ENTRANCE = TemplateParam("own_entrance", "Kylpytuvan oma sisäänkäynti ulkoa", "choice", "no",
                               choices=("no", "yes"))


def _slices(b: Builder, p: dict, specs: list[tuple[str, str, str, Optional[float], float]], first_wall: int = 5
            ) -> list[tuple[str, float, float]]:
    """Huoneet länsi→itä koko syvyydeltä: (id, nimi, käyttö, sisäleveys tai None = loput, vähimmäisleveys).
    Väliseinät W{first_wall}… Palauttaa [(id, x0, x1)] (huoneen sisäpinnat)."""
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    fixed = sum(w for *_, w, _ in specs if w is not None)
    rest = (X1 - X0) - fixed - ti * (len(specs) - 1)
    out: list[tuple[str, float, float]] = []
    x = X0
    for i, (rid, name, func, w, wmin) in enumerate(specs):
        width = rest if w is None else w
        if width < wmin - 0.5:
            raise TemplateError(f"Huoneen {name} sisäleveys olisi {width:.0f} mm (vähintään {wmin:.0f} mm): kasvata "
                                "leveyttä (width_mm) tai pienennä muita tiloja.", "width_mm")
        b.rect_room(rid, name, func, x, Y0, x + width, Y1)
        out.append((rid, x, x + width))
        if i < len(specs) - 1:
            b.interior_wall(f"W{first_wall + i}", x + width + ti / 2, y0, x + width + ti / 2, y1)
        x += width + ti
    return out


def _sauna_end(b: Builder, p: dict, rid: str, sx0: float, sx1: float, *, bench_window: bool = True) -> None:
    """Löylyhuone itäpäässä: kiuas lounaisnurkassa (etupuoli pohjoiseen), laude itäseinällä, laudeikkuna itäseinään."""
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    bw, bh = 1000.0, 400.0
    furnish_sauna(b, rid, (sx0, Y0, sx1, Y1), heater_back="s", bench_wall="e", heater_type=str(p["heater_type"]),
                  glass_m2=bw * bh / 1e6 if bench_window else 0.0)
    if bench_window:
        if any(f.kind.value == "sauna_bench" for f in b.spec.floors[0].fixtures):
            b.tool("place_window", {"id": "O9", "wall_id": b.wall("y", x1, (Y0 + Y1) / 2).id, "room_id": rid,
                                    "bench_window": True, "width_mm": bw, "height_mm": bh})
        else:   # pragma: no cover - laudetta ei ole (testikirjasto ilman laudemallia lisää silti parametrisen)
            b.window("O9", "y", x1, (Y0 + Y1) / 2, 600, 400, 1500)


def _cottage_kylpytupa(p: dict, b: Builder) -> None:
    """Saunamökki kylpytuvalla (vertailu: Teno). Länsi→itä: [tupa] [eteinen, vain XXL] kylpytupa, löylyhuone. Tupa
    jätetään pois, jos leveys ei riitä (pienin koko: kylpytupa + sauna + terassi)."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    sw, ww, ti = float(p["sauna_width_mm"]), float(p["wash_width_mm"]), b.ti
    inner = X1 - X0
    has_tupa = inner - sw - ww - 2 * ti >= 1800
    has_hall = has_tupa and p.get("size") == "XXL" and inner - sw - ww - 3 * ti - 1500 >= 1800
    specs: list[tuple[str, str, str, Optional[float], float]] = []
    if has_tupa:
        specs.append(("R1", "Tupa", "oleskelu", None, 1800))
        if has_hall:
            specs.append(("R4", "Eteinen", "eteinen", 1500, 1500))
        specs.append(("R2", "Kylpytupa", "pesuhuone", ww, 1400))
    else:
        specs.append(("R2", "Kylpytupa", "pesuhuone", None, 1400))
    specs.append(("R3", "Löylyhuone", "sauna", sw, 1700))
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, specs)}
    k0, k1 = rooms["R2"]
    s0, s1 = rooms["R3"]
    if has_tupa:
        t0, t1 = rooms["R1"]
        if has_hall:
            h0, h1 = rooms["R4"]
            b.door("D1", "x", y0, (h0 + h1) / 2, 800, DOOR_H)
            b.door("D4", "y", h0 - ti / 2, (Y0 + Y1) / 2, 800, DOOR_H)
            b.door("D2", "y", h1 + ti / 2, (Y0 + Y1) / 2, 800, DOOR_H)
        else:
            b.door("D1", "x", y0, (t0 + t1) / 2, 900, DOOR_H)
            b.door("D2", "y", t1 + ti / 2, (Y0 + Y1) / 2, 800, DOOR_H)
        b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 900)
        b.window("O2", "x", y1, (t0 + t1) / 2, 1000, 1000, 900)
        if p.get("own_entrance") == "yes":
            b.door("D5", "x", y0, (k0 + k1) / 2, 800, DOOR_H)
    else:
        b.door("D1", "x", y0, (k0 + k1) / 2, 800, DOOR_H)
        b.window("O1", "y", x0, (Y0 + Y1) / 2, 800, 800, 1000)
    b.door("D3", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O3", "x", y1, (k0 + k1) / 2, 600, 600, 1300)
    _front_terrace(b, p)
    _sauna_end(b, p, "R3", s0, s1)


def _cottage_own_entrance(p: dict, b: Builder) -> None:
    """Saunamökki tuvalla, saunaosastolla oma sisäänkäynti (vertailu: Naruska). Länsi→itä: tupa, pesuhuone,
    löylyhuone. Tuvalla ja pesuhuoneella omat ulko-ovet etusivulla; tuvan ja pesuhuoneen välillä ei ovea."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [
        ("R1", "Tupa", "oleskelu", None, 1800), ("R2", "Pesuhuone", "pesuhuone", float(p["wash_width_mm"]), 1400),
        ("R3", "Löylyhuone", "sauna", float(p["sauna_width_mm"]), 1700)])}
    (t0, t1), (k0, k1), (s0, s1) = rooms["R1"], rooms["R2"], rooms["R3"]
    b.door("D1", "x", y0, (t0 + t1) / 2, 900, DOOR_H)
    b.door("D2", "x", y0, (k0 + k1) / 2, 800, DOOR_H)
    b.door("D3", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 900)
    b.window("O2", "x", y1, (t0 + t1) / 2, 1000, 1000, 900)
    b.window("O3", "x", y1, (k0 + k1) / 2, 600, 600, 1300)
    _front_terrace(b, p)
    _sauna_end(b, p, "R3", s0, s1)


def _cottage_multi(p: dict, b: Builder) -> None:
    """Saunamökki monitoimitilalla ja sisäänkäyntiterassilla (vertailu: Nellim, Sevetti). Länsi→itä: monitoimitila,
    pukuhuone/pesu, löylyhuone; ovi monitoimitilasta pesuun. Terassi koko etusivulla (katosta ei mallinneta)."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [
        ("R1", "Monitoimitila", "oleskelu", None, 1800),
        ("R2", "Pukuhuone ja pesu", "pesuhuone", float(p["wash_width_mm"]), 1400),
        ("R3", "Löylyhuone", "sauna", float(p["sauna_width_mm"]), 1700)])}
    (t0, t1), (k0, k1), (s0, s1) = rooms["R1"], rooms["R2"], rooms["R3"]
    b.door("D1", "x", y0, (t0 + t1) / 2, 900, DOOR_H)
    b.door("D2", "y", t1 + ti / 2, (Y0 + Y1) / 2, 800, DOOR_H)
    b.door("D3", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 900)
    b.window("O2", "x", y1, (t0 + t1) / 2, 1000, 1000, 900)
    if p.get("own_entrance") == "yes":
        b.door("D5", "x", y0, (k0 + k1) / 2, 800, DOOR_H)
    else:
        b.window("O3", "x", y1, (k0 + k1) / 2, 600, 600, 1300)
    _front_terrace(b, p)
    _sauna_end(b, p, "R3", s0, s1)


def _yard_sauna_porch(p: dict, b: Builder) -> None:
    """Kompakti pihasauna kuistilla (vertailu: Havu, Naava): yksi löylyhuone, ovi etusivulla, kiuas
    luoteisnurkassa, laude itäseinällä, kuisti (terassi) etusivulla. Kuistin katosta ei mallinneta."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    _require(X1 - X0 >= 1700 and Y1 - Y0 >= 1700, "Löylyhuoneen sisämitat alle 1 700 mm.", "width_mm")
    b.rect_room("R1", "Löylyhuone", "sauna", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, X0 + 300 + 350, 700, DOOR_H)
    b.window("O1", "y", x0, Y0 + 300 + 250, 500, 500, 1200)
    _front_terrace(b, p)
    furnish_sauna(b, "R1", (X0, Y0, X1, Y1), heater_back="n", bench_wall="e", heater_type=str(p["heater_type"]),
                  glass_m2=0.25)


def _yard_sauna_dressing(p: dict, b: Builder) -> None:
    """Pihasauna pukuhuoneella (vertailu: Lastu): pukuhuone (länsi, ulko-ovi etusivulla) ja löylyhuone (itä)."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [("R1", "Pukuhuone", "pukuhuone", None, 1300),
                                                            ("R2", "Löylyhuone", "sauna", float(p["sauna_width_mm"]),
                                                             1700)])}
    (k0, k1), (s0, s1) = rooms["R1"], rooms["R2"]
    b.door("D1", "x", y0, (k0 + k1) / 2, 700, DOOR_H)
    b.door("D2", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 600, 600, 1200)
    _front_terrace(b, p)
    _sauna_end(b, p, "R2", s0, s1)


def _storehouse_bedroom(p: dict, b: Builder) -> None:
    """Aitta / vierasmaja (vertailu: Lokka). Pienet koot yksi makuutila; isommissa (leveys riittää) oleskelutila ja
    erillinen makuuhuone. Kuisti (terassi) etusivulla."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    bw, ti = float(p["bedroom_width_mm"]), b.ti
    if (X1 - X0) - bw - ti >= 1800:
        rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [("R1", "Oleskelu", "oleskelu", None, 1800),
                                                                ("R2", "Makuuhuone", "makuuhuone", bw, 1800)])}
        (t0, t1), (m0, m1) = rooms["R1"], rooms["R2"]
        b.door("D1", "x", y0, (t0 + t1) / 2, 900, DOOR_H)
        b.door("D2", "y", t1 + ti / 2, Y1 - 300 - 400, 800, DOOR_H)
        b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 900)
        b.window("O2", "y", x1, (Y0 + Y1) / 2, 900, 900, 1000)
    else:
        b.rect_room("R1", "Aitta", "makuuhuone", X0, Y0, X1, Y1)
        b.door("D1", "x", y0, (X0 + X1) / 2, 800, DOOR_H)
        b.window("O1", "y", x1, (Y0 + Y1) / 2, 600, 600, 1100)
    _front_terrace(b, p)


V_KYLPYTUPA = _variants("Tervas Teno", "lähde: runkosyvyys tervas.fi/mallisto/teno",
                        [("M", 9.5, 2200), ("L", 15.0, 2200), ("XL", 19.1, 2400), ("XXL", 24.8, 2600)])
V_OWN = _variants("Tervas Naruska", "oletus: runkosyvyys ei julkinen, luonnosoletus",
                  [("M", 15.8, 2600), ("L", 19.8, 2800), ("XL", 24.2, 3200), ("XXL", 32.2, 3600)])
V_MULTI = _variants("Tervas Nellim", "oletus: runkosyvyys ei julkinen, luonnosoletus",
                    [("M", 16.8, 2800), ("L", 19.6, 3000), ("XL", 24.9, 3400), ("XXL", 24.4, 3400)])
V_LOKKA = _variants("Tervas Lokka", "oletus: runkosyvyys ei julkinen, luonnosoletus",
                    [("S", 8.3, 2400), ("M", 15.8, 3600), ("L", 18.7, 3600), ("XL", 28.4, 4400), ("XXL", 29.9, 4400)])


# ------------------------------------------------------------------ vertailumallisto 2 (Smartia, Salvos; 2026-12-13)
# Omat parametriset mallit, jotka vastaavat kokoluokaltaan ja tilaohjelmaltaan julkisia Smartia- (smartia.fi) ja
# Salvos-malleja (salvos.fi), haettu 2026-12-13. Valmistajien nimet vain `reference`-kentässä ja kokovariantin
# `reference_model`-kentässä. Seinät aina VAARA-profiileja (vertailumallien omat seinärakenteet eivät koske näitä).
# Runkosyvyydet, huonejako, aukot ja kattokulmat ovat omia luonnosoletuksia (OPEN_QUESTIONS OQ-TPL-004…).

REF_SMARTIA = "smartia.fi, haettu 2026-12-13"
REF_SALVOS = "salvos.fi, haettu 2026-12-13"


def _named_variants(depth_source: str, rows: list[tuple[str, str, float, float]]) -> tuple[SizeVariant, ...]:
    """(koko, vertailumallin nimi, vertailuala m², syvyys mm) → kokovariantit; leveys kuten `_variants`."""
    out = []
    for sid, model, area, depth in rows:
        width = math.floor(area * 1e6 / depth / 100.0 + 0.5) * 100.0
        out.append(SizeVariant(sid, width, depth, model, area, depth_source))
    return tuple(out)


P_PANORAMA = _num("panorama_width_mm", "Löylyhuoneen panoraamaikkunan leveys (etuseinä)", 1400, 800, 1800)
P_BATH_DEPTH = _num("bath_depth_mm", "Kylpyhuoneen sisäsyvyys", 2000, 1600, 2800)


def _yard_sauna_panorama(p: dict, b: Builder) -> None:
    """Pulpettikattoinen pihasauna (vertailu: Smartia Aava 8–13). Länsi→itä: pikkutupa/pukuhuone (jos leveys riittää
    ≥ 1 300 mm) ja löylyhuone. Korkea räystäs etusivulla. Löylyhuoneen etuseinässä leveä panoraamaikkuna lauteen
    yläpuolella (place_window bench_window: alareuna ylin laude + luonnosväli). Kiuas luoteisnurkassa, laude itäseinällä."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    sw, ti = float(p["sauna_width_mm"]), b.ti
    if (X1 - X0) - sw - ti >= 1300:
        rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [("R1", "Pikkutupa", "oleskelu", None, 1300),
                                                                ("R2", "Löylyhuone", "sauna", sw, 1700)])}
        (t0, t1), (s0, s1) = rooms["R1"], rooms["R2"]
        b.door("D1", "x", y0, (t0 + t1) / 2, 800, DOOR_H)
        b.door("D2", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
        b.window("O1", "y", x0, (Y0 + Y1) / 2, 600, 600, 1200)
        sid = "R2"
    else:
        b.rect_room("R1", "Löylyhuone", "sauna", X0, Y0, X1, Y1)
        s0, s1 = X0, X1
        b.door("D1", "x", y0, X0 + 300 + 350, 700, DOOR_H)
        sid = "R1"
    # 300 mm nurkista (OPENING_NEAR_JOINT); yksihuoneisessa etuseinällä myös ovi (300 + 700 + 300 mm)
    pw = min(float(p["panorama_width_mm"]), s1 - s0 - (600 if sid == "R2" else 1600))
    _require(pw >= 800, "Löylyhuone on liian kapea panoraamaikkunalle (vähintään 800 mm + 300 mm molemmin puolin): "
                        "kasvata löylyhuonetta (sauna_width_mm).", "sauna_width_mm")
    ph = 500.0
    _front_terrace(b, p)
    furnish_sauna(b, sid, (s0, Y0, s1, Y1), heater_back="n", bench_wall="e", heater_type=str(p["heater_type"]),
                  glass_m2=pw * ph / 1e6)
    if any(f.kind.value == "sauna_bench" for f in b.spec.floors[0].fixtures):
        b.tool("place_window", {"id": "O9", "wall_id": b.wall("x", y0, (s0 + s1) / 2).id, "room_id": sid,
                                "bench_window": True, "width_mm": pw, "height_mm": ph})
    else:   # pragma: no cover - laudetta ei ole
        b.window("O9", "x", y0, (s0 + s1) / 2, pw, ph, 1500)


def _yard_sauna_lounge(p: dict, b: Builder) -> None:
    """Pihasauna tuvalla / kesäkeittiöllä (vertailu: Smartia Aava 15–29, Saaga). Länsi→itä: tupa ja kesäkeittiö,
    pesuhuone, löylyhuone; ovet tupa → pesu → löyly. Pesuhuoneelle valinnainen oma sisäänkäynti."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [
        ("R1", "Tupa ja kesäkeittiö", "oleskelu", None, 1800),
        ("R2", "Pesuhuone", "pesuhuone", float(p["wash_width_mm"]), 1400),
        ("R3", "Löylyhuone", "sauna", float(p["sauna_width_mm"]), 1700)])}
    (t0, t1), (k0, k1), (s0, s1) = rooms["R1"], rooms["R2"], rooms["R3"]
    b.door("D1", "x", y0, (t0 + t1) / 2, 900, DOOR_H)
    b.door("D2", "y", t1 + ti / 2, Y1 - 300 - 400, 800, DOOR_H)
    b.door("D3", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 900)
    b.window("O2", "x", y1, (t0 + t1) / 2, 1000, 1000, 900)
    if p.get("own_entrance") == "yes":
        b.door("D5", "x", y0, (k0 + k1) / 2, 800, DOOR_H)
    else:
        b.window("O3", "x", y1, (k0 + k1) / 2, 600, 600, 1300)
    _front_terrace(b, p)
    _sauna_end(b, p, "R3", s0, s1)


def _mini_sauna(p: dict, b: Builder) -> None:
    """Minisauna (vertailu: Salvos Veisto 6–11 m²). Pienimmässä koossa vain löylyhuone, isommissa pukuhuone
    (länsi, ulko-ovi etusivulla) ja löylyhuone (itä). Harjakatto oletuksena; kuisti (terassi) valinnainen."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    sw, ti = float(p["sauna_width_mm"]), b.ti
    if (X1 - X0) - sw - ti >= 1300:
        _yard_sauna_dressing_rooms(b, p, sw)
        return
    _require(X1 - X0 >= 1700 and Y1 - Y0 >= 1700, "Löylyhuoneen sisämitat alle 1 700 mm.", "width_mm")
    b.rect_room("R1", "Löylyhuone", "sauna", X0, Y0, X1, Y1)
    b.door("D1", "x", y0, X0 + 300 + 350, 700, DOOR_H)
    b.window("O1", "y", x0, Y0 + 300 + 250, 500, 500, 1200)
    _front_terrace(b, p)
    furnish_sauna(b, "R1", (X0, Y0, X1, Y1), heater_back="n", bench_wall="e", heater_type=str(p["heater_type"]),
                  glass_m2=0.25)


def _yard_sauna_dressing_rooms(b: Builder, p: dict, sw: float) -> None:
    """Pukuhuone + löylyhuone (laudeikkuna) valmiiseen runkoon (kuten `_yard_sauna_dressing`)."""
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ti = b.ti
    rooms = {rid: (a, c) for rid, a, c in _slices(b, p, [("R1", "Pukuhuone", "pukuhuone", None, 1300),
                                                            ("R2", "Löylyhuone", "sauna", sw, 1700)])}
    (k0, k1), (s0, s1) = rooms["R1"], rooms["R2"]
    b.door("D1", "x", y0, (k0 + k1) / 2, 700, DOOR_H)
    b.door("D2", "y", s0 - ti / 2, Y1 - 300 - 350, 700, DOOR_H)
    b.window("O1", "y", x0, (Y0 + Y1) / 2, 600, 600, 1200)
    _front_terrace(b, p)
    _sauna_end(b, p, "R2", s0, s1)


def _cottage_kitchen_sauna(p: dict, b: Builder) -> None:
    """Saunamökki tupakeittiöllä (vertailu: Salvos Haka 29, Luppo 29/32/46). Länsi→itä: [makuuhuone, jos leveys riittää]
    tupakeittiö, märkätilat (kylpyhuone ja WC etelässä, löylyhuone pohjoisessa). Vertailumallien erillinen WC ja
    eteinen on yhdistetty luonnoksessa kylpyhuoneeseen ja tupakeittiöön (OQ-TPL-007)."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    ww, sd, ti = float(p["wet_width_mm"]), float(p["sauna_depth_mm"]), b.ti
    bw = float(p["bedroom_width_mm"])
    has_bed = (X1 - X0) - ww - bw - 2 * ti >= 2800     # makuuhuone vain, jos tupakeittiö jää ≥ 2 800 mm
    if not has_bed:
        bw = 0.0
        b.notes.append("makuuhuonetta ei lisätty: leveys ei riitä (tupakeittiö vähintään 2 800 mm)")
    xs = X1 - ww - ti / 2                       # märkätilojen väliseinän keskilinja
    xb = X0 + bw + ti / 2                       # makuuhuoneen väliseinän keskilinja
    t0 = xb + ti / 2 if has_bed else X0
    t1 = xs - ti / 2
    ys = Y1 - sd - ti / 2
    _require(t1 - t0 >= 2800, f"Tupakeittiön sisäleveys olisi {t1 - t0:.0f} mm (vähintään 2 800 mm): kasvata leveyttä "
                              "(width_mm) tai kavenna märkätiloja tai makuuhuonetta.", "width_mm")
    _require(ys - ti / 2 - Y0 >= 1400, "Kylpyhuoneen sisäsyvyys alle 1 400 mm: kasvata syvyyttä (depth_mm) tai "
                                       "pienennä löylyhuonetta (sauna_depth_mm).", "sauna_depth_mm")
    if has_bed:
        b.interior_wall("W5", xb, y0, xb, y1)
    b.interior_wall("W6", xs, y0, xs, y1)
    b.interior_wall("W7", xs, ys, x1, ys)
    if has_bed:
        b.rect_room("R4", "Makuuhuone", "makuuhuone", X0, Y0, xb - ti / 2, Y1)
    b.rect_room("R1", "Tupakeittiö", "oleskelu", t0, Y0, t1, Y1)
    b.rect_room("R2", "Kylpyhuone ja WC", "pesuhuone", xs + ti / 2, Y0, X1, ys - ti / 2)
    b.rect_room("R3", "Löylyhuone", "sauna", xs + ti / 2, ys + ti / 2, X1, Y1)
    b.door("D1", "x", y0, t0 + 300 + 450 + 50, 900, 2000)
    b.door("D2", "y", xs, (Y0 + ys - ti / 2) / 2, 800, 2000)
    b.door("D3", "x", ys, (xs + ti / 2 + X1) / 2, 700, 1900)
    if has_bed:
        b.door("D4", "y", xb, Y1 - 300 - 400, 800, 2000)
        b.window("O4", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 1000)
    else:
        b.window("O4", "y", x0, (Y0 + Y1) / 2, 1200, 1200, 900)
    b.window("O1", "x", y0, (t0 + 1100 + t1) / 2, min(1500.0, t1 - t0 - 1100 - 700), 1200, 900)
    b.window("O2", "x", y1, (t0 + t1) / 2, 1000, 1000, 1000)
    b.window("O3", "y", x1, (Y0 + ys - ti / 2) / 2, 600, 600, 1400)
    _front_terrace(b, p)
    furnish_sauna(b, "R3", (xs + ti / 2, ys + ti / 2, X1, Y1), heater_back="n", bench_wall="e",
                  heater_type=str(p["heater_type"]), glass_m2=1.0 * 0.4)
    if any(f.kind.value == "sauna_bench" for f in b.spec.floors[0].fixtures):
        b.tool("place_window", {"id": "O9", "wall_id": b.wall("y", x1, (ys + Y1) / 2).id, "room_id": "R3",
                                "bench_window": True, "width_mm": 1000.0, "height_mm": 400.0})


def _villa_grid(p: dict, b: Builder, *, west_bedrooms: int) -> None:
    """Hirsihuvila / vapaa-ajan asunto: [länsisarake: 0–2 makuuhuonetta] olohuone ja keittiö (koko syvyys),
    itäsarake: kylpyhuone etelässä ja makuuhuone pohjoisessa. Harja x-suunnassa."""
    _create(b, p, ridge="x")
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    bw, bd, ti = float(p["bedroom_width_mm"]), float(p["bath_depth_mm"]), b.ti
    xe = X1 - bw - ti / 2                       # itäsarakkeen väliseinä
    xw = X0 + bw + ti / 2                       # länsisarakkeen väliseinä
    l0 = xw + ti / 2 if west_bedrooms else X0
    l1 = xe - ti / 2
    yb = Y0 + bd + ti / 2                       # kylpyhuoneen ja makuuhuoneen väliseinä (itä)
    ym = (Y0 + Y1) / 2                          # länsisarakkeen makuuhuoneiden väliseinä
    _require(l1 - l0 >= 3000, f"Olohuoneen ja keittiön sisäleveys olisi {l1 - l0:.0f} mm (vähintään 3 000 mm): "
                              "kasvata leveyttä (width_mm) tai kavenna makuuhuoneita (bedroom_width_mm).", "width_mm")
    _require(Y1 - yb - ti / 2 >= 2200, "Itäpään makuuhuoneen sisäsyvyys alle 2 200 mm: kasvata syvyyttä (depth_mm) tai "
                                       "pienennä kylpyhuonetta (bath_depth_mm).", "bath_depth_mm")
    if west_bedrooms:
        b.interior_wall("W5", xw, y0, xw, y1)
    b.interior_wall("W6", xe, y0, xe, y1)
    b.interior_wall("W7", xe, yb, x1, yb)
    if west_bedrooms == 2:
        _require(ym - ti / 2 - Y0 >= 2200, "Länsipään makuuhuoneiden sisäsyvyys alle 2 200 mm: kasvata syvyyttä "
                                           "(depth_mm).", "depth_mm")
        b.interior_wall("W8", x0, ym, xw, ym)
    b.rect_room("R1", "Olohuone ja keittiö", "oleskelu", l0, Y0, l1, Y1)
    b.rect_room("R2", "Kylpyhuone", "pesuhuone", xe + ti / 2, Y0, X1, yb - ti / 2)
    b.rect_room("R3", "Makuuhuone", "makuuhuone", xe + ti / 2, yb + ti / 2, X1, Y1)
    if west_bedrooms == 1:
        b.rect_room("R4", "Makuuhuone 2", "makuuhuone", X0, Y0, xw - ti / 2, Y1)
    elif west_bedrooms == 2:
        b.rect_room("R4", "Makuuhuone 2", "makuuhuone", X0, Y0, xw - ti / 2, ym - ti / 2)
        b.rect_room("R5", "Makuuhuone 3", "makuuhuone", X0, ym + ti / 2, xw - ti / 2, Y1)
    b.door("D1", "x", y0, l0 + 300 + 450 + 50, 900, 2000)
    b.door("D2", "y", xe, (Y0 + yb - ti / 2) / 2, 800, 2000)
    b.door("D3", "y", xe, Y1 - 300 - 400, 800, 2000)
    b.window("O1", "x", y0, (l0 + 1100 + l1) / 2, min(2400.0, l1 - l0 - 1100 - 700), 1200, 900)
    b.window("O3", "x", y1, (l0 + l1) / 2, 1200, 1200, 900)
    b.window("O4", "y", x1, (Y0 + yb - ti / 2) / 2, 600, 600, 1400)
    b.window("O5", "y", x1, (yb + ti / 2 + Y1) / 2, 1000, 1000, 1000)
    if west_bedrooms == 1:
        b.door("D4", "y", xw, Y1 - 300 - 400, 800, 2000)
        b.window("O6", "y", x0, (Y0 + Y1) / 2, 1000, 1000, 1000)
    elif west_bedrooms == 2:
        b.door("D4", "y", xw, (Y0 + ym - ti / 2) / 2, 800, 2000)
        b.door("D5", "y", xw, (ym + ti / 2 + Y1) / 2, 800, 2000)
        b.window("O6", "y", x0, (Y0 + ym - ti / 2) / 2, 1000, 1000, 1000)
        b.window("O7", "y", x0, (ym + ti / 2 + Y1) / 2, 1000, 1000, 1000)
    else:
        b.window("O6", "y", x0, (Y0 + Y1) / 2, 1200, 1200, 900)
    _front_terrace(b, p)


def _villa_loft(p: dict, b: Builder) -> None:
    """Hirsihuvila korkealla harjalla (vertailu: Smartia Suvanto 50/89, Saana 66, Suvanto 100). XL: toinen
    makuuhuone länsipäädyssä. Parvi (schema 1.6, oletus kyllä) itäpään kylpyhuoneen ja makuuhuoneen yllä: syvyys =
    itäsarakkeen leveys + väliseinä, tikkaat olohuoneen puolelle, kaide avoimelle reunalle; valinnainen polviseinä.
    Parven päätyikkuna itäpäätyyn, jos se mahtuu päätykolmioon. Luonnos (OQ-TPL-006, OQ-LOFT-001…006)."""
    _villa_grid(p, b, west_bedrooms=1 if p.get("size") in ("L", "XL") else 0)
    knee = float(p.get("knee_wall_mm") or 0)
    if knee > 0:
        b.tool("set_knee_wall", {"knee_wall_mm": knee})
    if p.get("loft", "yes") != "yes":
        return
    depth = round(float(p["bedroom_width_mm"]) + b.ti, 1)
    b.tool("set_loft", {"kind": "loft", "side": "end", "depth_mm": depth, "access_kind": "ladder"})
    from .validate import prepare
    prep = prepare(b.spec, b.lib)
    res = prep.loft.result if prep.loft is not None else None
    if res is None:                                   # pragma: no cover - parvi muodostuu aina päärungolle
        return
    X0, Y0, X1, Y1, x0, y0, x1, y1 = _box(b, p)
    sill = round(res.floor_z_mm + 600.0, 1)           # luonnos: parven päätyikkunan alareuna 600 mm lattiasta
    from .ops import ToolError
    try:
        b.window("O8", "y", x1, (Y0 + Y1) / 2, 800, 800, sill)
        b.notes.append(f"parven päätyikkuna O8 (800 × 800, alareuna {sill:.0f} mm) itäpäädyn päätykolmiossa")
    except ToolError:
        b.notes.append("parven päätyikkuna ei mahdu itäpäädyn päätykolmioon (kattokulma / syvyys)")
    if res.usable_area_m2 is not None:
        b.notes.append(f"parvi {res.gross_area_m2:.1f} m², vapaa korkeus ≥ 1,5 m: {res.usable_area_m2:.1f} m² "
                       "(luonnos)")


def _leisure_home(p: dict, b: Builder) -> None:
    """Vapaa-ajan asunto, kolme makuuhuonetta (vertailu: Salvos Vuolu 73, Vaarna 82/90/91)."""
    _villa_grid(p, b, west_bedrooms=2)


V_PANORAMA = _named_variants(
    "oletus: runkosyvyys ei julkinen; L-koon syvyys ≈ rakennusala 13,0 m² / katetun terassin leveys 4 906 mm (lähde)",
    [("S", "Smartia Aava 8", 8.0, 2600), ("M", "Smartia Aava 10 pukuhuoneella", 10.0, 2600),
     ("L", "Smartia Aava 13/4C", 13.0, 2600)])
V_LOUNGE = _named_variants("oletus: runkosyvyys ei julkinen, luonnosoletus",
                           [("S", "Smartia Aava 15 / Aava 16", 15.5, 2600), ("M", "Smartia Aava 17", 17.5, 2800),
                            ("L", "Smartia Aava 20 / Saaga", 20.0, 3000), ("XL", "Smartia Aava 25", 24.5, 3200),
                            ("XXL", "Smartia Aava 29 / Saaga", 29.5, 3600)])
V_VILLA = _named_variants("oletus: runkosyvyys ei julkinen, luonnosoletus",
                          [("S", "Smartia Suvanto 50", 32.0, 5000), ("M", "Smartia Saana 66", 42.6, 5600),
                           ("L", "Smartia Suvanto 89", 55.5, 6200), ("XL", "Smartia Suvanto 100", 62.5, 6600)])
V_MINI = _named_variants("oletus: runkosyvyys ei julkinen, luonnosoletus",
                         [("S", "Salvos Veisto (6 m², vain sauna)", 6.0, 2400), ("M", "Salvos Veisto (9 m²)", 9.0, 2400),
                          ("L", "Salvos Veisto (11 m²)", 11.0, 2600)])
V_KITCHEN = _named_variants("oletus: runkosyvyys ei julkinen, luonnosoletus; ala = kerrosala",
                            [("S", "Salvos Haka 29 / Luppo 29", 29.0, 4400), ("M", "Salvos Luppo 32", 32.0, 4000),
                             ("L", "Salvos Luppo 46", 43.0, 5000)])
V_LEISURE = _named_variants("oletus: runkosyvyys ei julkinen; ala oletettu mallinimen luvusta (kerrosala ei julkinen)",
                            [("S", "Salvos Vuolu 73", 73.0, 7200), ("M", "Salvos Vaarna 82", 82.0, 7600),
                             ("L", "Salvos Vaarna 90 / 91", 90.0, 8000)])


def _vdef(vs: tuple[SizeVariant, ...], sid: str) -> SizeVariant:
    return next(v for v in vs if v.id == sid)


TEMPLATES: dict[str, Template] = {t.id: t for t in [
    Template(
        "rantasauna", "Pieni rantasauna",
        "Kaksihuoneinen rantasauna: pukuhuone ja löylyhuone, puukiuas savupiippuineen, kaksitasoinen laude ja "
        "kuisti/terassi etusivulla. Kiuas ja savupiippu valitaan komponenttikirjastosta löylyhuoneen "
        "mitoitustilavuuden mukaan.", "sauna",
        (_num("width_mm", "Leveys (ulkomitta)", 4400, 4200, 6500), _num("depth_mm", "Syvyys (ulkomitta)", 3000, 2600, 4500),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2100, 1800, 2400), P_TERRACE(1800),
         P_HEIGHT(2600), P_PITCH(30), P_ROOF("gable"), P_PROFILE, P_HEATER),
        ("Pukuhuone", "Löylyhuone"), _two_room_sauna, features=("kiuas", "savupiippu", "laude", "terassi"), roof_structure="purlins"),
    Template(
        "saunamokki", "Saunamökki",
        "Saunamökki: tupa, pesuhuone ja löylyhuone, puukiuas savupiippuineen, laude ja terassi etusivulla.",
        "cottage",
        (_num("width_mm", "Leveys (ulkomitta)", 7000, 6000, 10000), _num("depth_mm", "Syvyys (ulkomitta)", 5000, 4400, 7000),
         _num("wet_width_mm", "Märkätilojen (pesuhuone + löylyhuone) sisäleveys", 2200, 1800, 3200),
         _num("sauna_depth_mm", "Löylyhuoneen sisäsyvyys", 2100, 1800, 3000), P_TERRACE(2000),
         P_HEIGHT(2600, 2400), P_PITCH(30), P_ROOF("gable"), P_PROFILE, P_HEATER),
        ("Tupa", "Pesuhuone", "Löylyhuone"), _sauna_cottage, features=("kiuas", "savupiippu", "laude", "terassi"), roof_structure="rafters"),
    Template(
        "saunarakennus-l", "L-muotoinen saunarakennus",
        "L-muotoinen saunarakennus: oleskelu-/pukuhuone siivessä, pesuhuone ja löylyhuone päärungossa, terassi "
        "L:n sisänurkassa. Harjakatto siivittäin (ristipääty).", "sauna",
        (_num("width_mm", "Kokonaisleveys (ulkomitta)", 8500, 7700, 12000),
         _num("depth_mm", "Kokonaissyvyys (ulkomitta)", 6500, 5600, 10000),
         _num("main_depth_mm", "Päärungon syvyys", 3600, 3000, 4500),
         _num("wing_width_mm", "Siiven leveys (enintään päärungon syvyys)", 3000, 2500, 3600),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2100, 1800, 2800),
         _num("wash_width_mm", "Pesuhuoneen sisäleveys", 1800, 1400, 2600),
         P_HEIGHT(2600, 2400), P_PITCH(30), P_ROOF("gable", ("gable", "flat")), P_PROFILE, P_HEATER),
        ("Oleskelu ja pukuhuone", "Pesuhuone", "Löylyhuone"), _sauna_l, shape="L",
        features=("kiuas", "savupiippu", "laude", "terassi"), roof_structure="rafters"),
    Template(
        "pihasauna-pulpetti", "Pihasauna pulpettikatolla",
        "Pieni pihasauna pulpettikatolla: pukuhuone ja löylyhuone, kiuas (oletus puu) ja laude. Korkea räystäs "
        "etusivulla.", "sauna",
        (_num("width_mm", "Leveys (ulkomitta)", 4200, 4000, 6000), _num("depth_mm", "Syvyys (ulkomitta)", 2600, 2400, 4000),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 1900, 1700, 2200), P_TERRACE(0, hi=2500),
         P_HEIGHT(2400, 2200, 3000), P_PITCH(12, 5, 30), P_ROOF("shed"), P_PROFILE, P_HEATER),
        ("Pukuhuone", "Löylyhuone"), _two_room_sauna, features=("kiuas", "savupiippu (puukiuas)", "laude"), roof_structure="rafters"),
    Template(
        "aitta", "Aitta",
        "Perinteinen aitta: yksi umpinainen huone, pieni ikkuna ja kapea ovi. Kevyempi hirsiprofiili oletuksena.",
        "outbuilding",
        (_num("width_mm", "Leveys (ulkomitta)", 3000, 2400, 5000), _num("depth_mm", "Syvyys (ulkomitta)", 3000, 2400, 5000),
         P_HEIGHT(2300, 2000, 3000), P_PITCH(30), P_ROOF("gable"), P_PROFILE_SMALL),
        ("Aitta",), _aitta, roof_structure="purlins"),
    Template(
        "vierasmaja", "Vierasmaja",
        "Vierasmaja: oleskelutila ja makuuhuone, terassi etusivulla.", "cottage",
        (_num("width_mm", "Leveys (ulkomitta)", 5000, 4700, 8000), _num("depth_mm", "Syvyys (ulkomitta)", 4000, 3400, 6000),
         _num("bedroom_width_mm", "Makuuhuoneen sisäleveys", 2300, 2000, 2600), P_TERRACE(1500),
         P_HEIGHT(2600, 2400), P_PITCH(30), P_ROOF("gable"), P_PROFILE),
        ("Oleskelu", "Makuuhuone"), _guest_cabin, features=("terassi",), roof_structure="rafters"),
    Template(
        "puuvaja", "Varasto / puuvaja",
        "Varasto tai puuvaja: yksi tila ja leveä pariovi etusivulla. Kevyempi hirsiprofiili oletuksena.", "storage",
        (_num("width_mm", "Leveys (ulkomitta)", 4000, 2700, 7000), _num("depth_mm", "Syvyys (ulkomitta)", 2500, 2000, 4500),
         _num("door_width_mm", "Oven (pariovi) leveys", 1800, 1000, 3000),
         P_HEIGHT(2400, 2200, 3000), P_PITCH(25), P_ROOF("gable"), P_PROFILE_SMALL),
        ("Varasto",), _woodshed, roof_structure="rafters"),
    Template(
        "autotalli", "Autotalli (1 auto)",
        "Yhden auton autotalli: nosto- tai pariovi leveänä aukkona päätyseinässä, sivuovi ja ikkuna. Ovituotetta ei "
        "valita (kirjastossa ei autotallin ovia).", "garage",
        (_num("width_mm", "Leveys (ulkomitta)", 4200, 3600, 6000), _num("depth_mm", "Syvyys (ulkomitta)", 6500, 5500, 8000),
         _num("door_width_mm", "Autotallin oven leveys", 2500, 2200, 3000),
         P_HEIGHT(2700, 2500, 3200), P_PITCH(27), P_ROOF("gable"), P_PROFILE),
        ("Autotalli",), _garage, roof_structure="trusses"),
    Template(
        "tyohuonemaja", "Toimisto- / työhuonemaja",
        "Pihan työhuonemaja: yksi valoisa huone, kolme ikkunaa ja terassi etusivulla.", "office",
        (_num("width_mm", "Leveys (ulkomitta)", 4000, 3000, 6000), _num("depth_mm", "Syvyys (ulkomitta)", 3500, 3000, 5000),
         P_TERRACE(1500), P_HEIGHT(2600), P_PITCH(25), P_ROOF("gable"), P_PROFILE),
        ("Työhuone",), _office, features=("terassi",), roof_structure="rafters"),
    # Moduulimitoitetut mallit (2,4 m) Vieskan Elementin hallien ja katosten tapaan; omat esimerkkihinnat.
    Template(
        "katos", "Katos (avoin, hirsinen takaseinä)",
        "Avoin katos: hirsinen takaseinä, etusivulla liimapuupilarit 2,4 m:n moduulijaolla ja palkki, "
        "kattoristikot. Mitat moduulijaolla 2,4 m. Pilarit ja palkki rakennekirjaston luonnosoletuksilla "
        "(ei mitoitettu).", "outbuilding",
        (_mod("width_mm", "Leveys (ulkomitta)", 7200, 4800, 14400), _mod("depth_mm", "Syvyys (ulkomitta)", 4800, 2400, 7200),
         P_HEIGHT(2600, 2400, 3200), P_PITCH(20, 10, 35), P_ROOF("gable", ("gable", "flat")), P_PROFILE_SMALL),
        ("Katos",), _katos, features=("avoin etusivu", "pilarit"), roof_structure="trusses"),
    Template(
        "varasto", "Varasto (moduulimitoitus)",
        "Hirsinen varasto 2,4 m:n moduulijaolla: yksi tila ja pariovi etusivulla. Kevyempi hirsiprofiili "
        "oletuksena.", "storage",
        (_mod("width_mm", "Leveys (ulkomitta)", 4800, 2400, 9600), _mod("depth_mm", "Syvyys (ulkomitta)", 2400, 2400, 4800),
         _num("door_width_mm", "Oven (pariovi) leveys", 1500, 1000, 2400),
         P_HEIGHT(2400, 2200, 3000), P_PITCH(20, 10, 35), P_ROOF("gable"), P_PROFILE_SMALL),
        ("Varasto",), _woodshed, roof_structure="rafters"),
    Template(
        "konehalli", "Pieni konehalli / autotallihalli",
        "Hirsirunkoinen pieni konehalli tai autotallihalli 2,4 m:n moduulijaolla: leveä halliovi etupäädyssä, "
        "sivuovi ja kaksi ikkunaa, kattoristikot. Ovituotetta ei valita (kirjastossa ei halliovia).", "garage",
        (_mod("width_mm", "Leveys (ulkomitta)", 7200, 4800, 12000), _mod("depth_mm", "Syvyys (ulkomitta)", 9600, 7200, 14400),
         _num("door_width_mm", "Hallin oven leveys", 3000, 2400, 4000),
         _num("door_height_mm", "Hallin oven korkeus", 3000, 2100, 3000),
         P_HEIGHT(3600, 3400, 4200), P_PITCH(20, 10, 35), P_ROOF("gable"), P_PROFILE),
        ("Halli",), _hall, features=("halliovi", "sivuovi"), roof_structure="trusses"),
    # Vertailumalliston (tervas.fi) kokoluokkia vastaavat omat mallit; omat esimerkkihinnat (hinnasto), VAARA-hirsi.
    Template(
        "saunamokki-kylpytupa", "Saunamökki kylpytuvalla",
        "Saunamökki, jossa kylpytupa löylyhuoneen vieressä: löylyhuone (laude, kiuas, laudeikkuna), kylpytupa ja "
        "isommissa koissa tupa (XXL: myös eteinen), terassi etusivulla. Kylpytuvalle valinnainen oma sisäänkäynti. "
        "Kokovariantit M–XXL; mitat johdettu vertailumallin pinta-alasta ja runkosyvyydestä (luonnos).", "sauna",
        (P_SIZE(V_KYLPYTUPA, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_KYLPYTUPA, "L").width_mm, 4000, 10000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_KYLPYTUPA, "L").depth_mm, 2200, 3200),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2200, 1800, 2600),
         _num("wash_width_mm", "Kylpytuvan sisäleveys", 2000, 1600, 2800),
         P_OWN_ENTRANCE, P_TERRACE(1500, hi=2500), P_HEIGHT(2400, 2200, 2800), P_PITCH(25, 10, 40),
         P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL, P_HEATER),
        ("Tupa", "Kylpytupa", "Löylyhuone"), _cottage_kylpytupa,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "terassi"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Tervas Teno -sarjaa (M 9,5 / L 15,0 / XL 19,1 / XXL 24,8 m², runkosyvyys "
                  f"2 200–2 600 mm; kylpytupa saunan vieressä, laudeikkuna), {REF_SRC}.",
        variants=V_KYLPYTUPA),
    Template(
        "saunamokki-oma-sisaankaynti", "Saunamökki tuvalla ja saunan omalla sisäänkäynnillä",
        "Saunamökki, jossa tupa ja saunaosasto (pesuhuone ja löylyhuone) ovat erillään: kummallakin oma ulko-ovi "
        "etusivulla. Laudeikkuna, terassi. Kokovariantit M–XXL (johdetut luonnosmitat).", "sauna",
        (P_SIZE(V_OWN, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_OWN, "L").width_mm, 6000, 10000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_OWN, "L").depth_mm, 2400, 4000),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2200, 1800, 2600),
         _num("wash_width_mm", "Pesuhuoneen sisäleveys", 1500, 1400, 2400),
         P_TERRACE(1500, hi=2500), P_HEIGHT(2400, 2200, 2800), P_PITCH(25, 10, 40),
         P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL, P_HEATER),
        ("Tupa", "Pesuhuone", "Löylyhuone"), _cottage_own_entrance,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "oma sisäänkäynti", "terassi"),
        roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Tervas Naruska -sarjaa (M 15,8 / L 19,8 / XL 24,2 / XXL 32,2 m²; saunalla "
                  f"oma sisäänkäynti), {REF_BROCHURE}, {REF_SRC}. Runkosyvyys oletettu.",
        variants=V_OWN),
    Template(
        "saunamokki-monitoimi", "Saunamökki monitoimitilalla ja terassilla",
        "Saunamökki: monitoimitila, pukuhuone ja pesu sekä löylyhuone (laudeikkuna); sisäänkäyntiterassi koko "
        "etusivulla. Pesulle valinnainen oma sisäänkäynti. Terassin katosta ei mallinneta (tarjouksella). "
        "Kokovariantit M–XXL (johdetut luonnosmitat).", "sauna",
        (P_SIZE(V_MULTI, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_MULTI, "L").width_mm, 6000, 10000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_MULTI, "L").depth_mm, 2600, 4000),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2200, 1800, 2600),
         _num("wash_width_mm", "Pukuhuoneen ja pesun sisäleveys", 1400, 1400, 2000),
         P_OWN_ENTRANCE, P_TERRACE(2400, hi=3500), P_HEIGHT(2400, 2200, 2800), P_PITCH(25, 10, 40),
         P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL, P_HEATER),
        ("Monitoimitila", "Pukuhuone ja pesu", "Löylyhuone"), _cottage_multi,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "terassi"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Tervas Nellim -sarjaa (M 16,8 / L 19,6 / XL 24,9 / XXL 24,4 m²; "
                  "monitoimitila sisäänkäyntiterassilla) ja Sevetti-sarjaa (M 12,2 / L 24 m²; katettu terassi, sauna "
                  f"ja monitoimitila erillään), {REF_BROCHURE}, {REF_SRC}. Runkosyvyys oletettu.",
        variants=V_MULTI),
    Template(
        "pihasauna-kuisti", "Pihasauna kuistilla",
        "Kompakti pihasauna: yksi löylyhuone (kiuas, laude), ovi kuistille. Kuisti (terassi) etusivulla; kuistin "
        "katosta ei mallinneta. Pulpetti- tai harjakatto.", "sauna",
        (_num("width_mm", "Leveys (ulkomitta)", 2400, 2200, 3200), _num("depth_mm", "Syvyys (ulkomitta)", 2400, 2200, 3200),
         P_TERRACE(1200, hi=2000), P_HEIGHT(2300, 2200, 2700), P_PITCH(12, 5, 30), P_ROOF("shed", ("shed", "gable")),
         P_PROFILE_SMALL, P_HEATER),
        ("Löylyhuone",), _yard_sauna_porch, features=("kiuas", "savupiippu", "laude", "kuisti"),
        roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Tervas Havu (5,7 m², katettu kuisti) ja Naava (5,7 m²) -pihasaunoja, "
                  f"{REF_BROCHURE}, {REF_SRC}. Mitat 2 400 × 2 400 mm johdettu pinta-alasta (luonnos)."),
    Template(
        "pihasauna-pukuhuone", "Pihasauna eristetyllä pukuhuoneella",
        "Pihasauna: pukuhuone ja löylyhuone (kiuas, laude). Pukuhuoneen eristys kuuluu toimitussisältöön "
        "(ei mallinnu hirsigeometriaan; tarjouksella). Pulpetti- tai harjakatto.", "sauna",
        (_num("width_mm", "Leveys (ulkomitta)", 3900, 3700, 5000), _num("depth_mm", "Syvyys (ulkomitta)", 2400, 2400, 3200),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 1900, 1800, 2200), P_TERRACE(0, hi=2000),
         P_HEIGHT(2400, 2200, 2800), P_PITCH(12, 5, 30), P_ROOF("shed", ("shed", "gable")), P_PROFILE_SMALL, P_HEATER),
        ("Pukuhuone", "Löylyhuone"), _yard_sauna_dressing,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "pukuhuone"),
        roof_structure="rafters",
        reference=f"Vastaa kokoluokaltaan Tervas Lastu -pihasaunaa (9,3 m², eristetty pukuhuone), {REF_BROCHURE}, "
                  f"{REF_SRC}. Mitat 3 900 × 2 400 mm johdettu pinta-alasta (luonnos)."),
    Template(
        "aitta-makuuhuone", "Aitta makuuhuoneella",
        "Aitta / vierasmaja: pienissä koissa yksi makuutila, isommissa oleskelutila ja erillinen makuuhuone. Kuisti "
        "etusivulla. Kokovariantit S–XXL (johdetut luonnosmitat).", "outbuilding",
        (P_SIZE(V_LOKKA, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_LOKKA, "L").width_mm, 3000, 8000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_LOKKA, "L").depth_mm, 2400, 5000),
         _num("bedroom_width_mm", "Makuuhuoneen sisäleveys", 2300, 2000, 2800), P_TERRACE(1200, hi=2500),
         P_HEIGHT(2400, 2200, 2800), P_PITCH(25, 10, 40), P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL),
        ("Oleskelu", "Makuuhuone"), _storehouse_bedroom, features=("makuuhuone", "kuisti"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Tervas Lokka -aittasarjaa (S 8,3 / M 15,8 / L 18,7 / XL 28,4 / XXL 29,9 m²; "
                  f"isommissa erillinen makuuhuone), {REF_BROCHURE}, {REF_SRC}. Runkosyvyys oletettu.",
        variants=V_LOKKA),
    # Vertailumallisto 2 (2026-12-13): Smartia (smartia.fi) ja Salvos (salvos.fi) -kokoluokkia vastaavat omat mallit.
    Template(
        "pihasauna-panoraama", "Pihasauna panoraamaikkunalla ja pikkutuvalla",
        "Pulpettikattoinen pihasauna: löylyhuone (kiuas, laude) ja leveä panoraamaikkuna etuseinässä lauteen "
        "yläpuolella; isommissa koissa pikkutupa/pukuhuone. Korkea räystäs etusivulla. Terassi valinnainen; katos "
        "valittavissa (terrace_roof). Kokovariantit S–L (johdetut luonnosmitat).", "sauna",
        (P_SIZE(V_PANORAMA, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_PANORAMA, "L").width_mm, 3000, 6000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_PANORAMA, "L").depth_mm, 2400, 3200),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2000, 1700, 2400), P_PANORAMA,
         P_TERRACE(0, hi=2500), P_HEIGHT(2300, 2200, 2800), P_PITCH(9, 5, 25), P_ROOF("shed", ("shed", "gable")),
         P_PROFILE_SMALL, P_HEATER),
        ("Pikkutupa", "Löylyhuone"), _yard_sauna_panorama,
        features=("kiuas", "savupiippu", "laude", "panoraamaikkuna"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Smartia Aava -pihasaunoja (Aava 8: 8 m², Aava 10 pukuhuoneella: 10 m², "
                  "Aava 13/4C: rakennusala 13,0 m², huoneistoala 12,0 m², löylyhuone 5,9 m² + pieni tupa, leveä "
                  "panoraamaikkuna, huonekorkeus 2 480 etuseinä / 2 090 takaseinä, katettu terassi 4 906 × 2 000 mm "
                  f"lisävarusteena), {REF_SMARTIA}. Runkosyvyys ja kattokulma oletettuja (luonnos).",
        variants=V_PANORAMA),
    Template(
        "pihasauna-tupa", "Pihasauna tuvalla ja kesäkeittiöllä",
        "Pihasauna, jossa tupa ja kesäkeittiö, pesuhuone ja löylyhuone (kiuas, laude, laudeikkuna); terassi "
        "etusivulla. Pesuhuoneelle valinnainen oma sisäänkäynti. Keittiökalusteita ei mallinneta. Kokovariantit S–XXL "
        "(johdetut luonnosmitat).", "sauna",
        (P_SIZE(V_LOUNGE, "L"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_LOUNGE, "L").width_mm, 6000, 10000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_LOUNGE, "L").depth_mm, 2600, 4000),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 2000, 1800, 2600),
         _num("wash_width_mm", "Pesuhuoneen sisäleveys", 1500, 1400, 2400),
         P_OWN_ENTRANCE, P_TERRACE(1500, hi=3000), P_HEIGHT(2400, 2200, 2800), P_PITCH(25, 10, 40),
         P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL, P_HEATER),
        ("Tupa ja kesäkeittiö", "Pesuhuone", "Löylyhuone"), _yard_sauna_lounge,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "terassi"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Smartia Aava 15–29 -pihasaunoja (Aava 15: 15,5 / Aava 16 pihasauna + tupa "
                  "tai kesäkeittiö: 15,5 / Aava 17: 17,5 / Aava 20 / Aava 25: 24,5 / Aava 29: 29,5 m² kerrosala) ja "
                  f"Saaga-pihasaunoja (20–29,8 m²), {REF_SMARTIA}. Runkosyvyys oletettu.",
        variants=V_LOUNGE),
    Template(
        "hirsihuvila-parvi", "Hirsihuvila parvella",
        "Hirsihuvila: olohuone ja keittiö, kylpyhuone ja makuuhuone; isommissa koissa toinen makuuhuone. Jyrkän "
        "harjakaton alla parvi itäpään yllä (välipohjapalkit, kaide, tikkaat, päätyikkuna; vapaan korkeuden alueet "
        "lasketaan), valinnainen polviseinä. Terassi etusivulla. Kokovariantit S–XL (johdetut luonnosmitat).",
        "cottage",
        (P_SIZE(V_VILLA, "M"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_VILLA, "M").width_mm, 6200, 11000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_VILLA, "M").depth_mm, 4800, 7200),
         _num("bedroom_width_mm", "Makuuhuoneen sisäleveys", 2600, 2200, 3600), P_BATH_DEPTH,
         P_TERRACE(2000, hi=3500), P_HEIGHT(2700, 2400, 3200), P_PITCH(38, 25, 45), P_ROOF("gable", ("gable",)),
         P_PROFILE, P_LOFT, P_KNEE),
        ("Olohuone ja keittiö", "Kylpyhuone", "Makuuhuone"), _villa_loft,
        features=("kylpyhuone", "makuuhuone", "parvi", "terassi"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Smartian hirsihuviloita Suvanto 50 parvella (32 m²), Saana 66 parvella "
                  "(42,6 m²), Suvanto 89 parvella (55,5 m²) ja Suvanto 100 (62,5 m²; parvesta ei tietoa), "
                  f"{REF_SMARTIA}. Runkosyvyys, huonejako, kattokulma ja parven syvyys oletettuja.",
        variants=V_VILLA),
    Template(
        "minisauna", "Minisauna",
        "Pieni pihasauna: pienimmässä koossa pelkkä löylyhuone, isommissa pukuhuone ja löylyhuone (laudeikkuna). "
        "Harjakatto oletuksena, kuisti (terassi) valinnainen. Vertailumallit on markkinoitu lupavapaiksi; ohjelma ei "
        "arvioi luvantarvetta, vaan se tarkistetaan kunnan rakennusvalvonnasta. Kokovariantit S–L (johdetut "
        "luonnosmitat).", "sauna",
        (P_SIZE(V_MINI, "M"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_MINI, "M").width_mm, 2400, 5000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_MINI, "M").depth_mm, 2200, 3200),
         _num("sauna_width_mm", "Löylyhuoneen sisäleveys", 1900, 1700, 2200), P_TERRACE(0, hi=2000),
         P_HEIGHT(2300, 2200, 2700), P_PITCH(25, 10, 40), P_ROOF("gable", ("gable", "shed")), P_PROFILE_SMALL,
         P_HEATER),
        ("Pukuhuone", "Löylyhuone"), _mini_sauna, features=("kiuas", "savupiippu", "laude", "pukuhuone"),
        roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Salvos Veisto -minisaunoja (6 m² vain sauna; 9–11 m² sauna ja pukuhuone; "
                  f"osassa kuisti; harjakatto; valmistajan mukaan lupavapaita), {REF_SALVOS}. Runkosyvyys oletettu.",
        variants=V_MINI),
    Template(
        "saunamokki-tupakeittio", "Saunamökki tupakeittiöllä ja kylpyhuoneella",
        "Saunamökki: tupakeittiö, kylpyhuone ja WC (yhdistetty luonnoksessa), löylyhuone (kiuas, laude, laudeikkuna); "
        "isommissa koissa (M, L) myös makuuhuone. Terassi etusivulla. Keittiökalusteita ei mallinneta. Kokovariantit S–L "
        "(johdetut luonnosmitat).", "cottage",
        (P_SIZE(V_KITCHEN, "M"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_KITCHEN, "M").width_mm, 6000, 11000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_KITCHEN, "M").depth_mm, 3800, 6000),
         _num("wet_width_mm", "Märkätilojen (kylpyhuone + löylyhuone) sisäleveys", 2200, 1800, 2800),
         _num("sauna_depth_mm", "Löylyhuoneen sisäsyvyys", 1900, 1800, 2200),
         _num("bedroom_width_mm", "Makuuhuoneen sisäleveys (jos leveys riittää)", 2400, 2200, 3200),
         P_TERRACE(1500, hi=3000), P_HEIGHT(2600, 2400, 2800), P_PITCH(27, 15, 40), P_ROOF("gable", ("gable", "shed")),
         P_PROFILE_SMALL, P_HEATER),
        ("Makuuhuone", "Tupakeittiö", "Kylpyhuone ja WC", "Löylyhuone"), _cottage_kitchen_sauna,
        features=("kiuas", "savupiippu", "laude", "laudeikkuna", "terassi"), roof_structure="rafters",
        reference="Vastaa kokoluokaltaan Salvos-saunamökkejä Haka 29 (kerrosala 29 / kokonaisala 35 m²: tupakeittiö, "
                  "sauna, wc), Luppo 29 (29 / 38 m²: tupakeittiö, sauna, kph, wc), Luppo 32 (32 / 41 m²: tupakeittiö, "
                  f"makuuhuone, sauna) ja Luppo 46 (43 m²: tupakeittiö, mh, kph, eteinen, sauna), {REF_SALVOS}. "
                  "Kokonaisalan ja kerrosalan ero tulkittu terassiksi/kuistiksi; runkosyvyys oletettu.",
        variants=V_KITCHEN),
    Template(
        "vapaa-ajan-asunto-3mh", "Vapaa-ajan asunto, kolme makuuhuonetta",
        "Vapaa-ajan asunto tai pihamökki: olohuone ja keittiö, kolme makuuhuonetta ja kylpyhuone; terassi tai "
        "veranta etusivulla (katos valittavissa, terrace_roof). Keittiökalusteita ei mallinneta. Kokovariantit S–L (johdetut "
        "luonnosmitat).", "cottage",
        (P_SIZE(V_LEISURE, "M"),
         _num("width_mm", "Leveys (ulkomitta)", _vdef(V_LEISURE, "M").width_mm, 9700, 12000),
         _num("depth_mm", "Syvyys (ulkomitta)", _vdef(V_LEISURE, "M").depth_mm, 6600, 8400),
         _num("bedroom_width_mm", "Makuuhuoneiden sisäleveys", 3000, 2600, 3500),
         _num("bath_depth_mm", "Kylpyhuoneen sisäsyvyys", 2200, 1800, 2800),
         P_TERRACE(2500, hi=3500), P_HEIGHT(2700, 2400, 3000), P_PITCH(27, 15, 40), P_ROOF("gable", ("gable", "shed")),
         P_PROFILE),
        ("Olohuone ja keittiö", "Kylpyhuone", "Makuuhuone", "Makuuhuone 2", "Makuuhuone 3"), _leisure_home,
        features=("kylpyhuone", "makuuhuone", "terassi"), roof_structure="trusses",
        reference="Vastaa kokoluokaltaan Salvos-pihamökkejä ja -vapaa-ajan asuntoja Vuolu 73 (oh/k, 3 mh, kph), "
                  "Vaarna 82 (oh, k, 3 mh, kph, et, terassi; kokonaisala 115 m²), Vaarna 90 (+ veranta; 107 m²) ja "
                  f"Vaarna 91 (+ wc, terassi; 134 m²), {REF_SALVOS}. Kerrosala ei julkinen: ala oletettu mallinimen "
                  "luvusta; runkosyvyys ja huonejako oletettuja.",
        variants=V_LEISURE),
]}

UNSUPPORTED_TEMPLATES = [
    {"id": "grillikota", "name": "Grillikota (6- tai 8-kulmainen)",
     "reason": "Moottori tukee vain akselinsuuntaisia (x/y) seiniä ja suorakaiteen tai L/T/U-muotoisia pohjia; "
               "monikulmaisen kodan seinät, viistonurkat ja aumakatto puuttuvat. Ei mallina ennen vinojen seinien "
               "tukea."},
]

# schema 1.6: terassikatos-valinta kaikkiin malleihin, joilla on terassiparametri (oletus none = ennallaan)
for _t in list(TEMPLATES.values()):
    if any(_p.name == "terrace_depth_mm" for _p in _t.params) and not any(_p.name == "terrace_roof" for _p in _t.params):
        object.__setattr__(_t, "params", _t.params + (P_TERRACE_ROOF,))

TEMPLATE_IDS = tuple(TEMPLATES)


def list_templates(category: Optional[str] = None) -> dict[str, Any]:
    items = []
    for t in TEMPLATES.values():
        if category is not None and t.category != category:
            continue
        d = {"id": t.id, "name": t.name, "description": t.description, "category": t.category,
             "defaults": t.defaults(), "params": [p.describe() for p in t.params], "preview": t.preview()}
        if t.reference:
            d["reference"] = t.reference
        if t.variants:
            d["variants"] = [v.describe() for v in t.variants]
        items.append(d)
    return {"total": len(items), "items": items, "unsupported": UNSUPPORTED_TEMPLATES}


def on_step(p: TemplateParam, v: float) -> bool:
    """Onko arvo parametrin moduulijaon mukainen (min + k · step, toleranssi 0,5 mm)? Ilman askelta aina True."""
    if p.step is None or p.min is None:
        return True
    k = (v - p.min) / p.step
    return abs(k - round(k)) * p.step <= 0.5


def resolve_params(t: Template, given: dict[str, Any], lib: Library) -> dict[str, Any]:
    """Oletukset + annetut parametrit; tuntematon parametri, rajojen ulkopuolinen arvo tai tuntematon profiili →
    TemplateError."""
    allowed = {p.name: p for p in t.params}
    out = t.defaults()
    for k in sorted(given):
        v = given[k]
        if v is None:
            continue
        p = allowed.get(k)
        if p is None:
            raise TemplateError(f"Parametri {k} ei koske pohjamallia {t.id} (sallitut: {', '.join(allowed)}).", k)
        if p.kind == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise TemplateError(f"Parametrin {k} on oltava luku.", k)
            if (p.min is not None and v < p.min) or (p.max is not None and v > p.max):
                raise TemplateError(f"Parametri {k} = {v:g} on sallitun alueen {p.min:g}–{p.max:g} ulkopuolella "
                                    f"(pohjamalli {t.id}; mallikohtaiset rajat: list_templates).", k)
            if not on_step(p, float(v)):
                raise TemplateError(f"Parametri {k} = {v:g} ei ole moduulijaon mukainen: pohjamallissa {t.id} arvo on "
                                    f"{p.min:g} + k · {p.step:g} mm (esim. "
                                    + ", ".join(f"{p.min + i * p.step:g}" for i in range(3)) + ").", k)
            out[k] = float(v)
        elif p.kind == "choice":
            if v not in p.choices:
                raise TemplateError(f"Parametrin {k} arvo {v!r} ei ole sallittu ({', '.join(p.choices)}).", k)
            out[k] = v
        else:
            if not any(x.id == v for x in lib.profiles):
                raise TemplateError(f"Hirsiprofiilia '{v}' ei löydy kirjastosta.", k)
            out[k] = v
    if "size" in given and given["size"] is not None and t.variants:
        v = t.variant(out.get("size"))
        if v is not None:                      # kokovariantti asettaa mitat, ellei niitä annettu erikseen
            for k, val in (("width_mm", v.width_mm), ("depth_mm", v.depth_mm)):
                if given.get(k) is None:
                    out[k] = float(val)
    if not any(x.id == out.get("profile_id") for x in lib.profiles):
        raise TemplateError(f"Pohjamallin oletusprofiilia '{out.get('profile_id')}' ei löydy kirjastosta; anna "
                            "profile_id.", "profile_id")
    return out


def _apply_terrace_roof(b: Builder, p: dict) -> None:
    """Terassin katos (schema 1.6) pohjamallin terasseille. Lappeen jatke vain, jos terassi on kaltevan katon
    räystässivulla; muuten oma pulpetti (huomautus)."""
    kind = p.get("terrace_roof") or "none"
    if kind == "none":
        return
    if not b.spec.terraces:
        b.notes.append("terassin katosta ei lisätty: mallissa ei ole terassia (terassin syvyys 0)")
        return
    from .ops import ToolError
    for tr in b.spec.terraces:
        try:
            b.tool("set_terrace_roof", {"terrace_id": tr.id, "type": kind})
        except ToolError:
            if kind != "extension":
                raise
            b.tool("set_terrace_roof", {"terrace_id": tr.id, "type": "shed"})
            b.notes.append(f"terassin {tr.id} katos tehtiin omana pulpettina (lappeen jatke ei mahdollinen)")


def instantiate(template_id: str, given: dict[str, Any], base: BuildingSpec, lib: Library,
                run: Callable[[BuildingSpec, str, dict], BuildingSpec], name: Optional[str] = None
                ) -> tuple[BuildingSpec, str, list[str]]:
    """Rakentaa mallin `base`-speksin (id, valmistaja) päälle. Palauttaa (speksi, yhteenveto, huomiot)."""
    t = TEMPLATES.get(template_id)
    if t is None:
        raise TemplateError(f"Tuntematon pohjamalli: {template_id}.", "template_id")
    p = resolve_params(t, given, lib)
    p["_name"] = name or t.name
    p["_roof_structure"] = t.roof_structure
    b = Builder(base, lib, run)
    b.heater_explicit = given.get("heater_type") is not None
    t.build(p, b)
    _apply_terrace_roof(b, p)
    used = {k: v for k, v in p.items() if not k.startswith("_")}
    summary = (f"Luotiin pohjamallista {t.name} ({t.id}): "
               + ", ".join(f"{k} {v:g}" if isinstance(v, float) else f"{k} {v}" for k, v in used.items()) + ".")
    return b.spec, summary, b.notes

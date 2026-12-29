"""Validoidut työkalut (CLAUDE.md §12): puhtaat, deterministiset BuildingSpec-muunnokset.

Sama rajapinta palvelee käyttöliittymää (POST /api/projects/{id}/tools/{name}) ja AI:ta (tool calling).

- `TOOLS`: työkalujen määrittelyt (nimi, suomenkielinen kuvaus, JSON Schema, laji).
- `apply_tool(spec, name, args, *, confirm_locked=False, library=None) -> ToolOutcome` muokkaaville työkaluille
  (`kind == "mutate"`). Syötettä ei koskaan muuteta; palautetaan uusi spec.
- `validate_args(name, args)` validoi minkä tahansa työkalun argumentit (myös laskenta- ja estetyt työkalut).
- `blocked_error(name, production_blocked)` palauttaa estetyn työkalun virheen (NOT_IN_MVP / PRODUCTION_BLOCKED).

Lukitukset: seinän, aukon tai katon `locked = True` tai `BuildingSpec.locked_fields`-polku. Muutospolut
ovat id-pohjaisia, esim. `floors[F0].walls[W1].profile_id`, `floors[F0].openings[O1].offset_mm`,
`roof.pitch_deg`, `target_wall_height_mm`, `terraces[T1]`. `locked_fields`-polku lukitsee itsensä ja kaikki
alipolkunsa (esim. `roof` lukitsee `roof.pitch_deg`:n). Aukon muutos lukitulla seinällä on lukittu muutos.
Lukitun kohteen muutos → `ToolError("LOCKED_FIELD")`, ellei `confirm_locked=True`.

Muutos palauttaa hyväksyntätilan luonnokseksi (CLAUDE.md §14: muutokset mitätöivät hyväksynnät).
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated, Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .geometry.footprint import ShapeError, centerline_loop, make_shape, polygon_area
from .geometry.polygons import dedupe, exterior_loop, inside_tol, is_simple, overlap_area_orthogonal, polygon_within
from .components import (FIXTURE_CATEGORY, OPENING_CATEGORY, find_component, find_roofing_color,
                         list_components as _list_components)
from .fittings import FIXTURE_PARAMS
from .foundation import DEFAULT_HEIGHT_MM, LEGACY_TYPE, SYSTEM_NAMES_FI as FOUNDATION_NAMES_FI
from .library import load_library
from .countries import get_country, ground_snow_load_source, ground_snow_load_values
from .model import (Beam, BuildingSpec, Column, CornerType, DesignStatus, DoorProduct, Finish, Fixture, FixtureKind,
                    Floor, Footprint, Foundation, FoundationSystem, FootprintShape, Issue, Library, Loft, LoftAccess, Opening, OpeningKind, Point2, Roof,
                    TerraceRoof,
                    RoofingProduct, RoofStructure, RoofStructureSystem, RoofType, RoofWing, Room, Severity, Terrace,
                    Wall, WallKind, WindowProduct, SITE_COORD_MAX, DataStatus, Site, SiteArea, SiteBuilding, Terrain,
                    TerrainPoint)
from .structure import SYSTEM_NAMES_FI, structural_of
from .templates import TEMPLATE_IDS, TemplateError, instantiate as _instantiate_template, \
    list_templates as _list_templates
from .logs.corners import CORNER_NAMES_FI
from .validate import prepare, validate_spec

__all__ = ["ToolDef", "TOOLS", "ToolError", "ToolOutcome", "apply_tool", "validate_args", "blocked_error",
           "DEFAULT_EXTERIOR_PROFILE", "DEFAULT_INTERIOR_PROFILE", "LIMITS", "COST_EXTRA_KEYS", "opening_errors",
           "has_control_chars", "run_list_components", "run_list_templates"]

DEFAULT_EXTERIOR_PROFILE = "vaara-stabil-202x260"
DEFAULT_INTERIOR_PROFILE = "vaara-stabil-110x210"
TOL = 1.0  # mm, pisteiden yhtenevyys (sama kuin geometria)
COORD_MAX = 100_000.0   # mm, kaikkien koordinaattien itseisarvon yläraja (yhteinen rajaus, BUG-003)

# Rakenteen kovat katot (SEC-001). Muutos, joka ylittää katon (ja kasvattaa määrää), hylätään VALIDATION_ERRORilla.
LIMITS: dict[str, float] = {
    "walls": 60,                 # seiniä per speksi (kaikki kerrokset)
    "openings": 200,             # aukkoja per speksi
    "rooms": 40,                 # huoneita per speksi
    "terraces": 10,              # terasseja per speksi
    "fixtures": 50,              # kalusteita (savupiiput, kiukaat, lauteet) per speksi (schema 1.2)
    "columns": 60,               # pilareita per speksi (schema 1.4)
    "beams": 60,                 # palkkeja per speksi (schema 1.4)
    "wall_length_mm": 30_000,    # yksittäisen seinän keskilinjan enimmäispituus
    "extent_mm": 40_000,         # seinien ja terassien ulottuma (x- ja y-suunnassa)
    "min_terrace_area_mm2": 10_000,   # 0,01 m²: tätä pienempi terassi on surkastunut (BUG-012)
    "min_room_area_mm2": 500_000,     # 0,5 m²: tätä pienempi huone on surkastunut (BUG-018)
}
ROOM_INSIDE_TOL_MM = 50.0      # huoneen monikulmio saa ylittää sisäpinnan enintään näin paljon (BUG-018)
TERRACE_OVERLAP_TOL_MM = 10.0  # terassi saa limittyä rakennuksen ulkoääriviivan kanssa enintään näin paljon (BUG-018)
INTERIOR_WALL_TOL_MM = 1.0     # väliseinän pisteiden toleranssi ulkoääriviivaan (BUG-022)
MAX_EXTRA_QUANTITY = 100_000.0   # calculate_costs.extras: määrän yläraja (BUG-004)
COST_EXTRA_KEYS = ("roof", "terrace", "floor", "foundation", "insulation", "accessories", "hvac_electrical", "labour",
                   "packaging", "transport")

# Ohjausmerkit (C0 paitsi tab/LF/CR, sekä DEL). NUL kaataisi PostgreSQL:n tekstikentät (BUG-006).
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def has_control_chars(v: Any) -> bool:
    """True, jos merkkijonossa tai sisäkkäisen rakenteen (dict/list) avaimissa/arvoissa on kiellettyjä ohjausmerkkejä."""
    if isinstance(v, str):
        return bool(_CTRL_RE.search(v))
    if isinstance(v, dict):
        return any(has_control_chars(k) or has_control_chars(x) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return any(has_control_chars(x) for x in v)
    return False

ToolKind = Literal["mutate", "compute", "blocked"]


# ------------------------------------------------------------------ perustyypit

class ToolError(Exception):
    """Työkalun virhe. code: UNKNOWN_TOOL, VALIDATION_ERROR, LOCKED_FIELD, NOT_FOUND, NOT_IN_MVP, PRODUCTION_BLOCKED."""

    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = details


@dataclass(frozen=True)
class ToolDef:
    name: str
    description: str          # suomeksi, AI:lle ja käyttöliittymälle
    input_schema: dict        # JSON Schema (Pydantic-argumenttimallista, $ref:t avattu)
    kind: ToolKind
    args_model: type[BaseModel] = field(repr=False, compare=False, default=None)  # type: ignore[assignment]


@dataclass
class ToolOutcome:
    spec: BuildingSpec
    changed_paths: list[str]
    summary: str              # suomenkielinen yhden rivin yhteenveto
    issues: list[Issue] = field(default_factory=list)   # työkalun omat huomautukset (esim. FOOTPRINT_CLEARED, info)


class _A(BaseModel):
    """Kaikkien argumenttimallien pohja: ei ylimääräisiä kenttiä, ei NaN/Infinity-lukuja, ei ohjausmerkkejä."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @field_validator("*", mode="after")
    @classmethod
    def _no_control_chars(cls, v: Any) -> Any:
        if has_control_chars(v):
            raise ValueError("teksti sisältää kiellettyjä ohjausmerkkejä (esim. NUL)")
        return v


Coord = Annotated[float, Field(ge=-COORD_MAX, le=COORD_MAX, allow_inf_nan=False, description="mm")]


class P2(_A):
    x: Coord
    y: Coord


def _id_field():
    return Field(default=None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$",
                 description="Valinnainen tunniste; oletuksena seuraava vapaa")


# ------------------------------------------------------------------ argumenttimallit: muokkaavat

class CreateBuildingArgs(_A):
    width_mm: float = Field(ge=2000, le=30000, description="Ulkoleveys x-suunnassa (seinien ulkopinnat), mm. "
                                                           "L/T/U: kokonaisleveys")
    depth_mm: float = Field(ge=2000, le=30000, description="Ulkosyvyys y-suunnassa (seinien ulkopinnat), mm. "
                                                           "L/T/U: kokonaissyvyys")
    shape: Literal["rectangle", "L", "T", "U"] = Field(
        "rectangle", description="Pohjamuoto: rectangle (oletus), L, T tai U. L/T/U: päärunko + siivet, jotka ulkonevat "
                                 "suuntaan wing_direction; harjakatto siivittäin (ristipääty, kattolaaksot).")
    main_depth_mm: Optional[float] = Field(None, ge=1500, le=30000, description=(
        "L/T/U: päärungon syvyys siipien suunnassa (ulkopinnat), mm. Siipi ulkonee kokonaismitta − main_depth_mm."))
    wing_width_mm: Optional[float] = Field(None, ge=1500, le=30000, description=(
        "L/T/U: siiven leveys päärungon suunnassa (ulkopinnat), mm. U: molemmat siivet."))
    wing_position: Optional[Literal["left", "right"]] = Field(None, description=(
        "L: siipi päärungon vasemmassa (pienempi koordinaatti: länsi tai etelä, oletus) tai oikeassa päässä"))
    wing_offset_mm: Optional[float] = Field(None, ge=0, le=30000, description=(
        "T: siiven reunan etäisyys päärungon alusta, mm (oletus: keskellä)"))
    wing_direction: Literal["north", "south", "east", "west"] = Field(
        "north", description="L/T/U: suunta, johon siivet ulkonevat päärungosta (north = +y)")
    target_wall_height_mm: float = Field(2600, ge=1000, le=6000, description="Tavoiteseinäkorkeus, mm")
    exterior_profile_id: str = Field(DEFAULT_EXTERIOR_PROFILE, description="Ulkoseinien hirsiprofiili (kirjaston id)")
    corner_type: CornerType = Field(CornerType.cross, description=("Nurkkatyyppi: cross = ristinurkka (päät ulkonevat), short = lyhytnurkka, miter = jiirinurkka, "
                  "dovetail = lohenpyrstönurkka, city = citynurkka (piilosalvos). Muut kuin cross ovat tasanurkkia."))
    roof_pitch_deg: float = Field(30, gt=0, lt=60, description="Kattokaltevuus, astetta")
    ridge_axis: Optional[Literal["x", "y"]] = Field(
        None, description="Harjan suunta (suorakaide; oletus y). L/T/U: määräytyy muodosta (päärungon harja "
                          "päärungon suuntaan, siipien harjat kohtisuoraan).")
    name: Optional[str] = Field(None, max_length=200)

    @model_validator(mode="after")
    def _shape_params(self):
        extra = {"main_depth_mm": self.main_depth_mm, "wing_width_mm": self.wing_width_mm,
                 "wing_position": self.wing_position, "wing_offset_mm": self.wing_offset_mm}
        if self.shape == "rectangle":
            given = [k for k, v in extra.items() if v is not None]
            if given:
                raise ValueError(f"parametrit {', '.join(given)} koskevat vain muotoja L, T ja U")
        else:
            if self.main_depth_mm is None or self.wing_width_mm is None:
                raise ValueError(f"muoto {self.shape} vaatii main_depth_mm ja wing_width_mm")
            if self.wing_position is not None and self.shape != "L":
                raise ValueError("wing_position koskee vain L-muotoa")
            if self.wing_offset_mm is not None and self.shape != "T":
                raise ValueError("wing_offset_mm koskee vain T-muotoa")
        return self


class UpdateDimensionsArgs(_A):
    width_mm: Optional[float] = Field(None, ge=2000, le=30000, description="Uusi ulkoleveys (x), mm")
    depth_mm: Optional[float] = Field(None, ge=2000, le=30000, description="Uusi ulkosyvyys (y), mm")
    target_wall_height_mm: Optional[float] = Field(None, ge=1000, le=6000, description="Uusi tavoiteseinäkorkeus, mm")
    opening_policy: Literal["reject", "relocate", "remove"] = Field(
        "reject", description="Mitä tehdään aukoille, jotka muutoksen jälkeen eivät olisi kelvollisia (osuvat liitokseen, "
                              "ulottuvat seinän yli tai päällekkäin): reject = muutos hylätään ja aukot luetellaan "
                              "(oletus), relocate = aukko siirretään samalla seinällä lähimpään kelvolliseen kohtaan "
                              "(50 mm askelin), remove = aukko poistetaan. Siirrot ja poistot kerrotaan yhteenvedossa.")

    @model_validator(mode="after")
    def _any(self):
        if self.width_mm is None and self.depth_mm is None and self.target_wall_height_mm is None:
            raise ValueError("anna vähintään yksi: width_mm, depth_mm tai target_wall_height_mm")
        return self


class CreateRoomArgs(_A):
    name: str = Field(min_length=1, max_length=100)
    function: Optional[str] = Field(None, max_length=60, description="esim. sauna, makuuhuone, olohuone")
    polygon: list[P2] = Field(min_length=3, max_length=64, description="Sisäpinnan monikulmio, mm")
    floor_id: Optional[str] = None
    id: Optional[str] = _id_field()


class UpdateRoomArgs(_A):
    room_id: str
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    function: Optional[str] = Field(None, max_length=60)
    polygon: Optional[list[P2]] = Field(None, min_length=3, max_length=64)


class AddWallArgs(_A):
    start: P2
    end: P2
    kind: WallKind = WallKind.interior
    profile_id: Optional[str] = Field(None, description="Oletus: väliseinä 110×210, ulkoseinä 202×260")
    floor_id: Optional[str] = None
    id: Optional[str] = _id_field()


class AddInteriorWallArgs(_A):
    start: P2 = Field(description="Keskilinjan alkupiste, mm")
    end: P2 = Field(description="Keskilinjan loppupiste, mm")
    profile_id: Optional[str] = Field(None, description="Oletus väliseinä vaara-stabil-110x210")
    snap_mm: float = Field(300, ge=0, le=1000, description=(
        "Pää kiinnitetään lähimmän kohtisuoran seinän keskilinjaan, jos se on enintään näin kaukana seinän "
        "suunnassa (T-liitos). 0 = ei kiinnitystä."))
    require_attached: bool = Field(True, description=(
        "True: molempien päiden on liityttävä seinään (T-liitos tai nurkka), muuten virhe. False: vapaa pää sallittu."))
    floor_id: Optional[str] = None
    id: Optional[str] = _id_field()


class RemoveWallArgs(_A):
    wall_id: str
    remove_openings: bool = Field(True, description="Poista seinän aukot samalla (False: virhe, jos seinällä on aukkoja)")
    allow_exterior: bool = Field(False, description=(
        "Ulkoseinän poisto avaa ulkokehän; se sallitaan vain, kun tämä on true (käyttäjän nimenomainen pyyntö). "
        "Pohjamuoto (footprint) muuttuu vapaaksi. Muuta mieluummin rakennuksen muotoa tai mittoja."))
    keep_roof_outline: bool = Field(False, description=(
        "Avoin sivu (esim. katos): katto säilyy alkuperäisen suorakaiteen mukaisena (katon siipi tallennetaan). "
        "Vaatii allow_exterior: true ja suorakulmaisen rakennuksen. Avoin sivu tuetaan pilareilla ja palkilla "
        "(add_column, add_beam purpose open_space); vaatii rakennesuunnittelijan mitoituksen."))


class UpdateWallArgs(_A):
    wall_id: str
    start: Optional[P2] = None
    end: Optional[P2] = None
    kind: Optional[WallKind] = None
    profile_id: Optional[str] = None


class SetLogProfileArgs(_A):
    wall_id: str = Field(description="Seinän id tai 'all_exterior' / 'all_interior'")
    profile_id: str = Field(description="Kirjaston hirsiprofiili, esim. vaara-stabil-202x260")


class _OpeningBase(_A):
    wall_id: str
    offset_mm: float = Field(ge=0, le=30000, description="Etäisyys seinän alusta aukon reunaan keskilinjalla, mm")
    product_ref: Optional[str] = Field(None, max_length=100)
    id: Optional[str] = _id_field()


class AddWindowArgs(_OpeningBase):
    width_mm: float = Field(1200, ge=200, le=6000)
    height_mm: float = Field(1200, ge=200, le=3000)
    sill_mm: float = Field(900, ge=0, le=8000, description="Alareunan korkeus z=0:sta (yli seinän yläpinnan vain parven/yläkerran päätyikkunalle, schema 1.6)")


class AddDoorArgs(_OpeningBase):
    width_mm: float = Field(1000, ge=500, le=4000)
    height_mm: float = Field(2100, ge=1500, le=3000)
    sill_mm: float = Field(0, ge=0, le=1000)


class MoveOpeningArgs(_A):
    opening_id: str
    offset_mm: float = Field(ge=0, le=30000)
    wall_id: Optional[str] = Field(None, description="Valinnainen: siirrä toiselle seinälle")


class UpdateOpeningArgs(_A):
    opening_id: str
    width_mm: Optional[float] = Field(None, ge=200, le=6000)
    height_mm: Optional[float] = Field(None, ge=200, le=3000)
    sill_mm: Optional[float] = Field(None, ge=0, le=8000)
    offset_mm: Optional[float] = Field(None, ge=0, le=30000)
    product_ref: Optional[str] = Field(None, max_length=100)


class RemoveOpeningArgs(_A):
    opening_id: str


class SetRoofTypeArgs(_A):
    type: RoofType
    ridge_axis: Optional[Literal["x", "y"]] = None
    overhang_mm: Optional[float] = Field(None, ge=0, le=2000)
    shed_high_side: Optional[Literal["min", "max"]] = Field(
        None, description="Pulpetti: korkea räystäs harjaa vastaan kohtisuoran akselin pienemmällä (min) tai suuremmalla "
                          "(max, oletus) koordinaatilla")
    gable_logs: Optional[bool] = Field(None, description=(
        "Päätykolmiot hirttä (true, oletus) vai muuta rakennetta / avoin pääty (false, esim. katos)"))


class SetRoofOverhangArgs(_A):
    overhang_mm: float = Field(ge=0, le=2000, description="Räystään vaakaulottuma seinän ulkopinnasta, mm")


class SetRoofPitchArgs(_A):
    pitch_deg: float = Field(gt=0, lt=60)


class AddTerraceArgs(_A):
    polygon: Optional[list[P2]] = Field(None, min_length=3, max_length=64, description="Terassin monikulmio, mm")
    x_mm: Optional[Coord] = Field(None, description="Suorakaiteen nurkka x (vaihtoehto monikulmiolle), mm")
    y_mm: Optional[Coord] = Field(None, description="Suorakaiteen nurkka y, mm")
    width_mm: Optional[float] = Field(None, gt=0, le=30000)
    depth_mm: Optional[float] = Field(None, gt=0, le=30000)
    level_mm: float = Field(0, ge=-2000, le=5000)
    id: Optional[str] = _id_field()

    @model_validator(mode="after")
    def _form(self):
        rect = (self.x_mm, self.y_mm, self.width_mm, self.depth_mm)
        if self.polygon is None and any(v is None for v in rect):
            raise ValueError("anna joko polygon tai x_mm, y_mm, width_mm ja depth_mm")
        if self.polygon is not None and any(v is not None for v in rect):
            raise ValueError("anna joko polygon tai suorakaide, ei molempia")
        if self.polygon is None:
            for v, d in ((self.x_mm, self.width_mm), (self.y_mm, self.depth_mm)):
                if abs(v + d) > COORD_MAX:
                    raise ValueError(f"terassi ulottuu koordinaattirajan ±{COORD_MAX:.0f} mm ulkopuolelle")
        return self


class UpdateTerraceArgs(_A):
    terrace_id: str
    polygon: Optional[list[P2]] = Field(None, min_length=3, max_length=64, description="Uusi monikulmio, mm")
    x_mm: Optional[Coord] = Field(None, description="Suorakaiteen nurkka x (vaihtoehto monikulmiolle), mm")
    y_mm: Optional[Coord] = Field(None, description="Suorakaiteen nurkka y, mm")
    width_mm: Optional[float] = Field(None, gt=0, le=30000)
    depth_mm: Optional[float] = Field(None, gt=0, le=30000)
    level_mm: Optional[float] = Field(None, ge=-2000, le=5000, description="Terassin korko z=0:sta, mm")

    @model_validator(mode="after")
    def _form(self):
        rect = (self.x_mm, self.y_mm, self.width_mm, self.depth_mm)
        if any(v is not None for v in rect) and any(v is None for v in rect):
            raise ValueError("suorakaiteelle anna kaikki: x_mm, y_mm, width_mm ja depth_mm")
        if self.polygon is not None and any(v is not None for v in rect):
            raise ValueError("anna joko polygon tai suorakaide, ei molempia")
        if self.polygon is None and rect[0] is None and self.level_mm is None:
            raise ValueError("anna vähintään yksi muutos: polygon, suorakaide tai level_mm")
        if rect[0] is not None:
            for v, d in ((self.x_mm, self.width_mm), (self.y_mm, self.depth_mm)):
                if abs(v + d) > COORD_MAX:
                    raise ValueError(f"terassi ulottuu koordinaattirajan ±{COORD_MAX:.0f} mm ulkopuolelle")
        return self


class RemoveTerraceArgs(_A):
    terrace_id: str


class SetCornerTypeArgs(_A):
    corner_type: CornerType = Field(description=("Nurkkatyyppi: cross = ristinurkka (päät ulkonevat), short = lyhytnurkka, miter = jiirinurkka, "
                  "dovetail = lohenpyrstönurkka, city = citynurkka (piilosalvos). Muut kuin cross ovat tasanurkkia."))
    corner_overhang_mm: Optional[float] = Field(None, ge=0, le=1000,
                                                description="Ristinurkan ulkonema ulkopinnasta, mm (vain cross)")


class SetFoundationArgs(_A):
    system: Optional[FoundationSystem] = Field(description=(
        "Perustus: slab = maanvarainen laatta, strip = antura ja sokkeli + laatta, crawl_space = ryömintätilainen, "
        "piers = pilariperustus, screw_piles = ruuvipaalut; null = ei valittu (ei hinnassa)"))
    height_mm: Optional[float] = Field(None, ge=100, le=1500, description=(
        "Näkyvä korkeus maanpinnasta alimman hirren alapintaan, mm; null = perustustavan luonnosoletus"))


class SetLockArgs(_A):
    target: Literal["wall", "opening", "roof", "field", "fixture"]
    id: Optional[str] = Field(None, description="Seinän, aukon tai kalusteen id (target wall/opening/fixture)")
    path: Optional[str] = Field(None, max_length=200, description="Lukittava polku (target field), esim. roof.pitch_deg")
    locked: bool = True


# ------------------------------------------------------------------ argumenttimallit: komponentit (schema 1.2)

def _ref_field(desc: str):
    return Field(None, min_length=1, max_length=100, description=desc)


class SetOpeningProductArgs(_A):
    opening_id: str
    product_ref: Optional[str] = Field(..., min_length=1, max_length=100,
                                       description="Komponenttikirjaston tuote (ikkuna: windows, ovi: doors); "
                                                   "null poistaa tuotteen")
    resize: bool = Field(False, description="true: aukon leveys ja korkeus tuotteen mitoista (kiinteä koko) tai "
                                            "rajattuna tuotteen mittasarjaan (size_range)")


class SetOpeningTrimArgs(_A):
    opening_id: str
    exterior_ref: Optional[str] = _ref_field("Ulkovuorilauta (trims); null poistaa, puuttuva kenttä = ei muutosta")
    interior_ref: Optional[str] = _ref_field("Sisävuorilauta (trims); väliseinällä molemmille puolille; null poistaa")


class FixtureParamsArgs(_A):
    length_mm: Optional[float] = Field(None, ge=300, le=10000, description="Laude: pituus")
    depth_mm: Optional[float] = Field(None, ge=200, le=1500, description="Laude: ylimmän tason syvyys")
    tiers: Optional[int] = Field(None, ge=1, le=5, description="Laude: tasojen määrä")
    top_bench_height_mm: Optional[float] = Field(None, ge=300, le=2500, description="Laude: ylimmän tason korkeus")
    step_rise_mm: Optional[float] = Field(None, ge=100, le=800, description="Laude: tasojen välinen nousu")
    lower_depth_mm: Optional[float] = Field(None, ge=150, le=1000, description="Laude: alempien tasojen syvyys")
    ceiling_height_mm: Optional[float] = Field(None, ge=1500, le=5000,
                                               description="Kiuas/laude: saunan sisäkorkeus (oletus seinien yläpinta)")
    height_mm: Optional[float] = Field(None, ge=500, le=30000, description="Savupiippu: kokonaiskorkeus z=0:sta")
    shape: Optional[Literal["straight", "l_shape", "u_shape", "stepped"]] = Field(
        None, description="Laude: muoto (suora, L, U, porraslaude askelmalla); oletus tuotteen tyypistä")
    wing_length_mm: Optional[float] = Field(None, ge=600, le=6000,
                                            description="L/U-laude: siiven pituus takaseinästä mitattuna")
    wing_side: Optional[Literal["left", "right"]] = Field(None, description="L-laude: siiven puoli (vasen = paikallinen −x)")
    step_depth_mm: Optional[float] = Field(None, ge=150, le=600, description="Porraslaude: askelman syvyys")


class AddFixtureArgs(_A):
    kind: FixtureKind = Field(description="chimney = savupiippu, sauna_heater = kiuas, sauna_bench = laude")
    product_ref: Optional[str] = _ref_field("Tuote (chimneys / sauna_heaters / sauna_benches); pakollinen "
                                            "savupiipulle ja kiukaalle, laude voi olla parametrinen")
    room_id: Optional[str] = Field(None, max_length=40, description="Huone; oletus päätellään sijainnista")
    x_mm: Coord = Field(description="Pohjaprojektion keskipiste x, mm")
    y_mm: Coord = Field(description="Pohjaprojektion keskipiste y, mm")
    rotation_deg: Literal[0, 90, 180, 270] = Field(0, description="Etupuoli: 0 etelään, 90 itään, 180 pohjoiseen, "
                                                                  "270 länteen")
    params: Optional[FixtureParamsArgs] = None
    floor_id: Optional[str] = None
    id: Optional[str] = _id_field()


class UpdateFixtureArgs(_A):
    fixture_id: str
    product_ref: Optional[str] = _ref_field("Uusi tuote; null poistaa (vain laude)")
    room_id: Optional[str] = Field(None, max_length=40, description="null = päätellään sijainnista")
    x_mm: Optional[Coord] = None
    y_mm: Optional[Coord] = None
    rotation_deg: Optional[Literal[0, 90, 180, 270]] = None
    params: Optional[FixtureParamsArgs] = Field(None, description="Yhdistetään nykyisiin; null-arvo poistaa parametrin")


class RemoveFixtureArgs(_A):
    fixture_id: str


class SetSaunaBenchArgs(_A):
    room_id: str = Field(max_length=40, description="Löylyhuone (suorakaide)")
    shape: Literal["straight", "l_shape", "u_shape", "stepped"] = Field(
        "straight", description="straight = suora, l_shape = L (kulma), u_shape = U, stepped = porraslaude askelmalla")
    tiers: Optional[int] = Field(None, ge=1, le=3, description="Tasojen määrä (oletus laudetuotteesta)")
    wall: Optional[Literal["n", "e", "s", "w"]] = Field(
        None, description="Seinä, jolle laude sijoitetaan (oletus nykyisen lauteen seinä, muuten ensimmäinen vapaa)")
    wing_side: Optional[Literal["left", "right"]] = Field(None, description="L-laude: siiven puoli (oletus vapaa puoli)")
    wing_length_mm: Optional[float] = Field(None, ge=600, le=6000,
                                            description="L/U: siiven pituus (oletus pisin, joka mahtuu)")
    product_ref: Optional[str] = _ref_field("Laudetuote (sauna_benches); oletus kirjaston generic-<muoto>")
    floor_id: Optional[str] = None


class PlaceWindowArgs(_A):
    wall_id: str = Field(description="Ulkoseinä")
    room_id: Optional[str] = Field(None, max_length=40, description="Rajaa sijainnin huoneen kohdalle seinällä")
    width_mm: float = Field(900, ge=200, le=6000)
    height_mm: float = Field(900, ge=200, le=3000)
    sill_mm: Optional[float] = Field(None, ge=0, le=3000, description="Alareuna z=0:sta (oletus 900; laudeikkunalla "
                                                                       "ylin laude + luonnosväli)")
    bench_window: bool = Field(False, description="Laudeikkuna: alareuna ylimmän lauteen yläpuolelle, lauteen kohdalle")
    product_ref: Optional[str] = Field(None, max_length=100)
    id: Optional[str] = _id_field()


ComponentCategoryName = Literal["windows", "doors", "trims", "chimneys", "sauna_heaters", "sauna_benches",
                                "finishes", "roofing", "wall_stain", "interior_stain"]


class ListComponentsArgs(_A):
    category: ComponentCategoryName
    type: Optional[str] = Field(None, max_length=40, description="Esim. wood / electric (kiuas), exterior (ovi)")
    manufacturer: Optional[str] = Field(None, max_length=100)
    status: Optional[str] = Field(None, max_length=40, description="Esim. verified / preliminary")
    use: Optional[str] = Field(None, max_length=40, description="Vuorilauta: exterior / interior")
    min_power_kw: Optional[float] = Field(None, ge=0, le=100)
    max_power_kw: Optional[float] = Field(None, ge=0, le=100)
    room_volume_m3: Optional[float] = Field(None, ge=0, le=1000,
                                            description="Kiuas: room_min_m3 ≤ tilavuus ≤ room_max_m3")
    width_mm: Optional[float] = Field(None, ge=100, le=10000, description="Ikkuna/ovi: sopii leveyteen")
    height_mm: Optional[float] = Field(None, ge=100, le=10000, description="Ikkuna/ovi: sopii korkeuteen")
    subcategory: Optional[str] = Field(None, max_length=40, description="Pintakäsittely: wall_stain / interior_stain "
                                                                        "(tuotteen category-kenttä)")
    pitch_deg: Optional[float] = Field(None, ge=0, le=90, description="Kate: sallii tämän kattokaltevuuden "
                                                                      "(min_pitch_deg…max_pitch_deg)")
    color: Optional[str] = Field(None, min_length=1, max_length=60,
                                 description="Pintakäsittely/kate: värikoodin tai -nimen osa")
    limit: int = Field(50, ge=1, le=200)


# ------------------------------------------------------------------ argumenttimallit: pintakäsittely ja kate (1.3)

class SetWallFinishArgs(_A):
    exterior_stain_ref: Optional[str] = _ref_field("Ulkoseinien kuullote (finishes, wall_stain); null poistaa, "
                                                   "puuttuva kenttä = ei muutosta")
    interior_stain_ref: Optional[str] = _ref_field("Sisäseinien kuullote (finishes, interior_stain); null poistaa")


class SetRoofMaterialArgs(_A):
    roof_material_ref: Optional[str] = Field(..., min_length=1, max_length=100,
                                             description="Katemateriaali (roofing); null poistaa katteen ja värin")
    color_code: Optional[str] = Field(None, min_length=1, max_length=60,
                                      description="Katteen värikoodi (tuotteen colors[].code); puuttuva = säilytetään, "
                                                  "jos sama koodi löytyy uudelta tuotteelta")


# ------------------------------------------------------------------ argumenttimallit: kantavat rakenteet (1.4)

_SectionRef = Annotated[str, Field(min_length=1, max_length=60)]
_Purpose = Optional[Literal["terrace_canopy", "open_space", "ridge_support", "other"]]


class SetRoofStructureArgs(_A):
    system: RoofStructureSystem = Field(description=(
        "trusses = NR-kattoristikot (ristikkovalmistaja mitoittaa), rafters = kattoparret + harjapalkki (tasakatossa "
        "vasat), purlins = orret hirsipäätyjen varassa (harja- ja pulpettikatto), none = ei kantavaa rakennetta"))
    spacing_mm: Optional[float] = Field(None, ge=300, le=2400, description=(
        "k-jako mm (esim. 600/900/1200); orsilla orsien enimmäisväli lappeen suunnassa. null = kirjaston luonnosoletus"))
    member_section: Optional[_SectionRef] = Field(None, description="Kattoparret/vasat (rakennekirjaston id, esim. "
                                                                    "c24-48x198); ei ristikoille")
    ridge_section: Optional[_SectionRef] = Field(None, description="Harjapalkki (rafters) tai harjaorsi (purlins)")
    purlin_section: Optional[_SectionRef] = Field(None, description="Orret (purlins), esim. gl30c-115x270")
    sheathing: Optional[Literal["boards", "battens", "none"]] = Field(
        None, description="Aluslaudoitus (boards), ruoteet (battens) tai ei (none); puuttuva = ennallaan/oletus boards")
    underlay: Optional[Literal["membrane", "none"]] = Field(None, description="Aluskate (membrane) tai ei (none)")
    snow_load_kn_m2: Optional[float] = Field(None, gt=0, le=10, description=(
        "Maan ominaislumikuorma s_k kN/m² VAIN käyttäjän/suunnittelijan syöttämänä (vaatii snow_load_source). "
        "Suomessa arvo valitaan YM:n asetuksen 6/16 kartasta joukosta 2.0, 2.5, 2.75, 3.0, 3.5; ohjelma ei päättele "
        "arvoa paikkakunnasta. null yhdessä snow_load_source: null kanssa poistaa arvon."))
    snow_load_source: Optional[str] = Field(None, min_length=1, max_length=200)
    snow_load_country: Optional[str] = Field(None, pattern=r"^[A-Z]{2}$", description=(
        "Maa (ISO 3166-1 alpha-2), jonka kansallisen liitteen arvojoukkoa vasten s_k tarkistetaan; null = projektin "
        "maa"))
    wind_terrain: Optional[Literal["0", "I", "II", "III"]] = Field(None, description=(
        "Tuulen maastoluokka käyttäjän valitsemana (0 meri, I järvi/aukea, II maaseutu, III metsä/asutus). Yhdessä "
        "lumikuorman kanssa laskee alustavan mitoituksen; ei korvaa rakennesuunnittelijaa."))


class AddColumnArgs(_A):
    id: Optional[str] = _id_field()
    x_mm: Coord
    y_mm: Coord
    base_z_mm: float = Field(0, ge=-5000, le=20000, description="Alapään korko z=0:sta (perustuksen yläpinta), mm")
    height_mm: Optional[float] = Field(None, gt=0, le=10000, description=(
        "Pilarin korkeus; null = automaattinen (tuettavan palkin alapinta / kattolinja / seinän yläpinta)"))
    section_id: _SectionRef = Field(description="Rakennekirjaston pilaripoikkileikkaus (uses: column), esim. gl30c-140x140")
    purpose: _Purpose = None


class AddBeamArgs(_A):
    id: Optional[str] = _id_field()
    start: P2
    end: P2
    top_z_mm: Optional[float] = Field(None, ge=-5000, le=20000, description="Yläpinnan korko; null = ulkoseinien yläpinta")
    section_id: _SectionRef = Field(description="Rakennekirjaston palkkipoikkileikkaus (uses: beam), esim. gl30c-90x270")
    support_ids: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field([], max_length=10, description=(
        "Tukevat pilarit tai seinät (id:t)"))
    purpose: _Purpose = None


class UpdateStructuralMemberArgs(_A):
    member_id: str = Field(min_length=1, max_length=40, description="Pilarin tai palkin id (columns/beams)")
    x_mm: Optional[Coord] = None
    y_mm: Optional[Coord] = None
    base_z_mm: Optional[float] = Field(None, ge=-5000, le=20000)
    height_mm: Optional[float] = Field(None, gt=0, le=10000)
    start: Optional[P2] = None
    end: Optional[P2] = None
    top_z_mm: Optional[float] = Field(None, ge=-5000, le=20000)
    section_id: Optional[_SectionRef] = None
    support_ids: Optional[list[Annotated[str, Field(min_length=1, max_length=40)]]] = Field(None, max_length=10)
    purpose: _Purpose = None


class RemoveStructuralMemberArgs(_A):
    member_id: str = Field(min_length=1, max_length=40)


# ------------------------------------------------------------------ argumenttimallit: parvi, polviseinä, katos (1.6)

class LoftAccessArgs(_A):
    kind: Literal["ladder", "stair"] = Field("ladder", description="ladder = tikkaat, stair = porras")
    x_mm: Coord = Field(description="Kulkuaukon (varauksen) keskipiste x, mm")
    y_mm: Coord = Field(description="Keskipiste y, mm")
    size_x_mm: float = Field(gt=0, le=6000, description="Varauksen mitta x-suunnassa, mm")
    size_y_mm: float = Field(gt=0, le=6000, description="Varauksen mitta y-suunnassa, mm")


class LoftRoomArgs(_A):
    id: Optional[str] = _id_field()
    name: str = Field(min_length=1, max_length=100)
    function: Optional[str] = Field(None, max_length=60)
    polygon: list[P2] = Field(min_length=3, max_length=64, description="Sisäpinnan monikulmio parven tasolla, mm")


class SetLoftArgs(_A):
    kind: Optional[Literal["loft", "half_storey"]] = Field(None, description=(
        "loft = parvi osalle pohja-alaa (avoin reuna + kaide), half_storey = 1,5-kerroksen yläkerta koko sisäalalle"))
    side: Optional[Literal["start", "end", "full"]] = Field(None, description=(
        "Parven paikka harjan suunnassa: start = pienemmän koordinaatin pääty, end = suuremman, full = koko sisäala"))
    depth_mm: Optional[float] = Field(None, ge=600, le=30000, description="Parven syvyys päätyseinän sisäpinnasta, mm")
    floor_z_mm: Optional[float] = Field(None, gt=0, le=10000, description=(
        "Parven lattiapinnan korko z=0:sta, mm; puuttuva = alakerran seinäkorkeus + lattiarakenne"))
    joist_section: Optional[_SectionRef] = Field(None, description="Välipohjapalkit (rakennekirjasto, uses joist)")
    joist_spacing_mm: Optional[float] = Field(None, ge=300, le=1200)
    floor_build_up_mm: Optional[float] = Field(None, ge=0, le=500)
    roof_build_up_mm: Optional[float] = Field(None, ge=0, le=1000)
    railing: Optional[bool] = Field(None, description="Kaide parven avoimille reunoille (oletus true)")
    railing_height_mm: Optional[float] = Field(None, ge=600, le=1500)
    access_kind: Optional[Literal["ladder", "stair", "none"]] = Field(None, description=(
        "Kulku parvelle automaattisella sijoituksella (avoimen reunan keskelle / porrasaukko); none poistaa"))
    access: Optional[LoftAccessArgs] = Field(None, description="Kulkuaukko tarkasti (ohittaa access_kind-sijoituksen)")
    rooms: Optional[list[LoftRoomArgs]] = Field(None, max_length=12, description="Parven / yläkerran huoneet (korvaa)")


class SetKneeWallArgs(_A):
    knee_wall_mm: Optional[float] = Field(description=(
        "Polviseinä: ulkoseinien korotus alakerran tavoiteseinäkorkeuden yläpuolelle, mm (0–2500); 0 tai null poistaa"),
        ge=0, le=2500)


class SetTerraceRoofArgs(_A):
    terrace_id: str = Field(min_length=1, max_length=40)
    type: Literal["extension", "shed", "gable", "none"] = Field(description=(
        "extension = päärakennuksen lappeen jatke (vain räystässivulla), shed = oma pulpetti, gable = oma harja, "
        "none = poistaa katoksen"))
    pitch_deg: Optional[float] = Field(None, gt=0, lt=60, description="Kaltevuus; puuttuva = oletus (ei extension)")
    overhang_mm: Optional[float] = Field(None, ge=0, le=1500)
    eave_z_mm: Optional[float] = Field(None, gt=0, le=10000, description=(
        "Kiinnityskorko seinällä (pulpetin korkea reuna / harjakatoksen räystäslinja), mm; puuttuva = automaattinen"))
    post_section: Optional[_SectionRef] = None
    beam_section: Optional[_SectionRef] = None
    rafter_section: Optional[_SectionRef] = None
    post_spacing_mm: Optional[float] = Field(None, ge=600, le=6000)
    rafter_spacing_mm: Optional[float] = Field(None, ge=300, le=1500)


# ------------------------------------------------------------------ argumenttimallit: pohjamallit

class ListTemplatesArgs(_A):
    category: Optional[Literal["sauna", "outbuilding", "cottage", "garage", "storage", "office"]] = None


class CreateFromTemplateArgs(_A):
    template_id: Literal[TEMPLATE_IDS] = Field(description="Pohjamallin id (list_templates)")  # type: ignore[valid-type]
    name: Optional[str] = Field(None, max_length=200)
    width_mm: Optional[float] = Field(None, ge=1000, le=30000, description="Leveys (ulkomitta), mm")
    depth_mm: Optional[float] = Field(None, ge=1000, le=30000, description="Syvyys (ulkomitta), mm")
    target_wall_height_mm: Optional[float] = Field(None, ge=1000, le=6000)
    roof_pitch_deg: Optional[float] = Field(None, gt=0, lt=60)
    roof_type: Optional[Literal["gable", "shed", "flat"]] = None
    profile_id: Optional[str] = Field(None, max_length=100, description="Ulkoseinän hirsiprofiili")
    terrace_depth_mm: Optional[float] = Field(None, ge=0, le=10000)
    sauna_width_mm: Optional[float] = Field(None, ge=500, le=10000)
    sauna_depth_mm: Optional[float] = Field(None, ge=500, le=10000)
    wet_width_mm: Optional[float] = Field(None, ge=500, le=10000)
    wash_width_mm: Optional[float] = Field(None, ge=500, le=10000)
    bedroom_width_mm: Optional[float] = Field(None, ge=500, le=10000)
    main_depth_mm: Optional[float] = Field(None, ge=500, le=30000)
    wing_width_mm: Optional[float] = Field(None, ge=500, le=30000)
    door_width_mm: Optional[float] = Field(None, ge=500, le=6000)
    door_height_mm: Optional[float] = Field(None, ge=1500, le=6000)
    heater_type: Optional[Literal["wood", "electric"]] = None
    size: Optional[Literal["S", "M", "L", "XL", "XXL"]] = Field(
        None, description="Kokovariantti (mallit, joilla variants): asettaa leveyden ja syvyyden, ellei niitä anneta")
    own_entrance: Optional[Literal["no", "yes"]] = Field(None, description="Pesu-/kylpytuvan oma sisäänkäynti ulkoa")
    panorama_width_mm: Optional[float] = Field(None, ge=500, le=6000, description="Panoraamaikkunan leveys, mm")
    bath_depth_mm: Optional[float] = Field(None, ge=500, le=10000, description="Kylpyhuoneen sisäsyvyys, mm")
    # schema 1.6
    terrace_roof: Optional[Literal["none", "extension", "shed", "gable"]] = Field(None, description=(
        "Terassin katos (mallit, joilla terassi): extension = katon jatke (räystässivulla), shed, gable, none"))
    loft: Optional[Literal["yes", "no"]] = Field(None, description="Parvi (hirsihuvila-parvi)")
    knee_wall_mm: Optional[float] = Field(None, ge=0, le=2500, description="Polviseinä, mm (hirsihuvila-parvi)")


def _describe_template_limits() -> None:
    """BUG-032: mallikohtaiset parametrirajat työkaluskeeman kuvauksiin (JSON Schema pysyy yleisenä; AI näkee rajat)."""
    from .templates import TEMPLATES
    changed = False
    for name, fi in CreateFromTemplateArgs.model_fields.items():
        parts = []
        for t in TEMPLATES.values():
            for p in t.params:
                if p.name == name and p.kind == "number" and p.min is not None and p.max is not None:
                    parts.append(f"{t.id} {p.min:g}–{p.max:g}")
        if parts:
            base = (fi.description or name).split(" Mallikohtaiset rajat:")[0]
            fi.description = f"{base} Mallikohtaiset rajat: " + "; ".join(parts) + ". Yleinen skeemaraja on väljempi."
            changed = True
    if changed:
        CreateFromTemplateArgs.model_rebuild(force=True)


_describe_template_limits()


# ------------------------------------------------------------------ argumenttimallit: laskenta ja estetyt

class NoArgs(_A):
    pass


class CuttingArgs(_A):
    kerf_mm: Optional[float] = Field(None, ge=0, le=20)
    end_allowance_mm: Optional[float] = Field(None, ge=0, le=500)
    min_reusable_offcut_mm: Optional[float] = Field(None, ge=0, le=12200)
    stock_length_mm: Optional[float] = Field(None, ge=1000, le=20000)


ExtraKey = Literal["roof", "terrace", "floor", "foundation", "insulation", "accessories", "hvac_electrical", "labour",
                   "packaging", "transport"]


class CostArgs(_A):
    extras: Optional[dict[ExtraKey, Annotated[float, Field(ge=0, le=MAX_EXTRA_QUANTITY)]]] = Field(
        None, description="Lisärivien määrät (0–100 000): roof, terrace, floor, foundation, insulation, accessories, "
                          "hvac_electrical, labour, packaging, transport")


class QuotationArgs(_A):
    customer_name: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=2000)
    valid_days: int = Field(30, ge=1, le=365)
    margin_pct: Optional[float] = Field(None, ge=0, le=90, description="Yleinen kate % (vain yrityksen sisäinen käyttö)")
    vat_pct: Optional[float] = Field(None, ge=0, le=50, description="ALV % (oletus hinnaston/palvelun asetus)")
    terms: Optional[str] = Field(None, max_length=4000)
    internal_notes: Optional[str] = Field(None, max_length=2000)


class PurchaseOrderArgs(_A):
    delivery_address: Optional[str] = Field(None, max_length=500)
    requested_delivery_date: Optional[str] = Field(None, max_length=40)
    notes: Optional[str] = Field(None, max_length=2000)


class ManufacturingExportArgs(_A):
    format: Literal["json", "csv", "btlx", "dxf", "step", "ifc"] = "json"


# ------------------------------------------------------------------ apufunktiot

@lru_cache(maxsize=8)
def _default_library(manufacturer: str) -> Library:
    return load_library(manufacturer)


def _r(v: float) -> float:
    x = round(float(v), 1)
    return 0.0 if x == 0 else x


def _fmt(v: float) -> str:
    return f"{v:,.0f}".replace(",", " ")


def _profile_width(lib: Library, pid: str) -> float:
    for p in lib.profiles:
        if p.id == pid:
            return float(p.width_mm)
    raise ToolError("NOT_FOUND", f"Hirsiprofiilia '{pid}' ei löydy kirjastosta {lib.manufacturer} {lib.version}.")


def _floor(spec: BuildingSpec, floor_id: Optional[str]) -> Floor:
    if not spec.floors:
        raise ToolError("NOT_FOUND", "Rakennuksella ei ole kerroksia; luo rakennus ensin (create_building).")
    if floor_id is None:
        return spec.floors[0]
    for f in spec.floors:
        if f.id == floor_id:
            return f
    raise ToolError("NOT_FOUND", f"Kerrosta {floor_id} ei löydy.")


def _find_wall(spec: BuildingSpec, wall_id: str) -> tuple[Floor, Wall]:
    for f in spec.floors:
        for w in f.walls:
            if w.id == wall_id:
                return f, w
    raise ToolError("NOT_FOUND", f"Seinää {wall_id} ei löydy.")


def _find_opening(spec: BuildingSpec, opening_id: str) -> tuple[Floor, Opening]:
    for f in spec.floors:
        for o in f.openings:
            if o.id == opening_id:
                return f, o
    raise ToolError("NOT_FOUND", f"Aukkoa {opening_id} ei löydy.")


def _find_room(spec: BuildingSpec, room_id: str) -> tuple[Floor, Room]:
    for f in spec.floors:
        for r in f.rooms:
            if r.id == room_id:
                return f, r
    raise ToolError("NOT_FOUND", f"Huonetta {room_id} ei löydy.")


def _find_fixture(spec: BuildingSpec, fixture_id: str) -> tuple[Floor, Fixture]:
    for f in spec.floors:
        for x in f.fixtures:
            if x.id == fixture_id:
                return f, x
    raise ToolError("NOT_FOUND", f"Kalustetta {fixture_id} ei löydy.")


def _check_product(lib: Library, ref: str, want: str, what: str):
    """Tuote kirjastosta ja oikeasta kategoriasta; muuten VALIDATION_ERROR."""
    cat, item = find_component(lib, ref)
    if item is None:
        raise ToolError("VALIDATION_ERROR", f"Tuotetta '{ref}' ei löydy komponenttikirjastosta ({what}). "
                                            "Hae tuotteet työkalulla list_components.",
                        details=[{"loc": ["product_ref"], "type": "unknown_component"}])
    if cat != want:
        raise ToolError("VALIDATION_ERROR", f"Tuote '{ref}' on kategoriassa {cat}; {what} vaatii kategorian {want}.",
                        details=[{"loc": ["product_ref"], "type": "component_category"}])
    return item


def _wall_len(w: Wall) -> float:
    return abs(w.end.x - w.start.x) + abs(w.end.y - w.start.y)   # akselinsuuntainen


def _all_ids(spec: BuildingSpec) -> set[str]:
    ids: set[str] = set()
    for f in spec.floors:
        ids.add(f.id)
        ids |= {w.id for w in f.walls} | {o.id for o in f.openings} | {r.id for r in f.rooms}
        ids |= {x.id for x in f.fixtures}
    ids |= {t.id for t in spec.terraces}
    ids |= {c.id for c in spec.columns} | {b.id for b in spec.beams}
    if spec.site is not None:      # schema 1.5: tontin rakennukset ja rakennusalat
        ids |= {b.id for b in spec.site.buildings} | {a.id for a in spec.site.building_areas}
    return ids


def _next_id(spec: BuildingSpec, prefix: str, wanted: Optional[str] = None) -> str:
    ids = _all_ids(spec)
    if wanted is not None:
        if wanted in ids:
            raise ToolError("VALIDATION_ERROR", f"Tunniste {wanted} on jo käytössä.")
        return wanted
    n = 1
    while f"{prefix}{n}" in ids:
        n += 1
    return f"{prefix}{n}"


def _check_axis_aligned(start: P2 | Point2, end: P2 | Point2) -> None:
    dx, dy = abs(end.x - start.x), abs(end.y - start.y)
    if dx < TOL and dy < TOL:
        raise ToolError("VALIDATION_ERROR", "Seinän alku- ja loppupiste ovat samat.")
    if dx >= TOL and dy >= TOL:
        raise ToolError("VALIDATION_ERROR", "MVP tukee vain akselinsuuntaisia (x- tai y-suuntaisia) seiniä.")


def _check_opening_fits(spec: BuildingSpec, o: Opening) -> None:
    _, w = _find_wall(spec, o.wall_id)
    L = _wall_len(w)
    if o.offset_mm + o.width_mm > L + 0.05:
        raise ToolError("VALIDATION_ERROR",
                        f"Aukko {o.id} ({_fmt(o.offset_mm)}…{_fmt(o.offset_mm + o.width_mm)} mm) ei mahdu seinälle "
                        f"{w.id} (keskilinjan pituus {_fmt(L)} mm).")


# ------------------------------------------------------------------ rakennuksen ääriviivat (BUG-017/018/022)

def _outlines(spec: BuildingSpec, lib: Library, floor: Optional[Floor] = None
              ) -> Optional[tuple[list[tuple[float, float]], list[tuple[float, float]]]]:
    """(ulkopinnan, sisäpinnan) monikulmiot kerroksen ulkoseinistä tai None, jos ulkoseinät eivät muodosta yhtä
    suljettua akselinsuuntaista kehää (esim. avattu ulkokehä) tai profiili puuttuu kirjastosta."""
    f = floor if floor is not None else (spec.floors[0] if spec.floors else None)
    if f is None:
        return None
    widths = {p.id: float(p.width_mm) for p in lib.profiles}
    ext = []
    for w in f.walls:
        if w.kind != WallKind.exterior:
            continue
        t = widths.get(w.profile_id)
        if t is None:
            return None
        ext.append(((w.start.x, w.start.y), (w.end.x, w.end.y), t))
    return exterior_loop(ext, TOL) if ext else None


def _check_room_polygon(spec: BuildingSpec, lib: Library, f: Floor, poly: list[Point2], rid: str) -> None:
    """BUG-018: yksinkertainen monikulmio, ala ≥ 0,5 m² ja sisäpinnan sisällä (toleranssi ROOM_INSIDE_TOL_MM)."""
    pts = [(p.x, p.y) for p in poly]
    if not is_simple(pts):
        raise ToolError("VALIDATION_ERROR", f"Huoneen {rid} monikulmio leikkaa itseään tai sen kärjet ovat "
                                            "päällekkäin; anna kärjet järjestyksessä huoneen reunaa kiertäen.",
                        details=[{"loc": ["polygon"], "type": "self_intersecting"}])
    area = abs(polygon_area(pts))
    if area < LIMITS["min_room_area_mm2"]:
        raise ToolError("VALIDATION_ERROR", f"Huoneen {rid} pinta-ala on {area / 1e6:.2f} m² (vähintään "
                                            f"{LIMITS['min_room_area_mm2'] / 1e6:.1f} m²).",
                        details=[{"loc": ["polygon"], "type": "area_too_small"}])
    ol = _outlines(spec, lib, f)
    if ol is not None and not polygon_within(pts, ol[1], ROOM_INSIDE_TOL_MM):
        raise ToolError("VALIDATION_ERROR", f"Huone {rid} ulottuu rakennuksen sisäpinnan ulkopuolelle (toleranssi "
                                            f"{_fmt(ROOM_INSIDE_TOL_MM)} mm). Anna monikulmio ulkoseinien "
                                            "sisäpintojen sisältä.",
                        details=[{"loc": ["polygon"], "type": "outside_building"}])


def _check_terrace_polygon(spec: BuildingSpec, lib: Library, poly: list[Point2], tid: str) -> None:
    """BUG-018: terassi ei ole itseleikkaava eikä limity rakennuksen ulkoääriviivan kanssa (TERRACE_OVERLAP_TOL_MM)."""
    pts = [(p.x, p.y) for p in poly]
    if not is_simple(pts):
        raise ToolError("VALIDATION_ERROR", f"Terassin {tid} monikulmio leikkaa itseään tai sen kärjet ovat "
                                            "päällekkäin.", details=[{"loc": ["polygon"], "type": "self_intersecting"}])
    ol = _outlines(spec, lib)
    if ol is None:
        return
    ov = overlap_area_orthogonal(pts, ol[0], TERRACE_OVERLAP_TOL_MM)
    if ov > 100.0:      # mm²; reunaa vasten oleva terassi on sallittu
        raise ToolError("VALIDATION_ERROR", f"Terassi {tid} on päällekkäin rakennuksen kanssa ({ov / 1e6:.2f} m²). "
                                            "Sijoita terassi rakennuksen ulkopuolelle (voi olla seinää vasten).",
                        details=[{"loc": ["polygon"], "type": "overlaps_building"}])


def _check_interior_wall_inside(spec: BuildingSpec, lib: Library, f: Floor, w: Wall) -> None:
    """BUG-022: väliseinän keskilinja (päät, keskipiste ja koko jana) on rakennuksen ulkoääriviivan sisällä.
    Seinän pituusraja (SEC-001) tarkistetaan ensin, jotta virheilmoitus on sama kuin ennen."""
    L = _wall_len(w)
    if L > LIMITS["wall_length_mm"] + TOL:
        raise ToolError("VALIDATION_ERROR", f"Seinän enimmäispituus on {_fmt(LIMITS['wall_length_mm'])} mm "
                                            f"(olisi {_fmt(L)} mm).")
    ol = _outlines(spec, lib, f)
    if ol is None:
        return
    a, b = (w.start.x, w.start.y), (w.end.x, w.end.y)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    outer = ol[0]
    bad = [n for n, p in (("alkupää", a), ("keskikohta", mid), ("loppupää", b))
           if not inside_tol(p, outer, INTERIOR_WALL_TOL_MM)]
    if not bad and not polygon_within([a, b], outer, INTERIOR_WALL_TOL_MM):
        bad = ["osa keskilinjasta"]
    if bad:
        raise ToolError("VALIDATION_ERROR",
                        f"Väliseinä {w.id} on rakennuksen ulkopuolella ({', '.join(bad)}). Väliseinän on oltava "
                        "ulkoseinien sisäpuolella; ulkotilaa (esim. U-muodon pihaa) rajaava seinä on ulkoseinä.",
                        details=[{"loc": ["start", "end"], "type": "outside_building"}])


def _footprint_locked(spec: BuildingSpec) -> bool:
    return any(_path_matches(lf, "footprint") for lf in spec.locked_fields)


def _outline_key(spec: BuildingSpec, lib: Library) -> Any:
    """Pohjamuodon vertailuavain: ulkoääriviiva (kierto normalisoitu) tai ulkoseinien keskilinjat, jos kehä on auki."""
    ol = _outlines(spec, lib)
    if ol is not None:
        pts = [(round(x, 1), round(y, 1)) for x, y in ol[0]]
        k = min(range(len(pts)), key=lambda i: (pts[i][1], pts[i][0]))
        return ("loop", tuple(pts[k:] + pts[:k]))
    segs = sorted(tuple(sorted(((round(w.start.x, 1), round(w.start.y, 1)), (round(w.end.x, 1), round(w.end.y, 1)))))
                  for f in spec.floors for w in f.walls if w.kind == WallKind.exterior)
    return ("open", tuple(segs))


def _footprint_lock_hits(old: BuildingSpec, new: BuildingSpec, lib: Library) -> list[str]:
    """OBS-8: `footprint`-lukko suojaa pohjamuodon (ulkoääriviivan) myös suorakaiteella ja seinämuutoksissa."""
    if not _footprint_locked(old) or _outline_key(old, lib) == _outline_key(new, lib):
        return []
    return ["footprint (pohjamuoto on lukittu: rakennuksen ulkoääriviiva muuttuisi)"]


# ------------------------------------------------------------------ suorakulmainen rakennus

@dataclass
class _Rect:
    floor: Floor
    x0: float
    x1: float
    y0: float
    y1: float
    t: dict[str, float]          # S, E, N, W -> seinän paksuus
    side_wall: dict[str, str]    # S, E, N, W -> seinän id

    @property
    def width(self) -> float:
        return self.x1 - self.x0 + (self.t["W"] + self.t["E"]) / 2

    @property
    def depth(self) -> float:
        return self.y1 - self.y0 + (self.t["S"] + self.t["N"]) / 2


def _rect(spec: BuildingSpec, lib: Library, *, required: bool = True) -> Optional[_Rect]:
    """Tunnistaa suorakulmaisen rakennuksen: tasan neljä ulkoseinää suorakaiteen sivuilla."""
    def fail(msg: str):
        if required:
            raise ToolError("VALIDATION_ERROR", msg)
        return None

    if not spec.floors:
        return fail("Rakennuksella ei ole kerroksia; luo rakennus ensin (create_building).")
    f = spec.floors[0]
    ext = [w for w in f.walls if w.kind == WallKind.exterior]
    if len(ext) != 4:
        return fail("Mittamuutos tukee MVP:ssä vain suorakulmaista rakennusta (tasan 4 ulkoseinää).")
    xs = [p.x for w in ext for p in (w.start, w.end)]
    ys = [p.y for w in ext for p in (w.start, w.end)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    sides: dict[str, Wall] = {}
    for w in ext:
        horiz = abs(w.start.y - w.end.y) < TOL and abs(w.start.x - w.end.x) >= TOL
        vert = abs(w.start.x - w.end.x) < TOL and abs(w.start.y - w.end.y) >= TOL
        spans_x = abs(min(w.start.x, w.end.x) - x0) < TOL and abs(max(w.start.x, w.end.x) - x1) < TOL
        spans_y = abs(min(w.start.y, w.end.y) - y0) < TOL and abs(max(w.start.y, w.end.y) - y1) < TOL
        if horiz and spans_x and abs(w.start.y - y0) < TOL:
            sides.setdefault("S", w)
        elif horiz and spans_x and abs(w.start.y - y1) < TOL:
            sides.setdefault("N", w)
        elif vert and spans_y and abs(w.start.x - x0) < TOL:
            sides.setdefault("W", w)
        elif vert and spans_y and abs(w.start.x - x1) < TOL:
            sides.setdefault("E", w)
    if len(sides) != 4:
        return fail("Ulkoseinät eivät muodosta suorakaidetta; mittamuutos tukee MVP:ssä vain suorakulmaista rakennusta.")
    t = {k: _profile_width(lib, w.profile_id) for k, w in sides.items()}
    return _Rect(f, x0, x1, y0, y1, t, {k: w.id for k, w in sides.items()})


def _map(v: float, a0: float, a1: float, b0: float, b1: float) -> float:
    if abs(v - a0) <= TOL:
        return b0
    if abs(v - a1) <= TOL:
        return b1
    if v < a0:
        return v + (b0 - a0)
    if v > a1:
        return v + (b1 - a1)
    return b0 + (v - a0) * (b1 - b0) / (a1 - a0)


def _refit(spec: BuildingSpec, rect: _Rect, width: float, depth: float, t_new: dict[str, float]) -> list[str]:
    """Sovittaa suorakulmaisen rakennuksen uusiin ulkomittoihin ja seinäpaksuuksiin (mutatoi `spec`-kopiota).
    Ulkopintojen vasen alanurkka pysyy paikallaan. Palauttaa huomautukset (aukkojen rajaus)."""
    ox = rect.x0 - rect.t["W"] / 2
    oy = rect.y0 - rect.t["S"] / 2
    nx0, nx1 = ox + t_new["W"] / 2, ox + width - t_new["E"] / 2
    ny0, ny1 = oy + t_new["S"] / 2, oy + depth - t_new["N"] / 2
    if nx1 - nx0 < 1000 or ny1 - ny0 < 1000:
        raise ToolError("VALIDATION_ERROR", "Rakennus on liian pieni valituille seinäpaksuuksille.")

    def mp(p: Point2) -> Point2:
        return Point2(x=_r(_map(p.x, rect.x0, rect.x1, nx0, nx1)), y=_r(_map(p.y, rect.y0, rect.y1, ny0, ny1)))

    notes: list[str] = []
    f = next(fl for fl in spec.floors if fl.id == rect.floor.id)
    f.walls = [w.model_copy(update={"start": mp(w.start), "end": mp(w.end)}) for w in f.walls]
    f.rooms = [r.model_copy(update={"polygon": [mp(p) for p in r.polygon]}) for r in f.rooms]
    lens = {w.id: _wall_len(w) for w in f.walls}
    new_openings = []
    for o in f.openings:
        L = lens.get(o.wall_id)
        if L is not None:
            mx = max(0.0, L - o.width_mm)
            off = min(max(o.offset_mm, 0.0), mx)
            if abs(off - o.offset_mm) > 0.05:
                notes.append(f"aukon {o.id} paikka rajattu {_fmt(o.offset_mm)} → {_fmt(off)} mm")
                o = o.model_copy(update={"offset_mm": _r(off)})
            if o.width_mm > L:
                notes.append(f"aukko {o.id} on leveämpi kuin seinä {o.wall_id}")
        new_openings.append(o)
    f.openings = new_openings
    return notes


# ------------------------------------------------------------------ diff ja lukitukset

def _diff(a: Any, b: Any, path: str, out: list[str]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}" if path else k
            if k not in a or k not in b:
                out.append(p)
            else:
                _diff(a[k], b[k], p, out)
        return
    if (isinstance(a, list) and isinstance(b, list) and all(isinstance(x, dict) and "id" in x for x in a + b)
            and (a or b)):
        da = {x["id"]: x for x in a}
        db = {x["id"]: x for x in b}
        for i in [x["id"] for x in a] + [x["id"] for x in b if x["id"] not in da]:
            p = f"{path}[{i}]"
            if i not in da or i not in db:
                if p not in out:
                    out.append(p)
            else:
                _diff(da[i], db[i], p, out)
        if [x["id"] for x in a if x["id"] in db] != [x["id"] for x in b if x["id"] in da]:
            out.append(f"{path}#order")
        return
    if a != b:
        out.append(path)


def changed_paths(old: BuildingSpec, new: BuildingSpec) -> list[str]:
    out: list[str] = []
    _diff(old.model_dump(mode="json"), new.model_dump(mode="json"), "", out)
    return out


def _path_matches(locked: str, p: str) -> bool:
    if locked == p:
        return True
    for sep in (".", "[", "#"):
        if p.startswith(locked + sep) or locked.startswith(p + sep):
            return True
    return False


def _locked_hits(old: BuildingSpec, new: BuildingSpec, paths: list[str]) -> list[str]:
    hits: list[str] = []
    locked_walls = {f"floors[{f.id}].walls[{w.id}]" for f in old.floors for w in f.walls if w.locked}
    locked_wall_ids = {w.id for f in old.floors for w in f.walls if w.locked}
    locked_openings = {f"floors[{f.id}].openings[{o.id}]" for f in old.floors for o in f.openings if o.locked}
    locked_fixtures = {f"floors[{f.id}].fixtures[{x.id}]" for f in old.floors for x in f.fixtures if x.locked}
    locked_members = {f"columns[{c.id}]" for c in old.columns if c.locked} | \
        {f"beams[{b.id}]" for b in old.beams if b.locked}
    opening_wall = {}
    for s in (old, new):
        for f in s.floors:
            for o in f.openings:
                opening_wall.setdefault(f"floors[{f.id}].openings[{o.id}]", set()).add(o.wall_id)
    for p in paths:
        if p == "status":
            continue
        why = None
        for lw in locked_walls:
            if p == lw or p.startswith(lw + "."):
                why = f"seinä {lw.split('[')[-1][:-1]} on lukittu"
        if why is None:
            for lo in locked_openings:
                if p == lo or p.startswith(lo + "."):
                    why = f"aukko {lo.split('[')[-1][:-1]} on lukittu"
        if why is None:
            for lx in locked_fixtures:
                if p == lx or p.startswith(lx + "."):
                    why = f"kaluste {lx.split('[')[-1][:-1]} on lukittu"
        if why is None:
            for lm in locked_members:
                if p == lm or p.startswith(lm + "."):
                    why = f"rakenneosa {lm.split('[')[-1][:-1]} on lukittu"
        if why is None and ".openings[" in p:
            key = p.split("]", 2)
            okey = key[0] + "]" + key[1] + "]"
            walls = opening_wall.get(okey, set()) & locked_wall_ids
            if walls:
                why = f"aukon seinä {sorted(walls)[0]} on lukittu"
        if why is None and old.roof.locked and (p == "roof" or p.startswith("roof.")):
            why = "katto on lukittu"
        if why is None and old.loft is not None and old.loft.locked and (p == "loft" or p.startswith("loft.")):
            why = "parvi on lukittu"
        if why is None and ".roof" in p and p.startswith("terraces["):
            tid = p[len("terraces["):].split("]", 1)[0]
            tt = next((x for x in old.terraces if x.id == tid), None)
            if tt is not None and tt.roof is not None and tt.roof.locked:
                why = f"terassin {tid} katos on lukittu"
        if why is None:
            for lf in old.locked_fields:
                if _path_matches(lf, p):
                    why = f"ominaisuus {lf} on lukittu"
                    break
        if why is not None:
            hits.append(f"{p} ({why})")
    return hits


# ------------------------------------------------------------------ muokkaavat toteutukset
# Jokainen saa (spec-kopio, args, lib, ctx) ja muokkaa kopiota; palauttaa yhteenvedon.

_SHAPE_NAMES = {"rectangle": "suorakulmainen", "L": "L-muotoinen", "T": "T-muotoinen", "U": "U-muotoinen"}


def _t_create_building(s: BuildingSpec, a: CreateBuildingArgs, lib: Library, ctx: dict) -> str:
    t = _profile_width(lib, a.exterior_profile_id)
    pid = a.exterior_profile_id
    try:
        shp = make_shape(a.shape, a.width_mm, a.depth_mm, main_depth=a.main_depth_mm, wing_width=a.wing_width_mm,
                         wing_position=a.wing_position or "left", wing_offset=a.wing_offset_mm,
                         wing_direction=a.wing_direction)
    except ShapeError as e:
        raise ToolError("VALIDATION_ERROR", str(e)) from None
    notes: list[str] = []
    if a.shape != "rectangle":
        if s.roof.type == RoofType.shed:
            raise ToolError("VALIDATION_ERROR", "Pulpettikattoa ei tueta L/T/U-muodoille; vaihda ensin kattotyypiksi "
                                                "harja- tai tasakatto (set_roof_type).")
        main = shp.wings[0]
        main_depth = (main.y1 - main.y0) if main.ridge_axis == "x" else (main.x1 - main.x0)
        if s.roof.type == RoofType.gable and a.wing_width_mm > main_depth + TOL:
            raise ToolError("VALIDATION_ERROR",
                            f"Siiven leveys {_fmt(a.wing_width_mm)} mm on suurempi kuin päärungon syvyys "
                            f"{_fmt(main_depth)} mm: siiven harja nousisi päärungon harjaa korkeammalle. Kavenna siipeä "
                            "tai syvennä päärunkoa.")
        if a.ridge_axis is not None and a.ridge_axis != shp.main_ridge_axis:
            notes.append(f"harjan suunta määräytyy muodosta (päärunko {shp.main_ridge_axis})")
    walls = []
    for i, ((x0, y0), (x1, y1)) in enumerate(centerline_loop(shp.outline, [t] * len(shp.outline)), start=1):
        walls.append(Wall(id=f"W{i}", start=Point2(x=_r(x0), y=_r(y0)), end=Point2(x=_r(x1), y=_r(y1)), profile_id=pid))
    s.floors = [Floor(id="F0", level=0, walls=walls)]
    s.terraces = []
    if s.loft is not None or s.knee_wall_mm is not None:
        notes.append("parvi ja polviseinä poistettiin")
        s.loft, s.knee_wall_mm = None, None
    if s.columns or s.beams:
        notes.append(f"pilarit ja palkit ({len(s.columns) + len(s.beams)} kpl) poistettiin")
        s.columns, s.beams = [], []
    s.target_wall_height_mm = a.target_wall_height_mm
    s.corner_type = a.corner_type
    if a.shape == "rectangle":
        s.footprint = None
        s.roof = s.roof.model_copy(update={"pitch_deg": a.roof_pitch_deg, "ridge_axis": a.ridge_axis or "y",
                                           "wings": []})
    else:
        s.footprint = Footprint(
            shape=FootprintShape(a.shape), width_mm=a.width_mm, depth_mm=a.depth_mm, main_depth_mm=a.main_depth_mm,
            wing_width_mm=a.wing_width_mm, wing_position=(a.wing_position or "left") if a.shape == "L" else None,
            wing_offset_mm=a.wing_offset_mm, wing_direction=a.wing_direction,
            outline=[Point2(x=_r(x), y=_r(y)) for x, y in shp.outline], wall_ids=[w.id for w in walls])
        s.roof = s.roof.model_copy(update={
            "pitch_deg": a.roof_pitch_deg, "ridge_axis": shp.main_ridge_axis,
            "wings": [RoofWing(id=w.id, x0=_r(w.x0), y0=_r(w.y0), x1=_r(w.x1), y1=_r(w.y1), ridge_axis=w.ridge_axis,
                               role=w.role) for w in shp.wings]})
    if a.name:
        s.name = a.name
    area = abs(polygon_area(shp.outline)) / 1e6
    dims = f"{_fmt(a.width_mm)} × {_fmt(a.depth_mm)} mm"
    if a.shape != "rectangle":
        dims += (f", päärungon syvyys {_fmt(a.main_depth_mm)} mm, siiven leveys {_fmt(a.wing_width_mm)} mm, "
                 f"siivet suuntaan {a.wing_direction}, {len(walls)} ulkoseinää")
    msg = (f"Luotiin {_SHAPE_NAMES[a.shape]} rakennus {dims} ({area:.1f} m² ulkomitoin), ulkoseinä {pid}, "
           f"katto {a.roof_pitch_deg:g}°.")
    if notes:
        msg += " Huom: " + "; ".join(notes) + "."
    return msg


def _t_update_dimensions(s: BuildingSpec, a: UpdateDimensionsArgs, lib: Library, ctx: dict) -> str:
    parts: list[str] = []
    notes: list[str] = []
    if a.width_mm is not None or a.depth_mm is not None:
        if s.footprint is not None and s.footprint.shape != FootprintShape.rectangle:
            raise ToolError("VALIDATION_ERROR",
                            f"Leveyden/syvyyden muutos tukee vain suorakulmaista rakennusta; tämä rakennus on "
                            f"{s.footprint.shape.value}-muotoinen. Luo rakennus uudelleen uusilla mitoilla "
                            "(create_building, shape ja siipien mitat) tai siirrä yksittäisiä seiniä (update_wall). "
                            "Tavoiteseinäkorkeuden voi muuttaa.")
        rect = _rect(s, lib)
        W = a.width_mm if a.width_mm is not None else rect.width
        D = a.depth_mm if a.depth_mm is not None else rect.depth
        notes = _refit(s, rect, W, D, rect.t)
        parts.append(f"ulkomitat {_fmt(rect.width)} × {_fmt(rect.depth)} → {_fmt(W)} × {_fmt(D)} mm")
    if a.target_wall_height_mm is not None:
        parts.append(f"tavoiteseinäkorkeus {_fmt(s.target_wall_height_mm)} → {_fmt(a.target_wall_height_mm)} mm")
        s.target_wall_height_mm = a.target_wall_height_mm
    msg = "Muutettiin " + ", ".join(parts) + "."
    if notes:
        msg += " Huom: " + "; ".join(notes) + "."
    return msg


def _t_create_room(s: BuildingSpec, a: CreateRoomArgs, lib: Library, ctx: dict) -> str:
    f = _floor(s, a.floor_id)
    rid = _next_id(s, "R", a.id)
    _check_room_polygon(s, lib, f, [Point2(x=_r(p.x), y=_r(p.y)) for p in a.polygon], rid)
    f.rooms = f.rooms + [Room(id=rid, name=a.name, function=a.function,
                              polygon=[Point2(x=_r(p.x), y=_r(p.y)) for p in a.polygon])]
    return f"Lisättiin huone {rid} ({a.name})."


def _t_update_room(s: BuildingSpec, a: UpdateRoomArgs, lib: Library, ctx: dict) -> str:
    f, r = _find_room(s, a.room_id)
    upd: dict[str, Any] = {k: v for k, v in (("name", a.name), ("function", a.function)) if v is not None}
    if a.polygon is not None:
        upd["polygon"] = [Point2(x=_r(p.x), y=_r(p.y)) for p in a.polygon]
        _check_room_polygon(s, lib, f, upd["polygon"], r.id)
    if not upd:
        raise ToolError("VALIDATION_ERROR", "Ei muutettavia kenttiä.")
    f.rooms = [x.model_copy(update=upd) if x.id == r.id else x for x in f.rooms]
    return f"Päivitettiin huone {r.id}."


def _t_add_wall(s: BuildingSpec, a: AddWallArgs, lib: Library, ctx: dict) -> str:
    f = _floor(s, a.floor_id)
    _check_axis_aligned(a.start, a.end)
    pid = a.profile_id or (DEFAULT_INTERIOR_PROFILE if a.kind == WallKind.interior else DEFAULT_EXTERIOR_PROFILE)
    _profile_width(lib, pid)
    wid = _next_id(s, "W", a.id)
    nw = Wall(id=wid, start=Point2(x=_r(a.start.x), y=_r(a.start.y)), end=Point2(x=_r(a.end.x), y=_r(a.end.y)),
              kind=a.kind, profile_id=pid)
    if a.kind == WallKind.interior:
        _check_interior_wall_inside(s, lib, f, nw)
    f.walls = f.walls + [nw]
    L = abs(a.end.x - a.start.x) + abs(a.end.y - a.start.y)
    return f"Lisättiin {'väliseinä' if a.kind == WallKind.interior else 'ulkoseinä'} {wid} ({_fmt(L)} mm, {pid})."


def _t_update_wall(s: BuildingSpec, a: UpdateWallArgs, lib: Library, ctx: dict) -> str:
    f, w = _find_wall(s, a.wall_id)
    upd: dict[str, Any] = {}
    if a.start is not None:
        upd["start"] = Point2(x=_r(a.start.x), y=_r(a.start.y))
    if a.end is not None:
        upd["end"] = Point2(x=_r(a.end.x), y=_r(a.end.y))
    if a.kind is not None:
        upd["kind"] = a.kind
    if a.profile_id is not None:
        _profile_width(lib, a.profile_id)
        upd["profile_id"] = a.profile_id
    if not upd:
        raise ToolError("VALIDATION_ERROR", "Ei muutettavia kenttiä.")
    nw = w.model_copy(update=upd)
    _check_axis_aligned(nw.start, nw.end)
    f.walls = [nw if x.id == w.id else x for x in f.walls]
    if nw.kind == WallKind.interior and (nw.start != w.start or nw.end != w.end or nw.kind != w.kind):
        _check_interior_wall_inside(s, lib, f, nw)
    for o in f.openings:
        if o.wall_id == w.id:
            _check_opening_fits(s, o)
    return f"Päivitettiin seinä {w.id}."


def _snap_end(f: Floor, p: P2, axis: str, snap: float) -> tuple[Optional[float], Optional[str]]:
    """Etsii kohtisuoran seinän, jonka keskilinja on enintään `snap` päässä pisteestä seinän omalla akselilla ja jonka
    keskilinjan väli kattaa pisteen. Palauttaa (uusi akselikoordinaatti, seinän id) tai (None, None)."""
    best: Optional[tuple[float, int, float, str]] = None
    for i, w in enumerate(f.walls):
        horiz = abs(w.start.y - w.end.y) < TOL
        if (axis == "x") == horiz:
            continue            # samansuuntainen
        if axis == "x":         # uusi seinä x-suuntainen → isäntä y-suuntainen, keskilinja x = vakio
            c, lo, hi, q, other = w.start.x, *sorted((w.start.y, w.end.y)), p.x, p.y
        else:
            c, lo, hi, q, other = w.start.y, *sorted((w.start.x, w.end.x)), p.y, p.x
        d = abs(q - c)
        if d <= snap + 1e-9 and lo - TOL <= other <= hi + TOL:
            cand = (d, i, c, w.id)
            if best is None or cand[:2] < best[:2]:
                best = cand
    return (best[2], best[3]) if best else (None, None)


def _t_add_interior_wall(s: BuildingSpec, a: AddInteriorWallArgs, lib: Library, ctx: dict) -> str:
    f = _floor(s, a.floor_id)
    _check_axis_aligned(a.start, a.end)
    axis = "x" if abs(a.end.x - a.start.x) >= TOL else "y"
    pid = a.profile_id or DEFAULT_INTERIOR_PROFILE
    _profile_width(lib, pid)
    pts = {"start": a.start, "end": a.end}
    hosts: dict[str, Optional[str]] = {}
    for which, p in pts.items():
        c, host = _snap_end(f, p, axis, a.snap_mm)
        hosts[which] = host
        if c is not None:
            pts[which] = P2(x=c, y=p.y) if axis == "x" else P2(x=p.x, y=c)
    missing = [w for w in ("start", "end") if hosts[w] is None]
    if a.require_attached and missing:
        names = {"start": "alkupää", "end": "loppupää"}
        raise ToolError("VALIDATION_ERROR",
                        f"Väliseinän {' ja '.join(names[m] for m in missing)} ei osu kohtisuoraan seinään "
                        f"(etsintäetäisyys {_fmt(a.snap_mm)} mm). Anna päät seinien keskilinjoille, kasvata snap_mm "
                        "tai salli vapaa pää (require_attached: false).")
    _check_axis_aligned(pts["start"], pts["end"])
    wid = _next_id(s, "W", a.id)
    nw = Wall(id=wid, start=Point2(x=_r(pts["start"].x), y=_r(pts["start"].y)),
              end=Point2(x=_r(pts["end"].x), y=_r(pts["end"].y)), kind=WallKind.interior, profile_id=pid)
    f.walls = f.walls + [nw]
    # Moottorin validointi: uusi seinä ei saa olla virheellinen (päällekkäin, ulkoseinän läpi tms.).
    prep = prepare(s, lib)
    errs = [i for i in prep.issues if i.severity == Severity.error and i.entity_id == wid]
    if errs:
        raise ToolError("VALIDATION_ERROR", "Väliseinää ei voi lisätä: " + " ".join(i.message for i in errs[:3]))
    _check_interior_wall_inside(s, lib, f, nw)    # BUG-022
    joints = [j for fp in prep.floors for j in fp.topo.joints if wid in j.wall_ids]
    kinds = {"t": "T-liitos", "corner": "nurkka", "x": "ristiliitos"}
    desc = ", ".join(f"{kinds[j.kind]} {'/'.join(x for x in j.wall_ids if x != wid)}" for j in joints)
    L = abs(pts["end"].x - pts["start"].x) + abs(pts["end"].y - pts["start"].y)
    return f"Lisättiin väliseinä {wid} ({_fmt(L)} mm, {pid})" + (f": {desc}." if desc else ", ei liitoksia.")


def _t_remove_wall(s: BuildingSpec, a: RemoveWallArgs, lib: Library, ctx: dict) -> str:
    f, w = _find_wall(s, a.wall_id)
    ext = w.kind == WallKind.exterior
    if ext and not a.allow_exterior:     # BUG-017
        raise ToolError("VALIDATION_ERROR",
                        f"Ulkoseinää ei voi poistaa; muuta rakennuksen muotoa tai mittoja (create_building, "
                        f"update_building_dimensions) tai siirrä seinää (update_wall). Seinä {w.id} on ulkoseinä; "
                        "ulkokehän avaaminen vaatii nimenomaisen vahvistuksen (allow_exterior: true).",
                        details=[{"loc": ["allow_exterior"], "type": "exterior_wall", "wall_id": w.id}])
    if ext and _footprint_locked(s) and not ctx["confirm_locked"]:
        raise ToolError("LOCKED_FIELD", f"Pohjamuoto (footprint) on lukittu; ulkoseinää {w.id} ei voi poistaa. "
                                        "Vahvista muutos (confirm_locked).",
                        details={"locked": [f"floors[{f.id}].walls[{w.id}] (ominaisuus footprint on lukittu)"]})
    if a.keep_roof_outline and not ext:
        raise ToolError("VALIDATION_ERROR", "keep_roof_outline koskee vain ulkoseinän poistoa.",
                        details=[{"loc": ["keep_roof_outline"], "type": "not_allowed"}])
    keep_wing: Optional[RoofWing] = None
    if a.keep_roof_outline and not s.roof.wings:
        rect = _rect(s, lib, required=False)
        if rect is None:
            raise ToolError("VALIDATION_ERROR", "Katon ääriviivan säilytys (keep_roof_outline) vaatii suorakulmaisen "
                                                "rakennuksen (tasan neljä ulkoseinää).",
                            details=[{"loc": ["keep_roof_outline"], "type": "not_rectangle"}])
        keep_wing = RoofWing(id="A", x0=_r(rect.x0 - rect.t["W"] / 2), y0=_r(rect.y0 - rect.t["S"] / 2),
                             x1=_r(rect.x1 + rect.t["E"] / 2), y1=_r(rect.y1 + rect.t["N"] / 2),
                             ridge_axis=s.roof.ridge_axis, role="main")
    ops = [o.id for o in f.openings if o.wall_id == w.id]
    if ops and not a.remove_openings:
        raise ToolError("VALIDATION_ERROR", f"Seinällä {w.id} on aukkoja ({', '.join(ops)}); poista ne ensin tai anna "
                                            "remove_openings: true.")
    f.walls = [x for x in f.walls if x.id != w.id]
    f.openings = [o for o in f.openings if o.wall_id != w.id]
    msg = f"Poistettiin {'väliseinä' if w.kind == WallKind.interior else 'ulkoseinä'} {w.id}"
    msg += f" ja sen aukot {', '.join(ops)}." if ops else "."
    if keep_wing is not None:
        s.roof = s.roof.model_copy(update={"wings": [keep_wing]})
        msg += (" Katon ääriviiva säilytettiin (siipi A); avoin sivu on tuettava pilareilla ja palkilla "
                "(rakennesuunnittelijan mitoitus).")
    if ext:
        msg += " Huom: ulkokehä on nyt avoin."
        if s.footprint is not None and w.id in s.footprint.wall_ids:
            shape = s.footprint.shape.value
            s.footprint = None
            msg += f" Pohjamuoto ({shape}) muuttui vapaaksi; katon siivet eivät enää vastaa seiniä."
            ctx["issues"].append(Issue(
                code="FOOTPRINT_CLEARED", severity=Severity.info, entity_id=w.id,
                message=f"Ulkoseinä {w.id} poistettiin, joten pohjamuoto ({shape}) poistettiin ja muoto on vapaa; "
                        "mittamuutokset ja profiilinvaihdon ulkomittojen säilytys eivät enää käytä pohjamuotoa."))
    return msg


def _t_set_log_profile(s: BuildingSpec, a: SetLogProfileArgs, lib: Library, ctx: dict) -> str:
    newt = _profile_width(lib, a.profile_id)
    if a.wall_id in ("all_exterior", "all_interior"):
        kind = WallKind.exterior if a.wall_id == "all_exterior" else WallKind.interior
        targets = [w.id for f in s.floors for w in f.walls if w.kind == kind]
        if not targets:
            raise ToolError("NOT_FOUND", f"Rakennuksessa ei ole {'ulko' if kind == WallKind.exterior else 'väli'}seiniä.")
    else:
        _find_wall(s, a.wall_id)
        targets = [a.wall_id]
    rect = _rect(s, lib, required=False)
    for f in s.floors:
        f.walls = [w.model_copy(update={"profile_id": a.profile_id}) if w.id in targets else w for w in f.walls]
    msg = f"Hirsiprofiiliksi {a.profile_id} vaihdettiin: {', '.join(targets)}."
    if rect is None and s.footprint is not None and s.footprint.outline:
        if _refit_footprint(s, lib):
            msg += " Ulkomitat säilytettiin (pohjamuodon keskilinjat siirretty)."
    if rect is not None:
        t_new = dict(rect.t)
        for side, wid in rect.side_wall.items():
            if wid in targets:
                t_new[side] = newt
        if t_new != rect.t:
            notes = _refit(s, rect, rect.width, rect.depth, t_new)
            msg += f" Ulkomitat {_fmt(rect.width)} × {_fmt(rect.depth)} mm säilytettiin (keskilinjat siirretty)."
            if notes:
                msg += " Huom: " + "; ".join(notes) + "."
    return msg


def _refit_footprint(s: BuildingSpec, lib: Library) -> bool:
    """L/T/U-pohja: siirtää pohjamuodon ulkoseinien keskilinjat niin, että ulkopinnat pysyvät pohjamuodon monikulmiolla
    (seinäpaksuus muuttunut). Väliseinien päät, jotka olivat siirtyneen seinän keskilinjalla, siirretään mukana ja
    aukkojen paikka seinällä säilytetään. Palauttaa False, jos seinät eivät enää vastaa pohjamuotoa (ei muutosta)."""
    fp = s.footprint
    f = s.floors[0] if s.floors else None
    if fp is None or f is None or len(fp.wall_ids) != len(fp.outline):
        return False
    by_id = {w.id: w for w in f.walls}
    if any(wid not in by_id or by_id[wid].kind != WallKind.exterior for wid in fp.wall_ids):
        return False
    old = {wid: by_id[wid] for wid in fp.wall_ids}
    th = [_profile_width(lib, old[wid].profile_id) for wid in fp.wall_ids]
    lines = centerline_loop([(p.x, p.y) for p in fp.outline], th)
    new: dict[str, Wall] = {}
    for wid, ((x0, y0), (x1, y1)) in zip(fp.wall_ids, lines):
        new[wid] = old[wid].model_copy(update={"start": Point2(x=_r(x0), y=_r(y0)), "end": Point2(x=_r(x1), y=_r(y1))})

    def moved(p: Point2) -> Point2:
        for wid, ow in old.items():
            nw = new[wid]
            if abs(ow.start.y - ow.end.y) < TOL:     # vaakaseinä
                lo, hi = sorted((ow.start.x, ow.end.x))
                if abs(p.y - ow.start.y) <= TOL and lo - TOL <= p.x <= hi + TOL:
                    return Point2(x=p.x, y=nw.start.y)
            else:
                lo, hi = sorted((ow.start.y, ow.end.y))
                if abs(p.x - ow.start.x) <= TOL and lo - TOL <= p.y <= hi + TOL:
                    return Point2(x=nw.start.x, y=p.y)
        return p

    walls = []
    for w in f.walls:
        if w.id in new:
            walls.append(new[w.id])
        elif w.kind == WallKind.interior:
            walls.append(w.model_copy(update={"start": moved(w.start), "end": moved(w.end)}))
        else:
            walls.append(w)
    f.walls = walls
    nb = {w.id: w for w in walls}
    ops_new = []
    for o in f.openings:
        ow, nw = by_id.get(o.wall_id), nb.get(o.wall_id)
        if ow is not None and nw is not None and ow != nw:
            L = _wall_len(nw)
            ux = (nw.end.x - nw.start.x) / L if L else 0.0
            uy = (nw.end.y - nw.start.y) / L if L else 0.0
            delta = (nw.start.x - ow.start.x) * ux + (nw.start.y - ow.start.y) * uy
            o = o.model_copy(update={"offset_mm": _r(max(0.0, o.offset_mm - delta))})
        ops_new.append(o)
    f.openings = ops_new
    return True


def _add_opening(s: BuildingSpec, a: _OpeningBase, kind: OpeningKind, prefix: str, lib: Library) -> str:
    f, w = _find_wall(s, a.wall_id)
    oid = _next_id(s, prefix, a.id)
    width, height = a.width_mm, a.height_mm
    if a.product_ref is not None:
        item = _check_product(lib, a.product_ref, OPENING_CATEGORY[kind.value], "ikkuna" if kind == OpeningKind.window
                              else "ovi")
        # Kiinteäkokoinen tuote mitoittaa aukon, ellei kokoa annettu erikseen (schema 1.2).
        if "width_mm" not in a.model_fields_set and getattr(item, "width_mm", None):
            width = float(item.width_mm)
        if "height_mm" not in a.model_fields_set and getattr(item, "height_mm", None):
            height = float(item.height_mm)
    o = Opening(id=oid, wall_id=w.id, kind=kind, offset_mm=_r(a.offset_mm), width_mm=width,
                height_mm=height, sill_mm=a.sill_mm, product_ref=a.product_ref)
    f.openings = f.openings + [o]
    _check_opening_fits(s, o)
    name = "ikkuna" if kind == OpeningKind.window else "ovi"
    return (f"Lisättiin {name} {oid} seinälle {w.id}: {_fmt(width)} × {_fmt(height)} mm, "
            f"etäisyys seinän alusta {_fmt(a.offset_mm)} mm.")


def _t_add_window(s: BuildingSpec, a: AddWindowArgs, lib: Library, ctx: dict) -> str:
    return _add_opening(s, a, OpeningKind.window, "O", lib)


def _t_add_door(s: BuildingSpec, a: AddDoorArgs, lib: Library, ctx: dict) -> str:
    return _add_opening(s, a, OpeningKind.door, "D", lib)


def _replace_opening(s: BuildingSpec, old: Opening, new: Opening) -> None:
    for f in s.floors:
        if any(o.id == old.id for o in f.openings):
            if new.wall_id != old.wall_id:
                nf, _ = _find_wall(s, new.wall_id)
                if nf.id != f.id:
                    f.openings = [o for o in f.openings if o.id != old.id]
                    nf.openings = nf.openings + [new]
                    return
            f.openings = [new if o.id == old.id else o for o in f.openings]
            return


def _t_move_opening(s: BuildingSpec, a: MoveOpeningArgs, lib: Library, ctx: dict) -> str:
    _, o = _find_opening(s, a.opening_id)
    upd: dict[str, Any] = {"offset_mm": _r(a.offset_mm)}
    if a.wall_id is not None:
        _find_wall(s, a.wall_id)
        upd["wall_id"] = a.wall_id
    n = o.model_copy(update=upd)
    _replace_opening(s, o, n)
    _check_opening_fits(s, n)
    where = f" seinälle {n.wall_id}" if n.wall_id != o.wall_id else ""
    return f"Siirrettiin aukko {o.id}{where}: etäisyys seinän alusta {_fmt(o.offset_mm)} → {_fmt(n.offset_mm)} mm."


def _t_update_opening(s: BuildingSpec, a: UpdateOpeningArgs, lib: Library, ctx: dict) -> str:
    _, o = _find_opening(s, a.opening_id)
    upd = {k: (_r(v) if isinstance(v, float) else v)
           for k, v in a.model_dump(exclude={"opening_id"}, exclude_none=True).items()}
    if not upd:
        raise ToolError("VALIDATION_ERROR", "Ei muutettavia kenttiä.")
    if "product_ref" in upd:
        _check_product(lib, upd["product_ref"], OPENING_CATEGORY[o.kind.value],
                       "ikkuna" if o.kind == OpeningKind.window else "ovi")
    n = o.model_copy(update=upd)
    _replace_opening(s, o, n)
    _check_opening_fits(s, n)
    desc = ", ".join(f"{k} {getattr(o, k)} → {v}" for k, v in upd.items())
    return f"Päivitettiin aukko {o.id}: {desc}."


def _t_remove_opening(s: BuildingSpec, a: RemoveOpeningArgs, lib: Library, ctx: dict) -> str:
    f, o = _find_opening(s, a.opening_id)
    f.openings = [x for x in f.openings if x.id != o.id]
    return f"Poistettiin aukko {o.id} seinältä {o.wall_id}."


def _t_set_roof_type(s: BuildingSpec, a: SetRoofTypeArgs, lib: Library, ctx: dict) -> str:
    upd: dict[str, Any] = {"type": a.type}
    wings = s.roof.wings
    if wings and a.type == RoofType.shed:
        raise ToolError("VALIDATION_ERROR", "Pulpettikattoa ei tueta L/T/U-muotoiselle rakennukselle; valitse harja- "
                                            "(gable) tai tasakatto (flat).")
    if wings and a.ridge_axis is not None and a.ridge_axis != s.roof.ridge_axis:
        raise ToolError("VALIDATION_ERROR", "L/T/U-muotoisen rakennuksen harjojen suunnat määräytyvät muodosta "
                                            "(päärunko ja siivet); ridge_axis-arvoa ei voi muuttaa.")
    if wings and a.type == RoofType.gable:
        main = next((w for w in wings if w.role == "main"), wings[0])
        md = (main.y1 - main.y0) if main.ridge_axis == "x" else (main.x1 - main.x0)
        for w in wings:
            if w is main:
                continue
            ww = (w.x1 - w.x0) if w.ridge_axis == "y" else (w.y1 - w.y0)
            if ww > md + TOL:
                raise ToolError("VALIDATION_ERROR", f"Siipi {w.id} ({_fmt(ww)} mm) on leveämpi kuin päärungon syvyys "
                                                    f"({_fmt(md)} mm); harjakattoa ei voi muodostaa ristipäätynä.")
    if a.ridge_axis is not None:
        upd["ridge_axis"] = a.ridge_axis
    if a.overhang_mm is not None:
        upd["overhang_mm"] = a.overhang_mm
    if a.shed_high_side is not None:
        upd["shed_high_side"] = a.shed_high_side
    if a.gable_logs is not None:
        upd["gable_logs"] = a.gable_logs
    s.roof = s.roof.model_copy(update=upd)
    names = {RoofType.gable: "harjakatto", RoofType.shed: "pulpettikatto", RoofType.flat: "tasakatto"}
    msg = f"Kattotyypiksi asetettiin {names[a.type]}."
    if a.type == RoofType.flat and s.roof.structure is not None and s.roof.structure.system == RoofStructureSystem.purlins:
        ctx["issues"].append(Issue(code="STRUCTURE_SYSTEM_UNSUPPORTED", severity=Severity.warning, entity_id=s.id,
                                   message="Orsirakenne ei sovellu tasakattoon; valitse uusi kattorakenne "
                                           "(set_roof_structure: rafters tai trusses)."))
        msg += " Huom: orsirakenne ei sovellu tasakattoon; valitse uusi kattorakenne."
    if a.type == RoofType.shed:
        msg += (f" Korkea räystäs: {s.roof.shed_high_side}-puoli. Huom: pulpettikaton hirsipäädyt ja korkean seinän "
                "lisäkerrat ovat simuloitu luonnos.")
    return msg


def _t_set_roof_overhang(s: BuildingSpec, a: SetRoofOverhangArgs, lib: Library, ctx: dict) -> str:
    old = s.roof.overhang_mm
    s.roof = s.roof.model_copy(update={"overhang_mm": a.overhang_mm})
    return f"Räystään ulottuma {_fmt(old)} → {_fmt(a.overhang_mm)} mm."


def _t_set_roof_pitch(s: BuildingSpec, a: SetRoofPitchArgs, lib: Library, ctx: dict) -> str:
    old = s.roof.pitch_deg
    s.roof = s.roof.model_copy(update={"pitch_deg": a.pitch_deg})
    return f"Kattokaltevuus {old:g}° → {a.pitch_deg:g}°."


def _terrace_polygon(a: AddTerraceArgs | UpdateTerraceArgs) -> tuple[list[Point2], float]:
    if a.polygon is not None:
        poly = [Point2(x=_r(p.x), y=_r(p.y)) for p in a.polygon]
    else:
        x, y, w, d = a.x_mm, a.y_mm, a.width_mm, a.depth_mm
        poly = [Point2(x=_r(x), y=_r(y)), Point2(x=_r(x + w), y=_r(y)), Point2(x=_r(x + w), y=_r(y + d)),
                Point2(x=_r(x), y=_r(y + d))]
    area_mm2 = abs(sum(poly[i].x * poly[(i + 1) % len(poly)].y - poly[(i + 1) % len(poly)].x * poly[i].y
                       for i in range(len(poly)))) / 2
    if area_mm2 < LIMITS["min_terrace_area_mm2"]:
        raise ToolError("VALIDATION_ERROR", f"Terassin pinta-ala on {area_mm2 / 1e6:.2f} m² (monikulmio on surkastunut "
                                            "tai pisteet ovat samalla suoralla).")
    return poly, area_mm2 / 1e6


def _find_terrace(s: BuildingSpec, tid: str) -> Terrace:
    for t in s.terraces:
        if t.id == tid:
            return t
    raise ToolError("NOT_FOUND", f"Terassia {tid} ei löydy.")


def _t_update_terrace(s: BuildingSpec, a: UpdateTerraceArgs, lib: Library, ctx: dict) -> str:
    t = _find_terrace(s, a.terrace_id)
    upd: dict[str, Any] = {}
    parts: list[str] = []
    if a.polygon is not None or a.x_mm is not None:
        poly, area = _terrace_polygon(a)
        _check_terrace_polygon(s, lib, poly, t.id)
        upd["polygon"] = poly
        parts.append(f"muoto ({area:.1f} m²)")
    if a.level_mm is not None:
        upd["level_mm"] = a.level_mm
        parts.append(f"korko {_fmt(t.level_mm)} → {_fmt(a.level_mm)} mm")
    s.terraces = [x.model_copy(update=upd) if x.id == t.id else x for x in s.terraces]
    return f"Päivitettiin terassi {t.id}: {', '.join(parts)}."


def _t_remove_terrace(s: BuildingSpec, a: RemoveTerraceArgs, lib: Library, ctx: dict) -> str:
    t = _find_terrace(s, a.terrace_id)
    s.terraces = [x for x in s.terraces if x.id != t.id]
    return f"Poistettiin terassi {t.id}."


def _t_add_terrace(s: BuildingSpec, a: AddTerraceArgs, lib: Library, ctx: dict) -> str:
    poly, area = _terrace_polygon(a)
    tid = _next_id(s, "T", a.id)
    _check_terrace_polygon(s, lib, poly, tid)
    s.terraces = s.terraces + [Terrace(id=tid, polygon=poly, level_mm=a.level_mm)]
    return f"Lisättiin terassi {tid} ({area:.1f} m²)."


def _t_set_corner_type(s: BuildingSpec, a: SetCornerTypeArgs, lib: Library, ctx: dict) -> str:
    s.corner_type = a.corner_type
    if a.corner_overhang_mm is not None:
        s.corner_overhang_mm = a.corner_overhang_mm
    return f"Nurkkatyypiksi asetettiin {CORNER_NAMES_FI[a.corner_type]}."


def _t_set_foundation(s: BuildingSpec, a: SetFoundationArgs, lib: Library, ctx: dict) -> str:
    if a.system is None:
        if a.height_mm is not None:
            raise ToolError("VALIDATION_ERROR", "Perustuksen korkeus vaatii perustustavan (system).")
        s.foundation = Foundation()
        return "Perustuksen valinta poistettiin."
    k = a.system.value
    s.foundation = Foundation(type=LEGACY_TYPE[k], system=a.system,
                              height_mm=_r(a.height_mm) if a.height_mm is not None else None)
    return (f"Perustukseksi asetettiin {FOUNDATION_NAMES_FI[k].lower()}, korkeus "
            f"{_fmt(a.height_mm or DEFAULT_HEIGHT_MM[k])} mm (luonnos, ei mitoitusta).")


# ------------------------------------------------------------------ komponentit (schema 1.2)

def _t_set_opening_product(s: BuildingSpec, a: SetOpeningProductArgs, lib: Library, ctx: dict) -> str:
    f, o = _find_opening(s, a.opening_id)
    name = "ikkuna" if o.kind == OpeningKind.window else "ovi"
    if a.product_ref is None:
        if a.resize:
            raise ToolError("VALIDATION_ERROR", "resize vaatii tuotteen (product_ref).")
        _replace_opening(s, o, o.model_copy(update={"product_ref": None}))
        return f"Poistettiin aukon {o.id} tuote."
    item = _check_product(lib, a.product_ref, OPENING_CATEGORY[o.kind.value], name)
    upd: dict[str, Any] = {"product_ref": item.id}
    note = ""
    if a.resize:
        assert isinstance(item, (WindowProduct, DoorProduct))
        w, h = o.width_mm, o.height_mm
        if item.width_mm or item.height_mm:
            w = float(item.width_mm) if item.width_mm else w
            h = float(item.height_mm) if item.height_mm else h
        elif item.size_range is not None:
            sr = item.size_range
            w = min(max(w, sr.min_w if sr.min_w is not None else w), sr.max_w if sr.max_w is not None else w)
            h = min(max(h, sr.min_h if sr.min_h is not None else h), sr.max_h if sr.max_h is not None else h)
        else:
            ctx["issues"].append(Issue(code="COMPONENT_DATA_MISSING", severity=Severity.info, entity_id=item.id,
                                       message=f"Tuotteen {item.id} mitat puuttuvat; aukon kokoa ei muutettu."))
            note = " Tuotteen mitat puuttuvat, kokoa ei muutettu."
        if (w, h) != (o.width_mm, o.height_mm):
            upd.update(width_mm=_r(w), height_mm=_r(h))
            note = f" Aukon koko {_fmt(o.width_mm)} × {_fmt(o.height_mm)} → {_fmt(w)} × {_fmt(h)} mm."
    n = o.model_copy(update=upd)
    _replace_opening(s, o, n)
    _check_opening_fits(s, n)
    return f"Aukon {o.id} tuotteeksi asetettiin {item.id} ({item.manufacturer or ''} {item.model or ''}".rstrip() \
        + ")." + note


def _t_set_opening_trim(s: BuildingSpec, a: SetOpeningTrimArgs, lib: Library, ctx: dict) -> str:
    _, o = _find_opening(s, a.opening_id)
    given = a.model_fields_set & {"exterior_ref", "interior_ref"}
    if not given:
        raise ToolError("VALIDATION_ERROR", "Anna exterior_ref ja/tai interior_ref (null poistaa).")
    upd: dict[str, Any] = {}
    parts = []
    for fld, key, label in (("exterior_ref", "trim_exterior_ref", "ulko"), ("interior_ref", "trim_interior_ref", "sisä")):
        if fld not in given:
            continue
        ref = getattr(a, fld)
        if ref is not None:
            _check_product(lib, ref, "trims", f"{label}vuorilauta")
        upd[key] = ref
        parts.append(f"{label}vuorilauta {ref or '–'}")
    _replace_opening(s, o, o.model_copy(update=upd))
    return f"Aukon {o.id} vuorilaudat: " + ", ".join(parts) + "."


def _fixture_params(kind: FixtureKind, p: Optional[FixtureParamsArgs], base: dict | None = None) -> dict:
    out = dict(base or {})
    if p is None:
        return out
    allowed = FIXTURE_PARAMS[kind]
    for k in sorted(p.model_fields_set):
        if k not in allowed:
            raise ToolError("VALIDATION_ERROR", f"Parametri {k} ei koske kalustetta {kind.value} "
                                                f"(sallitut: {', '.join(allowed)}).",
                            details=[{"loc": ["params", k], "type": "param_not_allowed"}])
        v = getattr(p, k)
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v if isinstance(v, str) else float(v)
    return out


def _check_fixture_product(kind: FixtureKind, ref: Optional[str], lib: Library) -> None:
    if ref is None:
        if kind != FixtureKind.sauna_bench:
            raise ToolError("VALIDATION_ERROR", f"Kaluste {kind.value} vaatii tuotteen (product_ref); hae tuotteet "
                                                "työkalulla list_components.")
        return
    _check_product(lib, ref, FIXTURE_CATEGORY[kind], {"chimney": "savupiippu", "sauna_heater": "kiuas",
                                                      "sauna_bench": "laude"}[kind.value])


def _check_room_ref(f: Floor, room_id: Optional[str]) -> None:
    if room_id is not None and not any(r.id == room_id for r in f.rooms):
        raise ToolError("VALIDATION_ERROR", f"Huonetta {room_id} ei ole kerroksessa {f.id}.")


_FIXTURE_NAMES = {"chimney": "savupiippu", "sauna_heater": "kiuas", "sauna_bench": "laude"}


def _t_add_fixture(s: BuildingSpec, a: AddFixtureArgs, lib: Library, ctx: dict) -> str:
    f = _floor(s, a.floor_id)
    _check_fixture_product(a.kind, a.product_ref, lib)
    _check_room_ref(f, a.room_id)
    fid = _next_id(s, "FX", a.id)
    fx = Fixture(id=fid, kind=a.kind, product_ref=a.product_ref, room_id=a.room_id, x_mm=_r(a.x_mm), y_mm=_r(a.y_mm),
                 rotation_deg=a.rotation_deg, params=_fixture_params(a.kind, a.params))
    f.fixtures = f.fixtures + [fx]
    what = f" ({a.product_ref})" if a.product_ref else " (parametrinen)"
    return (f"Lisättiin {_FIXTURE_NAMES[a.kind.value]} {fid}{what} kohtaan ({_fmt(a.x_mm)}, {_fmt(a.y_mm)}) mm, "
            f"kierto {a.rotation_deg}°.")


def _t_update_fixture(s: BuildingSpec, a: UpdateFixtureArgs, lib: Library, ctx: dict) -> str:
    f, fx = _find_fixture(s, a.fixture_id)
    given = a.model_fields_set - {"fixture_id"}
    if not given:
        raise ToolError("VALIDATION_ERROR", "Ei muutettavia kenttiä.")
    upd: dict[str, Any] = {}
    if "product_ref" in given:
        _check_fixture_product(fx.kind, a.product_ref, lib)
        upd["product_ref"] = a.product_ref
    if "room_id" in given:
        _check_room_ref(f, a.room_id)
        upd["room_id"] = a.room_id
    for k in ("x_mm", "y_mm", "rotation_deg"):
        if k in given:
            v = getattr(a, k)
            if v is None:
                raise ToolError("VALIDATION_ERROR", f"{k} ei voi olla null.")
            upd[k] = _r(v) if k != "rotation_deg" else v
    if "params" in given and a.params is not None:
        upd["params"] = _fixture_params(fx.kind, a.params, fx.params)
    n = fx.model_copy(update=upd)
    f.fixtures = [n if x.id == fx.id else x for x in f.fixtures]
    return f"Päivitettiin kaluste {fx.id}: " + ", ".join(sorted(upd)) + "."


def _t_remove_fixture(s: BuildingSpec, a: RemoveFixtureArgs, lib: Library, ctx: dict) -> str:
    f, fx = _find_fixture(s, a.fixture_id)
    f.fixtures = [x for x in f.fixtures if x.id != fx.id]
    return f"Poistettiin {_FIXTURE_NAMES[fx.kind.value]} {fx.id}."


# ------------------------------------------------------------------ sauna: lauteet ja ikkunan automaattinen sijoitus

DEFAULT_BENCH_TIERS = 2
_BENCH_SHAPE_FI = {"straight": "suora", "l_shape": "L-muotoinen", "u_shape": "U-muotoinen", "stepped": "porraslaude"}
_KEEP_BENCH_PARAMS = ("top_bench_height_mm", "ceiling_height_mm")


def _t_set_sauna_bench(s: BuildingSpec, a: SetSaunaBenchArgs, lib: Library, ctx: dict) -> str:
    from . import sauna as sa
    f = _floor(s, a.floor_id)
    room = next((r for r in f.rooms if r.id == a.room_id), None)
    if room is None:
        raise ToolError("VALIDATION_ERROR", f"Huonetta {a.room_id} ei ole kerroksessa {f.id}.",
                        details=[{"loc": ["room_id"], "type": "not_found"}])
    rr = sa.room_rect(room)
    if rr is None:
        raise ToolError("VALIDATION_ERROR", f"Lauteen automaattinen sijoitus vaatii suorakaiteen muotoisen huoneen "
                                            f"({room.id}); käytä add_fixture/update_fixture.",
                        details=[{"loc": ["room_id"], "type": "not_rectangle"}])
    ref = a.product_ref if "product_ref" in a.model_fields_set else sa.generic_bench_ref(lib, a.shape)
    _check_fixture_product(FixtureKind.sauna_bench, ref, lib)
    item = find_component(lib, ref)[1] if ref else None
    cur = next((x for x in f.fixtures if x.kind == FixtureKind.sauna_bench
                and (x.room_id == room.id or (x.room_id is None and sa.in_rect(x.x_mm, x.y_mm, rr)))), None)
    wall = a.wall
    if wall is None and cur is not None:
        wall = {v: k for k, v in sa.WALL_ROT.items()}.get(int(cur.rotation_deg))
    zones = sa.heater_zones(s, lib, room, rr)
    # tasomäärä: annettu tai tuotteen oletus; jos oletus ei mahdu, kokeillaan pienempiä (deterministinen järjestys)
    n0 = a.tiers or int((item.tiers if item is not None and item.tiers else None) or DEFAULT_BENCH_TIERS)
    tier_opts = [a.tiers] if a.tiers else list(range(n0, 0, -1))
    plan, why, tiers_used = None, "", a.tiers
    for n in tier_opts:
        dims = sa.bench_dims(item, n, a.shape)
        plan, why = sa.plan_bench(rr, zones, a.shape, dims, wall, a.wing_side, a.wing_length_mm)
        if plan is None and a.wall is None and wall is not None:     # nykyinen seinä ei käy → kokeillaan muita
            plan, why = sa.plan_bench(rr, zones, a.shape, dims, None, a.wing_side, a.wing_length_mm)
        if plan is not None:
            tiers_used = n if (a.tiers or n != n0) else None
            break
    if plan is None:
        raise ToolError("VALIDATION_ERROR", f"Lauteen muoto {_BENCH_SHAPE_FI[a.shape]} ei mahdu huoneeseen {room.id}: "
                                            f"{why}. Valitse toinen muoto, seinä tai pienempi tasomäärä.",
                        details=[{"loc": ["shape"], "type": "does_not_fit", "reason": why}])
    params: dict[str, Any] = {k: v for k, v in (cur.params if cur else {}).items() if k in _KEEP_BENCH_PARAMS}
    params.update({"length_mm": plan.length, "shape": a.shape})
    if tiers_used is not None:
        params["tiers"] = float(tiers_used)
    if plan.wing_length is not None:
        params["wing_length_mm"] = plan.wing_length
    if plan.wing_side is not None:
        params["wing_side"] = plan.wing_side
    fid = cur.id if cur is not None else _next_id(s, "FX")
    fx = Fixture(id=fid, kind=FixtureKind.sauna_bench, product_ref=ref, room_id=room.id, x_mm=plan.x, y_mm=plan.y,
                 rotation_deg=plan.rotation, params=params, locked=cur.locked if cur else False)
    f.fixtures = [fx if x.id == fid else x for x in f.fixtures] if cur is not None else f.fixtures + [fx]
    extra = f", siipi {_fmt(plan.wing_length)} mm" if plan.wing_length else ""
    return (f"{'Päivitettiin' if cur else 'Lisättiin'} laude {fid} huoneeseen {room.id}: "
            f"{_BENCH_SHAPE_FI[a.shape]}, seinä {plan.wall}, pituus {_fmt(plan.length)} mm{extra}"
            f"{f', {tiers_used} tasoa' if tiers_used else ''}"
            f"{' (tasoja vähennetty, jotta laude mahtuu)' if tiers_used and not a.tiers else ''} (luonnos).")


def _wall_span(w: Wall, lo: float, hi: float) -> tuple[float, float]:
    """Akselin väli [lo, hi] → seinän offset-väli (etäisyys alkupisteestä)."""
    if abs(w.start.y - w.end.y) < 1:
        a, b = (lo - w.start.x, hi - w.start.x) if w.end.x > w.start.x else (w.start.x - hi, w.start.x - lo)
    else:
        a, b = (lo - w.start.y, hi - w.start.y) if w.end.y > w.start.y else (w.start.y - hi, w.start.y - lo)
    return max(0.0, a), min(_wall_len(w), b)


def _t_place_window(s: BuildingSpec, a: PlaceWindowArgs, lib: Library, ctx: dict) -> str:
    from . import sauna as sa
    from .fittings import DEFAULT_RULES
    f, w = _find_wall(s, a.wall_id)
    if w.kind != WallKind.exterior:
        raise ToolError("VALIDATION_ERROR", f"Ikkunan voi sijoittaa vain ulkoseinälle ({w.id} on väliseinä).",
                        details=[{"loc": ["wall_id"], "type": "not_exterior"}])
    _check_axis_aligned(w.start, w.end)
    xaxis = abs(w.start.y - w.end.y) < 1
    coord = w.start.y if xaxis else w.start.x
    t = _profile_width(lib, w.profile_id or DEFAULT_EXTERIOR_PROFILE)
    rid = a.room_id
    if a.bench_window and rid is None:
        rid = next((r.id for r in f.rooms if sa.is_sauna(r) and (rr := sa.room_rect(r)) is not None
                    and min(abs(coord - rr[1 if xaxis else 0]), abs(coord - rr[3 if xaxis else 2])) <= t / 2 + 50),
                   None)
        if rid is None:
            raise ToolError("VALIDATION_ERROR", f"Laudeikkuna vaatii löylyhuoneen seinän {w.id} vieressä.",
                            details=[{"loc": ["bench_window"], "type": "no_sauna"}])
    seg = (0.0, _wall_len(w))
    room = None
    if rid is not None:
        room = next((r for r in f.rooms if r.id == rid), None)
        rr = sa.room_rect(room) if room is not None else None
        if rr is None:
            raise ToolError("VALIDATION_ERROR", f"Huonetta {rid} ei löydy tai se ei ole suorakaide.",
                            details=[{"loc": ["room_id"], "type": "not_found"}])
        near = min(abs(coord - rr[1 if xaxis else 0]), abs(coord - rr[3 if xaxis else 2]))
        if near > t / 2 + 50:
            raise ToolError("VALIDATION_ERROR", f"Huone {rid} ei rajaudu seinään {w.id}.",
                            details=[{"loc": ["room_id"], "type": "not_adjacent"}])
        seg = _wall_span(w, rr[0], rr[2]) if xaxis else _wall_span(w, rr[1], rr[3])
    width, height = a.width_mm, a.height_mm
    if a.bench_window and "height_mm" not in a.model_fields_set:
        height = 400.0
    if a.bench_window and "width_mm" not in a.model_fields_set:
        width = 1000.0
    sill = a.sill_mm if a.sill_mm is not None else 900.0
    note = ""
    segs: list[tuple[float, float]] = [seg]
    if a.bench_window:
        prep = prepare(s, lib)
        benches = [r for r in (prep.fittings.fixtures if prep.fittings else [])
                   if r.kind == FixtureKind.sauna_bench and r.room_id == rid]
        if not benches:
            raise ToolError("VALIDATION_ERROR", f"Laudeikkuna vaatii lauteen huoneessa {rid}.",
                            details=[{"loc": ["bench_window"], "type": "no_bench"}])
        bres = benches[0]
        if a.sill_mm is None:
            sill = round(bres.height_mm + DEFAULT_RULES.bench_window_sill_above_top_mm, 1)
            note = (f" Alareuna {_fmt(sill)} mm = ylin laude {_fmt(bres.height_mm)} mm + "
                    f"{_fmt(DEFAULT_RULES.bench_window_sill_above_top_mm)} mm (luonnossääntö).")
        b0, b1 = (bres.bbox.min.x, bres.bbox.max.x) if xaxis else (bres.bbox.min.y, bres.bbox.max.y)
        bs = _wall_span(w, b0, b1)
        bseg = (max(seg[0], bs[0]), min(seg[1], bs[1]))
        if bseg[1] - bseg[0] >= width:          # ensisijaisesti lauteen kohdalle
            segs.insert(0, bseg)
    if a.product_ref is not None:
        item = _check_product(lib, a.product_ref, OPENING_CATEGORY["window"], "ikkuna")
        if "width_mm" not in a.model_fields_set and getattr(item, "width_mm", None):
            width = float(item.width_mm)
        if "height_mm" not in a.model_fields_set and getattr(item, "height_mm", None):
            height = float(item.height_mm)
    if seg[1] - seg[0] < width:
        raise ToolError("VALIDATION_ERROR", f"Ikkuna {_fmt(width)} mm ei mahdu seinälle {w.id}"
                                            f"{f' huoneen {rid} kohdalle' if rid else ''} ({_fmt(seg[1] - seg[0])} mm).",
                        details=[{"loc": ["width_mm"], "type": "does_not_fit"}])
    oid = _next_id(s, "O", a.id)

    def cands_of(sg: tuple[float, float]) -> list[float]:
        lo, hi = sg[0], sg[1] - width
        mid = _r((lo + hi) / 2)
        out: list[float] = []
        for k in range(_PLACE_MAX_STEPS):
            for sign in ((1,) if k == 0 else (-1, 1)):
                off = _r(mid + sign * k * RELOCATE_STEP_MM)
                if lo - 0.05 <= off <= hi + 0.05 and off not in out:
                    out.append(off)
        return out

    before = set(opening_errors(s, lib))
    chosen: Optional[float] = None
    for strict in (True, False):
        for off in (o for sg in segs for o in cands_of(sg)):
            trial = s.model_copy(deep=True)
            tf = next(x for x in trial.floors if x.id == f.id)
            tf.openings = tf.openings + [Opening(id=oid, wall_id=w.id, kind=OpeningKind.window, offset_mm=off,
                                                 width_mm=width, height_mm=height, sill_mm=sill,
                                                 product_ref=a.product_ref)]
            issues = validate_spec(trial, lib)
            ids = {x.id for fl in trial.floors for x in fl.openings}
            errs = {(i.entity_id, i.code) for i in issues
                    if i.severity.value == "error" and i.entity_id in ids and i.code.startswith("OPENING_")}
            if errs - before:
                continue
            if strict and any(i.entity_id == oid and i.code == "OPENING_NEAR_JOINT" for i in issues):
                continue
            chosen = off
            break
        if chosen is not None:
            break
    if chosen is None:
        raise ToolError("VALIDATION_ERROR", f"Ikkunalle {_fmt(width)} × {_fmt(height)} mm ei löytynyt vapaata paikkaa "
                                            f"seinältä {w.id}{f' huoneen {rid} kohdalta' if rid else ''} (aukot, "
                                            "liitokset tai seinän korkeus). Pienennä ikkunaa tai valitse toinen seinä.",
                        details=[{"loc": ["wall_id"], "type": "no_free_position"}])
    f.openings = f.openings + [Opening(id=oid, wall_id=w.id, kind=OpeningKind.window, offset_mm=chosen,
                                       width_mm=width, height_mm=height, sill_mm=sill, product_ref=a.product_ref)]
    what = "laudeikkuna" if a.bench_window else "ikkuna"
    return (f"Lisättiin {what} {oid} seinälle {w.id}: {_fmt(width)} × {_fmt(height)} mm, etäisyys seinän alusta "
            f"{_fmt(chosen)} mm (automaattinen sijoitus).{note}")


# ------------------------------------------------------------------ pintakäsittely ja kate (schema 1.3)

def _set_finish(s: BuildingSpec, upd: dict[str, Any]) -> None:
    cur = s.finish or Finish()
    new = cur.model_copy(update=upd)
    s.finish = None if all(v is None for v in new.model_dump().values()) else new


def _t_set_wall_finish(s: BuildingSpec, a: SetWallFinishArgs, lib: Library, ctx: dict) -> str:
    given = a.model_fields_set & {"exterior_stain_ref", "interior_stain_ref"}
    if not given:
        raise ToolError("VALIDATION_ERROR", "Anna exterior_stain_ref ja/tai interior_stain_ref (null poistaa).")
    upd: dict[str, Any] = {}
    parts = []
    for fld, sub, label in (("exterior_stain_ref", "wall_stain", "ulkoseinät"),
                            ("interior_stain_ref", "interior_stain", "sisäseinät")):
        if fld not in given:
            continue
        ref = getattr(a, fld)
        if ref is not None:
            item = _check_product(lib, ref, "finishes", f"{label} (pintakäsittely)")
            if (item.category or "").lower() != sub:
                ctx["issues"].append(Issue(code="FINISH_USE_MISMATCH", severity=Severity.info, entity_id=item.id,
                                           message=f"Tuote {item.id} on luokassa '{item.category}', mutta se "
                                                   f"asetettiin: {label} (odotettiin {sub})."))
            desc = f"{item.id} ({item.manufacturer or ''} {item.model or ''} {item.color_code or ''})"
            parts.append(f"{label} {' '.join(desc.split())}")
        else:
            parts.append(f"{label} – (poistettu)")
        upd[fld] = ref
    _set_finish(s, upd)
    return "Pintakäsittely: " + ", ".join(parts) + "."


def _t_set_roof_material(s: BuildingSpec, a: SetRoofMaterialArgs, lib: Library, ctx: dict) -> str:
    if a.roof_material_ref is None:
        if a.color_code is not None:
            raise ToolError("VALIDATION_ERROR", "color_code vaatii katemateriaalin (roof_material_ref).")
        _set_finish(s, {"roof_material_ref": None, "roof_color_code": None})
        return "Poistettiin katemateriaali."
    item = _check_product(lib, a.roof_material_ref, "roofing", "katemateriaali")
    assert isinstance(item, RoofingProduct)
    code: Optional[str]
    note = ""
    if a.color_code is not None:
        if find_roofing_color(item, a.color_code) is None:
            codes = ", ".join(c.code for c in item.colors[:20]) or "ei värejä kirjastossa"
            raise ToolError("VALIDATION_ERROR", f"Katteella {item.id} ei ole värikoodia '{a.color_code}' "
                                                f"(vaihtoehdot: {codes}).",
                            details=[{"loc": ["color_code"], "type": "unknown_color"}])
        code = a.color_code
    else:
        old = s.finish.roof_color_code if s.finish else None
        code = old if old is not None and find_roofing_color(item, old) is not None else None
        if old is not None and code is None:
            note = f" Aiempi väri {old} ei kuulu uudelle katteelle; väri poistettiin."
    _set_finish(s, {"roof_material_ref": item.id, "roof_color_code": code})
    pitch = 0.0 if s.roof.type == RoofType.flat else s.roof.pitch_deg
    lo, hi = item.min_pitch_deg, item.max_pitch_deg
    if (lo is not None and pitch < lo - 1e-9) or (hi is not None and pitch > hi + 1e-9):
        ctx["issues"].append(Issue(
            code="ROOF_PITCH_MATERIAL", severity=Severity.warning, entity_id=item.id,
            message=f"Katon kaltevuus {pitch:g}° on katteen {item.id} sallitun alueen "
                    f"{format(lo, 'g') if lo is not None else '?'}–{format(hi, 'g') if hi is not None else '?'}° "
                    "ulkopuolella."))
    col = find_roofing_color(item, code)
    cdesc = f", väri {col.code} {col.name or ''}".rstrip() if col else ""
    return f"Katemateriaaliksi asetettiin {item.id} ({item.manufacturer or ''} {item.model or ''}".rstrip() \
        + f"){cdesc}." + note


# ------------------------------------------------------------------ kantavat rakenteet (schema 1.4)

_SECTION_FIELDS = {"member_section": ("rafter", "joist"), "ridge_section": ("ridge_beam", "purlin"),
                   "purlin_section": ("purlin",)}
_SECTION_ALLOWED = {RoofStructureSystem.trusses: (), RoofStructureSystem.rafters: ("member_section", "ridge_section"),
                    RoofStructureSystem.purlins: ("ridge_section", "purlin_section"), RoofStructureSystem.none: ()}
_FIELD_FI = {"member_section": "parsien/vasojen poikkileikkaus", "ridge_section": "harjapalkin/-orren poikkileikkaus",
             "purlin_section": "orsien poikkileikkaus"}


def _check_section(lib: Library, sid: str, uses: tuple[str, ...], what: str, loc: str):
    sl = structural_of(lib)
    sec = next((x for x in sl.sections if x.id == sid), None)
    ok = [x.id for x in sl.sections if any(u in x.uses for u in uses)]
    if sec is None or not any(u in sec.uses for u in uses):
        why = "ei löydy rakennekirjastosta" if sec is None else "ei sovellu tähän käyttöön"
        raise ToolError("VALIDATION_ERROR", f"{what}: poikkileikkaus '{sid}' {why} ({sl.version}). Vaihtoehdot: "
                                            + (", ".join(ok) or "ei yhtään (rakennekirjasto puuttuu)") + ".",
                        details=[{"loc": [loc], "type": "structural_section"}])
    return sec


def _check_snow_load(new: RoofStructure, a: SetRoofStructureArgs, ctx: dict) -> RoofStructure:
    """Maan ominaislumikuorma s_k (OQ-ST-002): käyttäjän/suunnittelijan syöttämä arvo lähteineen. Maa = argumentti,
    aiempi arvo tai projektin maa (apply_tool country). Jos maaprofiilissa on lähteellinen arvojoukko (FI: YM 6/16),
    arvon on kuuluttava siihen. Ohjelma ei päättele arvoa paikkakunnasta."""
    def _kn(x: float) -> str:
        return f"{x:g}".replace(".", ",")

    if new.snow_load_kn_m2 is None:
        return new.model_copy(update={"snow_load_country": None}) if new.snow_load_country is not None else new
    if not {"snow_load_kn_m2", "snow_load_country"} & a.model_fields_set:
        return new        # arvo ei muutu tässä kutsussa (vanha arvo säilyy; generointi varoittaa tarvittaessa)
    country = a.snow_load_country or ctx.get("country") or new.snow_load_country
    if country is None:
        raise ToolError("VALIDATION_ERROR", "Lumikuorman tarkistukseen tarvitaan maa: anna snow_load_country "
                                            "(esim. FI) tai aseta projektille maa.",
                        details=[{"loc": ["snow_load_country"], "type": "missing"}])
    country = country.upper()
    if get_country(country) is None:
        raise ToolError("VALIDATION_ERROR", f"Maata {country} ei ole maaprofiileissa; lumikuormaa ei voi tarkistaa.",
                        details=[{"loc": ["snow_load_country"], "type": "unknown_country"}])
    vals = ground_snow_load_values(country)
    v = float(new.snow_load_kn_m2)
    if vals is not None and not any(abs(x - v) < 1e-9 for x in vals):
        src = ground_snow_load_source(country) or {}
        raise ToolError("VALIDATION_ERROR",
                        f"Maan ominaislumikuorma s_k = {_kn(v)} kN/m² ei ole maan {country} kansallisen liitteen arvo. "
                        f"Sallitut arvot: {', '.join(_kn(x) for x in vals)} kN/m²"
                        + (f" ({src.get('title')})" if src.get("title") else "")
                        + ". Lue arvo rakennuspaikan mukaan kartasta; ohjelma ei päättele sitä paikkakunnasta.",
                        details=[{"loc": ["snow_load_kn_m2"], "type": "snow_load_not_allowed",
                                  "allowed": vals, "country": country}])
    return new.model_copy(update={"snow_load_country": country})


def _t_set_roof_structure(s: BuildingSpec, a: SetRoofStructureArgs, lib: Library, ctx: dict) -> str:
    given = a.model_fields_set - {"system"}
    cur = s.roof.structure
    if cur is not None and cur.system == a.system:
        base = cur.model_copy()
    else:   # järjestelmä vaihtuu: järjestelmäkohtaiset valinnat palaavat oletuksiin, yleiset säilyvät
        keep = {k: getattr(cur, k) for k in ("sheathing", "underlay", "snow_load_kn_m2", "snow_load_source",
                                             "snow_load_country", "wind_terrain")} if cur is not None else {}
        base = RoofStructure(system=a.system, **keep)
    upd: dict[str, Any] = {}
    for k in sorted(given):
        v = getattr(a, k)
        if k in ("sheathing", "underlay") and v is None:
            v = RoofStructure.model_fields[k].default
        upd[k] = v
    new = base.model_copy(update=upd)
    for k in _SECTION_FIELDS:
        v = getattr(new, k)
        if v is None:
            continue
        if k not in _SECTION_ALLOWED[a.system]:
            why = ("kattoristikot mitoittaa ja valmistaa ristikkovalmistaja; poikkileikkausta ei valita mallissa"
                   if a.system == RoofStructureSystem.trusses else
                   f"kenttä ei koske järjestelmää {a.system.value}")
            raise ToolError("VALIDATION_ERROR", f"{_FIELD_FI[k]}: {why}.", details=[{"loc": [k], "type": "not_allowed"}])
        _check_section(lib, v, _SECTION_FIELDS[k], _FIELD_FI[k], k)
    if a.system == RoofStructureSystem.none and new.spacing_mm is not None:
        raise ToolError("VALIDATION_ERROR", "k-jakoa ei voi antaa, kun kattorakennetta ei ole (system = none).")
    if a.system == RoofStructureSystem.purlins and s.roof.type == RoofType.flat:
        raise ToolError("VALIDATION_ERROR", "Orsirakenne vaatii harja- tai pulpettikaton (orret päätyjen varassa); "
                                            "tasakatolle valitse rafters (vasat) tai trusses.")
    if (new.snow_load_kn_m2 is None) != (new.snow_load_source is None):
        raise ToolError("VALIDATION_ERROR", "Lumikuorma (snow_load_kn_m2) ja sen lähde (snow_load_source, esim. "
                                            "rakennesuunnittelija tai rakennusvalvonta) annetaan yhdessä.")
    new = _check_snow_load(new, a, ctx)
    s.roof = s.roof.model_copy(update={"structure": new})
    sp = f" k{_fmt(new.spacing_mm)}" if new.spacing_mm is not None else " (k-jako kirjaston luonnosoletus)"
    msg = f"Kattorakenteeksi asetettiin {SYSTEM_NAMES_FI[a.system.value]}"
    if a.system == RoofStructureSystem.none:
        return msg + " (vain luonnos: kantavia osia ei mallinneta)."
    msg += sp + "."
    if new.snow_load_kn_m2 is not None and {"snow_load_kn_m2", "snow_load_country"} & a.model_fields_set:
        sk = f"{new.snow_load_kn_m2:g}".replace(".", ",")
        msg += (f" Maan ominaislumikuorma s_k = {sk} kN/m² ({new.snow_load_country}, käyttäjän syöttämä; lähde: "
                f"{new.snow_load_source}).")
    if a.system == RoofStructureSystem.trusses:
        msg += " Ristikot mitoittaa ristikkovalmistaja; malli antaa määrän, jännevälin, kaltevuuden ja k-välin."
    return msg + " Ei rakennelaskentaa: vaatii rakennesuunnittelijan mitoituksen."


# ------------------------------------------------------------------ parvi, polviseinä ja terassikatos (schema 1.6)

# Kulkuvarausten LUONNOSmitat (simuloitu, ei määräysarvoja; OQ-LOFT-003): (leveys avoimen reunan suunnassa, pituus)
LADDER_RESERVATION_MM = (600.0, 1200.0)
STAIR_RESERVATION_MM = (1000.0, 2800.0)
HATCH_RESERVATION_MM = (700.0, 1000.0)
_LOFT_KIND_FI = {"loft": "parvi", "half_storey": "1,5-kerroksen yläkerta"}


def _frame_of(s: BuildingSpec, lib: Library) -> tuple[str, float, float, float, float]:
    from .loft import interior_frame
    prep = prepare(s, lib)
    fr = interior_frame(s, prep.floors, prep.roof)
    if fr is None:
        raise ToolError("VALIDATION_ERROR", "Parvea ei voi lisätä: rakennuksella ei ole ulkoseinien muodostamaa "
                                            "päärunkoa (luo ensin rakennus).")
    if prep.roof is None or prep.roof.result is None:
        raise ToolError("VALIDATION_ERROR", "Parvea ei voi lisätä: katon geometriaa ei muodostettu (ks. katon "
                                            "varoitukset); parven vapaa korkeus lasketaan katosta.")
    return fr


def _auto_access(kind: str, loft_kind: str, side: str, fr: tuple[str, float, float, float, float], u0: float,
                 u1: float) -> Optional[LoftAccess]:
    axis, U0, U1, V0, V1 = fr
    vm = (V0 + V1) / 2
    if kind == "none":
        return None
    if side != "full":
        edge, sgn = (u1, 1.0) if side == "start" else (u0, -1.0)
        w, ln = LADDER_RESERVATION_MM if kind == "ladder" else STAIR_RESERVATION_MM
        uc, vc, su, sv = edge + sgn * ln / 2, vm, ln, w      # varaus avoimen reunan edessä (alakerrassa)
    else:
        w, ln = HATCH_RESERVATION_MM if kind == "ladder" else STAIR_RESERVATION_MM
        uc, vc, su, sv = U0 + ln / 2, V0 + w / 2, ln, w      # aukko päätyseinän ja räystässeinän nurkkaan
    x, y = (uc, vc) if axis == "x" else (vc, uc)
    sx, sy = (su, sv) if axis == "x" else (sv, su)
    return LoftAccess(kind=kind, x_mm=_r(x), y_mm=_r(y), size_x_mm=_r(sx), size_y_mm=_r(sy))


def _t_set_loft(s: BuildingSpec, a: SetLoftArgs, lib: Library, ctx: dict) -> str:
    fr = _frame_of(s, lib)
    axis, U0, U1, V0, V1 = fr
    cur = s.loft
    given = a.model_fields_set
    base = cur.model_copy(deep=True) if cur is not None else Loft()
    upd: dict[str, Any] = {}
    for k in ("kind", "side", "depth_mm", "floor_z_mm", "joist_section", "joist_spacing_mm", "floor_build_up_mm",
              "roof_build_up_mm", "railing", "railing_height_mm"):
        if k in given:
            v = getattr(a, k)
            if v is None and k in ("kind", "side", "railing"):
                v = Loft.model_fields[k].default
            upd[k] = v
    if "kind" in given and a.kind == "half_storey" and "side" not in given:
        upd["side"] = "full"
    if "kind" in given and a.kind == "loft" and "side" not in given and base.side == "full":
        upd["side"] = "start"
    new = base.model_copy(update=upd)
    length = U1 - U0
    if new.side == "full":
        if "depth_mm" in given and a.depth_mm is not None:
            raise ToolError("VALIDATION_ERROR", "Syvyyttä ei anneta, kun parvi kattaa koko sisäalan (side: full); "
                                                "valitse side start tai end.",
                            details=[{"loc": ["depth_mm"], "type": "not_allowed"}])
        new = new.model_copy(update={"depth_mm": None})
    else:
        if new.depth_mm is None:
            new = new.model_copy(update={"depth_mm": _r(max(1200.0, min(length - 600.0, round(length * 0.4 / 100) * 100)))})
        if new.depth_mm > length - TOL:
            raise ToolError("VALIDATION_ERROR",
                            f"Parven syvyys {_fmt(new.depth_mm)} mm ylittää rakennuksen sisäpituuden harjan suunnassa "
                            f"({_fmt(length)} mm); käytä side: full (koko sisäala).",
                            details=[{"loc": ["depth_mm"], "type": "too_deep"}])
    if new.joist_section is not None:
        _check_section(lib, new.joist_section, ("joist",), "Välipohjapalkit", "joist_section")
    u0, u1 = (U0, U1) if new.side == "full" else ((U0, U0 + new.depth_mm) if new.side == "start"
                                                  else (U1 - new.depth_mm, U1))
    reposition = ("side" in given or "kind" in given or "depth_mm" in given) and cur is not None and \
        cur.access is not None and "access" not in given and "access_kind" not in given
    if "access" in given:
        new = new.model_copy(update={"access": LoftAccess(**a.access.model_dump()) if a.access else None})
    elif "access_kind" in given or cur is None or reposition:
        kind = a.access_kind or (cur.access.kind if cur is not None and cur.access is not None else
                                 ("stair" if new.kind == "half_storey" else "ladder"))
        new = new.model_copy(update={"access": _auto_access(kind, new.kind, new.side, fr, u0, u1)})
    if "rooms" in given:
        rooms = []
        used = {r.id for r in (a.rooms or []) if r.id}
        n = 0
        rx0, rx1 = (u0, u1) if axis == "x" else (V0, V1)
        ry0, ry1 = (V0, V1) if axis == "x" else (u0, u1)
        for r in a.rooms or []:
            rid = r.id
            if rid is None:
                n += 1
                while f"LR{n}" in used:
                    n += 1
                rid = f"LR{n}"
            pts = [Point2(x=_r(p.x), y=_r(p.y)) for p in r.polygon]
            if any(p.x < rx0 - ROOM_INSIDE_TOL_MM or p.x > rx1 + ROOM_INSIDE_TOL_MM or p.y < ry0 - ROOM_INSIDE_TOL_MM
                   or p.y > ry1 + ROOM_INSIDE_TOL_MM for p in pts):
                raise ToolError("VALIDATION_ERROR", f"Parven huone {r.name} ulottuu parven alueen ulkopuolelle.",
                                details=[{"loc": ["rooms"], "type": "outside_loft"}])
            if abs(polygon_area([(p.x, p.y) for p in pts])) < LIMITS["min_room_area_mm2"]:
                raise ToolError("VALIDATION_ERROR", f"Parven huone {r.name} on liian pieni (alle 0,5 m²).")
            rooms.append(Room(id=rid, name=r.name, function=r.function, polygon=pts))
        if len({r.id for r in rooms}) != len(rooms):
            raise ToolError("VALIDATION_ERROR", "Parven huoneiden tunnisteet toistuvat.")
        new = new.model_copy(update={"rooms": rooms})
    s.loft = new
    what = _LOFT_KIND_FI[new.kind]
    pos = "koko sisäala" if new.side == "full" else \
        f"{'alku' if new.side == 'start' else 'loppu'}päädyssä, syvyys {_fmt(new.depth_mm)} mm"
    acc = {"ladder": "tikkaat", "stair": "porras"}.get(new.access.kind, "") if new.access else "ei kulkua"
    msg = f"{'Asetettiin' if cur is not None else 'Lisättiin'} {what} ({pos}; kulku: {acc})."
    return msg + (" Välipohjapalkit ja vapaat korkeudet ovat luonnosta; ei rakennelaskentaa (vaatii "
                  "rakennesuunnittelijan mitoituksen).")


def _t_remove_loft(s: BuildingSpec, a: "NoArgs", lib: Library, ctx: dict) -> str:
    if s.loft is None:
        raise ToolError("NOT_FOUND", "Suunnitelmassa ei ole parvea.")
    s.loft = None
    return "Poistettiin parvi (välipohja, kaide ja kulkuaukko)."


def _t_set_knee_wall(s: BuildingSpec, a: SetKneeWallArgs, lib: Library, ctx: dict) -> str:
    v = a.knee_wall_mm
    if not v:
        if s.knee_wall_mm is None:
            return "Polviseinää ei ole."
        s.knee_wall_mm = None
        return "Poistettiin polviseinä (ulkoseinät alakerran korkeuteen)."
    s.knee_wall_mm = _r(v)
    return (f"Asetettiin polviseinä {_fmt(v)} mm: ulkoseinät korotetaan {_fmt(s.target_wall_height_mm)} + {_fmt(v)} mm "
            "korkeuteen (hirsikertoihin pyöristettynä); väliseinät jäävät alakerran korkeuteen. Jäykistys ja "
            "kattorakenteen tuenta vaativat rakennesuunnittelijan mitoituksen.")


_TERRACE_ROOF_FI = {"extension": "päärakennuksen lappeen jatke", "shed": "pulpettikatos", "gable": "harjakatos"}


def _t_set_terrace_roof(s: BuildingSpec, a: SetTerraceRoofArgs, lib: Library, ctx: dict) -> str:
    t = _find_terrace(s, a.terrace_id)
    if a.type == "none":
        if t.roof is None:
            raise ToolError("NOT_FOUND", f"Terassilla {t.id} ei ole katosta.")
        s.terraces = [x.model_copy(update={"roof": None}) if x.id == t.id else x for x in s.terraces]
        return f"Poistettiin terassin {t.id} katos."
    given = a.model_fields_set - {"terrace_id", "type"}
    base = t.roof.model_copy() if t.roof is not None and t.roof.type == a.type else \
        TerraceRoof(type=a.type, **({k: getattr(t.roof, k) for k in ("overhang_mm", "post_section", "beam_section",
                                                                   "rafter_section", "post_spacing_mm",
                                                                   "rafter_spacing_mm")} if t.roof else {}))
    upd = {k: getattr(a, k) for k in sorted(given)}
    if "overhang_mm" in upd and upd["overhang_mm"] is None:
        upd["overhang_mm"] = TerraceRoof.model_fields["overhang_mm"].default
    new = base.model_copy(update=upd)
    if a.type == "extension" and new.pitch_deg is not None:
        raise ToolError("VALIDATION_ERROR", "Lappeen jatkeen kaltevuus on päärakennuksen katon kaltevuus; älä anna "
                                            "pitch_deg (valitse shed tai gable omalle kaltevuudelle).",
                        details=[{"loc": ["pitch_deg"], "type": "not_allowed"}])
    for k, uses, what in (("post_section", ("column",), "Katoksen pilarit"), ("beam_section", ("beam",), "Katoksen palkit"),
                          ("rafter_section", ("rafter",), "Katoksen parret")):
        v = getattr(new, k)
        if v is not None:
            _check_section(lib, v, uses, what, k)
    s.terraces = [x.model_copy(update={"roof": new}) if x.id == t.id else x for x in s.terraces]
    if a.type == "extension":
        from .loft import compute_loft
        prep = prepare(s, lib)
        out = compute_loft(s, lib, prep.floors, prep.roof)
        if any(i.code == "TERRACE_ROOF_EXTENSION_UNSUPPORTED" and i.entity_id == t.id for i in out.issues):
            raise ToolError("VALIDATION_ERROR",
                            f"Terassin {t.id} katosta ei voi tehdä päärakennuksen lappeen jatkeena: terassi ei ole "
                            "kaltevan katon räystässivulla. Valitse shed (oma pulpetti) tai gable.",
                            details=[{"loc": ["type"], "type": "extension_unsupported"}])
    return (f"Terassille {t.id} asetettiin katos: {_TERRACE_ROOF_FI[a.type]}"
            + (f", {new.pitch_deg:g}°" if new.pitch_deg is not None else "")
            + ". Pilarit, palkit ja parret luonnoksena; vaatii rakennesuunnittelijan mitoituksen.")


def _find_member(s: BuildingSpec, mid: str) -> tuple[str, Column | Beam]:
    for c in s.columns:
        if c.id == mid:
            return "column", c
    for b in s.beams:
        if b.id == mid:
            return "beam", b
    raise ToolError("NOT_FOUND", f"Pilaria tai palkkia {mid} ei löydy (kattorakenteen generoituja osia muutetaan "
                                 "työkalulla set_roof_structure).")


def _check_supports(s: BuildingSpec, ids: list[str], self_id: Optional[str] = None) -> list[str]:
    valid = {c.id for c in s.columns} | {w.id for f in s.floors for w in f.walls}
    out: list[str] = []
    for i in ids:
        if i == self_id or i not in valid:
            raise ToolError("VALIDATION_ERROR", f"Tukea {i} ei löydy pilareista eikä seinistä.",
                            details=[{"loc": ["support_ids"], "type": "unknown_support"}])
        if i not in out:
            out.append(i)
    return out


def _beam_geom_ok(start: Point2 | P2, end: Point2 | P2) -> None:
    L = ((end.x - start.x) ** 2 + (end.y - start.y) ** 2) ** 0.5
    if L < 100:
        raise ToolError("VALIDATION_ERROR", "Palkin pituuden on oltava vähintään 100 mm.")
    if L > LIMITS["wall_length_mm"] + TOL:
        raise ToolError("VALIDATION_ERROR", f"Palkin enimmäispituus on {_fmt(LIMITS['wall_length_mm'])} mm.")


_PURPOSE_FI = {"terrace_canopy": "terassin katos", "open_space": "avotila", "ridge_support": "harjapalkin tuki",
               "other": "muu"}


def _t_add_column(s: BuildingSpec, a: AddColumnArgs, lib: Library, ctx: dict) -> str:
    sec = _check_section(lib, a.section_id, ("column",), "Pilari", "section_id")
    cid = _next_id(s, "C", a.id)
    s.columns = s.columns + [Column(id=cid, x_mm=_r(a.x_mm), y_mm=_r(a.y_mm), base_z_mm=_r(a.base_z_mm),
                                    height_mm=_r(a.height_mm) if a.height_mm is not None else None, section_id=sec.id,
                                    purpose=a.purpose)]
    h = f"korkeus {_fmt(a.height_mm)} mm" if a.height_mm is not None else "korkeus automaattinen"
    return (f"Lisättiin pilari {cid} ({sec.name or sec.id}) kohtaan ({_fmt(a.x_mm)}, {_fmt(a.y_mm)}) mm, {h}"
            + (f", käyttö: {_PURPOSE_FI[a.purpose]}" if a.purpose else "") + ". Vaatii rakennesuunnittelijan mitoituksen.")


def _t_add_beam(s: BuildingSpec, a: AddBeamArgs, lib: Library, ctx: dict) -> str:
    sec = _check_section(lib, a.section_id, ("beam",), "Palkki", "section_id")
    _beam_geom_ok(a.start, a.end)
    sup = _check_supports(s, list(a.support_ids))
    bid = _next_id(s, "B", a.id)
    s.beams = s.beams + [Beam(id=bid, start=Point2(x=_r(a.start.x), y=_r(a.start.y)),
                              end=Point2(x=_r(a.end.x), y=_r(a.end.y)),
                              top_z_mm=_r(a.top_z_mm) if a.top_z_mm is not None else None, section_id=sec.id,
                              support_ids=sup, purpose=a.purpose)]
    return (f"Lisättiin palkki {bid} ({sec.name or sec.id}) ({_fmt(a.start.x)}, {_fmt(a.start.y)}) → "
            f"({_fmt(a.end.x)}, {_fmt(a.end.y)}) mm" + (f", tuet {', '.join(sup)}" if sup else ", ei tukia")
            + ". Vaatii rakennesuunnittelijan mitoituksen.")


_COLUMN_FIELDS = {"x_mm", "y_mm", "base_z_mm", "height_mm", "section_id", "purpose"}
_BEAM_FIELDS = {"start", "end", "top_z_mm", "section_id", "support_ids", "purpose"}
_NULLABLE = {"height_mm", "top_z_mm", "purpose"}


def _t_update_structural_member(s: BuildingSpec, a: UpdateStructuralMemberArgs, lib: Library, ctx: dict) -> str:
    kind, m = _find_member(s, a.member_id)
    given = a.model_fields_set - {"member_id"}
    if not given:
        raise ToolError("VALIDATION_ERROR", "Ei muutettavia kenttiä.")
    allowed = _COLUMN_FIELDS if kind == "column" else _BEAM_FIELDS
    bad = sorted(given - allowed)
    if bad:
        raise ToolError("VALIDATION_ERROR", f"Kenttä(t) {', '.join(bad)} eivät koske {'pilaria' if kind == 'column' else 'palkkia'} "
                                            f"(sallitut: {', '.join(sorted(allowed))}).",
                        details=[{"loc": [b], "type": "field_not_allowed"} for b in bad])
    upd: dict[str, Any] = {}
    for k in sorted(given):
        v = getattr(a, k)
        if v is None and k not in _NULLABLE:
            raise ToolError("VALIDATION_ERROR", f"{k} ei voi olla null.")
        if k == "section_id":
            v = _check_section(lib, v, ("column",) if kind == "column" else ("beam",),
                               "Pilari" if kind == "column" else "Palkki", "section_id").id
        elif k in ("start", "end"):
            v = Point2(x=_r(v.x), y=_r(v.y))
        elif k == "support_ids":
            v = _check_supports(s, list(v), m.id)
        elif isinstance(v, float):
            v = _r(v)
        upd[k] = v
    n = m.model_copy(update=upd)
    if kind == "beam":
        _beam_geom_ok(n.start, n.end)
        s.beams = [n if x.id == m.id else x for x in s.beams]
    else:
        s.columns = [n if x.id == m.id else x for x in s.columns]
    return f"Päivitettiin {'pilari' if kind == 'column' else 'palkki'} {m.id}: " + ", ".join(sorted(upd)) + "."


def _t_remove_structural_member(s: BuildingSpec, a: RemoveStructuralMemberArgs, lib: Library, ctx: dict) -> str:
    kind, m = _find_member(s, a.member_id)
    if kind == "beam":
        s.beams = [x for x in s.beams if x.id != m.id]
        return f"Poistettiin palkki {m.id}."
    s.columns = [x for x in s.columns if x.id != m.id]
    touched = sorted(b.id for b in s.beams if m.id in b.support_ids)
    s.beams = [b.model_copy(update={"support_ids": [i for i in b.support_ids if i != m.id]}) if b.id in touched else b
               for b in s.beams]
    msg = f"Poistettiin pilari {m.id}."
    if touched:
        msg += f" Pilari poistettiin palkkien {', '.join(touched)} tuista: tarkista palkkien tuenta."
    return msg


# ------------------------------------------------------------------ tontti ja sijoittelu (schema 1.5)
# docs/GEOMETRY_ENGINE.md "Tontti". Tontin tiedot (raja, pohjoissuunta, rakennusala, kaavamääräykset, maasto) ovat
# käyttäjän syöttämiä (status user_entered); AI saa vain ehdottaa sijoittelua (place_building, *_site_building).
# Ei määräystenmukaisuustarkastusta, ei keksittyjä kaava- tai määräysarvoja.

SiteCoord = Annotated[float, Field(ge=-SITE_COORD_MAX, le=SITE_COORD_MAX, allow_inf_nan=False, description="mm")]
SITE_LIMITS = {"boundary_points": 200, "building_areas": 10, "area_points": 200, "site_buildings": 20,
               "terrain_points": 200}
SITE_KIND_FI = {"residential": "asuinrakennus", "sauna": "sauna", "garage": "autotalli", "storage": "varasto",
                "other": "rakennus"}


class SP2(_A):
    x: SiteCoord
    y: SiteCoord


class SetSiteBoundaryArgs(_A):
    points: list[SP2] = Field(max_length=SITE_LIMITS["boundary_points"], description=(
        "Tonttirajan kärkipisteet tontin paikallisessa koordinaatistossa (mm), järjestyksessä; [] poistaa rajan. "
        "Lähde: käyttäjän aineisto (esim. kiinteistörekisterin kartta)."))
    source: Optional[str] = Field(None, max_length=200, description="Tonttirajan lähde (vapaa teksti)")


class SetNorthArgs(_A):
    north_deg: float = Field(ge=0, lt=360, allow_inf_nan=False, description=(
        "Todellisen pohjoisen suunta asteina myötäpäivään tontin +y-akselista (0 = +y on pohjoinen)"))
    latitude_deg: Optional[float] = Field(None, ge=-90, le=90, description="Leveysaste (auringon suunta); null poistaa")
    longitude_deg: Optional[float] = Field(None, ge=-180, le=180, description="Pituusaste; null poistaa")


class SiteAreaArgs(_A):
    id: Optional[str] = _id_field()
    polygon: list[SP2] = Field(min_length=3, max_length=SITE_LIMITS["area_points"])
    label: Optional[str] = Field(None, max_length=80)


class SetBuildingAreaArgs(_A):
    areas: list[SiteAreaArgs] = Field(max_length=SITE_LIMITS["building_areas"], description=(
        "Rakennusalat (korvaa kaikki; [] poistaa). Käyttäjän piirtämä kaavan rakennusala, ei ohjelman päättelemä."))


_RULE_FIELDS = ("building_rights_m2", "building_rights_source", "min_boundary_distance_mm", "min_building_distance_mm",
                "fire_distance_mm", "max_floors", "max_height_mm", "notes", "source")


class SetSiteRulesArgs(_A):
    """Puuttuva kenttä = ennallaan, null = poistetaan. Kaikki arvot käyttäjältä (lähde suositeltava)."""
    building_rights_m2: Optional[float] = Field(None, gt=0, le=1_000_000, description="Rakennusoikeus k-m²")
    building_rights_source: Optional[str] = Field(None, max_length=200)
    min_boundary_distance_mm: Optional[float] = Field(None, ge=0, le=100_000)
    min_building_distance_mm: Optional[float] = Field(None, ge=0, le=100_000)
    fire_distance_mm: Optional[float] = Field(None, ge=0, le=100_000, description=(
        "Rakennusten välinen paloturvallisuusetäisyys käyttäjän lähteestä; ohjelma ei määritä arvoa"))
    max_floors: Optional[int] = Field(None, ge=1, le=20)
    max_height_mm: Optional[float] = Field(None, gt=0, le=100_000)
    notes: Optional[str] = Field(None, max_length=4000, description="Kaavamääräykset vapaana tekstinä")
    source: Optional[str] = Field(None, max_length=200, description="Kaava / aineisto, josta arvot on luettu")


class TerrainPointArgs(_A):
    x: SiteCoord
    y: SiteCoord
    z_mm: float = Field(ge=-100_000, le=100_000, allow_inf_nan=False)


class SetTerrainArgs(_A):
    points: Optional[list[TerrainPointArgs]] = Field(None, max_length=SITE_LIMITS["terrain_points"],
                                                     description="Korkeuspisteet (mm); [] poistaa")
    slope_pct: Optional[float] = Field(None, ge=0, le=100, description="Tasainen kaltevuus %; null poistaa")
    slope_direction_deg: Optional[float] = Field(None, ge=0, lt=360, description=(
        "Suunta (atsimuutti pohjoisesta myötäpäivään), johon maasto laskee"))
    source: Optional[str] = Field(None, max_length=200)
    clear: bool = Field(False, description="Poistaa maastotiedot kokonaan")


class PlaceBuildingArgs(_A):
    building_id: str = Field("main", min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$",
                             description="main = tämän projektin rakennus, muuten muun rakennuksen id (SB…)")
    x_mm: Optional[SiteCoord] = None
    y_mm: Optional[SiteCoord] = None
    rotation_deg: Optional[float] = Field(None, ge=-360, le=360, allow_inf_nan=False,
                                          description="Kierto vastapäivään asteina paikallisen origon ympäri")


class AddSiteBuildingArgs(_A):
    id: Optional[str] = _id_field()
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["residential", "sauna", "garage", "storage", "other"] = "other"
    width_mm: Optional[float] = Field(None, ge=1000, le=60_000, description="Suorakaiteen leveys (paikallinen x)")
    depth_mm: Optional[float] = Field(None, ge=1000, le=60_000, description="Suorakaiteen syvyys (paikallinen y)")
    outline: Optional[list[SP2]] = Field(None, min_length=3, max_length=200, description=(
        "Ääriviiva paikallisessa koordinaatistossa (vaihtoehto leveydelle/syvyydelle)"))
    x_mm: SiteCoord = 0
    y_mm: SiteCoord = 0
    rotation_deg: float = Field(0, ge=-360, le=360, allow_inf_nan=False)
    height_mm: Optional[float] = Field(None, gt=0, le=100_000)
    floors: int = Field(1, ge=1, le=20)
    linked_project_id: Optional[str] = Field(None, max_length=64, description=(
        "Saman organisaation projekti, josta ääriviiva ja korkeus kopioidaan (palvelin täyttää)"))


class UpdateSiteBuildingArgs(_A):
    building_id: str = Field(min_length=1, max_length=40)
    name: Optional[str] = Field(None, min_length=1, max_length=80)
    kind: Optional[Literal["residential", "sauna", "garage", "storage", "other"]] = None
    width_mm: Optional[float] = Field(None, ge=1000, le=60_000)
    depth_mm: Optional[float] = Field(None, ge=1000, le=60_000)
    height_mm: Optional[float] = Field(None, gt=0, le=100_000)
    floors: Optional[int] = Field(None, ge=1, le=20)


class RemoveSiteBuildingArgs(_A):
    building_id: str = Field(min_length=1, max_length=40)


def _site(s: BuildingSpec) -> Site:
    if s.site is None:
        s.site = Site()
    return s.site


def _site_poly(pts: list[SP2], what: str, loc: str) -> list[Point2]:
    poly = [(p.x, p.y) for p in pts]
    if len(dedupe(poly)) < 3 or not is_simple(poly) or abs(polygon_area(dedupe(poly))) < 1.0:
        raise ToolError("VALIDATION_ERROR", f"{what} on oltava yksinkertainen monikulmio (vähintään 3 eri pistettä, "
                                            "sivut eivät leikkaa toisiaan).",
                        details=[{"loc": [loc], "type": "polygon", "msg": "not a simple polygon"}])
    return [Point2(x=_r(x), y=_r(y)) for x, y in dedupe(poly)]


def _rot(v: float) -> float:
    r = round(float(v) % 360.0, 3)
    return 0.0 if r >= 360.0 or r == 0 else r


def _site_building(s: BuildingSpec, bid: str):
    site = s.site
    b = next((x for x in (site.buildings if site else []) if x.id == bid), None)
    if b is None:
        raise ToolError("NOT_FOUND", f"Tontilla ei ole rakennusta {bid}.")
    return b


def _rect_outline(w: float, d: float) -> list[Point2]:
    return [Point2(x=0, y=0), Point2(x=_r(w), y=0), Point2(x=_r(w), y=_r(d)), Point2(x=0, y=_r(d))]


def _t_set_site_boundary(s: BuildingSpec, a: SetSiteBoundaryArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    if not a.points:
        site.boundary = []
        site.boundary_source = None
        return "Tonttiraja poistettiin."
    site.boundary = _site_poly(a.points, "Tonttiraja", "points")
    if "source" in a.model_fields_set:
        site.boundary_source = a.source
    area = abs(polygon_area([(p.x, p.y) for p in site.boundary])) / 1e6
    return f"Tonttiraja asetettiin ({len(site.boundary)} pistettä, {area:.1f} m², käyttäjän syöttämä)."


def _t_set_north(s: BuildingSpec, a: SetNorthArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    upd: dict[str, Any] = {"north_deg": _rot(a.north_deg)}
    for k in ("latitude_deg", "longitude_deg"):
        if k in a.model_fields_set:
            v = getattr(a, k)
            upd[k] = None if v is None else round(v, 6)
    s.site = site.model_copy(update=upd)
    msg = f"Pohjoissuunta {upd['north_deg']:g}° tontin +y-akselista myötäpäivään."
    if s.site.latitude_deg is not None and s.site.longitude_deg is not None:
        msg += f" Sijainti {s.site.latitude_deg:g}, {s.site.longitude_deg:g}."
    return msg


def _t_set_building_area(s: BuildingSpec, a: SetBuildingAreaArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    taken = _all_ids(s) - {x.id for x in site.building_areas}
    out: list[SiteArea] = []
    for i, ar in enumerate(a.areas):
        poly = _site_poly(ar.polygon, f"Rakennusala {i + 1}", f"areas.{i}.polygon")
        aid = ar.id
        if aid is None:
            n = 1
            while f"BA{n}" in taken:
                n += 1
            aid = f"BA{n}"
        elif aid in taken:
            raise ToolError("VALIDATION_ERROR", f"Tunniste {aid} on jo käytössä.")
        taken.add(aid)
        out.append(SiteArea(id=aid, polygon=poly, label=ar.label))
    site.building_areas = out
    return f"Rakennusaloja {len(out)} (käyttäjän piirtämä)." if out else "Rakennusalat poistettiin."


def _t_set_site_rules(s: BuildingSpec, a: SetSiteRulesArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    given = [k for k in _RULE_FIELDS if k in a.model_fields_set]
    if not given:
        raise ToolError("VALIDATION_ERROR", "Anna vähintään yksi kaavamääräys tai raja (null poistaa arvon).")
    upd = {k: getattr(a, k) for k in given}
    site.rules = site.rules.model_copy(update={**upd, "status": DataStatus.user_entered})
    set_ = sorted(k for k in given if upd[k] is not None)
    cleared = sorted(k for k in given if upd[k] is None)
    msg = "Kaavamääräykset (käyttäjän syöttämä): "
    msg += ", ".join(set_) if set_ else "–"
    if cleared:
        msg += "; poistettiin " + ", ".join(cleared)
    if a.building_rights_m2 is not None and not (a.building_rights_source or site.rules.building_rights_source
                                                 or site.rules.source):
        ctx["issues"].append(Issue(code="SITE_RULE_SOURCE_MISSING", severity=Severity.info,
                                   message="Rakennusoikeudelle ei annettu lähdettä; lisää kaava tai aineisto "
                                           "(building_rights_source).", entity_id=None))
    return msg + ". Ei määräystenmukaisuustarkastusta."


def _t_set_terrain(s: BuildingSpec, a: SetTerrainArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    if a.clear:
        site.terrain = None
        return "Maastotiedot poistettiin."
    t = site.terrain or Terrain()
    upd: dict[str, Any] = {}
    if "points" in a.model_fields_set:
        upd["points"] = [TerrainPoint(x=_r(p.x), y=_r(p.y), z_mm=_r(p.z_mm)) for p in (a.points or [])]
    for k in ("slope_pct", "slope_direction_deg", "source"):
        if k in a.model_fields_set:
            upd[k] = getattr(a, k)
    if not upd:
        raise ToolError("VALIDATION_ERROR", "Anna korkeuspisteet, kaltevuus tai clear: true.")
    t = t.model_copy(update={**upd, "status": DataStatus.user_entered})
    if (t.slope_pct is None) != (t.slope_direction_deg is None) and not t.points:
        raise ToolError("VALIDATION_ERROR", "Kaltevuus vaatii sekä slope_pct- että slope_direction_deg-arvon.")
    site.terrain = t
    return (f"Maasto (luonnos): {len(t.points)} korkeuspistettä" +
            (f", kaltevuus {t.slope_pct:g} % suuntaan {t.slope_direction_deg:g}°" if t.slope_pct is not None else "")
            + ".")


def _t_place_building(s: BuildingSpec, a: PlaceBuildingArgs, lib: Library, ctx: dict) -> str:
    if a.x_mm is None and a.y_mm is None and a.rotation_deg is None:
        raise ToolError("VALIDATION_ERROR", "Anna x_mm, y_mm tai rotation_deg.")
    site = _site(s)
    upd = {k: (_r(v) if k != "rotation_deg" else _rot(v)) for k, v in
           (("x_mm", a.x_mm), ("y_mm", a.y_mm), ("rotation_deg", a.rotation_deg)) if v is not None}
    if a.building_id == "main":
        site.placement = site.placement.model_copy(update=upd)
        p = site.placement
        name = "Päärakennus"
    else:
        b = _site_building(s, a.building_id)
        nb = b.model_copy(update=upd)
        site.buildings = [nb if x.id == b.id else x for x in site.buildings]
        p = nb
        name = f"Rakennus {b.name} ({b.id})"
    return f"{name} sijoitettiin tontille: x {_fmt(p.x_mm)} mm, y {_fmt(p.y_mm)} mm, kierto {p.rotation_deg:g}°."


def _t_add_site_building(s: BuildingSpec, a: AddSiteBuildingArgs, lib: Library, ctx: dict) -> str:
    site = _site(s)
    if len(site.buildings) >= SITE_LIMITS["site_buildings"]:
        raise ToolError("VALIDATION_ERROR", f"Tontilla saa olla enintään {SITE_LIMITS['site_buildings']} muuta "
                                            "rakennusta.", details=[{"loc": ["site", "buildings"], "type": "limit"}])
    if a.outline is not None:
        if a.width_mm is not None or a.depth_mm is not None:
            raise ToolError("VALIDATION_ERROR", "Anna joko outline tai width_mm ja depth_mm, ei molempia.")
        outline = _site_poly(a.outline, "Rakennuksen ääriviiva", "outline")
    elif a.width_mm is not None and a.depth_mm is not None:
        outline = _rect_outline(a.width_mm, a.depth_mm)
    elif a.linked_project_id is not None:
        raise ToolError("VALIDATION_ERROR", "Linkitetyn projektin ääriviivaa ei saatu (projekti ilman ulkoseiniä?).")
    else:
        raise ToolError("VALIDATION_ERROR", "Anna rakennuksen width_mm ja depth_mm tai ääriviiva (outline).")
    ids = _all_ids(s) | {"main"}
    if a.id is not None and a.id in ids:
        raise ToolError("VALIDATION_ERROR", f"Tunniste {a.id} on jo käytössä.")
    bid = a.id
    if bid is None:
        n = 1
        while f"SB{n}" in ids:
            n += 1
        bid = f"SB{n}"
    site.buildings = site.buildings + [SiteBuilding(
        id=bid, name=a.name, kind=a.kind, outline=outline, x_mm=_r(a.x_mm), y_mm=_r(a.y_mm),
        rotation_deg=_rot(a.rotation_deg), height_mm=None if a.height_mm is None else _r(a.height_mm), floors=a.floors,
        linked_project_id=a.linked_project_id)]
    area = abs(polygon_area([(p.x, p.y) for p in outline])) / 1e6
    return (f"Tontille lisättiin {SITE_KIND_FI[a.kind]} {a.name} ({bid}, {area:.1f} m²" +
            (", ääriviiva linkitetystä projektista" if a.linked_project_id else "") + ").")


def _t_update_site_building(s: BuildingSpec, a: UpdateSiteBuildingArgs, lib: Library, ctx: dict) -> str:
    b = _site_building(s, a.building_id)
    upd: dict[str, Any] = {k: getattr(a, k) for k in ("name", "kind", "height_mm", "floors")
                           if k in a.model_fields_set and (getattr(a, k) is not None or k == "height_mm")}
    if a.width_mm is not None or a.depth_mm is not None:
        xs, ys = [p.x for p in b.outline], [p.y for p in b.outline]
        is_rect = len(b.outline) == 4 and sorted(set(xs)) == sorted({min(xs), max(xs)}) and \
            sorted(set(ys)) == sorted({min(ys), max(ys)}) and min(xs) == 0 and min(ys) == 0
        if not is_rect:
            raise ToolError("VALIDATION_ERROR", f"Rakennuksen {b.id} ääriviiva ei ole suorakaide; mittoja ei voi muuttaa "
                                                "(poista ja lisää uudelleen).")
        upd["outline"] = _rect_outline(a.width_mm or max(xs), a.depth_mm or max(ys))
        upd["linked_project_id"] = None
    if not upd:
        raise ToolError("VALIDATION_ERROR", "Anna muutettava kenttä.")
    nb = b.model_copy(update=upd)
    s.site.buildings = [nb if x.id == b.id else x for x in s.site.buildings]  # type: ignore[union-attr]
    return f"Päivitettiin rakennus {b.id}: " + ", ".join(sorted(upd)) + "."


def _t_remove_site_building(s: BuildingSpec, a: RemoveSiteBuildingArgs, lib: Library, ctx: dict) -> str:
    b = _site_building(s, a.building_id)
    s.site.buildings = [x for x in s.site.buildings if x.id != b.id]  # type: ignore[union-attr]
    return f"Tontilta poistettiin rakennus {b.name} ({b.id})."


# ------------------------------------------------------------------ pohjamallit

def _t_create_from_template(s: BuildingSpec, a: CreateFromTemplateArgs, lib: Library, ctx: dict) -> str:
    given = a.model_dump(exclude={"template_id", "name"}, exclude_none=True)
    base = BuildingSpec(id=s.id, manufacturer=s.manufacturer, floors=[], finish=s.finish)

    def run(spec: BuildingSpec, name: str, args: dict) -> BuildingSpec:
        return apply_tool(spec, name, args, confirm_locked=True, library=lib).spec

    try:
        new, summary, notes = _instantiate_template(a.template_id, given, base, lib, run, a.name)
    except TemplateError as e:
        raise ToolError("VALIDATION_ERROR", str(e),
                        details=[{"loc": [e.loc or "template_id"], "type": "template_param"}]) from None
    except ToolError as e:
        raise ToolError(e.code, f"Pohjamalli {a.template_id}: {e.message}", e.details) from None
    for k in BuildingSpec.model_fields:
        if k in ("id", "manufacturer", "status", "locked_fields", "schema_version", "site"):
            continue         # tontti ja sijoittelu säilyvät (schema 1.5)
        setattr(s, k, getattr(new, k))
    if notes:
        summary += " Huom: " + "; ".join(notes) + "."
    return summary


def run_list_templates(args: dict | None = None) -> dict:
    """list_templates-laskentatyökalu (ei muuta speksiä): mallit, oletusparametrit, rajat ja esikatselutiedot."""
    a = validate_args("list_templates", args)
    assert isinstance(a, ListTemplatesArgs)
    return _list_templates(a.category)


def run_list_components(args: dict | None, library: Library | None = None, manufacturer: str = "vaara") -> dict:
    """list_components-laskentatyökalu (ei muuta speksiä). Palauttaa {category, catalog, total, items, truncated}."""
    a = validate_args("list_components", args)
    assert isinstance(a, ListComponentsArgs)
    lib = library or _default_library(manufacturer)
    return _list_components(lib, a.category, **a.model_dump(exclude={"category"}))


_SEG_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)((?:\[[A-Za-z0-9_\-]+\])*)")
_SEL_RE = re.compile(r"\[([A-Za-z0-9_\-]+)\]")
_UNLOCKABLE_ROOTS = ("id", "status", "locked_fields", "schema_version")


def _path_exists(spec: BuildingSpec, path: str) -> bool:
    """Onko lukituspolku (esim. `roof.pitch_deg`, `floors[F0].walls[W5]`) olemassa speksissä (BUG-012)."""
    cur: Any = spec.model_dump(mode="json")
    segs = path.split(".")
    if not segs or segs[0].split("[")[0] in _UNLOCKABLE_ROOTS:
        return False
    for seg in segs:
        m = _SEG_RE.fullmatch(seg)
        if m is None or not isinstance(cur, dict) or m.group(1) not in cur:
            return False
        cur = cur[m.group(1)]
        for sel in _SEL_RE.findall(m.group(2)):
            if not isinstance(cur, list):
                return False
            cur = next((x for x in cur if isinstance(x, dict) and x.get("id") == sel), None)
            if cur is None:
                return False
    return True


def _t_set_lock(s: BuildingSpec, a: SetLockArgs, lib: Library, ctx: dict) -> str:
    state = "Lukittiin" if a.locked else "Avattiin lukitus:"
    if a.target == "field":
        if not a.path:
            raise ToolError("VALIDATION_ERROR", "Anna path, kun target on field.")
        if a.locked:
            if not _path_exists(s, a.path):
                raise ToolError("VALIDATION_ERROR",
                                f"Polkua {a.path} ei ole suunnitelmassa. Esimerkkejä: roof.pitch_deg, "
                                "target_wall_height_mm, floors[F0].walls[W1], terraces[T1].")
            if a.path not in s.locked_fields:
                s.locked_fields = sorted(s.locked_fields + [a.path])
        else:
            if a.path not in s.locked_fields:
                raise ToolError("NOT_FOUND", f"Polkua {a.path} ei ole lukittu.")
            if not ctx["confirm_locked"]:
                raise ToolError("LOCKED_FIELD", f"Lukituksen {a.path} avaaminen vaatii vahvistuksen.")
            s.locked_fields = [p for p in s.locked_fields if p != a.path]
        return f"{state} {a.path}."
    if a.target == "roof":
        s.roof = s.roof.model_copy(update={"locked": a.locked})
        return f"{state} katto."
    if not a.id:
        raise ToolError("VALIDATION_ERROR", "Anna id, kun target on wall, opening tai fixture.")
    if a.target == "wall":
        f, w = _find_wall(s, a.id)
        f.walls = [x.model_copy(update={"locked": a.locked}) if x.id == w.id else x for x in f.walls]
    elif a.target == "fixture":
        f, fx = _find_fixture(s, a.id)
        f.fixtures = [x.model_copy(update={"locked": a.locked}) if x.id == fx.id else x for x in f.fixtures]
        return f"{state} kaluste {a.id}."
    else:
        f, o = _find_opening(s, a.id)
        f.openings = [x.model_copy(update={"locked": a.locked}) if x.id == o.id else x for x in f.openings]
    return f"{state} {'seinä' if a.target == 'wall' else 'aukko'} {a.id}."


# ------------------------------------------------------------------ rekisteri

def _inline_refs(schema: dict) -> dict:
    defs = schema.get("$defs", {})

    def walk(n):
        if isinstance(n, dict):
            if "$ref" in n and n["$ref"].startswith("#/$defs/"):
                target = dict(defs[n["$ref"].split("/")[-1]])
                rest = {k: v for k, v in n.items() if k != "$ref"}
                return walk({**target, **rest})
            return {k: walk(v) for k, v in n.items() if k != "$defs"}
        if isinstance(n, list):
            return [walk(x) for x in n]
        return n

    out = walk(schema)
    out.pop("title", None)
    out["additionalProperties"] = False
    return out


_REGISTRY: list[tuple[str, ToolKind, type[BaseModel], str, Optional[Callable]]] = [
    ("create_building", "mutate", CreateBuildingArgs,
     "Luo (korvaa) yksikerroksisen rakennuksen ulkomittojen (seinien ulkopinnat) mukaan: suorakaide (oletus) tai "
     "L-, T- tai U-muoto (shape, main_depth_mm, wing_width_mm, wing_direction; L: wing_position, T: wing_offset_mm). "
     "L/T/U saa harjakaton siivittäin (ristipääty, kattolaaksot). Poistaa nykyiset seinät, aukot, huoneet ja terassit.",
     _t_create_building),
    ("update_building_dimensions", "mutate", UpdateDimensionsArgs,
     "Muuttaa suorakulmaisen rakennuksen ulkomittoja ja/tai tavoiteseinäkorkeutta. Väliseinät skaalataan, "
     "aukkojen paikat rajataan seinälle. L/T/U-muodolle vain tavoiteseinäkorkeus (mitat: create_building uudelleen).",
     _t_update_dimensions),
    ("create_room", "mutate", CreateRoomArgs, "Lisää huoneen (nimi, käyttötarkoitus, monikulmio mm).", _t_create_room),
    ("update_room", "mutate", UpdateRoomArgs, "Muuttaa huoneen nimeä, käyttötarkoitusta tai monikulmiota.",
     _t_update_room),
    ("add_wall", "mutate", AddWallArgs,
     "Lisää akselinsuuntaisen seinän keskilinjan alku- ja loppupisteillä (mm). Oletuksena väliseinä 110×210.",
     _t_add_wall),
    ("update_wall", "mutate", UpdateWallArgs, "Muuttaa seinän keskilinjaa, tyyppiä tai hirsiprofiilia.",
     _t_update_wall),
    ("add_interior_wall", "mutate", AddInteriorWallArgs,
     "Lisää väliseinän (oletus 110×210), jonka päät kiinnitetään T-liitoksella lähimpään kohtisuoraan seinään "
     "(snap_mm). Toisen väliseinän läpi menevä väliseinä muodostaa ristiliitoksen (X). Ulkoseinän läpi ei sallita.",
     _t_add_interior_wall),
    ("remove_wall", "mutate", RemoveWallArgs,
     "Poistaa seinän (oletuksena myös sen aukot). Ulkoseinän poisto vaatii allow_exterior: true (avaa ulkokehän, "
     "pohjamuoto muuttuu vapaaksi); muuta mieluummin rakennuksen muotoa tai mittoja.", _t_remove_wall),
    ("set_log_profile", "mutate", SetLogProfileArgs,
     "Vaihtaa seinän (tai kaikkien ulko-/väliseinien: all_exterior / all_interior) VAARA-hirsiprofiilin. "
     "Suorakulmaisen rakennuksen ulkomitat säilytetään.", _t_set_log_profile),
    ("add_window", "mutate", AddWindowArgs,
     "Lisää ikkunan seinälle. offset_mm = etäisyys seinän alkupisteestä ikkunan reunaan keskilinjalla.",
     _t_add_window),
    ("add_door", "mutate", AddDoorArgs, "Lisää oven seinälle (oletus 1000 × 2100 mm).", _t_add_door),
    ("move_opening", "mutate", MoveOpeningArgs, "Siirtää aukkoa seinällä (ja valinnaisesti toiselle seinälle).",
     _t_move_opening),
    ("update_opening", "mutate", UpdateOpeningArgs, "Muuttaa aukon leveyttä, korkeutta, kynnyskorkeutta tai paikkaa.",
     _t_update_opening),
    ("remove_opening", "mutate", RemoveOpeningArgs, "Poistaa aukon.", _t_remove_opening),
    ("set_roof_type", "mutate", SetRoofTypeArgs,
     "Asettaa kattotyypin (gable = harja, shed = pulpetti, flat = tasa). Pulpetti vain suorakaiteelle "
     "(shed_high_side = korkean räystään puoli).", _t_set_roof_type),
    ("set_roof_pitch", "mutate", SetRoofPitchArgs, "Asettaa kattokaltevuuden asteina (0–60).", _t_set_roof_pitch),
    ("set_roof_overhang", "mutate", SetRoofOverhangArgs,
     "Asettaa räystään vaakaulottuman seinän ulkopinnasta (0–2000 mm, myös päätyräystäs).", _t_set_roof_overhang),
    ("add_terrace", "mutate", AddTerraceArgs,
     "Lisää terassin monikulmiona tai suorakaiteena (x_mm, y_mm, width_mm, depth_mm).", _t_add_terrace),
    ("update_terrace", "mutate", UpdateTerraceArgs,
     "Muuttaa terassin muotoa (monikulmio tai suorakaide) ja/tai korkoa (level_mm).", _t_update_terrace),
    ("remove_terrace", "mutate", RemoveTerraceArgs, "Poistaa terassin.", _t_remove_terrace),
    ("set_corner_type", "mutate", SetCornerTypeArgs, "Asettaa nurkkatyypin: cross = ristinurkka (pitkänurkka, ulkonevat päät), "
     "short = lyhytnurkka, miter = jiirinurkka, dovetail = lohenpyrstönurkka, city = citynurkka (liitos piilossa). "
     "Salvosmitat ovat simuloituja; Vaara ei ole vahvistanut nurkkatyyppejä.",
     _t_set_corner_type),
    ("set_foundation", "mutate", SetFoundationArgs,
     "Valitsee perustustavan ja sen näkyvän korkeuden hinta-arviota ja kuvaa varten. Määrät ovat luonnosarvoja: "
     "mitoitus vaatii pohjatutkimuksen ja rakennesuunnittelijan.", _t_set_foundation),
    ("set_opening_product", "mutate", SetOpeningProductArgs,
     "Asettaa aukolle ikkuna- tai ovituotteen komponenttikirjastosta (null poistaa). resize: true mitoittaa aukon "
     "tuotteen mukaan (kiinteä koko tai mittasarjaan rajattu). Kokoristiriita näkyy varoituksena.",
     _t_set_opening_product),
    ("set_opening_trim", "mutate", SetOpeningTrimArgs,
     "Asettaa aukon ulko- ja/tai sisävuorilaudan (trims) komponenttikirjastosta; null poistaa. Vuorilauta kiertää "
     "aukon (ikkunassa myös alalauta).", _t_set_opening_trim),
    ("add_fixture", "mutate", AddFixtureArgs,
     "Lisää kalusteen: savupiippu (chimney), kiuas (sauna_heater) tai laude (sauna_bench). x_mm/y_mm = keskipiste, "
     "rotation_deg = etupuolen suunta. Laude voi olla parametrinen (params: length_mm, tiers, top_bench_height_mm …).",
     _t_add_fixture),
    ("update_fixture", "mutate", UpdateFixtureArgs, "Muuttaa kalusteen tuotetta, paikkaa, kiertoa, huonetta tai "
     "parametreja.", _t_update_fixture),
    ("remove_fixture", "mutate", RemoveFixtureArgs, "Poistaa kalusteen.", _t_remove_fixture),
    ("set_sauna_bench", "mutate", SetSaunaBenchArgs,
     "Asettaa löylyhuoneen lauteen muodon (suora, L, U, porraslaude) ja tasomäärän ja sijoittaa sen automaattisesti "
     "seinälle (wall n/e/s/w; oletus nykyisen lauteen seinä). L/U-siiven pituus ja puoli valitaan niin, että laude "
     "pysyy kiukaan suojaetäisyyden (kiuastuotteesta) ulkopuolella; ei mahdu → VALIDATION_ERROR. Luonnosgeometria.",
     _t_set_sauna_bench),
    ("place_window", "mutate", PlaceWindowArgs,
     "Lisää ikkunan ulkoseinälle automaattisesti vapaaseen kohtaan: seinän (tai room_id:n huoneen kohdan) keskeltä "
     "50 mm askelin, ilman päällekkäisyyttä ja liitosten vähimmäisetäisyyttä. bench_window: laudeikkuna löylyhuoneeseen "
     "(alareuna ylimmän lauteen yläpuolella, luonnossääntö).", _t_place_window),
    ("set_wall_finish", "mutate", SetWallFinishArgs,
     "Asettaa ulko- ja/tai sisäseinien kuullotteen (värisävy = tuote) komponenttikirjastosta (finishes; hae "
     "list_components category wall_stain / interior_stain). null poistaa. Malli laskee litrat (luonnos).",
     _t_set_wall_finish),
    ("set_roof_material", "mutate", SetRoofMaterialArgs,
     "Asettaa katemateriaalin (roofing: huopa, pelti, tiili …) ja valinnaisesti värin (color_code). null poistaa. "
     "Kaltevuus tarkistetaan tuotteen min/max-kaltevuutta vasten (varoitus ROOF_PITCH_MATERIAL).",
     _t_set_roof_material),
    ("set_roof_structure", "mutate", SetRoofStructureArgs,
     "Valitsee kantavan kattorakenteen: trusses (NR-kattoristikot, ristikkovalmistaja mitoittaa), rafters "
     "(kattoparret + harjapalkki; tasakatossa vasat), purlins (orret hirsipäätyjen varassa) tai none. Parametrit: "
     "k-jako (spacing_mm), poikkileikkaukset rakennekirjastosta, aluslaudoitus/ruoteet ja aluskate. Malli generoi osat, "
     "määrät ja kustannukset luonnoksena; EI rakennelaskentaa (vaatii rakennesuunnittelijan mitoituksen).",
     _t_set_roof_structure),
    ("add_column", "mutate", AddColumnArgs,
     "Lisää pilarin (x_mm, y_mm = keskipiste; section_id rakennekirjastosta, esim. terassin katos tai harjapalkin tuki). "
     "Korkeus automaattinen, jos height_mm puuttuu. Vaatii rakennesuunnittelijan mitoituksen.", _t_add_column),
    ("add_beam", "mutate", AddBeamArgs,
     "Lisää vaakapalkin pohjan pisteestä start pisteeseen end (top_z_mm = yläpinnan korko, support_ids = tukevat "
     "pilarit/seinät). Vaatii rakennesuunnittelijan mitoituksen.", _t_add_beam),
    ("update_structural_member", "mutate", UpdateStructuralMemberArgs,
     "Muuttaa pilarin (x_mm, y_mm, base_z_mm, height_mm, section_id, purpose) tai palkin (start, end, top_z_mm, "
     "section_id, support_ids, purpose) tietoja.", _t_update_structural_member),
    ("remove_structural_member", "mutate", RemoveStructuralMemberArgs,
     "Poistaa pilarin tai palkin (pilari poistetaan myös palkkien tuista).", _t_remove_structural_member),
    ("set_loft", "mutate", SetLoftArgs,
     "Lisää tai muuttaa parven (kind loft: osa pohja-alasta päädyssä, side start/end, depth_mm; avoin reuna saa "
     "kaiteen) tai 1,5-kerroksen yläkerran (kind half_storey: koko sisäala). Välipohjapalkit räystässeinien varassa, "
     "lattian korko (floor_z_mm), kulku (access_kind ladder/stair/none tai access-suorakaide) ja yläkerran huoneet "
     "(rooms). Malli laskee vapaan korkeuden alueet (≥ 1 500 / ≥ 2 200 mm) katosta. Luonnos, ei rakennelaskentaa.",
     _t_set_loft),
    ("remove_loft", "mutate", NoArgs, "Poistaa parven / yläkerran (välipohja, kaide, kulkuaukko, huoneet).",
     _t_remove_loft),
    ("set_knee_wall", "mutate", SetKneeWallArgs,
     "Asettaa polviseinän (1,5-kerros): ulkoseinät korotetaan knee_wall_mm alakerran tavoiteseinäkorkeuden "
     "yläpuolelle, jolloin yläkerta mahtuu harjakaton alle; väliseinät jäävät alakerran korkeuteen. 0/null poistaa.",
     _t_set_knee_wall),
    ("set_terrace_roof", "mutate", SetTerraceRoofArgs,
     "Asettaa terassille katoksen: extension (päärakennuksen lappeen jatke, vain räystässivulla), shed (oma pulpetti "
     "rakennuksesta poispäin) tai gable (oma harjakatos); none poistaa. Pilarit (post_section, post_spacing_mm), "
     "palkit, parret ja räystäs (overhang_mm) luonnoksena rakennekirjaston oletuksilla. Ei rakennelaskentaa.",
     _t_set_terrace_roof),
    ("set_site_boundary", "mutate", SetSiteBoundaryArgs,
     "Asettaa tonttirajan monikulmiona tontin paikallisessa koordinaatistossa (mm). Arvo käyttäjän aineistosta "
     "(ei AI:n käytössä). [] poistaa rajan.", _t_set_site_boundary),
    ("set_north", "mutate", SetNorthArgs,
     "Asettaa pohjoissuunnan (astetta myötäpäivään tontin +y-akselista) ja valinnaisesti sijainnin (leveys-/pituusaste "
     "auringon suuntaa varten). Käyttäjän tieto (ei AI:n käytössä).", _t_set_north),
    ("set_building_area", "mutate", SetBuildingAreaArgs,
     "Asettaa kaavan rakennusalat monikulmioina (korvaa kaikki). Käyttäjän piirtämä (ei AI:n käytössä).",
     _t_set_building_area),
    ("set_site_rules", "mutate", SetSiteRulesArgs,
     "Tallentaa käyttäjän syöttämät kaavamääräykset: rakennusoikeus k-m² lähteineen, vähimmäisetäisyydet tonttirajaan "
     "ja rakennusten välillä, paloturvallisuusetäisyys, enimmäiskerrosluku ja -korkeus, vapaa teksti. Puuttuva = "
     "ennallaan, null poistaa. Ei määräystenmukaisuustarkastusta (ei AI:n käytössä).", _t_set_site_rules),
    ("set_terrain", "mutate", SetTerrainArgs,
     "Maasto luonnoksena: korkeuspisteet tai tasainen kaltevuus ja suunta (käyttäjän tieto, ei AI:n käytössä).",
     _t_set_terrain),
    ("place_building", "mutate", PlaceBuildingArgs,
     "Sijoittaa rakennuksen tontille: building_id main (tämä projekti) tai muun rakennuksen id; x_mm, y_mm = "
     "paikallisen origon sijainti tontilla, rotation_deg = kierto vastapäivään. Tontin varoitukset eivät ole "
     "määräystenmukaisuustarkastus.", _t_place_building),
    ("add_site_building", "mutate", AddSiteBuildingArgs,
     "Lisää tontille muun rakennuksen massamallina (esim. sauna, autotalli): suorakaide (width_mm, depth_mm) tai "
     "ääriviiva, sijainti ja kierto, korkeus ja kerrosluku. linked_project_id kopioi ääriviivan toisesta projektista.",
     _t_add_site_building),
    ("update_site_building", "mutate", UpdateSiteBuildingArgs,
     "Muuttaa tontin muun rakennuksen nimeä, tyyppiä, suorakaiteen mittoja, korkeutta tai kerroslukua.",
     _t_update_site_building),
    ("remove_site_building", "mutate", RemoveSiteBuildingArgs, "Poistaa tontilta muun rakennuksen.",
     _t_remove_site_building),
    ("create_from_template", "mutate", CreateFromTemplateArgs,
     "Luo (korvaa) rakennuksen pohjamallista (list_templates): esim. rantasauna, saunamokki, saunarakennus-l, "
     "pihasauna-pulpetti, aitta, vierasmaja, puuvaja, autotalli, tyohuonemaja. Valinnaiset parametrit (width_mm, "
     "depth_mm, profile_id …) mallin rajoissa (mallikohtaiset rajat: parametrien kuvaukset ja list_templates; "
     "rajan ylitys → VALIDATION_ERROR, joka mainitsee mallin). Tulos on muokattava luonnos.", _t_create_from_template),
    ("set_lock", "mutate", SetLockArgs,
     "Lukitsee tai avaa seinän, aukon, kalusteen, katon tai ominaisuuspolun. Lukituksen avaaminen vaatii käyttäjän vahvistuksen.",
     _t_set_lock),
    ("list_components", "compute", ListComponentsArgs,
     "Hakee komponenttikirjastosta tuotteita (ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, lauteet, "
     "pintakäsittelyt: finishes / wall_stain / interior_stain, katteet: roofing) suodattimin (type, manufacturer, "
     "status, use, teho kW, saunan tilavuus m³, leveys/korkeus, subcategory, pitch_deg, color). Hinnat ja puuttuvat tiedot "
     "(null) palautetaan sellaisinaan.", None),
    ("list_templates", "compute", ListTemplatesArgs,
     "Listaa pohjamallit (saunat, piharakennukset, mökit, autotalli, varasto, työhuonemaja): kuvaus, kategoria, "
     "oletusmitat, säädettävät parametrit rajoineen ja esikatselu (ala m², huoneet). Ei tuetut mallit (esim. "
     "grillikota) kerrotaan erikseen.", None),
    ("regenerate_geometry", "compute", NoArgs, "Generoi geometrian ja hirret uudelleen speksistä.", None),
    ("generate_logs", "compute", NoArgs, "Muodostaa hirsiluettelon (numero, seinä, kerta, pituus, tilavuus).", None),
    ("validate_design", "compute", NoArgs, "Tarkistaa suunnitelman ja palauttaa virheet ja varoitukset.", None),
    ("calculate_materials", "compute", CuttingArgs,
     "Laskee materiaalit: ostettava aihiotilavuus, nimellistilavuus, hukka ja materiaalitase.", None),
    ("optimize_raw_material", "compute", CuttingArgs,
     "Optimoi aihioiden katkaisun (cutting stock) ja näyttää säästön naiiviin ratkaisuun verrattuna.", None),
    ("calculate_costs", "compute", CostArgs, "Laskee kustannukset (ESIMERKKIHINNAT) ja asiakashinnan.", None),
    ("generate_quotation", "compute", QuotationArgs, "Luo tarjousluonnoksen nykyisestä versiosta (ei lähetetä).",
     None),
    ("generate_drawings", "compute", NoArgs, "Muodostaa piirustukset ja raportin (PDF) nykyisestä versiosta.", None),
    ("create_purchase_order_draft", "compute", PurchaseOrderArgs,
     "Luo Vaaralle tilausluonnoksen (aihiot, profiilit, määrät, m³). Luonnosta ei koskaan lähetetä automaattisesti.",
     None),
    ("generate_production_plan", "blocked", NoArgs, "Tuotantosuunnitelma – ei käytössä MVP:ssä.", None),
    ("export_manufacturing_data", "blocked", ManufacturingExportArgs,
     "Valmistustiedostojen vienti – estetty, kunnes validointi on hyväksytty (CLAUDE.md §9).", None),
]

TOOLS: dict[str, ToolDef] = {
    name: ToolDef(name=name, description=desc, input_schema=_inline_refs(model.model_json_schema()), kind=kind,
                  args_model=model)
    for name, kind, model, desc, _ in _REGISTRY
}
_IMPL: dict[str, Callable] = {name: fn for name, _, _, _, fn in _REGISTRY if fn is not None}


# ------------------------------------------------------------------ jälkitarkistukset (BUG-001, SEC-001)

_OPENING_CHECK_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
RELOCATE_STEP_MM = 50.0
_RELOCATE_MAX_STEPS = 700
_PLACE_MAX_STEPS = 40          # place_window: keskeltä ± 40 × 50 mm


def _opening_error_map(spec: BuildingSpec, lib: Library) -> dict[tuple[str, str], str]:
    ids = {o.id for f in spec.floors for o in f.openings}
    return {(i.entity_id, i.code): i.message for i in validate_spec(spec, lib)
            if i.severity.value == "error" and i.entity_id in ids and i.code.startswith("OPENING_")}


def opening_errors(spec: BuildingSpec, lib: Library) -> dict[tuple[str, str], str]:
    """Aukkojen error-tason issuet moottorin validoinnista: {(aukon id, koodi): viesti}.
    Samat säännöt kuin generate_model käyttää (aukko, jolla on error-issue, pudotetaan mallista)."""
    key = (lib.manufacturer, lib.version, spec.model_dump_json())
    hit = _OPENING_CHECK_CACHE.get(key)
    if hit is not None:
        _OPENING_CHECK_CACHE.move_to_end(key)
        return hit
    out = _opening_error_map(spec, lib)
    _OPENING_CHECK_CACHE[key] = out
    while len(_OPENING_CHECK_CACHE) > 64:
        _OPENING_CHECK_CACHE.popitem(last=False)
    return out


def _relocate(spec: BuildingSpec, oid: str, before: dict, lib: Library) -> Optional[float]:
    """Etsii aukolle samalta seinältä lähimmän offsetin (50 mm askelin nykyisestä), jolla ei synny uusia aukkovirheitä.
    Ensin ilman OPENING_NEAR_JOINT-varoitusta, sitten ilman. Muuttaa `spec`-kopiota; palauttaa uuden offsetin tai None."""
    _, o = _find_opening(spec, oid)
    _, w = _find_wall(spec, o.wall_id)
    base, hi = o.offset_mm, _wall_len(w) - o.width_mm
    if hi < 0:
        return None
    cands: list[float] = []
    for k in range(_RELOCATE_MAX_STEPS):
        for sign in ((1,) if k == 0 else (-1, 1)):
            off = _r(base + sign * k * RELOCATE_STEP_MM)
            if 0 <= off <= hi and off not in cands:
                cands.append(off)
    for edge in (0.0, _r(hi)):
        if edge not in cands:
            cands.append(edge)
    # sallitut virheet: alkuperäiset + muiden (vielä käsittelemättömien) aukkojen nykyiset virheet
    allowed = set(before) | {k for k in _opening_error_map(spec, lib) if k[0] != oid}
    for strict in (True, False):
        for off in cands:
            o.offset_mm = off
            issues = validate_spec(spec, lib)
            ids = {x.id for f in spec.floors for x in f.openings}
            errs = {(i.entity_id, i.code) for i in issues
                    if i.severity.value == "error" and i.entity_id in ids and i.code.startswith("OPENING_")}
            if errs - allowed:
                continue
            if strict and any(i.entity_id == oid and i.code == "OPENING_NEAR_JOINT" for i in issues):
                continue
            return off
    o.offset_mm = base
    return None


def _check_openings(old: BuildingSpec, new: BuildingSpec, lib: Library, summary: str, *,
                    policy: str = "reject", has_policy: bool = False) -> tuple[BuildingSpec, str]:
    """Hylkää muutoksen, joka tekee aukosta virheellisen (BUG-001). Aiemmin jo virheelliset aukot eivät estä muutosta.
    update_building_dimensions.opening_policy: relocate = siirrä samalla seinällä, remove = poista."""
    before = opening_errors(old, lib)
    added = {k: v for k, v in opening_errors(new, lib).items() if k not in before}
    if not added:
        return new, summary
    notes: list[str] = []
    if policy in ("relocate", "remove"):
        new = new.model_copy(deep=True)
        failed: list[str] = []
        for oid in sorted({oid for oid, _ in added}):
            cur = {k for k in _opening_error_map(new, lib) if k not in before}
            if not any(k[0] == oid for k in cur):
                continue    # korjaantui jo toisen aukon siirron myötä
            _, o = _find_opening(new, oid)
            old_off = o.offset_mm
            if policy == "relocate":
                off = _relocate(new, oid, before, lib)
                if off is None:
                    failed.append(oid)
                else:
                    notes.append(f"aukko {oid} siirrettiin {_fmt(old_off)} → {_fmt(off)} mm")
            else:
                for f in new.floors:
                    f.openings = [x for x in f.openings if x.id != oid]
                notes.append(f"aukko {oid} poistettiin")
        new = BuildingSpec.model_validate(new.model_dump(mode="json"))
        added = {k: v for k, v in opening_errors(new, lib).items() if k not in before}
        if failed and not added:   # pragma: no cover - turvaverkko
            added = {(oid, "OPENING_NOT_RELOCATABLE"): f"Aukolle {oid} ei löytynyt kelvollista paikkaa." for oid in failed}
    if added:
        bad = sorted({oid for oid, _ in added})
        details = [{"loc": ["openings", oid], "opening_id": oid, "type": code, "code": code, "msg": msg}
                   for (oid, code), msg in sorted(added.items())]
        hint = (" Siirrä tai poista aukot ensin, tai anna opening_policy: relocate / remove." if has_policy
                else " Valitse aukolle kelvollinen paikka ja koko.")
        raise ToolError("VALIDATION_ERROR",
                        f"Muutos tekisi aukoista virheellisiä: {', '.join(bad)} – "
                        + " ".join(m for _, m in sorted(added.items()))[:600] + hint, details=details)
    if notes:
        summary += " Aukot: " + "; ".join(notes) + "."
    return new, summary


def _counts(spec: BuildingSpec) -> dict[str, int]:
    return {"walls": sum(len(f.walls) for f in spec.floors), "openings": sum(len(f.openings) for f in spec.floors),
            "rooms": sum(len(f.rooms) for f in spec.floors), "terraces": len(spec.terraces),
            "fixtures": sum(len(f.fixtures) for f in spec.floors), "columns": len(spec.columns),
            "beams": len(spec.beams)}


def _extent(spec: BuildingSpec) -> tuple[float, float, float]:
    """(suurin seinäpituus, x-ulottuma, y-ulottuma), mm."""
    pts = [p for f in spec.floors for w in f.walls for p in (w.start, w.end)]
    pts += [p for t in spec.terraces for p in t.polygon]
    pts += [Point2(x=c.x_mm, y=c.y_mm) for c in spec.columns] + [p for b in spec.beams for p in (b.start, b.end)]
    longest = max((_wall_len(w) for f in spec.floors for w in f.walls), default=0.0)
    if not pts:
        return longest, 0.0, 0.0
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    return longest, max(xs) - min(xs), max(ys) - min(ys)


def _check_limits(old: BuildingSpec, new: BuildingSpec) -> None:
    """Kovat kokorajat (SEC-001). Vain kasvattava muutos hylätään, joten rajan ylittävää vanhaa speksiä voi pienentää."""
    a, b = _counts(old), _counts(new)
    names = {"walls": "seiniä", "openings": "aukkoja", "rooms": "huoneita", "terraces": "terasseja",
             "fixtures": "kalusteita", "columns": "pilareita", "beams": "palkkeja"}
    for k, label in names.items():
        if b[k] > LIMITS[k] and b[k] > a[k]:
            raise ToolError("VALIDATION_ERROR", f"Suunnitelmassa saa olla enintään {LIMITS[k]:.0f} {label} "
                                                f"(olisi {b[k]}).", details=[{"loc": [k], "type": "limit",
                                                                              "msg": f"max {LIMITS[k]:.0f}"}])
    (la, xa, ya), (lb, xb, yb) = _extent(old), _extent(new)
    if lb > LIMITS["wall_length_mm"] + TOL and lb > la:
        raise ToolError("VALIDATION_ERROR", f"Seinän enimmäispituus on {_fmt(LIMITS['wall_length_mm'])} mm "
                                            f"(olisi {_fmt(lb)} mm).")
    if max(xb, yb) > LIMITS["extent_mm"] + TOL and max(xb, yb) > max(xa, ya):
        raise ToolError("VALIDATION_ERROR", f"Rakennuksen ja terassien ulottuma saa olla enintään "
                                            f"{_fmt(LIMITS['extent_mm'])} mm kumpaankin suuntaan "
                                            f"(olisi {_fmt(max(xb, yb))} mm).")


def _pydantic_message(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ())) or "argumentit"
        parts.append(f"{loc}: {err.get('msg')}")
    return "Virheelliset argumentit – " + "; ".join(parts)


def validate_args(name: str, args: dict | None) -> BaseModel:
    td = TOOLS.get(name)
    if td is None:
        raise ToolError("UNKNOWN_TOOL", f"Tuntematon työkalu: {name}.")
    if args is not None and not isinstance(args, dict):
        raise ToolError("VALIDATION_ERROR", "Argumenttien on oltava JSON-objekti.")
    try:
        return td.args_model.model_validate(args or {})
    except ValidationError as e:
        raise ToolError("VALIDATION_ERROR", _pydantic_message(e),
                        details=json.loads(e.json(include_url=False, include_context=False,
                                                  include_input=False))) from None


def blocked_error(name: str, production_blocked: bool) -> ToolError:
    if production_blocked:
        return ToolError("PRODUCTION_BLOCKED",
                         f"{name}: tuotanto on estetty – suunnitelmassa on vahvistamattomia tai puuttuvia teknisiä "
                         "tietoja (simuloitu nousukorkeus, simuloidut hirsisäännöt). Valmistustiedostoja ei vapauteta "
                         "ilman hyväksyttyä validointia.")
    return ToolError("NOT_IN_MVP", f"{name} ei ole käytössä MVP-versiossa.")


def apply_tool(spec: BuildingSpec, name: str, args: dict | None, *, confirm_locked: bool = False,
               library: Library | None = None, country: Optional[str] = None) -> ToolOutcome:
    """Soveltaa muokkaavan työkalun. Ei muuta `spec`-syötettä. Nostaa ToolErrorin."""
    td = TOOLS.get(name)
    if td is None:
        raise ToolError("UNKNOWN_TOOL", f"Tuntematon työkalu: {name}.")
    parsed = validate_args(name, args)
    if td.kind == "blocked":
        raise blocked_error(name, True)
    if td.kind != "mutate":
        raise ToolError("VALIDATION_ERROR", f"Työkalu {name} on laskentatyökalu eikä muuta suunnitelmaa.")
    lib = library or _default_library(spec.manufacturer)

    work = spec.model_copy(deep=True)
    ctx: dict[str, Any] = {"confirm_locked": confirm_locked, "issues": [], "country": country}
    summary = _IMPL[name](work, parsed, lib, ctx)
    try:
        new = BuildingSpec.model_validate(work.model_dump(mode="json"))
    except ValidationError as e:
        raise ToolError("VALIDATION_ERROR", _pydantic_message(e)) from None

    paths = changed_paths(spec, new)
    for stage in ("change", "openings"):
        hits = _locked_hits(spec, new, paths)
        if stage == "change" and not any(h.startswith("footprint") for h in hits):
            hits += _footprint_lock_hits(spec, new, lib)
        if hits and not confirm_locked:
            raise ToolError("LOCKED_FIELD", "Muutos koskee lukittua ominaisuutta: " + "; ".join(hits[:5])
                            + ". Vahvista muutos (confirm_locked).", details={"locked": hits})
        if stage == "change" and paths:
            # aukkojen kelpoisuus (BUG-001); relocate/remove voi muuttaa aukkoja → lukitukset tarkistetaan uudelleen
            new, summary = _check_openings(spec, new, lib, summary,
                                           policy=getattr(parsed, "opening_policy", "reject"),
                                           has_policy=hasattr(parsed, "opening_policy"))
            paths = changed_paths(spec, new)
    if not paths:
        return ToolOutcome(spec=new, changed_paths=[], summary=summary + " (ei muutosta)", issues=ctx["issues"])
    _check_limits(spec, new)
    if new.status != DesignStatus.draft:
        old_status = new.status.value
        new = new.model_copy(update={"status": DesignStatus.draft})
        paths.append("status")
        summary += f" Hyväksynnät mitätöity: tila {old_status} → draft."
    return ToolOutcome(spec=new, changed_paths=paths, summary=summary, issues=ctx["issues"])

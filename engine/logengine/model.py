"""Jaettu tietomalli (rajapintasopimus). Omistaja: system-architect.

Koordinaatisto: x itään (leveys), y pohjoiseen (syvyys), z ylös. Yksikkö mm, kulmat asteina.
z = 0 on alimman hirsikerran alapinta (perustuksen yläpinta).

Kaksi tasoa:
- BuildingSpec = suunnitelman tarkoitus, jota käyttäjä ja AI-työkalut muokkaavat (tallennetaan versioina).
- GeneratedModel = moottorin deterministisesti johtama tulos (hirret, liitokset, työstöt, varoitukset).
  Sitä ei koskaan muokata käsin; se johdetaan aina uudelleen speksistä ja kirjastosta.

Muutokset tähän tiedostoon kirjataan project-memory/DECISIONS.md-tiedostoon ja docs/API.md-tiedostoon.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.1"  # 1.1 (vaihe 2): footprint, roof.wings/shed_high_side, GeneratedModel.roof/rooms/terraces


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- statukset

class DesignStatus(str, Enum):
    """CLAUDE.md §14. Muutos mitätöi siihen liittyvät hyväksynnät (palautus 'draft'-tilaan)."""
    draft = "draft"                                   # luonnos
    preliminary = "preliminary"                       # alustava
    in_review = "in_review"                           # tarkastus kesken
    structural_approved = "structural_approved"       # rakennesuunnittelijan hyväksymä
    manufacturing_approved = "manufacturing_approved" # valmistusteknisesti hyväksytty
    customer_approved = "customer_approved"           # asiakkaan hyväksymä
    released_to_production = "released_to_production" # tuotantoon vapautettu


class DataStatus(str, Enum):
    """Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13)."""
    verified = "verified"          # vahvistettu valmistajan lähteestä
    preliminary = "preliminary"    # julkinen lähde, ei valmistajan vahvistusta
    simulated = "simulated"        # simulaatioarvo, ei saa käyttää tuotannossa
    missing = "missing"            # arvo puuttuu (null)


class Severity(str, Enum):
    info = "info"
    warning = "warning"
    error = "error"             # estää generoinnin
    blocks_production = "blocks_production"  # luonnostelu sallittu, tuotanto estetty


# ---------------------------------------------------------------- perusgeometria

class Point2(_M):
    x: float
    y: float


class Point3(_M):
    x: float
    y: float
    z: float


# ---------------------------------------------------------------- spec (suunnitelma)

class CornerType(str, Enum):
    """Nurkkatyyppi (docs/LOG_RULES.md "Nurkkatyypit", D-007). Arvot ovat pysyviä tunnisteita: vanhoja ei muuteta.

    Ulkonema vain ristinurkassa; muut ovat tasanurkkia (hirsi päättyy risteävän seinän ulkopintaan).
    Yksikään nurkkatyyppi ei ole Vaaran vahvistama VAARA Stabil -hirrelle (joints.json, OQ-V-009).
    """
    cross = "cross"         # ristinurkka / pitkänurkka: päät jatkuvat nurkan yli (corner_overhang_mm)
    short = "short"         # lyhytnurkka (lyhyt ristinurkka, mininurkka): päättyy ulkopintaan
    miter = "miter"         # jiirinurkka (esim. Kontio "Neo-nurkka"): tasanurkka, 45° jiiri
    dovetail = "dovetail"   # lohenpyrstönurkka (lohenpyrstösalvos): tasanurkka, päätypuu näkyvissä
    city = "city"           # citynurkka: tasanurkka, liitos piilossa rakenteen sisällä (esim. nollanurkka)


class WallKind(str, Enum):
    exterior = "exterior"
    interior = "interior"


class Wall(_M):
    id: str
    start: Point2            # seinän keskilinjan alkupiste
    end: Point2              # seinän keskilinjan loppupiste
    kind: WallKind = WallKind.exterior
    profile_id: str          # LogProfile.id
    locked: bool = False


class OpeningKind(str, Enum):
    window = "window"
    door = "door"


class Opening(_M):
    id: str
    wall_id: str
    kind: OpeningKind
    offset_mm: float = Field(description="Etäisyys seinän alkupisteestä aukon vasempaan reunaan (keskilinjalla)")
    width_mm: float = Field(gt=0)
    height_mm: float = Field(gt=0)
    sill_mm: float = Field(0, ge=0, description="Aukon alareunan korkeus z=0:sta; ovelle tyypillisesti 0")
    product_ref: Optional[str] = None   # ikkuna-/ovituote, myöhemmin
    locked: bool = False


class RoofType(str, Enum):
    gable = "gable"       # harjakatto
    shed = "shed"         # pulpetti (vaihe 2)
    flat = "flat"


class RoofWing(_M):
    """Katon siipi (vaihe 2): suorakaide seinien ULKOPINTOJEN mukaan (ilman räystäitä) ja oma harjan suunta.

    Ensimmäinen siipi (role = main) on päärunko, jonka harja kulkee koko rungon läpi. Muut siivet (role = wing)
    liittyvät päärungon räystäänpuoleiseen sivuun ristipäätynä: harja kohtisuoraan päärungon harjaa vastaan, kattolaaksot
    liittymäkohdassa. Tyhjä lista = katto johdetaan ulkoseinien suorakaiteesta (MVP-käytös)."""
    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    ridge_axis: Literal["x", "y"]
    role: Literal["main", "wing"] = "wing"


class Roof(_M):
    type: RoofType = RoofType.gable
    pitch_deg: float = Field(30, gt=0, lt=60)
    ridge_axis: Literal["x", "y"] = "y"     # harjan suunta (pulpetissa räystäslinjojen suunta); siivillä päärungon harja
    overhang_mm: float = 500                # räystään vaakaulottuma seinän ulkopinnasta (myös päätyräystäs)
    gable_logs: bool = True                 # päätykolmiot (pulpetissa päätyseinien vinot kerrat) hirrestä
    shed_high_side: Literal["min", "max"] = Field(
        "max", description="Pulpettikatto: korkea räystäs harjaa vastaan kohtisuoran akselin pienemmällä (min) vai "
                           "suuremmalla (max) koordinaatilla")
    wings: list[RoofWing] = []              # vaihe 2: L/T/U-muotojen siivet (create_building shape)
    locked: bool = False


class Room(_M):
    id: str
    name: str
    function: Optional[str] = None          # esim. "sauna", "makuuhuone"
    polygon: list[Point2]                   # sisäpinnan monikulmio (informatiivinen MVP:ssä)


class Terrace(_M):
    id: str
    polygon: list[Point2]
    level_mm: float = 0


class Floor(_M):
    id: str
    level: int = 0
    walls: list[Wall] = []
    openings: list[Opening] = []
    rooms: list[Room] = []


class FootprintShape(str, Enum):
    rectangle = "rectangle"
    L = "L"
    T = "T"
    U = "U"


class Footprint(_M):
    """Pohjamuoto, josta create_building muodosti ulkoseinät (vaihe 2). Informatiivinen + mittamuutosten pohja.

    Kanoninen kehys: päärunko (leveys = koko pituus u-suunnassa, syvyys main_depth_mm) ja siivet, jotka ulkonevat
    suuntaan wing_direction. outline = ulkopintojen monikulmio vastapäivään lounaisimmasta kulmasta; outline[i] →
    outline[i+1] on seinän wall_ids[i] ulkopinta."""
    shape: FootprintShape = FootprintShape.rectangle
    width_mm: float                          # kokonaisleveys x (ulkopinnat)
    depth_mm: float                          # kokonaissyvyys y (ulkopinnat)
    main_depth_mm: Optional[float] = None    # päärungon syvyys siipien suunnassa
    wing_width_mm: Optional[float] = None    # siiven leveys päärungon suunnassa
    wing_position: Optional[Literal["left", "right"]] = None   # L: siipi päärungon alku- vai loppupäässä
    wing_offset_mm: Optional[float] = None   # T: siiven reunan etäisyys päärungon alusta
    wing_direction: Literal["north", "south", "east", "west"] = "north"
    outline: list[Point2] = []
    wall_ids: list[str] = []


class Foundation(_M):
    type: Literal["plinth", "slab", "strip"] = "plinth"   # pilari, laatta, antura


class BuildingSpec(_M):
    """Suunnitelman tarkoitus. Tämä on se, mitä AI-työkalut muuttavat."""
    schema_version: str = SCHEMA_VERSION
    id: str
    name: str = "Rakennus"
    manufacturer: str = "vaara"
    status: DesignStatus = DesignStatus.draft
    target_wall_height_mm: float = Field(2600, gt=0)
    corner_type: CornerType = CornerType.cross
    corner_overhang_mm: float = Field(250, ge=0, description="Ristinurkan ulkonema seinän ulkopinnasta (vain corner_type = cross; tasanurkissa 0)")
    floors: list[Floor]
    roof: Roof = Roof()
    foundation: Foundation = Foundation()
    terraces: list[Terrace] = []
    footprint: Optional[Footprint] = None   # vaihe 2: L/T/U-pohja (None = vapaa / suorakaide MVP-tapaan)
    locked_fields: list[str] = Field([], description="Rakennustason lukitut ominaisuudet JSON-polkuina")


# ---------------------------------------------------------------- materiaalikirjasto (luettu manufacturers/<id>/)

class SourcedValue(_M):
    value: Optional[float] = None
    unit: Optional[str] = None
    status: DataStatus = DataStatus.missing
    source: Optional[str] = None
    note: Optional[str] = None


class LogProfile(_M):
    id: str                          # esim. "vaara-stabil-202x260"
    product_code: Optional[str] = None
    name: str
    width_mm: float                  # valmis nimellisleveys (seinän paksuus)
    height_mm: float                 # valmis nimelliskorkeus
    effective_course_height: SourcedValue    # tehollinen nousukorkeus (EI = nimelliskorkeus)
    raw_material_id: str
    species: list[str] = []
    density_kg_m3: SourcedValue = SourcedValue()
    status: DataStatus = DataStatus.preliminary


class RawMaterialProfile(_M):
    id: str                          # esim. "vaara-raw-210x288"
    width_mm: float
    height_mm: float
    standard_lengths_mm: list[float] # alustavasti [12200]
    status: DataStatus = DataStatus.preliminary


class Library(_M):
    manufacturer: str
    version: str
    profiles: list[LogProfile]
    raw_materials: list[RawMaterialProfile]


# ---------------------------------------------------------------- generoitu malli

class Issue(_M):
    code: str                        # esim. "OPENING_OUTSIDE_WALL", "EFFECTIVE_HEIGHT_SIMULATED"
    severity: Severity
    message: str                     # suomeksi
    entity_id: Optional[str] = None


class MachiningKind(str, Enum):
    corner_notch = "corner_notch"    # nurkkasalvos (ristinurkka, lyhytnurkka, jiirinurkka)
    dovetail_notch = "dovetail_notch"  # lohenpyrstösalvos (lohenpyrstönurkka), mitat simuloitu/puuttuu
    city_notch = "city_notch"        # citynurkan piilosalvos, mitat simuloitu/puuttuu
    t_notch = "t_notch"              # T-liitoksen salvos
    cross_notch = "cross_notch"      # väliseinien ristiliitoksen (X) salvos, vaihe 2, mitat simuloitu
    opening_cut = "opening_cut"      # aukon katkaisu
    end_cut = "end_cut"              # päätykatkaisu
    gable_cut = "gable_cut"          # päätykolmion viisto
    dowel_hole = "dowel_hole"        # tappi-/karapuureikä
    electrical = "electrical"        # sähkövaraus


class MachiningOperation(_M):
    id: str
    kind: MachiningKind
    position_mm: float               # hirren paikallisella x-akselilla alkupäästä
    length_mm: Optional[float] = None
    params: dict[str, float | str] = {}


class JointKind(str, Enum):
    corner_cross = "corner_cross"
    corner_short = "corner_short"
    corner_miter = "corner_miter"
    corner_dovetail = "corner_dovetail"   # lohenpyrstönurkka
    corner_city = "corner_city"           # citynurkka
    t_joint = "t_joint"
    x_joint = "x_joint"              # kahden väliseinän ristiliitos (vaihe 2)
    splice = "splice"                # jatkos


class Joint(_M):
    id: str
    kind: JointKind
    wall_ids: list[str]
    position: Point2


class Log(_M):
    id: str                          # deterministinen, esim. "F0-W1-C03-S1"
    number: int                      # juokseva hirsinumero (asennusjärjestyksessä)
    floor_id: str
    wall_id: str
    course: int                      # hirsikerta 0..n (0 = alin)
    segment: int                     # saman kerran osa (aukot/jatkokset jakavat)
    profile_id: str
    length_mm: float                 # valmis pituus
    start_mm: float                  # hirren alkupään paikka seinän akselilla (seinän alusta, voi olla <0 ulkonemassa)
    origin: Point3                   # hirren alkupään alapinnan keskipiste
    direction: Point2                # yksikkövektori seinän suuntaan
    height_mm: float                 # tämän hirren korkeus (puolikas alahirsi / päätykolmio voi poiketa)
    top_cut: Optional[dict[str, float]] = None  # päätykolmion viistokatkaisu
    volume_m3: float                 # nimellinen valmis tilavuus (työstöt vähennetty, jos laskettu)
    weight_kg: Optional[float] = None
    machining: list[MachiningOperation] = []
    joint_ids: list[str] = []
    assembly_order: int
    qr_payload: str
    cost_eur: Optional[float] = None


class WallResult(_M):
    wall_id: str
    length_mm: float                 # keskilinjan pituus
    courses: int
    top_z_mm: float                  # todellinen seinäkorkeus
    effective_course_height_mm: float
    effective_course_height_status: DataStatus


class RoomResult(_M):
    room_id: str
    floor_id: str
    name: str
    function: Optional[str] = None
    area_m2: float                   # monikulmion pinta-ala (sisäpinnat, kuten annettu)
    perimeter_mm: float


class RoofPlane(_M):
    id: str                          # esim. "RF-A-S1"
    wing_id: Optional[str] = None
    kind: Literal["slope", "flat"]
    polygon: list[Point3]            # vastapäivään ylhäältä katsottuna, räystäät mukaan
    slope_deg: float
    plan_area_m2: float              # vaakaprojektio
    area_m2: float                   # todellinen (kalteva) pinta-ala


class RoofLine(_M):
    id: str
    kind: Literal["ridge", "valley", "eave", "verge"]
    wing_id: Optional[str] = None
    start: Point3
    end: Point3
    length_mm: float


class RafterLayout(_M):
    """Kattotuolien/vasojen ALUSTAVA jako. Luonnosarvo: status aina simulated (ei rakennelaskentaa)."""
    wing_id: str
    kind: Literal["rafter_pair", "rafter", "joist"]
    axis: Literal["x", "y"]          # kattotuolien jakosuunta (= harjan suunta)
    spacing_mm: float
    count: int
    length_mm: float                 # yhden kattotuolin/vasan pituus lappeen suunnassa räystäineen
    status: DataStatus = DataStatus.simulated
    note: str = ""


class RoofResult(_M):
    type: RoofType
    pitch_deg: float
    overhang_mm: float
    base_z_mm: float                 # kattolinjan taso seinän ulkopinnan kohdalla (= ulkoseinien yläpinta)
    eave_z_mm: float                 # räystään reuna
    ridge_z_mm: float                # ylin kohta (harja / pulpetin korkea räystäs)
    planes: list[RoofPlane]
    lines: list[RoofLine]
    area_m2: float                   # lappeiden todellinen pinta-ala yhteensä
    plan_area_m2: float
    rafters: list[RafterLayout] = []
    gable_wall_ids: list[str] = []   # seinät, joille muodostettiin päätykolmio- tai pulpettipäätyhirsiä
    status: DataStatus = DataStatus.simulated


class TerraceMaterial(_M):
    item: str                        # "decking", "joists", "posts", "edge_boards"
    description: str
    quantity: float
    unit: Literal["m2", "jm", "kpl"]
    status: DataStatus = DataStatus.simulated
    note: str = ""


class TerraceResult(_M):
    terrace_id: str
    area_m2: float
    perimeter_mm: float
    level_mm: float                  # korko z=0:sta
    bbox: list[Point2]               # [min, max]
    materials: list[TerraceMaterial] = []


class GeneratedModel(_M):
    schema_version: str = SCHEMA_VERSION
    engine_version: str
    spec_id: str
    spec_hash: str                   # sha256 kanonisesta spec-JSONista + kirjaston versio
    library_version: str
    walls: list[WallResult]
    logs: list[Log]
    joints: list[Joint]
    issues: list[Issue]
    production_blocked: bool         # True jos yksikin blocks_production/error-issue
    # vaihe 2 (schema 1.1): katto, huoneet ja terassit (luonnosarvoja; ei vaikuta hirsiin muuten kuin päätykolmioina)
    roof: Optional[RoofResult] = None
    rooms: list[RoomResult] = []
    terraces: list[TerraceResult] = []


# ---------------------------------------------------------------- optimointi ja kustannukset

class CutPiece(_M):
    log_id: str
    length_mm: float
    offset_mm: float                 # paikka aihiossa


class StockBar(_M):
    id: str
    raw_material_id: str
    profile_id: str
    stock_length_mm: float
    pieces: list[CutPiece]
    waste_mm: float                  # terät, päätyvarat, hukka
    offcut_mm: float                 # jäljelle jäävä pala
    offcut_reusable: bool


class CuttingParams(_M):
    kerf_mm: float = 5.0             # terän leveys
    end_allowance_mm: float = 20.0   # päätyvara per aihion pää
    min_reusable_offcut_mm: float = 1000.0
    stock_length_mm: Optional[float] = None   # None = kirjaston vakiopituus


class CuttingPlan(_M):
    params: CuttingParams
    bars: list[StockBar]
    purchased_volume_m3: float       # ostettava aihiotilavuus (raw-mitoilla)
    nominal_volume_m3: float         # valmiiden hirsien nimellinen tilavuus
    actual_volume_m3: float          # todellinen tilavuus työstöjen jälkeen (jos laskettu, muuten = nimellinen)
    waste_volume_m3: float
    reusable_offcut_volume_m3: float
    baseline_bars: int               # vertailu: naiivi ratkaisu (yksi hirsi / aihio)
    savings_eur: Optional[float] = None
    savings_pct: Optional[float] = None
    issues: list[Issue] = []


class CostLine(_M):
    category: str                    # esim. "raw_material", "planing", "cnc", "windows"
    description: str
    quantity: float
    unit: Literal["m3", "jm", "m2", "kpl", "h", "km", "tyosto", "erä"]
    unit_price_eur: float
    total_eur: float
    is_example_price: bool = True    # testihinnat aina merkitty


class CostBreakdown(_M):
    currency: Literal["EUR"] = "EUR"
    internal_lines: list[CostLine]
    internal_total_eur: float
    margin_pct: float
    vat_pct: float
    customer_total_excl_vat_eur: float
    customer_total_incl_vat_eur: float
    contains_example_prices: bool

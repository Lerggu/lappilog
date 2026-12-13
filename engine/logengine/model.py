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

from pydantic import BaseModel, ConfigDict, Field, model_serializer

SCHEMA_VERSION = "1.3"  # 1.3: pintakäsittely ja katemateriaali (BuildingSpec.finish, GeneratedModel.finish)
# 1.2: komponentit (Opening.trim_*_ref, Floor.fixtures, GeneratedModel.fixtures/opening_details)
COMPONENTS_SCHEMA_VERSION = "1.2"
# 1.1 (vaihe 2): footprint, roof.wings/shed_high_side, GeneratedModel.roof/rooms/terraces.
# Speksi, joka ei käytä 1.2-ominaisuuksia, tuottaa saman spec_hashin ja mallin kuin 1.1 (GeneratedModel.schema_version
# = LEGACY_SCHEMA_VERSION), ks. docs/GEOMETRY_ENGINE.md "Komponentit". Vastaavasti speksi, joka ei käytä 1.3:n
# finish-kenttää, tuottaa saman hashin ja mallin kuin 1.2 (tai 1.1). Ks. "Pintakäsittely ja katemateriaali".
LEGACY_SCHEMA_VERSION = "1.1"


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
    product_ref: Optional[str] = None   # komponenttikirjaston ikkuna-/ovituote (windows/doors, schema 1.2)
    trim_exterior_ref: Optional[str] = None   # ulkopuolen vuorilauta (trims), schema 1.2
    trim_interior_ref: Optional[str] = None   # sisäpuolen vuorilauta (trims), schema 1.2; väliseinällä molemmat puolet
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


class FixtureKind(str, Enum):
    """Kiinteä kaluste (schema 1.2). Tuotteet: manufacturers/components/{chimneys,sauna_heaters,sauna_benches}.json."""
    chimney = "chimney"
    sauna_heater = "sauna_heater"
    sauna_bench = "sauna_bench"


class Fixture(_M):
    """Kaluste pohjassa. (x_mm, y_mm) = pohjaprojektion keskipiste. Paikallinen kehys: leveys paikallisella x:llä,
    syvyys paikallisella y:llä; etupuoli (kiukaan luukku, lauteen askelmat) = paikallinen −y, takapuoli = +y.
    rotation_deg kiertää vastapäivään keskipisteen ympäri (0: etupuoli etelään, 90: itään, 180: pohjoiseen,
    270: länteen). params: lauteen length_mm, depth_mm, tiers, top_bench_height_mm, step_rise_mm, lower_depth_mm;
    kiukaan ceiling_height_mm; savupiipun height_mm (ks. docs/GEOMETRY_ENGINE.md "Komponentit")."""
    id: str
    kind: FixtureKind
    product_ref: Optional[str] = None       # pakollinen savupiipulle ja kiukaalle; laude voi olla parametrinen
    room_id: Optional[str] = None           # None = päätellään keskipisteestä
    x_mm: float
    y_mm: float
    rotation_deg: Literal[0, 90, 180, 270] = 0
    params: dict[str, float | str] = {}
    locked: bool = False


class Floor(_M):
    id: str
    level: int = 0
    walls: list[Wall] = []
    openings: list[Opening] = []
    rooms: list[Room] = []
    fixtures: list[Fixture] = []            # schema 1.2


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


class Finish(_M):
    """Pintakäsittely ja katemateriaali (schema 1.3). Viitteet komponenttikirjastoon:
    manufacturers/components/finishes.json (kuullotteet, värisävy per rivi) ja roofing.json (katteet, värit listana)."""
    exterior_stain_ref: Optional[str] = None   # ulkoseinien kuullote (finishes, category wall_stain)
    interior_stain_ref: Optional[str] = None   # sisäseinien kuullote (finishes, category interior_stain)
    roof_material_ref: Optional[str] = None    # katemateriaali (roofing)
    roof_color_code: Optional[str] = None      # katteen värikoodi (roofing.colors[].code)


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
    finish: Optional[Finish] = None         # schema 1.3: pintakäsittely ja katemateriaali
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


# ---------------------------------------------------------------- komponenttikirjasto (manufacturers/components/)
# Lenient-mallit: tuntemattomat kentät ohitetaan, puuttuvat ovat None. Tiedot ovat toimittajien julkisista lähteistä
# kerättyjä; status kertoo vahvistuksen tason. Moottori ei keksi puuttuvia arvoja (COMPONENT_DATA_MISSING).

class _CM(BaseModel):
    model_config = ConfigDict(extra="ignore", protected_namespaces=())


class SizeRange(_CM):
    min_w: Optional[float] = None
    max_w: Optional[float] = None
    min_h: Optional[float] = None
    max_h: Optional[float] = None


class ComponentBase(_CM):
    id: str
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    category: Optional[str] = None
    source: Optional[object] = None          # URL tai lähdekuvaus (vapaa muoto)
    status: Optional[str] = None             # verified / preliminary / simulated / missing / ...
    price_eur: Optional[float] = None        # None = hinta puuttuu (ei keksitä)
    price_status: Optional[str] = None
    price_unit: Optional[str] = None         # valinnainen; vuorilaudoilla esim. "jm"


class WindowProduct(ComponentBase):
    type: Optional[str] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    size_range: Optional[SizeRange] = None
    frame_depth_mm: Optional[float] = None
    u_value: Optional[float] = None
    glazing: Optional[object] = None
    suitable_for: Optional[object] = None


class DoorProduct(ComponentBase):
    type: Optional[str] = None               # exterior | interior | sauna_glass | terrace | other
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    size_range: Optional[SizeRange] = None
    frame_depth_mm: Optional[float] = None
    u_value: Optional[float] = None


class TrimProduct(ComponentBase):
    use: Optional[str] = None
    width_mm: Optional[float] = None
    thickness_mm: Optional[float] = None
    profile: Optional[str] = None
    wood: Optional[str] = None
    length_mm: Optional[float] = None        # myyntipituus (kpl-hinnoittelu)


class ChimneyProduct(ComponentBase):
    type: Optional[str] = None
    flue_diameter_mm: Optional[float] = None
    outer_w_mm: Optional[float] = None
    outer_d_mm: Optional[float] = None
    outer_diameter_mm: Optional[float] = None
    temp_class: Optional[str] = None
    clearance_combustible_mm: Optional[float] = None
    weight_kg_per_m: Optional[float] = None


class SaunaHeaterProduct(ComponentBase):
    type: Optional[str] = None               # wood | electric
    power_kw: Optional[float] = None
    room_min_m3: Optional[float] = None
    room_max_m3: Optional[float] = None
    width_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    height_mm: Optional[float] = None
    stones_kg: Optional[float] = None
    clearance_side_mm: Optional[float] = None
    clearance_front_mm: Optional[float] = None
    clearance_back_mm: Optional[float] = None
    clearance_ceiling_mm: Optional[float] = None
    flue_connection: Optional[str] = None
    flue_diameter_mm: Optional[float] = None
    outer_diameter_mm: Optional[float] = None   # pyöreä kiuas (jos width/depth puuttuvat)
    min_room_height_mm: Optional[float] = None  # saunan vähimmäiskorkeus (HEATER_ROOM_HEIGHT)


class FinishProduct(ComponentBase):
    """Pintakäsittelytuote yhdellä värisävyllä (finishes.json; category wall_stain | interior_stain)."""
    color_code: Optional[str] = None
    color_name: Optional[str] = None
    hex: Optional[str] = None                # "#RRGGBB" tai None (sävyn RGB-arvo puuttuu)
    hex_status: Optional[str] = None
    use: Optional[str] = None
    coverage_m2_per_l: Optional[float] = None   # riittoisuus m²/l yhdellä käsittelykerralla (laskennassa käytetty)
    # Jos lähde antaa riittoisuuden välinä ({"min", "max", "planed_or_log": [a, b], ...}), väli säilytetään tässä ja
    # coverage_m2_per_l = välin alaraja (varovainen: suurin litramäärä). Hirsipinnalle käytetään planed_or_log-väliä.
    coverage_range_m2_per_l: Optional[list[float]] = None
    coverage_basis: Optional[str] = None     # "number" | "planed_or_log" | "min_max"
    pack_sizes_l: Optional[list[float]] = None


class RoofingColor(_CM):
    code: str                                # valmistajan värikoodi; puuttuessa värin nimi (code_from_name = True)
    name: Optional[str] = None
    hex: Optional[str] = None
    hex_status: Optional[str] = None
    color_family: Optional[str] = None       # esim. red / grey (näyttövärin valintaan, kun hex puuttuu)
    code_from_name: bool = False


class RoofingProduct(ComponentBase):
    """Katemateriaali (roofing.json). type: felt | metal | tile | shingle | other."""
    type: Optional[str] = None
    min_pitch_deg: Optional[float] = None
    max_pitch_deg: Optional[float] = None
    weight_kg_m2: Optional[float] = None
    cover_width_mm: Optional[float] = None
    colors: list[RoofingColor] = []


class SaunaBenchProduct(ComponentBase):
    type: Optional[str] = None               # straight | l_shape | u_shape | corner | stepped | other
    tiers: Optional[float] = None
    top_bench_height_mm: Optional[float] = None
    top_bench_to_ceiling_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    length_mm: Optional[float] = None        # valmislauteen pituus (oletus params.length_mm:lle)
    step_mm: Optional[float] = None          # tulkinta: lauteiden välinen nousu (askelkorkeus), ks. OPEN_QUESTIONS
    tier_rise_range_mm: Optional[list[float]] = None   # [min, max] lauteiden välinen nousu (ohje); keskiarvo, jos step_mm puuttuu
    step_rise_range_mm: Optional[list[float]] = None   # [min, max] askelman nousu (ohje); varalla, jos tier_rise puuttuu
    wood: Optional[str] = None
    parametric: Optional[bool] = None


class ComponentCatalogInfo(_CM):
    category: str
    catalog: Optional[str] = None
    catalog_version: Optional[str] = None
    checked: Optional[str] = None
    item_count: int = 0


class ComponentLibrary(_CM):
    """Komponenttikirjasto. `version` = luettujen tiedostojen versiot; `digest` = sisällön sha256 (spec_hash)."""
    version: str = "none"
    digest: str = ""
    catalogs: list[ComponentCatalogInfo] = []
    windows: list[WindowProduct] = []
    doors: list[DoorProduct] = []
    trims: list[TrimProduct] = []
    chimneys: list[ChimneyProduct] = []
    sauna_heaters: list[SaunaHeaterProduct] = []
    sauna_benches: list[SaunaBenchProduct] = []
    finishes: list[FinishProduct] = []       # schema 1.3
    roofing: list[RoofingProduct] = []       # schema 1.3
    load_issues: list[str] = []              # ohitetut virheelliset rivit / tiedostot (ei kaada latausta)


class Library(_M):
    manufacturer: str
    version: str
    profiles: list[LogProfile]
    raw_materials: list[RawMaterialProfile]
    components: Optional[ComponentLibrary] = None   # schema 1.2; None = tyhjä komponenttikirjasto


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


class Box3(_M):
    """Akselinsuuntainen laatikko (maailman koordinaatit, mm)."""
    min: Point3
    max: Point3


class FixturePart(_M):
    id: str                          # esim. "FX1-BODY", "FX2-T1"
    kind: Literal["body", "chimney_stack", "bench_tier", "flue"]
    box: Box3
    tier: Optional[int] = None       # lauteen taso: 1 = ylin


class FixtureResult(_M):
    fixture_id: str
    floor_id: str
    kind: FixtureKind
    product_ref: Optional[str] = None
    room_id: Optional[str] = None    # annettu tai keskipisteestä päätelty huone
    center: Point2
    rotation_deg: int
    footprint: list[Point2]          # pohjaprojektio vastapäivään
    bbox: Box3
    height_mm: float
    round: bool = False              # pyöreä savupiippu (footprint = ympäröivä neliö)
    parts: list[FixturePart] = []
    params_used: dict[str, float | str] = {}
    roof_z_mm: Optional[float] = None          # savupiippu: katon pinnan korko piipun keskikohdassa
    room_volume_m3: Optional[float] = None     # kiuas: huoneen bruttotilavuus
    effective_room_volume_m3: Optional[float] = None  # kiuas: hirsi- ja lasipintakerroin huomioituna
    connects_to: Optional[str] = None          # puukiuas: lähin savupiippu
    status: DataStatus = DataStatus.simulated  # luonnosgeometria (oletuksia käytetty / säännöt simuloituja)
    notes: list[str] = []


class TrimPiece(_M):
    id: str                          # esim. "O1-TE-HEAD"
    position: Literal["head", "sill", "left", "right"]
    length_mm: float
    box: Box3


class OpeningTrimResult(_M):
    side: Literal["exterior", "interior"]
    trim_ref: str
    face_normal: Point2              # seinäpinnan ulkonormaali (vuorilaudan puoli)
    width_mm: Optional[float] = None
    thickness_mm: Optional[float] = None
    pieces: list[TrimPiece] = []
    total_length_mm: float = 0
    status: DataStatus = DataStatus.simulated


class OpeningDetailResult(_M):
    """Aukon tuote-, karmi- ja vuorilautageometria (vain aukoille, joilla on product_ref tai trim-viite)."""
    opening_id: str
    floor_id: str
    wall_id: str
    kind: OpeningKind
    product_ref: Optional[str] = None
    product_category: Optional[str] = None
    frame: Optional[Box3] = None     # karmi: aukon kokoinen, syvyys tuotteesta (puuttuessa seinän paksuus), keskellä
    frame_depth_mm: Optional[float] = None
    frame_depth_status: DataStatus = DataStatus.missing
    trims: list[OpeningTrimResult] = []


class FinishSurface(_M):
    """Kuullotteen määrä yhdelle pintaryhmälle (luonnos). liters = area_m2 × coats / coverage_m2_per_l."""
    side: Literal["exterior", "interior"]
    product_ref: str
    product_category: Optional[str] = None
    color_code: Optional[str] = None
    color_name: Optional[str] = None
    hex: Optional[str] = None
    hex_status: Optional[str] = None
    area_m2: float                   # käsiteltävä pinta-ala (aukot vähennetty)
    gross_area_m2: float             # ennen aukkojen vähennystä
    openings_area_m2: float
    coats: int
    coats_status: DataStatus = DataStatus.simulated
    coverage_m2_per_l: Optional[float] = None
    coverage_range_m2_per_l: Optional[list[float]] = None
    liters: Optional[float] = None   # None = riittoisuus puuttuu; välin tapauksessa alarajalla (suurin määrä)
    liters_range: Optional[list[float]] = None   # [pienin, suurin] riittoisuusvälin mukaan
    packs: list[dict[str, float]] = []   # ehdotus: [{"size_l": 2.7, "count": 3}] (luonnos)
    status: DataStatus = DataStatus.simulated
    notes: list[str] = []


class RoofingResult(_M):
    product_ref: str
    type: Optional[str] = None
    color_code: Optional[str] = None
    color_name: Optional[str] = None
    hex: Optional[str] = None
    hex_status: Optional[str] = None
    color_family: Optional[str] = None
    roof_area_m2: Optional[float] = None     # lappeiden pinta-ala (RoofResult.area_m2); None = kattoa ei muodostettu
    waste_pct: float
    waste_status: DataStatus = DataStatus.simulated
    area_m2: Optional[float] = None          # katteen määrä hukan kanssa
    weight_kg: Optional[float] = None
    pitch_deg: Optional[float] = None
    min_pitch_deg: Optional[float] = None
    max_pitch_deg: Optional[float] = None
    status: DataStatus = DataStatus.simulated


class FinishResult(_M):
    """Pintakäsittely ja kate (schema 1.3). render_colors: 3D-näkymän värit (hex tai None = ei tiedossa)."""
    render_colors: dict[str, Optional[str]] = {}
    surfaces: list[FinishSurface] = []
    roofing: Optional[RoofingResult] = None


_V12_OUTPUT_KEYS = ("fixtures", "opening_details", "component_catalog", "finish")


def _v12_optional_in_schema(schema: dict) -> None:
    """Serialisointiskeemassa 1.2-kentät eivät ole pakollisia (ne jätetään pois tyhjinä)."""
    req = schema.get("required")
    if isinstance(req, list):
        schema["required"] = [k for k in req if k not in _V12_OUTPUT_KEYS]   # myös 1.3:n finish


class GeneratedModel(_M):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_v12_optional_in_schema)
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
    # schema 1.2: komponentit. Serialisoinnissa jätetään pois, kun tyhjiä (1.1-speksin malli bitilleen ennallaan).
    fixtures: list[FixtureResult] = []
    opening_details: list[OpeningDetailResult] = []
    component_catalog: Optional[str] = None      # käytetyn komponenttikirjaston versio, jos komponentteja käytetään
    finish: Optional[FinishResult] = None        # schema 1.3: pintakäsittely ja kate; jätetään pois, kun None

    @model_serializer(mode="wrap")
    def _omit_empty_v12(self, handler):
        d = handler(self)
        if isinstance(d, dict):
            for k in _V12_OUTPUT_KEYS:
                if k in d and not d[k]:
                    del d[k]
        return d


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
    unit: Literal["m3", "jm", "m2", "kpl", "h", "km", "tyosto", "erä", "l"]   # "l" = litra (schema 1.3, kuullotteet)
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
    issues: list[Issue] = []          # schema 1.2: esim. COMPONENT_PRICE_MISSING (komponentin hinta puuttuu)

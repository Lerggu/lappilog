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

SCHEMA_VERSION = "1.4"  # 1.4: kantavat rakenteet (Roof.structure, BuildingSpec.columns/beams, GeneratedModel.structure)
# 1.5: tontti (BuildingSpec.site, GeneratedModel.site). Speksin oletusversio pysyy 1.4:nä; 1.5 on käytössä vain, kun
# speksissä on tontti (generate.effective_schema_version). Speksi ilman tonttia → hash ja malli ennallaan.
SITE_SCHEMA_VERSION = "1.5"
# 1.6: parvi / 1,5-kerros (BuildingSpec.loft, BuildingSpec.knee_wall_mm) ja katettu terassi (Terrace.roof);
# GeneratedModel.loft ja GeneratedModel.terrace_roofs. Käytössä vain, kun jokin näistä on asetettu
# (generate.effective_schema_version); muuten hash ja malli ennallaan. Ks. docs/GEOMETRY_ENGINE.md "Parvi".
LOFT_SCHEMA_VERSION = "1.6"
FINISH_SCHEMA_VERSION = "1.3"  # 1.3: pintakäsittely ja katemateriaali (BuildingSpec.finish, GeneratedModel.finish)
# 1.2: komponentit (Opening.trim_*_ref, Floor.fixtures, GeneratedModel.fixtures/opening_details)
COMPONENTS_SCHEMA_VERSION = "1.2"
# 1.1 (vaihe 2): footprint, roof.wings/shed_high_side, GeneratedModel.roof/rooms/terraces.
# Speksi, joka ei käytä 1.2-ominaisuuksia, tuottaa saman spec_hashin ja mallin kuin 1.1 (GeneratedModel.schema_version
# = LEGACY_SCHEMA_VERSION), ks. docs/GEOMETRY_ENGINE.md "Komponentit". Vastaavasti speksi, joka ei käytä 1.3:n
# finish-kenttää, tuottaa saman hashin ja mallin kuin 1.2 (tai 1.1). Ks. "Pintakäsittely ja katemateriaali".
# Samoin 1.4: speksi ilman roof.structure-, columns- ja beams-kenttiä tuottaa saman hashin ja mallin kuin aiempi versio
# (ks. docs/GEOMETRY_ENGINE.md "Kantavat rakenteet").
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
    user_entered = "user_entered"  # käyttäjän/suunnittelijan syöttämä arvo, lähde tallennettu (esim. lumikuorma sk)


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
    structure: Optional["RoofStructure"] = None   # schema 1.4: kantava kattorakenne (None = ei valittu)
    locked: bool = False


class Room(_M):
    id: str
    name: str
    function: Optional[str] = None          # esim. "sauna", "makuuhuone"
    polygon: list[Point2]                   # sisäpinnan monikulmio (informatiivinen MVP:ssä)


TerraceRoofType = Literal["extension", "shed", "gable"]


class TerraceRoof(_M):
    """Terassin katos (schema 1.6). LUONNOS: ei rakennelaskentaa (STRUCTURE_SIZING_REQUIRED).

    type: extension = päärakennuksen lappeen jatke (sama kaltevuus, vain räystässivulle), shed = oma pulpetti
    rakennuksesta poispäin, gable = erillinen harjakatto (harja kohtisuoraan rakennuksen seinää vastaan). None-arvot =
    luonnosoletus (rakennekirjaston system_defaults: open_side / rafters; kaltevuus extension/gable = päärakennuksen,
    shed = TerraceRoofParams). Ks. docs/GEOMETRY_ENGINE.md "Katettu terassi"."""
    type: TerraceRoofType = "shed"
    pitch_deg: Optional[float] = Field(None, gt=0, lt=60)
    overhang_mm: float = Field(300, ge=0, le=1500, description="Räystään vaakaulottuma terassin reunasta, mm")
    eave_z_mm: Optional[float] = Field(None, gt=0, le=10000, description=(
        "Katoksen kiinnityskorko seinällä (shed: korkea reuna rakennuksen ulkopinnassa; gable: räystäslinja); "
        "None = automaattinen (päärakennuksen räystään korko / seinän yläpinta)"))
    post_section: Optional[str] = None       # rakennekirjasto, uses column
    beam_section: Optional[str] = None       # rakennekirjasto, uses beam
    rafter_section: Optional[str] = None     # rakennekirjasto, uses rafter
    post_spacing_mm: Optional[float] = Field(None, ge=600, le=6000)
    rafter_spacing_mm: Optional[float] = Field(None, ge=300, le=1500)
    locked: bool = False


class Terrace(_M):
    id: str
    polygon: list[Point2]
    level_mm: float = 0
    roof: Optional[TerraceRoof] = None      # schema 1.6: katos (None jätetään kanonisesta JSONista pois)


class FixtureKind(str, Enum):
    """Kiinteä kaluste (schema 1.2). Tuotteet: manufacturers/components/{chimneys,sauna_heaters,sauna_benches}.json."""
    chimney = "chimney"
    sauna_heater = "sauna_heater"
    sauna_bench = "sauna_bench"


class Fixture(_M):
    """Kaluste pohjassa. (x_mm, y_mm) = pohjaprojektion keskipiste. Paikallinen kehys: leveys paikallisella x:llä,
    syvyys paikallisella y:llä; etupuoli (kiukaan luukku, lauteen askelmat) = paikallinen −y, takapuoli = +y.
    rotation_deg kiertää vastapäivään keskipisteen ympäri (0: etupuoli etelään, 90: itään, 180: pohjoiseen,
    270: länteen). params: lauteen length_mm, depth_mm, tiers, top_bench_height_mm, step_rise_mm, lower_depth_mm,
    shape (straight | l_shape | u_shape | stepped), wing_length_mm, wing_side (left | right), step_depth_mm;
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


class FoundationSystem(str, Enum):
    """Perustusvaihtoehto (docs/GEOMETRY_ENGINE.md "Perustukset"). Arvot ovat pysyviä tunnisteita."""
    slab = "slab"                  # maanvarainen, reunavahvistettu laatta
    strip = "strip"                # antura ja sokkeli + maanvarainen laatta
    crawl_space = "crawl_space"    # antura ja sokkeli, ryömintätila (alapohja ei sisälly)
    piers = "piers"                # pilariperustus (alapohja ei sisälly)
    screw_piles = "screw_piles"    # ruuvipaalut (alapohja ei sisälly)


class Foundation(_M):
    type: Literal["plinth", "slab", "strip"] = "plinth"   # pilari, laatta, antura (vanha luokittelu; seuraa system-arvoa)
    # Valittu perustus hinta-arvioon ja havainnekuvaan. None = ei valittu (ei hintaa); None-arvot jätetään pois
    # kanonisesta JSONista, joten vanhat hashit ovat ennallaan.
    system: Optional[FoundationSystem] = None
    height_mm: Optional[float] = Field(None, ge=100, le=1500, description=(
        "Perustuksen näkyvä korkeus maanpinnasta alimman hirren alapintaan, mm; None = luonnosoletus"))


class Finish(_M):
    """Pintakäsittely ja katemateriaali (schema 1.3). Viitteet komponenttikirjastoon:
    manufacturers/components/finishes.json (kuullotteet, värisävy per rivi) ja roofing.json (katteet, värit listana)."""
    exterior_stain_ref: Optional[str] = None   # ulkoseinien kuullote (finishes, category wall_stain)
    interior_stain_ref: Optional[str] = None   # sisäseinien kuullote (finishes, category interior_stain)
    roof_material_ref: Optional[str] = None    # katemateriaali (roofing)
    roof_color_code: Optional[str] = None      # katteen värikoodi (roofing.colors[].code)


# ---------------------------------------------------------------- kantavat rakenteet (schema 1.4)

class RoofStructureSystem(str, Enum):
    """Kattorakenteen järjestelmä (docs/GEOMETRY_ENGINE.md "Kantavat rakenteet"). Arvot ovat pysyviä tunnisteita."""
    trusses = "trusses"     # NR-kattoristikot: ristikkovalmistaja mitoittaa; malli antaa määrän, jännevälin, kaltevuuden, k-välin
    rafters = "rafters"     # kattoparret + harjapalkki (harjakatto); pulpetissa parret, tasakatossa vasat
    purlins = "purlins"     # hirsiorret / liimapuuorret päätykolmioiden varassa (perinteinen hirsirakenne)
    none = "none"           # ei kantavaa rakennetta mallissa (vain luonnos)


class RoofStructure(_M):
    """Kattorakenteen valinta. Puuttuva arvo (None) = kirjaston järjestelmäkohtainen LUONNOSoletus
    (manufacturers/structural/structural.json system_defaults). EI mitoitusta: ks. STRUCTURE_SIZING_REQUIRED."""
    system: RoofStructureSystem
    spacing_mm: Optional[float] = Field(None, ge=300, le=2400, description=(
        "k-jako mm: ristikot/parret/vasat harjan suunnassa; orsilla orsien enimmäisväli lappeen suunnassa"))
    member_section: Optional[str] = None     # parret / vasat (rafters); ei ristikoille (valmistaja mitoittaa)
    ridge_section: Optional[str] = None      # harjapalkki (rafters) / harjaorsi (purlins)
    purlin_section: Optional[str] = None     # orret (purlins)
    sheathing: Literal["boards", "battens", "none"] = "boards"   # aluslaudoitus / ruoteet / ei
    underlay: Literal["membrane", "none"] = "membrane"           # aluskate
    snow_load_kn_m2: Optional[float] = Field(None, gt=0, le=10, description=(
        "Maan ominaislumikuorma s_k kN/m² VAIN käyttäjän/suunnittelijan syöttämänä (status user_entered); "
        "None = ei tiedossa. Suomessa arvo luetaan YM:n asetuksen (6/16) kartasta; ohjelma ei päättele sitä."))
    snow_load_source: Optional[str] = Field(None, max_length=200)
    # Maa, jonka kansallisen liitteen arvojoukkoa vasten s_k tarkistettiin (ISO 3166-1 alpha-2). None jätetään
    # kanonisesta JSONista pois (spec_hash ennallaan aiemmille spekseille).
    snow_load_country: Optional[str] = Field(None, pattern=r"^[A-Z]{2}$")
    # Tuulen maastoluokka (EN 1991-1-4) käyttäjän valitsemana. Yhdessä lumikuorman kanssa käynnistää alustavan
    # mitoituksen (sizing.py). None jätetään kanonisesta JSONista pois (spec_hash ennallaan).
    wind_terrain: Optional[Literal["0", "I", "II", "III"]] = None


Roof.model_rebuild()

StructurePurpose = Literal["terrace_canopy", "open_space", "ridge_support", "other"]


class Column(_M):
    """Pilari (schema 1.4). (x_mm, y_mm) = poikkileikkauksen keskipiste; base_z_mm = alapään korko.
    height_mm None = automaattinen: tuettavan palkin alapinta (Beam.support_ids), muuten kattolinja pisteessä,
    muuten ulkoseinien yläpinta."""
    id: str
    x_mm: float
    y_mm: float
    base_z_mm: float = 0
    height_mm: Optional[float] = Field(None, gt=0, le=10000)
    section_id: str                          # manufacturers/structural sections[].id
    purpose: Optional[StructurePurpose] = None
    locked: bool = False


class Beam(_M):
    """Palkki (schema 1.4): vaakasuora, akseli pohjassa start → end. top_z_mm = yläpinnan korko
    (None = ulkoseinien yläpinta). support_ids: tukevat pilarit / seinät (riippuvuudet)."""
    id: str
    start: Point2
    end: Point2
    top_z_mm: Optional[float] = Field(None, ge=-5000, le=20000)
    section_id: str
    support_ids: list[str] = []
    purpose: Optional[StructurePurpose] = None
    locked: bool = False


# ---------------------------------------------------------------- tontti ja sijoittelu (schema 1.5)
# Kaikki tontin tiedot ovat käyttäjän syöttämiä (status user_entered) tai luonnoslaskentaa. Ohjelma EI tee
# määräystenmukaisuustarkastusta eikä keksi kaava- tai määräysarvoja (CLAUDE.md §8, §14). docs/GEOMETRY_ENGINE.md "Tontti".

SITE_COORD_MAX = 1_000_000.0    # mm; tontin paikallinen koordinaatisto (±1 km)


class SitePlacement(_M):
    """Rakennuksen sijainti tontilla: tonttipiste = R(rotation_deg) · paikallinen piste + (x_mm, y_mm).
    Kierto vastapäivään paikallisen origon ympäri (sama suunta kuin Fixture.rotation_deg)."""
    x_mm: float = Field(0, ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    y_mm: float = Field(0, ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    rotation_deg: float = Field(0, ge=0, lt=360)


class SiteArea(_M):
    """Rakennusala (kaavan rakennusala käyttäjän piirtämänä) monikulmiona tontin koordinaatistossa."""
    id: str
    polygon: list[Point2]
    label: Optional[str] = Field(None, max_length=80, title="SiteAreaLabel")


class SiteRules(_M):
    """Käyttäjän syöttämät kaavamääräykset ja rajat. EI ohjelman päättelemiä arvoja: None = ei annettu (ei tarkisteta)."""
    building_rights_m2: Optional[float] = Field(None, gt=0, le=1_000_000, description="Rakennusoikeus k-m² (käyttäjän syöttämä)")
    building_rights_source: Optional[str] = Field(None, max_length=200)
    min_boundary_distance_mm: Optional[float] = Field(None, ge=0, le=100_000,
                                                      description="Vähimmäisetäisyys tonttirajasta (käyttäjän syöttämä)")
    min_building_distance_mm: Optional[float] = Field(None, ge=0, le=100_000,
                                                      description="Rakennusten välinen vähimmäisetäisyys (käyttäjän syöttämä)")
    fire_distance_mm: Optional[float] = Field(None, ge=0, le=100_000, description=(
        "Rakennusten välinen paloturvallisuusetäisyys VAIN käyttäjän syöttämänä; ohjelma ei päättele arvoa"))
    max_floors: Optional[int] = Field(None, ge=1, le=20, description="Suurin sallittu kerrosluku (käyttäjän syöttämä)")
    max_height_mm: Optional[float] = Field(None, gt=0, le=100_000,
                                           description="Suurin korkeus z = 0:sta (käyttäjän syöttämä)")
    notes: Optional[str] = Field(None, max_length=4000, description="Kaavamääräykset vapaana tekstinä")
    source: Optional[str] = Field(None, max_length=200, description="Kaavan / aineiston lähde")
    status: DataStatus = DataStatus.user_entered


class TerrainPoint(_M):
    x: float = Field(ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    y: float = Field(ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    z_mm: float = Field(ge=-100_000, le=100_000)


class Terrain(_M):
    """Maasto luonnoksena: korkeuspisteet (interpoloidaan) tai tasainen kaltevuus. Ei maastomallia (OQ-SITE-002)."""
    points: list[TerrainPoint] = []
    slope_pct: Optional[float] = Field(None, ge=0, le=100)
    slope_direction_deg: Optional[float] = Field(None, ge=0, lt=360, description=(
        "Ilmansuunta (atsimuutti, astetta myötäpäivään pohjoisesta), johon maasto laskee"))
    source: Optional[str] = Field(None, max_length=200)
    status: DataStatus = DataStatus.user_entered


SiteBuildingKind = Literal["residential", "sauna", "garage", "storage", "other"]


class SiteBuilding(_M):
    """Muu rakennus samalla tontilla massamallina (ääriviiva paikallisessa koordinaatistossa + sijainti).
    linked_project_id: ääriviiva ja korkeus kopioitu toisesta projektista (tilannekuva lisäyshetkellä)."""
    id: str
    name: str = Field(max_length=80)
    kind: SiteBuildingKind = "other"
    outline: list[Point2]
    x_mm: float = Field(0, ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    y_mm: float = Field(0, ge=-SITE_COORD_MAX, le=SITE_COORD_MAX)
    rotation_deg: float = Field(0, ge=0, lt=360)
    height_mm: Optional[float] = Field(None, gt=0, le=100_000)
    floors: int = Field(1, ge=1, le=20)
    linked_project_id: Optional[str] = Field(None, max_length=64)


class Site(_M):
    """Tontti (schema 1.5). Paikallinen koordinaatisto (mm): x itään ja y pohjoiseen, kun north_deg = 0 (D-003)."""
    boundary: list[Point2] = []
    boundary_source: Optional[str] = Field(None, max_length=200, description="Tonttirajan lähde (käyttäjän aineisto)")
    north_deg: float = Field(0, ge=0, lt=360, description=(
        "Pohjoissuunta: todellisen pohjoisen suunta asteina myötäpäivään paikallisesta +y-akselista"))
    latitude_deg: Optional[float] = Field(None, ge=-90, le=90)
    longitude_deg: Optional[float] = Field(None, ge=-180, le=180)
    building_areas: list[SiteArea] = []
    rules: SiteRules = SiteRules()
    terrain: Optional[Terrain] = None
    placement: SitePlacement = SitePlacement()   # tämän projektin (päärakennuksen) sijainti tontilla
    buildings: list[SiteBuilding] = []      # lukitus: locked_fields-polku (esim. "site.placement", "site.buildings[SB1]")


# ---------------------------------------------------------------- parvi ja 1,5-kerros (schema 1.6)

class LoftAccess(_M):
    """Parven kulkuaukko (tikkaat / porras) suorakaiteena pohjassa: keskipiste ja mitat x- ja y-suunnassa.
    Parven sisäpuolinen osa on välipohjan aukko (vasat katkaistaan, vaihtopalkit); parven avoimen reunan ylittävä osa
    jättää kaiteeseen aukon. Itse tikkaita/porrasta ei mallinneta (vain varaus)."""
    kind: Literal["ladder", "stair"] = "ladder"
    x_mm: float
    y_mm: float
    size_x_mm: float = Field(gt=0, le=6000)
    size_y_mm: float = Field(gt=0, le=6000)


class Loft(_M):
    """Parvi tai 1,5-kerroksen yläkerta (schema 1.6). Alue on päärungon (katon siipi A / ulkoseinien suorakaide)
    sisäpintojen rajaama suorakaide: side = start/end = parvi harjan suuntaisen akselin alku-/loppupäädyssä
    (depth_mm sisäpinnasta), full = koko sisäala. None-arvot = luonnosoletukset (LoftParams, rakennekirjasto
    system_defaults.joists). Välipohjapalkit (vasat) tukeutuvat räystässeiniin. EI rakennelaskentaa.
    Ks. docs/GEOMETRY_ENGINE.md "Parvi ja 1,5-kerros"."""
    id: str = "L1"
    kind: Literal["loft", "half_storey"] = "loft"
    side: Literal["start", "end", "full"] = "start"
    depth_mm: Optional[float] = Field(None, gt=0, le=30000, description="Parven syvyys päätyseinän sisäpinnasta, mm")
    floor_z_mm: Optional[float] = Field(None, gt=0, le=10000, description=(
        "Parven lattiapinnan korko z = 0:sta; None = alakerran seinäkorkeus (kertoihin pyöristetty) + lattiarakenne"))
    joist_section: Optional[str] = None      # rakennekirjasto, uses joist
    joist_spacing_mm: Optional[float] = Field(None, ge=300, le=1200)
    floor_build_up_mm: Optional[float] = Field(None, ge=0, le=500, description="Lattiarakenne vasojen päällä, mm")
    roof_build_up_mm: Optional[float] = Field(None, ge=0, le=1000, description=(
        "Kattorakenteen paksuus kattolinjan alapuolella lappeen normaalin suunnassa, mm (vapaan korkeuden laskentaan)"))
    railing: bool = True
    railing_height_mm: Optional[float] = Field(None, ge=600, le=1500)
    access: Optional[LoftAccess] = None
    rooms: list[Room] = []                   # parven / yläkerran huoneet (sisäpinnan monikulmio)
    locked: bool = False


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
    columns: list[Column] = []              # schema 1.4: pilarit
    beams: list[Beam] = []                  # schema 1.4: palkit
    site: Optional[Site] = None             # schema 1.5: tontti, sijoittelu ja muut rakennukset (None = ei tonttia)
    # schema 1.6: polviseinä = ulkoseinien korotus alakerran tavoiteseinäkorkeuden yläpuolelle (1,5-kerros). Väliseinät
    # jäävät alakerran korkeuteen. None jätetään kanonisesta JSONista pois.
    knee_wall_mm: Optional[float] = Field(None, ge=0, le=2500)
    loft: Optional[Loft] = None             # schema 1.6: parvi / yläkerta (None jätetään kanonisesta JSONista pois)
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


# ---------------------------------------------------------------- rakennekirjasto (manufacturers/structural/, schema 1.4)

class StructuralSection(_CM):
    id: str
    name: Optional[str] = None
    kind: Literal["sawn", "glulam"]
    material: Optional[str] = None           # "C24", "GL30c"
    width_mm: float
    height_mm: float
    status: Optional[str] = None
    source: Optional[str] = None
    uses: list[str] = []


class StructuralItem(_CM):
    """Liitosdetalji, aluslaudoitus tai aluskate (määräsääntö luonnos)."""
    id: str
    name: Optional[str] = None
    kind: Optional[str] = None
    unit: Optional[str] = None
    waste_pct: Optional[float] = None
    spacing_mm: Optional[float] = None
    status: Optional[str] = None
    rule: Optional[str] = None
    note: Optional[str] = None


class SpanTableRow(_CM):
    section_id: str
    spacing_mm: float
    snow_load_kn_m2: float
    max_span_mm: float


class SpanTable(_CM):
    id: str
    name: Optional[str] = None
    source: Optional[str] = None
    status: Optional[str] = None
    member_kind: str
    rows: list[SpanTableRow] = []


class StructuralLibrary(_CM):
    version: str = "none"
    digest: str = ""
    sections: list[StructuralSection] = []
    connectors: list[StructuralItem] = []
    sheathing: list[StructuralItem] = []
    underlays: list[StructuralItem] = []
    system_defaults: dict[str, dict[str, object]] = {}
    spacing_choices_mm: list[float] = []
    span_tables: list[SpanTable] = []
    # NR-ristikoiden julkiset vähimmäismitat ja rajat (Rakennustieto, Naulalevyrakenteiden suunnitteluohje 2024)
    truss_rules: dict[str, object] = {}
    # Katon lumikuorman muotokerroin μ1 ja Ce/Ct-oletukset (SFS-EN 1991-1-3 §5.3.2 taulukko 5.2)
    snow_rules: dict[str, object] = {}
    design: dict[str, object] = {}       # preliminary_design.json (alustava mitoitus)
    design_digest: str = ""
    load_issues: list[str] = []


class Library(_M):
    manufacturer: str
    version: str
    profiles: list[LogProfile]
    raw_materials: list[RawMaterialProfile]
    components: Optional[ComponentLibrary] = None   # schema 1.2; None = tyhjä komponenttikirjasto
    structural: Optional[StructuralLibrary] = None  # schema 1.4; None = tyhjä rakennekirjasto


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
    kind: Literal["body", "chimney_stack", "bench_tier", "flue", "bench_step"]   # bench_step = porraslauteen askelma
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


# ---------------------------------------------------------------- kantavat rakenteet: tulos (schema 1.4)

class StructuralMember(_M):
    """Kantava osa 3D-piirtoon ja luetteloihin (docs/GEOMETRY_ENGINE.md "Kantavat rakenteet").

    Laatikko-osat (kaikki paitsi ristikot): start/end = poikkileikkauksen keskiöakseli, `up` = poikkileikkauksen
    korkeuden (height_mm) suunta (yksikkövektori), leveys (width_mm) = akselin ja up-vektorin ristitulon suuntaan.
    Ristikot (kind = truss): `outline` = yläpaarteen yläpinta (räystään pää → harja → räystään pää; pulpetissa ja
    tasakatossa kaksi pistettä) ja `bottom_chord` = alapaarteen alapinta tukiseinien ulkopintojen välillä; start/end =
    bottom_chord. Ristikoiden width/height ovat None (valmistaja mitoittaa); piirtopaksuus `render_*`."""
    id: str
    kind: Literal["truss", "rafter", "verge_rafter", "valley_rafter", "ridge_beam", "purlin", "ridge_purlin", "joist",
                  "column", "beam", "floor_joist", "trimmer", "header", "railing"]
    # schema 1.6: loft = parven välipohja ja kaide, terrace_roof = terassin katos
    source: Literal["roof", "user", "loft", "terrace_roof"] = "roof"
    wing_id: Optional[str] = None
    section_id: Optional[str] = None
    material: Optional[str] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    render_width_mm: float
    render_height_mm: float
    start: Point3
    end: Point3
    up: Point3
    length_mm: float
    volume_m3: Optional[float] = None
    outline: list[Point3] = []
    bottom_chord: list[Point3] = []
    span_mm: Optional[float] = None          # vapaa jänneväli (vaakaprojektio) tai ristikon jänneväli (tukien ulkopinnat)
    pitch_deg: Optional[float] = None
    depends_on: list[str] = []               # seinät, katon siivet/lappeet, pilarit, harjapalkki
    status: DataStatus = DataStatus.simulated


class TrussScheduleRow(_M):
    """Ristikkovalmistajan tilausluonnokseen: EI mitoitusta (valmistaja mitoittaa)."""
    wing_id: str
    truss_type: Literal["gable", "mono", "flat"]
    count: int
    span_mm: float                   # tukiseinien ulkopintojen väli
    pitch_deg: float
    spacing_mm: float                # nimellinen k-jako
    actual_spacing_mm: float         # tasajaon todellinen jako (≤ nimellinen)
    overhang_mm: float
    top_chord_length_mm: float       # yhden lappeen yläpaarre räystäineen
    status: DataStatus = DataStatus.simulated
    note: str = ""
    # NR-ohjeen tarkistus (rakennekirjaston truss_rules; ei mitoitusta). None = sääntöä ei ole kirjastossa.
    type_name_fi: Optional[str] = None         # harjaristikko / pulpettiristikko / tasakattoristikko
    height_mm: Optional[float] = None          # luonnoskorkeus: kattolinjan nousu alapaarteen tasosta harjalla
    two_part: Optional[bool] = None            # True = yli yksiosaisen enimmäiskorkeuden; None = raja-alueella
    min_thickness_mm: Optional[float] = None   # NR-ohjeen vähimmäispaksuus jännevälille
    min_chord_height_mm: Optional[float] = None
    min_web_height_mm: Optional[float] = None
    ground_snow_load_kn_m2: Optional[float] = None   # s_k (user_entered) ristikkovalmistajalle
    roof_snow_load_kn_m2: Optional[float] = None     # s = μ1·Ce·Ct·s_k (alustava)


class RoofSnowLoad(_M):
    """Katon lumikuorma s = μ1 · Ce · Ct · s_k (SFS-EN 1991-1-3 §5.3.2, taulukko 5.2). ALUSTAVA tieto
    ristikkovalmistajalle ja rakennesuunnittelijalle: ei mitoitus, ei kinostumaa eikä epäsymmetrisiä
    kuormitustapauksia."""
    ground_kn_m2: float                       # s_k
    ground_status: DataStatus = DataStatus.user_entered
    ground_source: Optional[str] = None
    country: Optional[str] = None
    pitch_deg: float
    mu1: float
    ce: float
    ct: float
    roof_kn_m2: float                         # s
    status: DataStatus = DataStatus.preliminary
    method: str = ""
    source: Optional[str] = None


class StructureMaterial(_M):
    """Määrärivi materiaaliluetteloon ja hankintaan. ref = poikkileikkaus-, kiinnike-, laudoitus- tai ristikkotyyppi."""
    key: str                         # yksilöivä, esim. "roof:sawn:c24-48x198", "roof:truss:gable:A"
    group: Literal["roof", "columns_beams", "loft", "terrace_roof"]
    # misc (schema 1.6): parven lattia ja kaide, terassikatoksen kate (pricing.json structure.misc, esimerkkihinnat)
    category: Literal["sawn", "glulam", "truss", "connector", "sheathing", "underlay", "misc"]
    ref: str
    description: str
    quantity: float
    unit: Literal["kpl", "jm", "m3", "m2"]
    count: Optional[int] = None      # kappalemäärä (puutavara, ristikot, kiinnikkeet)
    volume_m3: Optional[float] = None
    pieces: list[dict[str, float]] = []   # puutavara: [{"length_mm": .., "count": ..}] pituusjärjestyksessä
    span_mm: Optional[float] = None  # ristikot
    status: DataStatus = DataStatus.simulated
    note: str = ""


class SizingCheck(_M):
    """Alustava sääntöpohjainen tarkistus. allowed_span_mm vain julkisesta nimetystä taulukosta; muuten None ja
    result = not_checked (vaatii rakennesuunnittelijan mitoituksen). EI rakennelaskentaa eikä hyväksyntää."""
    target: str                      # osa tai ryhmä, esim. "A:rafter" tai "B1"
    member_kind: str
    section_id: Optional[str] = None
    span_mm: Optional[float] = None
    spacing_mm: Optional[float] = None
    snow_load_kn_m2: Optional[float] = None
    allowed_span_mm: Optional[float] = None
    table_id: Optional[str] = None
    result: Literal["within_table", "exceeds_table", "not_checked"] = "not_checked"
    note: str = ""


class PreliminaryCheck(_M):
    """Yhden kantavan osan ALUSTAVA mitoitus (sizing.py). Käyttöasteet: 1,0 = koko kapasiteetti käytössä."""
    target: str
    member_kind: str
    section_id: Optional[str] = None
    span_mm: Optional[float] = None               # pilarilla korkeus
    spacing_mm: Optional[float] = None
    load_width_mm: Optional[float] = None         # kuormitusleveys vaakatasossa
    load_uls_kn_m: Optional[float] = None         # pilarilla ja pistekuormalla None
    force_uls_kn: Optional[float] = None          # pilarin normaalivoima / palkin pistekuorma
    utilization: Optional[float] = None
    governing: Optional[Literal["bending", "shear", "deflection", "buckling"]] = None
    ok: Optional[bool] = None                     # None = ei laskettu
    recommended_section_id: Optional[str] = None  # pienin riittävä (vähintään nykyinen); None = mikään ei riitä
    recommended_spacing_mm: Optional[float] = None
    max_span_mm: Optional[float] = None           # suurin jänneväli kirjaston vahvimmalla poikkileikkauksella
    note: str = ""


class PreliminaryLoads(_M):
    snow_ground_kn_m2: float
    snow_roof_kn_m2: float
    snow_canopy_kn_m2: float
    wind_terrain: str
    wind_basic_ms: float
    wind_peak_kn_m2: float
    wind_height_mm: float
    dead_roof_kn_m2: float
    dead_canopy_kn_m2: float
    dead_floor_kn_m2: float
    imposed_floor_kn_m2: float


class PreliminaryOpening(_M):
    opening_id: str
    wall_id: str
    width_mm: float
    lintel_section_id: Optional[str] = None       # None = mikään kirjaston palkki ei riitä tai ei laskettu (note)
    utilization: Optional[float] = None
    note: str = ""                                # täytetty vain, kun aukkoa ei ole laskettu
    max_width_mm: Optional[float] = None


class PreliminaryDesign(_M):
    """Alustava mitoitus suunnittelun ja hinnoittelun tueksi. EI rakennesuunnittelijan mitoitus eikä hyväksyntä."""
    version: str
    loads: PreliminaryLoads
    checks: list[PreliminaryCheck] = []
    openings: list[PreliminaryOpening] = []       # tarkistettavat leveät aukot ulkoseinissä
    assumptions: list[str] = []
    open_items: list[str] = []
    sources: list[str] = []
    status: DataStatus = DataStatus.preliminary


class StructureResult(_M):
    system: Optional[RoofStructureSystem] = None   # None = ei kattorakennetta (vain pilarit/palkit)
    spacing_mm: Optional[float] = None
    sheathing: Optional[str] = None
    underlay: Optional[str] = None
    members: list[StructuralMember] = []
    trusses: list[TrussScheduleRow] = []
    materials: list[StructureMaterial] = []
    sizing: list[SizingCheck] = []
    snow_load_kn_m2: Optional[float] = None
    snow_load_status: DataStatus = DataStatus.missing
    snow_load_source: Optional[str] = None
    roof_snow_load: Optional[RoofSnowLoad] = None   # katon lumikuorma (alustava); None kun s_k tai katto puuttuu
    library_version: Optional[str] = None
    status: DataStatus = DataStatus.simulated
    notes: list[str] = []
    preliminary: Optional[PreliminaryDesign] = None   # vain kun lumikuorma ja maastoluokka on annettu


class SiteDistance(_M):
    """Lyhin etäisyys kahden kohteen välillä (tontin koordinaatisto). a/b = lähimmät pisteet mittaviivaa varten."""
    from_id: str
    to_id: str                       # rakennuksen id tai "boundary"
    distance_mm: float
    a: Point2
    b: Point2
    overlaps: bool = False           # ääriviivat leikkaavat / sisäkkäin (etäisyys 0)


class SiteBuildingResult(_M):
    id: str                          # päärakennus: "main"
    name: str
    is_main: bool
    kind: str
    polygon: list[Point2]            # ulkoseinien ulkopinnat tontin koordinaatistossa (vastapäivään)
    footprint_area_m2: float
    floors: int
    floor_area_m2: float             # luonnos: ääriviivan ala × kerrosluku (floor_area_status)
    height_mm: Optional[float] = None
    inside_boundary: Optional[bool] = None       # None = tonttirajaa ei annettu
    inside_building_area: Optional[bool] = None  # None = rakennusalaa ei annettu
    boundary_distance: Optional[SiteDistance] = None
    terrain_min_z_mm: Optional[float] = None
    terrain_max_z_mm: Optional[float] = None


class SiteResult(_M):
    """Tontin luonnosanalyysi (schema 1.5). EI määräystenmukaisuustarkastus: tarkistukset koskevat vain käyttäjän
    syöttämiä rajoja; ks. disclaimer ja docs/GEOMETRY_ENGINE.md "Tontti"."""
    disclaimer: str
    north_deg: float
    boundary_area_m2: Optional[float] = None
    boundary_perimeter_mm: Optional[float] = None
    boundary_valid: Optional[bool] = None
    buildings: list[SiteBuildingResult] = []
    distances: list[SiteDistance] = []           # rakennusparit
    floor_area_total_m2: float = 0
    floor_area_method: str
    floor_area_status: DataStatus = DataStatus.simulated
    building_rights_m2: Optional[float] = None
    building_rights_used_pct: Optional[float] = None
    rules_status: DataStatus = DataStatus.user_entered
    terrain_status: Optional[DataStatus] = None
    status: DataStatus = DataStatus.simulated


# ---------------------------------------------------------------- parvi ja katettu terassi: tulos (schema 1.6)

class LoftZone(_M):
    """Parven alue, jossa vapaa korkeus (lattiapinnasta kattorakenteen alapintaan) ≥ min_clear_height_mm."""
    min_clear_height_mm: float
    polygons: list[list[Point2]]     # vastapäivään; voi olla useita (esim. harjan molemmin puolin yhtenäinen = 1)
    area_m2: float


class LoftRailing(_M):
    id: str
    start: Point2
    end: Point2
    length_mm: float


class LoftAccessResult(_M):
    kind: Literal["ladder", "stair"]
    polygon: list[Point2]            # varauksen suorakaide (pohja)
    hole: Optional[list[Point2]] = None   # välipohjan aukko (parven sisäpuolinen osa); None = ei aukkoa
    hole_area_m2: float = 0
    railing_gap_mm: float = 0        # kaiteen aukko parven avoimella reunalla


class LoftResult(_M):
    """Parven / yläkerran luonnostulos. Kaikki korot z = 0:sta (alimman hirsikerran alapinta). status simulated."""
    loft_id: str
    kind: Literal["loft", "half_storey"]
    side: Literal["start", "end", "full"]
    region: list[Point2]             # parven suorakaide (sisäpinnat), vastapäivään
    open_edges: list[Literal["-x", "+x", "-y", "+y"]] = []   # reunat, jotka eivät ole ulkoseinää vasten
    ground_storey_top_z_mm: float    # alakerran seinäkorkeus kertoihin pyöristettynä (välipohjan kannatustaso)
    joist_top_z_mm: float
    floor_z_mm: float                # lattiapinta
    floor_z_status: DataStatus = DataStatus.simulated
    floor_build_up_mm: float
    roof_build_up_mm: float
    wall_top_z_mm: float             # ulkoseinien yläpinta (kattolinjan taso)
    knee_wall_mm: Optional[float] = None          # speksin polviseinä (alakerran tavoitekorkeuden yläpuolella)
    knee_height_above_floor_mm: float             # ulkoseinän yläpinta − parven lattiapinta (negatiivinen = alle)
    gross_area_m2: float             # suorakaide − välipohjan aukko
    clear_height_max_mm: Optional[float] = None   # None = kattoa ei muodostettu
    zones: list[LoftZone] = []
    usable_area_m2: Optional[float] = None        # vapaa korkeus ≥ ensimmäinen raja (oletus 1 500 mm)
    full_height_area_m2: Optional[float] = None   # vapaa korkeus ≥ toinen raja (oletus 2 200 mm)
    railing_height_mm: Optional[float] = None
    railings: list[LoftRailing] = []
    access: Optional[LoftAccessResult] = None
    rooms: list[RoomResult] = []
    status: DataStatus = DataStatus.simulated
    notes: list[str] = []


class TerraceRoofResult(_M):
    terrace_id: str
    type: Literal["extension", "shed", "gable"]
    requested_type: Literal["extension", "shed", "gable"]
    pitch_deg: float
    pitch_status: DataStatus = DataStatus.simulated
    overhang_mm: float
    attached_side: Optional[Literal["-x", "+x", "-y", "+y"]] = None   # terassin reuna, joka on rakennusta vasten
    attached_wall_ids: list[str] = []
    planes: list[RoofPlane] = []
    lines: list[RoofLine] = []
    area_m2: float = 0
    plan_area_m2: float = 0
    high_z_mm: float                 # ylin kohta (pulpetin korkea reuna / harja)
    eave_z_mm: float                 # räystään reuna (alin kohta)
    clear_height_mm: Optional[float] = None   # vapaa korkeus terassin pinnasta palkin alapintaan (matalin)
    posts: int = 0
    status: DataStatus = DataStatus.simulated
    notes: list[str] = []


_V12_OUTPUT_KEYS = ("fixtures", "opening_details", "component_catalog", "finish", "structure", "site", "loft",
                    "terrace_roofs", "foundation")


class FoundationQuantity(_M):
    key: str                                     # hinnaston foundation_types.<system>.<key>
    unit: Literal["m2", "jm", "kpl"]
    quantity: float
    description: str


class FoundationResult(_M):
    """Perustuksen luonnosmäärät hinta-arviota ja kuvaa varten. EI mitoitusta (FOUNDATION_SIZING_REQUIRED)."""
    system: FoundationSystem
    name: str
    height_mm: float                             # maanpinta z = −height_mm
    area_m2: float
    perimeter_m: float
    outline: list[Point2]                        # ulkoseinien ulkopinta
    outline_approximate: bool = False
    piers: list[Point2] = []                     # pilarien / paalujen paikat (luonnosjako)
    includes_floor: bool                         # sisältyykö alapohja (laatta) perustukseen
    quantities: list[FoundationQuantity]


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
    structure: Optional[StructureResult] = None  # schema 1.4: kantavat rakenteet; jätetään pois, kun None
    site: Optional[SiteResult] = None            # schema 1.5: tontin analyysi; jätetään pois, kun None
    loft: Optional[LoftResult] = None            # schema 1.6: parvi / yläkerta; jätetään pois, kun None
    terrace_roofs: list[TerraceRoofResult] = []  # schema 1.6: terassikatokset; jätetään pois, kun tyhjä
    foundation: Optional[FoundationResult] = None   # valittu perustus; jätetään pois, kun None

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

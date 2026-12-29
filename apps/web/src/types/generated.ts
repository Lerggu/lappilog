/* GENEROITU TIEDOSTO – älä muokkaa käsin. Aja: npm run gen:types (lähde: engine/logengine/model.py) */

export type SchemaVersion = string;
export type Id = string;
export type Name = string;
export type Manufacturer = string;
/**
 * CLAUDE.md §14. Muutos mitätöi siihen liittyvät hyväksynnät (palautus 'draft'-tilaan).
 */
export type DesignStatus =
  | "draft"
  | "preliminary"
  | "in_review"
  | "structural_approved"
  | "manufacturing_approved"
  | "customer_approved"
  | "released_to_production";
export type TargetWallHeightMm = number;
/**
 * Nurkkatyyppi (docs/LOG_RULES.md "Nurkkatyypit", D-007). Arvot ovat pysyviä tunnisteita: vanhoja ei muuteta.
 *
 * Ulkonema vain ristinurkassa; muut ovat tasanurkkia (hirsi päättyy risteävän seinän ulkopintaan).
 * Yksikään nurkkatyyppi ei ole Vaaran vahvistama VAARA Stabil -hirrelle (joints.json, OQ-V-009).
 */
export type CornerType = "cross" | "short" | "miter" | "dovetail" | "city";
/**
 * Ristinurkan ulkonema seinän ulkopinnasta (vain corner_type = cross; tasanurkissa 0)
 */
export type CornerOverhangMm = number;
export type Id1 = string;
export type Level = number;
export type Id2 = string;
export type X = number;
export type Y = number;
export type WallKind = "exterior" | "interior";
export type ProfileId = string;
export type Locked = boolean;
export type Walls = Wall[];
export type Id3 = string;
export type WallId = string;
export type OpeningKind = "window" | "door";
/**
 * Etäisyys seinän alkupisteestä aukon vasempaan reunaan (keskilinjalla)
 */
export type OffsetMm = number;
export type WidthMm = number;
export type HeightMm = number;
/**
 * Aukon alareunan korkeus z=0:sta; ovelle tyypillisesti 0
 */
export type SillMm = number;
export type ProductRef = string | null;
export type TrimExteriorRef = string | null;
export type TrimInteriorRef = string | null;
export type Locked1 = boolean;
export type Openings = Opening[];
export type Id4 = string;
export type Name1 = string;
export type Function = string | null;
export type Polygon = Point2[];
export type Rooms = Room[];
export type Id5 = string;
/**
 * Kiinteä kaluste (schema 1.2). Tuotteet: manufacturers/components/{chimneys,sauna_heaters,sauna_benches}.json.
 */
export type FixtureKind = "chimney" | "sauna_heater" | "sauna_bench";
export type ProductRef1 = string | null;
export type RoomId = string | null;
export type XMm = number;
export type YMm = number;
export type RotationDeg = 0 | 90 | 180 | 270;
export type Locked2 = boolean;
export type Fixtures = Fixture[];
export type Floors = Floor[];
export type RoofType = "gable" | "shed" | "flat";
export type PitchDeg = number;
export type RidgeAxis = "x" | "y";
export type OverhangMm = number;
export type GableLogs = boolean;
/**
 * Pulpettikatto: korkea räystäs harjaa vastaan kohtisuoran akselin pienemmällä (min) vai suuremmalla (max) koordinaatilla
 */
export type ShedHighSide = "min" | "max";
export type Id6 = string;
export type X0 = number;
export type Y0 = number;
export type X1 = number;
export type Y1 = number;
export type RidgeAxis1 = "x" | "y";
export type Role = "main" | "wing";
export type Wings = RoofWing[];
/**
 * Kattorakenteen järjestelmä (docs/GEOMETRY_ENGINE.md "Kantavat rakenteet"). Arvot ovat pysyviä tunnisteita.
 */
export type RoofStructureSystem = "trusses" | "rafters" | "purlins" | "none";
/**
 * k-jako mm: ristikot/parret/vasat harjan suunnassa; orsilla orsien enimmäisväli lappeen suunnassa
 */
export type SpacingMm = number | null;
export type MemberSection = string | null;
export type RidgeSection = string | null;
export type PurlinSection = string | null;
export type Sheathing = "boards" | "battens" | "none";
export type Underlay = "membrane" | "none";
/**
 * Maan ominaislumikuorma s_k kN/m² VAIN käyttäjän/suunnittelijan syöttämänä (status user_entered); None = ei tiedossa. Suomessa arvo luetaan YM:n asetuksen (6/16) kartasta; ohjelma ei päättele sitä.
 */
export type SnowLoadKnM2 = number | null;
export type SnowLoadSource = string | null;
export type SnowLoadCountry = string | null;
export type WindTerrain = ("0" | "I" | "II" | "III") | null;
export type Locked3 = boolean;
export type Type = "plinth" | "slab" | "strip";
/**
 * Perustusvaihtoehto (docs/GEOMETRY_ENGINE.md "Perustukset"). Arvot ovat pysyviä tunnisteita.
 */
export type FoundationSystem = "slab" | "strip" | "crawl_space" | "piers" | "screw_piles";
/**
 * Perustuksen näkyvä korkeus maanpinnasta alimman hirren alapintaan, mm; None = luonnosoletus
 */
export type HeightMm1 = number | null;
export type Id7 = string;
export type Polygon1 = Point2[];
export type LevelMm = number;
export type Type1 = "extension" | "shed" | "gable";
export type PitchDeg1 = number | null;
/**
 * Räystään vaakaulottuma terassin reunasta, mm
 */
export type OverhangMm1 = number;
/**
 * Katoksen kiinnityskorko seinällä (shed: korkea reuna rakennuksen ulkopinnassa; gable: räystäslinja); None = automaattinen (päärakennuksen räystään korko / seinän yläpinta)
 */
export type EaveZMm = number | null;
export type PostSection = string | null;
export type BeamSection = string | null;
export type RafterSection = string | null;
export type PostSpacingMm = number | null;
export type RafterSpacingMm = number | null;
export type Locked4 = boolean;
export type Terraces = Terrace[];
export type FootprintShape = "rectangle" | "L" | "T" | "U";
export type WidthMm1 = number;
export type DepthMm = number;
export type MainDepthMm = number | null;
export type WingWidthMm = number | null;
export type WingPosition = ("left" | "right") | null;
export type WingOffsetMm = number | null;
export type WingDirection = "north" | "south" | "east" | "west";
export type Outline = Point2[];
export type WallIds = string[];
export type ExteriorStainRef = string | null;
export type InteriorStainRef = string | null;
export type RoofMaterialRef = string | null;
export type RoofColorCode = string | null;
export type Id8 = string;
export type XMm1 = number;
export type YMm1 = number;
export type BaseZMm = number;
export type HeightMm2 = number | null;
export type SectionId = string;
export type Purpose = ("terrace_canopy" | "open_space" | "ridge_support" | "other") | null;
export type Locked5 = boolean;
export type Columns = Column[];
export type Id9 = string;
export type TopZMm = number | null;
export type SectionId1 = string;
export type SupportIds = string[];
export type Purpose1 = ("terrace_canopy" | "open_space" | "ridge_support" | "other") | null;
export type Locked6 = boolean;
export type Beams = Beam[];
export type Boundary = Point2[];
/**
 * Tonttirajan lähde (käyttäjän aineisto)
 */
export type BoundarySource = string | null;
/**
 * Pohjoissuunta: todellisen pohjoisen suunta asteina myötäpäivään paikallisesta +y-akselista
 */
export type NorthDeg = number;
export type LatitudeDeg = number | null;
export type LongitudeDeg = number | null;
export type Id10 = string;
export type Polygon2 = Point2[];
export type SiteAreaLabel = string | null;
export type BuildingAreas = SiteArea[];
/**
 * Rakennusoikeus k-m² (käyttäjän syöttämä)
 */
export type BuildingRightsM2 = number | null;
export type BuildingRightsSource = string | null;
/**
 * Vähimmäisetäisyys tonttirajasta (käyttäjän syöttämä)
 */
export type MinBoundaryDistanceMm = number | null;
/**
 * Rakennusten välinen vähimmäisetäisyys (käyttäjän syöttämä)
 */
export type MinBuildingDistanceMm = number | null;
/**
 * Rakennusten välinen paloturvallisuusetäisyys VAIN käyttäjän syöttämänä; ohjelma ei päättele arvoa
 */
export type FireDistanceMm = number | null;
/**
 * Suurin sallittu kerrosluku (käyttäjän syöttämä)
 */
export type MaxFloors = number | null;
/**
 * Suurin korkeus z = 0:sta (käyttäjän syöttämä)
 */
export type MaxHeightMm = number | null;
/**
 * Kaavamääräykset vapaana tekstinä
 */
export type Notes = string | null;
/**
 * Kaavan / aineiston lähde
 */
export type Source = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type X2 = number;
export type Y2 = number;
export type ZMm = number;
export type Points = TerrainPoint[];
export type SlopePct = number | null;
/**
 * Ilmansuunta (atsimuutti, astetta myötäpäivään pohjoisesta), johon maasto laskee
 */
export type SlopeDirectionDeg = number | null;
export type Source1 = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus1 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type XMm2 = number;
export type YMm2 = number;
export type RotationDeg1 = number;
export type Id11 = string;
export type Name2 = string;
export type Kind = "residential" | "sauna" | "garage" | "storage" | "other";
export type Outline1 = Point2[];
export type XMm3 = number;
export type YMm3 = number;
export type RotationDeg2 = number;
export type HeightMm3 = number | null;
export type Floors1 = number;
export type LinkedProjectId = string | null;
export type Buildings = SiteBuilding[];
export type KneeWallMm = number | null;
export type Id12 = string;
export type Kind1 = "loft" | "half_storey";
export type Side = "start" | "end" | "full";
/**
 * Parven syvyys päätyseinän sisäpinnasta, mm
 */
export type DepthMm1 = number | null;
/**
 * Parven lattiapinnan korko z = 0:sta; None = alakerran seinäkorkeus (kertoihin pyöristetty) + lattiarakenne
 */
export type FloorZMm = number | null;
export type JoistSection = string | null;
export type JoistSpacingMm = number | null;
/**
 * Lattiarakenne vasojen päällä, mm
 */
export type FloorBuildUpMm = number | null;
/**
 * Kattorakenteen paksuus kattolinjan alapuolella lappeen normaalin suunnassa, mm (vapaan korkeuden laskentaan)
 */
export type RoofBuildUpMm = number | null;
export type Railing = boolean;
export type RailingHeightMm = number | null;
export type Kind2 = "ladder" | "stair";
export type XMm4 = number;
export type YMm4 = number;
export type SizeXMm = number;
export type SizeYMm = number;
export type Rooms1 = Room[];
export type Locked7 = boolean;
/**
 * Rakennustason lukitut ominaisuudet JSON-polkuina
 */
export type LockedFields = string[];
export type Currency = "EUR";
export type Category = string;
export type Description = string;
export type Quantity = number;
export type Unit = "m3" | "jm" | "m2" | "kpl" | "h" | "km" | "tyosto" | "erä" | "l";
export type UnitPriceEur = number;
export type TotalEur = number;
export type IsExamplePrice = boolean;
export type InternalLines = CostLine[];
export type InternalTotalEur = number;
export type MarginPct = number;
export type VatPct = number;
export type CustomerTotalExclVatEur = number;
export type CustomerTotalInclVatEur = number;
export type ContainsExamplePrices = boolean;
export type Code = string;
export type Severity = "info" | "warning" | "error" | "blocks_production";
export type Message = string;
export type EntityId = string | null;
export type Issues = Issue[];
export type KerfMm = number;
export type EndAllowanceMm = number;
export type MinReusableOffcutMm = number;
export type StockLengthMm = number | null;
export type Id13 = string;
export type RawMaterialId = string;
export type ProfileId1 = string;
export type StockLengthMm1 = number;
export type LogId = string;
export type LengthMm = number;
export type OffsetMm1 = number;
export type Pieces = CutPiece[];
export type WasteMm = number;
export type OffcutMm = number;
export type OffcutReusable = boolean;
export type Bars = StockBar[];
export type PurchasedVolumeM3 = number;
export type NominalVolumeM3 = number;
export type ActualVolumeM3 = number;
export type WasteVolumeM3 = number;
export type ReusableOffcutVolumeM3 = number;
export type BaselineBars = number;
export type SavingsEur = number | null;
export type SavingsPct = number | null;
export type Issues1 = Issue[];
export type SchemaVersion1 = string;
export type EngineVersion = string;
export type SpecId = string;
export type SpecHash = string;
export type LibraryVersion = string;
export type WallId1 = string;
export type LengthMm1 = number;
export type Courses = number;
export type TopZMm1 = number;
export type EffectiveCourseHeightMm = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus2 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Walls1 = WallResult[];
export type Id14 = string;
export type Number = number;
export type FloorId = string;
export type WallId2 = string;
export type Course = number;
export type Segment = number;
export type ProfileId2 = string;
export type LengthMm2 = number;
export type StartMm = number;
export type X3 = number;
export type Y3 = number;
export type Z = number;
export type HeightMm4 = number;
export type TopCut = {
  [k: string]: number;
} | null;
export type VolumeM3 = number;
export type WeightKg = number | null;
export type Id15 = string;
export type MachiningKind =
  | "corner_notch"
  | "dovetail_notch"
  | "city_notch"
  | "t_notch"
  | "cross_notch"
  | "opening_cut"
  | "end_cut"
  | "gable_cut"
  | "dowel_hole"
  | "electrical";
export type PositionMm = number;
export type LengthMm3 = number | null;
export type Machining = MachiningOperation[];
export type JointIds = string[];
export type AssemblyOrder = number;
export type QrPayload = string;
export type CostEur = number | null;
export type Logs = Log[];
export type Id16 = string;
export type JointKind =
  | "corner_cross"
  | "corner_short"
  | "corner_miter"
  | "corner_dovetail"
  | "corner_city"
  | "t_joint"
  | "x_joint"
  | "splice";
export type WallIds1 = string[];
export type Joints = Joint[];
export type Issues2 = Issue[];
export type ProductionBlocked = boolean;
export type RoofType1 = "gable" | "shed" | "flat";
export type PitchDeg2 = number;
export type OverhangMm2 = number;
export type BaseZMm1 = number;
export type EaveZMm1 = number;
export type RidgeZMm = number;
export type Id17 = string;
export type WingId = string | null;
export type Kind3 = "slope" | "flat";
export type Polygon3 = Point3[];
export type SlopeDeg = number;
export type PlanAreaM2 = number;
export type AreaM2 = number;
export type Planes = RoofPlane[];
export type Id18 = string;
export type Kind4 = "ridge" | "valley" | "eave" | "verge";
export type WingId1 = string | null;
export type LengthMm4 = number;
export type Lines = RoofLine[];
export type AreaM21 = number;
export type PlanAreaM21 = number;
export type WingId2 = string;
export type Kind5 = "rafter_pair" | "rafter" | "joist";
export type Axis = "x" | "y";
export type SpacingMm1 = number;
export type Count = number;
export type LengthMm5 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus3 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Note = string;
export type Rafters = RafterLayout[];
export type GableWallIds = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus4 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type RoomId1 = string;
export type FloorId1 = string;
export type Name3 = string;
export type Function1 = string | null;
export type AreaM22 = number;
export type PerimeterMm = number;
export type Rooms2 = RoomResult[];
export type TerraceId = string;
export type AreaM23 = number;
export type PerimeterMm1 = number;
export type LevelMm1 = number;
export type Bbox = Point2[];
export type Item = string;
export type Description1 = string;
export type Quantity1 = number;
export type Unit1 = "m2" | "jm" | "kpl";
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus5 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Note1 = string;
export type Materials = TerraceMaterial[];
export type Terraces1 = TerraceResult[];
export type FixtureId = string;
export type FloorId2 = string;
export type ProductRef2 = string | null;
export type RoomId2 = string | null;
export type RotationDeg3 = number;
export type Footprint1 = Point2[];
export type HeightMm5 = number;
export type Round = boolean;
export type Id19 = string;
export type Kind6 = "body" | "chimney_stack" | "bench_tier" | "flue" | "bench_step";
export type Tier = number | null;
export type Parts = FixturePart[];
export type RoofZMm = number | null;
export type RoomVolumeM3 = number | null;
export type EffectiveRoomVolumeM3 = number | null;
export type ConnectsTo = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus6 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Notes1 = string[];
export type Fixtures1 = FixtureResult[];
export type OpeningId = string;
export type FloorId3 = string;
export type WallId3 = string;
export type ProductRef3 = string | null;
export type ProductCategory = string | null;
export type FrameDepthMm = number | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus7 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Side1 = "exterior" | "interior";
export type TrimRef = string;
export type WidthMm2 = number | null;
export type ThicknessMm = number | null;
export type Id20 = string;
export type Position = "head" | "sill" | "left" | "right";
export type LengthMm6 = number;
export type Pieces1 = TrimPiece[];
export type TotalLengthMm = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus8 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Trims = OpeningTrimResult[];
export type OpeningDetails = OpeningDetailResult[];
export type ComponentCatalog = string | null;
export type Side2 = "exterior" | "interior";
export type ProductRef4 = string;
export type ProductCategory1 = string | null;
export type ColorCode = string | null;
export type ColorName = string | null;
export type Hex = string | null;
export type HexStatus = string | null;
export type AreaM24 = number;
export type GrossAreaM2 = number;
export type OpeningsAreaM2 = number;
export type Coats = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus9 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type CoverageM2PerL = number | null;
export type CoverageRangeM2PerL = number[] | null;
export type Liters = number | null;
export type LitersRange = number[] | null;
export type Packs = {
  [k: string]: number;
}[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus10 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Notes2 = string[];
export type Surfaces = FinishSurface[];
export type ProductRef5 = string;
export type Type2 = string | null;
export type ColorCode1 = string | null;
export type ColorName1 = string | null;
export type Hex1 = string | null;
export type HexStatus1 = string | null;
export type ColorFamily = string | null;
export type RoofAreaM2 = number | null;
export type WastePct = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus11 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type AreaM25 = number | null;
export type WeightKg1 = number | null;
export type PitchDeg3 = number | null;
export type MinPitchDeg = number | null;
export type MaxPitchDeg = number | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus12 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type SpacingMm2 = number | null;
export type Sheathing1 = string | null;
export type Underlay1 = string | null;
export type Id21 = string;
export type Kind7 =
  | "truss"
  | "rafter"
  | "verge_rafter"
  | "valley_rafter"
  | "ridge_beam"
  | "purlin"
  | "ridge_purlin"
  | "joist"
  | "column"
  | "beam"
  | "floor_joist"
  | "trimmer"
  | "header"
  | "railing";
export type Source2 = "roof" | "user" | "loft" | "terrace_roof";
export type WingId3 = string | null;
export type SectionId2 = string | null;
export type Material = string | null;
export type WidthMm3 = number | null;
export type HeightMm6 = number | null;
export type RenderWidthMm = number;
export type RenderHeightMm = number;
export type LengthMm7 = number;
export type VolumeM31 = number | null;
export type Outline2 = Point3[];
export type BottomChord = Point3[];
export type SpanMm = number | null;
export type PitchDeg4 = number | null;
export type DependsOn = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus13 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Members = StructuralMember[];
export type WingId4 = string;
export type TrussType = "gable" | "mono" | "flat";
export type Count1 = number;
export type SpanMm1 = number;
export type PitchDeg5 = number;
export type SpacingMm3 = number;
export type ActualSpacingMm = number;
export type OverhangMm3 = number;
export type TopChordLengthMm = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus14 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Note2 = string;
export type TypeNameFi = string | null;
export type HeightMm7 = number | null;
export type TwoPart = boolean | null;
export type MinThicknessMm = number | null;
export type MinChordHeightMm = number | null;
export type MinWebHeightMm = number | null;
export type GroundSnowLoadKnM2 = number | null;
export type RoofSnowLoadKnM2 = number | null;
export type Trusses = TrussScheduleRow[];
export type Key = string;
export type Group = "roof" | "columns_beams" | "loft" | "terrace_roof";
export type Category1 = "sawn" | "glulam" | "truss" | "connector" | "sheathing" | "underlay" | "misc";
export type Ref = string;
export type Description2 = string;
export type Quantity2 = number;
export type Unit2 = "kpl" | "jm" | "m3" | "m2";
export type Count2 = number | null;
export type VolumeM32 = number | null;
export type Pieces2 = {
  [k: string]: number;
}[];
export type SpanMm2 = number | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus15 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Note3 = string;
export type Materials1 = StructureMaterial[];
export type Target = string;
export type MemberKind = string;
export type SectionId3 = string | null;
export type SpanMm3 = number | null;
export type SpacingMm4 = number | null;
export type SnowLoadKnM21 = number | null;
export type AllowedSpanMm = number | null;
export type TableId = string | null;
export type Result = "within_table" | "exceeds_table" | "not_checked";
export type Note4 = string;
export type Sizing = SizingCheck[];
export type SnowLoadKnM22 = number | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus16 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type SnowLoadSource1 = string | null;
export type GroundKnM2 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus17 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type GroundSource = string | null;
export type Country = string | null;
export type PitchDeg6 = number;
export type Mu1 = number;
export type Ce = number;
export type Ct = number;
export type RoofKnM2 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus18 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Method = string;
export type Source3 = string | null;
export type LibraryVersion1 = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus19 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Notes3 = string[];
export type Version = string;
export type SnowGroundKnM2 = number;
export type SnowRoofKnM2 = number;
export type SnowCanopyKnM2 = number;
export type WindTerrain1 = string;
export type WindBasicMs = number;
export type WindPeakKnM2 = number;
export type WindHeightMm = number;
export type DeadRoofKnM2 = number;
export type DeadCanopyKnM2 = number;
export type DeadFloorKnM2 = number;
export type ImposedFloorKnM2 = number;
export type Target1 = string;
export type MemberKind1 = string;
export type SectionId4 = string | null;
export type SpanMm4 = number | null;
export type SpacingMm5 = number | null;
export type LoadWidthMm = number | null;
export type LoadUlsKnM = number | null;
export type ForceUlsKn = number | null;
export type Utilization = number | null;
export type Governing = ("bending" | "shear" | "deflection" | "buckling") | null;
export type Ok = boolean | null;
export type RecommendedSectionId = string | null;
export type RecommendedSpacingMm = number | null;
export type MaxSpanMm = number | null;
export type Note5 = string;
export type Checks = PreliminaryCheck[];
export type OpeningId1 = string;
export type WallId4 = string;
export type WidthMm4 = number;
export type LintelSectionId = string | null;
export type Utilization1 = number | null;
export type Note6 = string;
export type MaxWidthMm = number | null;
export type Openings1 = PreliminaryOpening[];
export type Assumptions = string[];
export type OpenItems = string[];
export type Sources = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus20 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Disclaimer = string;
export type NorthDeg1 = number;
export type BoundaryAreaM2 = number | null;
export type BoundaryPerimeterMm = number | null;
export type BoundaryValid = boolean | null;
export type Id22 = string;
export type Name4 = string;
export type IsMain = boolean;
export type Kind8 = string;
export type Polygon4 = Point2[];
export type FootprintAreaM2 = number;
export type Floors2 = number;
export type FloorAreaM2 = number;
export type HeightMm8 = number | null;
export type InsideBoundary = boolean | null;
export type InsideBuildingArea = boolean | null;
export type FromId = string;
export type ToId = string;
export type DistanceMm = number;
export type Overlaps = boolean;
export type TerrainMinZMm = number | null;
export type TerrainMaxZMm = number | null;
export type Buildings1 = SiteBuildingResult[];
export type Distances = SiteDistance[];
export type FloorAreaTotalM2 = number;
export type FloorAreaMethod = string;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus21 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type BuildingRightsM21 = number | null;
export type BuildingRightsUsedPct = number | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus22 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus23 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type LoftId = string;
export type Kind9 = "loft" | "half_storey";
export type Side3 = "start" | "end" | "full";
export type Region = Point2[];
export type OpenEdges = ("-x" | "+x" | "-y" | "+y")[];
export type GroundStoreyTopZMm = number;
export type JoistTopZMm = number;
export type FloorZMm1 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus24 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type FloorBuildUpMm1 = number;
export type RoofBuildUpMm1 = number;
export type WallTopZMm = number;
export type KneeWallMm1 = number | null;
export type KneeHeightAboveFloorMm = number;
export type GrossAreaM21 = number;
export type ClearHeightMaxMm = number | null;
export type MinClearHeightMm = number;
export type Polygons = Point2[][];
export type AreaM26 = number;
export type Zones = LoftZone[];
export type UsableAreaM2 = number | null;
export type FullHeightAreaM2 = number | null;
export type RailingHeightMm1 = number | null;
export type Id23 = string;
export type LengthMm8 = number;
export type Railings = LoftRailing[];
export type Kind10 = "ladder" | "stair";
export type Polygon5 = Point2[];
export type Hole = Point2[] | null;
export type HoleAreaM2 = number;
export type RailingGapMm = number;
export type Rooms3 = RoomResult[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus25 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Notes4 = string[];
export type TerraceId1 = string;
export type Type3 = "extension" | "shed" | "gable";
export type RequestedType = "extension" | "shed" | "gable";
export type PitchDeg7 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus26 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type OverhangMm4 = number;
export type AttachedSide = ("-x" | "+x" | "-y" | "+y") | null;
export type AttachedWallIds = string[];
export type Planes1 = RoofPlane[];
export type Lines1 = RoofLine[];
export type AreaM27 = number;
export type PlanAreaM22 = number;
export type HighZMm = number;
export type EaveZMm2 = number;
export type ClearHeightMm = number | null;
export type Posts = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus27 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Notes5 = string[];
export type TerraceRoofs = TerraceRoofResult[];
export type Name5 = string;
export type HeightMm9 = number;
export type AreaM28 = number;
export type PerimeterM = number;
export type Outline3 = Point2[];
export type OutlineApproximate = boolean;
export type Piers = Point2[];
export type IncludesFloor = boolean;
export type Key1 = string;
export type Unit3 = "m2" | "jm" | "kpl";
export type Quantity3 = number;
export type Description3 = string;
export type Quantities = FoundationQuantity[];
export type Manufacturer1 = string;
export type Version1 = string;
export type Id24 = string;
export type ProductCode = string | null;
export type Name6 = string;
export type WidthMm5 = number;
export type HeightMm10 = number;
export type Value = number | null;
export type Unit4 = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus28 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Source4 = string | null;
export type Note7 = string | null;
export type RawMaterialId1 = string;
export type Species = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus29 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type Profiles = LogProfile[];
export type Id25 = string;
export type WidthMm6 = number;
export type HeightMm11 = number;
export type StandardLengthsMm = number[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus30 = "verified" | "preliminary" | "simulated" | "missing" | "user_entered";
export type RawMaterials = RawMaterialProfile[];
export type Version2 = string;
export type Digest = string;
export type Category2 = string;
export type Catalog = string | null;
export type CatalogVersion = string | null;
export type Checked = string | null;
export type ItemCount = number;
export type Catalogs = ComponentCatalogInfo[];
export type Id26 = string;
export type Manufacturer2 = string | null;
export type Model = string | null;
export type Category3 = string | null;
export type Status = string | null;
export type PriceEur = number | null;
export type PriceStatus = string | null;
export type PriceUnit = string | null;
export type Type4 = string | null;
export type WidthMm7 = number | null;
export type HeightMm12 = number | null;
export type MinW = number | null;
export type MaxW = number | null;
export type MinH = number | null;
export type MaxH = number | null;
export type FrameDepthMm1 = number | null;
export type UValue = number | null;
export type Windows = WindowProduct[];
export type Id27 = string;
export type Manufacturer3 = string | null;
export type Model1 = string | null;
export type Category4 = string | null;
export type Status1 = string | null;
export type PriceEur1 = number | null;
export type PriceStatus1 = string | null;
export type PriceUnit1 = string | null;
export type Type5 = string | null;
export type WidthMm8 = number | null;
export type HeightMm13 = number | null;
export type FrameDepthMm2 = number | null;
export type UValue1 = number | null;
export type Doors = DoorProduct[];
export type Id28 = string;
export type Manufacturer4 = string | null;
export type Model2 = string | null;
export type Category5 = string | null;
export type Status2 = string | null;
export type PriceEur2 = number | null;
export type PriceStatus2 = string | null;
export type PriceUnit2 = string | null;
export type Use = string | null;
export type WidthMm9 = number | null;
export type ThicknessMm1 = number | null;
export type Profile = string | null;
export type Wood = string | null;
export type LengthMm9 = number | null;
export type Trims1 = TrimProduct[];
export type Id29 = string;
export type Manufacturer5 = string | null;
export type Model3 = string | null;
export type Category6 = string | null;
export type Status3 = string | null;
export type PriceEur3 = number | null;
export type PriceStatus3 = string | null;
export type PriceUnit3 = string | null;
export type Type6 = string | null;
export type FlueDiameterMm = number | null;
export type OuterWMm = number | null;
export type OuterDMm = number | null;
export type OuterDiameterMm = number | null;
export type TempClass = string | null;
export type ClearanceCombustibleMm = number | null;
export type WeightKgPerM = number | null;
export type Chimneys = ChimneyProduct[];
export type Id30 = string;
export type Manufacturer6 = string | null;
export type Model4 = string | null;
export type Category7 = string | null;
export type Status4 = string | null;
export type PriceEur4 = number | null;
export type PriceStatus4 = string | null;
export type PriceUnit4 = string | null;
export type Type7 = string | null;
export type PowerKw = number | null;
export type RoomMinM3 = number | null;
export type RoomMaxM3 = number | null;
export type WidthMm10 = number | null;
export type DepthMm2 = number | null;
export type HeightMm14 = number | null;
export type StonesKg = number | null;
export type ClearanceSideMm = number | null;
export type ClearanceFrontMm = number | null;
export type ClearanceBackMm = number | null;
export type ClearanceCeilingMm = number | null;
export type FlueConnection = string | null;
export type FlueDiameterMm1 = number | null;
export type OuterDiameterMm1 = number | null;
export type MinRoomHeightMm = number | null;
export type SaunaHeaters = SaunaHeaterProduct[];
export type Id31 = string;
export type Manufacturer7 = string | null;
export type Model5 = string | null;
export type Category8 = string | null;
export type Status5 = string | null;
export type PriceEur5 = number | null;
export type PriceStatus5 = string | null;
export type PriceUnit5 = string | null;
export type Type8 = string | null;
export type Tiers = number | null;
export type TopBenchHeightMm = number | null;
export type TopBenchToCeilingMm = number | null;
export type DepthMm3 = number | null;
export type LengthMm10 = number | null;
export type StepMm = number | null;
export type TierRiseRangeMm = number[] | null;
export type StepRiseRangeMm = number[] | null;
export type Wood1 = string | null;
export type Parametric = boolean | null;
export type SaunaBenches = SaunaBenchProduct[];
export type Id32 = string;
export type Manufacturer8 = string | null;
export type Model6 = string | null;
export type Category9 = string | null;
export type Status6 = string | null;
export type PriceEur6 = number | null;
export type PriceStatus6 = string | null;
export type PriceUnit6 = string | null;
export type ColorCode2 = string | null;
export type ColorName2 = string | null;
export type Hex2 = string | null;
export type HexStatus2 = string | null;
export type Use1 = string | null;
export type CoverageM2PerL1 = number | null;
export type CoverageRangeM2PerL1 = number[] | null;
export type CoverageBasis = string | null;
export type PackSizesL = number[] | null;
export type Finishes = FinishProduct[];
export type Id33 = string;
export type Manufacturer9 = string | null;
export type Model7 = string | null;
export type Category10 = string | null;
export type Status7 = string | null;
export type PriceEur7 = number | null;
export type PriceStatus7 = string | null;
export type PriceUnit7 = string | null;
export type Type9 = string | null;
export type MinPitchDeg1 = number | null;
export type MaxPitchDeg1 = number | null;
export type WeightKgM2 = number | null;
export type CoverWidthMm = number | null;
export type Code1 = string;
export type Name7 = string | null;
export type Hex3 = string | null;
export type HexStatus3 = string | null;
export type ColorFamily1 = string | null;
export type CodeFromName = boolean;
export type Colors = RoofingColor[];
export type Roofing = RoofingProduct[];
export type LoadIssues = string[];
export type Version3 = string;
export type Digest1 = string;
export type Id34 = string;
export type Name8 = string | null;
export type Kind11 = "sawn" | "glulam";
export type Material1 = string | null;
export type WidthMm11 = number;
export type HeightMm15 = number;
export type Status8 = string | null;
export type Source13 = string | null;
export type Uses = string[];
export type Sections = StructuralSection[];
export type Id35 = string;
export type Name9 = string | null;
export type Kind12 = string | null;
export type Unit5 = string | null;
export type WastePct1 = number | null;
export type SpacingMm6 = number | null;
export type Status9 = string | null;
export type Rule = string | null;
export type Note8 = string | null;
export type Connectors = StructuralItem[];
export type Sheathing2 = StructuralItem[];
export type Underlays = StructuralItem[];
export type SpacingChoicesMm = number[];
export type Id36 = string;
export type Name10 = string | null;
export type Source14 = string | null;
export type Status10 = string | null;
export type MemberKind2 = string;
export type SectionId5 = string;
export type SpacingMm7 = number;
export type SnowLoadKnM23 = number;
export type MaxSpanMm1 = number;
export type Rows = SpanTableRow[];
export type SpanTables = SpanTable[];
export type DesignDigest = string;
export type LoadIssues1 = string[];

export interface ApiTypes {
  BuildingSpec: BuildingSpec;
  CostBreakdown: CostBreakdown;
  CuttingPlan: CuttingPlan;
  GeneratedModel: GeneratedModel;
  Library: Library;
}
/**
 * Suunnitelman tarkoitus. Tämä on se, mitä AI-työkalut muuttavat.
 */
export interface BuildingSpec {
  schema_version: SchemaVersion;
  id: Id;
  name: Name;
  manufacturer: Manufacturer;
  status: DesignStatus;
  target_wall_height_mm: TargetWallHeightMm;
  corner_type: CornerType;
  corner_overhang_mm: CornerOverhangMm;
  floors: Floors;
  roof: Roof;
  foundation: Foundation;
  terraces: Terraces;
  footprint: Footprint | null;
  finish?: Finish | null;
  columns?: Columns;
  beams?: Beams;
  site?: Site | null;
  knee_wall_mm: KneeWallMm;
  loft: Loft | null;
  locked_fields: LockedFields;
}
export interface Floor {
  id: Id1;
  level: Level;
  walls: Walls;
  openings: Openings;
  rooms: Rooms;
  fixtures?: Fixtures;
}
export interface Wall {
  id: Id2;
  start: Point2;
  end: Point2;
  kind: WallKind;
  profile_id: ProfileId;
  locked: Locked;
}
export interface Point2 {
  x: X;
  y: Y;
}
export interface Opening {
  id: Id3;
  wall_id: WallId;
  kind: OpeningKind;
  offset_mm: OffsetMm;
  width_mm: WidthMm;
  height_mm: HeightMm;
  sill_mm: SillMm;
  product_ref: ProductRef;
  trim_exterior_ref?: TrimExteriorRef;
  trim_interior_ref?: TrimInteriorRef;
  locked: Locked1;
}
export interface Room {
  id: Id4;
  name: Name1;
  function: Function;
  polygon: Polygon;
}
/**
 * Kaluste pohjassa. (x_mm, y_mm) = pohjaprojektion keskipiste. Paikallinen kehys: leveys paikallisella x:llä,
 * syvyys paikallisella y:llä; etupuoli (kiukaan luukku, lauteen askelmat) = paikallinen −y, takapuoli = +y.
 * rotation_deg kiertää vastapäivään keskipisteen ympäri (0: etupuoli etelään, 90: itään, 180: pohjoiseen,
 * 270: länteen). params: lauteen length_mm, depth_mm, tiers, top_bench_height_mm, step_rise_mm, lower_depth_mm,
 * shape (straight | l_shape | u_shape | stepped), wing_length_mm, wing_side (left | right), step_depth_mm;
 * kiukaan ceiling_height_mm; savupiipun height_mm (ks. docs/GEOMETRY_ENGINE.md "Komponentit").
 */
export interface Fixture {
  id: Id5;
  kind: FixtureKind;
  product_ref: ProductRef1;
  room_id: RoomId;
  x_mm: XMm;
  y_mm: YMm;
  rotation_deg: RotationDeg;
  params: Params;
  locked: Locked2;
}
export interface Params {
  [k: string]: number | string;
}
export interface Roof {
  type: RoofType;
  pitch_deg: PitchDeg;
  ridge_axis: RidgeAxis;
  overhang_mm: OverhangMm;
  gable_logs: GableLogs;
  shed_high_side: ShedHighSide;
  wings: Wings;
  structure?: RoofStructure | null;
  locked: Locked3;
}
/**
 * Katon siipi (vaihe 2): suorakaide seinien ULKOPINTOJEN mukaan (ilman räystäitä) ja oma harjan suunta.
 *
 * Ensimmäinen siipi (role = main) on päärunko, jonka harja kulkee koko rungon läpi. Muut siivet (role = wing)
 * liittyvät päärungon räystäänpuoleiseen sivuun ristipäätynä: harja kohtisuoraan päärungon harjaa vastaan, kattolaaksot
 * liittymäkohdassa. Tyhjä lista = katto johdetaan ulkoseinien suorakaiteesta (MVP-käytös).
 */
export interface RoofWing {
  id: Id6;
  x0: X0;
  y0: Y0;
  x1: X1;
  y1: Y1;
  ridge_axis: RidgeAxis1;
  role: Role;
}
/**
 * Kattorakenteen valinta. Puuttuva arvo (None) = kirjaston järjestelmäkohtainen LUONNOSoletus
 * (manufacturers/structural/structural.json system_defaults). EI mitoitusta: ks. STRUCTURE_SIZING_REQUIRED.
 */
export interface RoofStructure {
  system: RoofStructureSystem;
  spacing_mm: SpacingMm;
  member_section: MemberSection;
  ridge_section: RidgeSection;
  purlin_section: PurlinSection;
  sheathing: Sheathing;
  underlay: Underlay;
  snow_load_kn_m2: SnowLoadKnM2;
  snow_load_source: SnowLoadSource;
  snow_load_country: SnowLoadCountry;
  wind_terrain: WindTerrain;
}
export interface Foundation {
  type: Type;
  system: FoundationSystem | null;
  height_mm: HeightMm1;
}
export interface Terrace {
  id: Id7;
  polygon: Polygon1;
  level_mm: LevelMm;
  roof: TerraceRoof | null;
}
/**
 * Terassin katos (schema 1.6). LUONNOS: ei rakennelaskentaa (STRUCTURE_SIZING_REQUIRED).
 *
 * type: extension = päärakennuksen lappeen jatke (sama kaltevuus, vain räystässivulle), shed = oma pulpetti
 * rakennuksesta poispäin, gable = erillinen harjakatto (harja kohtisuoraan rakennuksen seinää vastaan). None-arvot =
 * luonnosoletus (rakennekirjaston system_defaults: open_side / rafters; kaltevuus extension/gable = päärakennuksen,
 * shed = TerraceRoofParams). Ks. docs/GEOMETRY_ENGINE.md "Katettu terassi".
 */
export interface TerraceRoof {
  type: Type1;
  pitch_deg: PitchDeg1;
  overhang_mm: OverhangMm1;
  eave_z_mm: EaveZMm;
  post_section: PostSection;
  beam_section: BeamSection;
  rafter_section: RafterSection;
  post_spacing_mm: PostSpacingMm;
  rafter_spacing_mm: RafterSpacingMm;
  locked: Locked4;
}
/**
 * Pohjamuoto, josta create_building muodosti ulkoseinät (vaihe 2). Informatiivinen + mittamuutosten pohja.
 *
 * Kanoninen kehys: päärunko (leveys = koko pituus u-suunnassa, syvyys main_depth_mm) ja siivet, jotka ulkonevat
 * suuntaan wing_direction. outline = ulkopintojen monikulmio vastapäivään lounaisimmasta kulmasta; outline[i] →
 * outline[i+1] on seinän wall_ids[i] ulkopinta.
 */
export interface Footprint {
  shape: FootprintShape;
  width_mm: WidthMm1;
  depth_mm: DepthMm;
  main_depth_mm: MainDepthMm;
  wing_width_mm: WingWidthMm;
  wing_position: WingPosition;
  wing_offset_mm: WingOffsetMm;
  wing_direction: WingDirection;
  outline: Outline;
  wall_ids: WallIds;
}
/**
 * Pintakäsittely ja katemateriaali (schema 1.3). Viitteet komponenttikirjastoon:
 * manufacturers/components/finishes.json (kuullotteet, värisävy per rivi) ja roofing.json (katteet, värit listana).
 */
export interface Finish {
  exterior_stain_ref: ExteriorStainRef;
  interior_stain_ref: InteriorStainRef;
  roof_material_ref: RoofMaterialRef;
  roof_color_code: RoofColorCode;
}
/**
 * Pilari (schema 1.4). (x_mm, y_mm) = poikkileikkauksen keskipiste; base_z_mm = alapään korko.
 * height_mm None = automaattinen: tuettavan palkin alapinta (Beam.support_ids), muuten kattolinja pisteessä,
 * muuten ulkoseinien yläpinta.
 */
export interface Column {
  id: Id8;
  x_mm: XMm1;
  y_mm: YMm1;
  base_z_mm: BaseZMm;
  height_mm: HeightMm2;
  section_id: SectionId;
  purpose: Purpose;
  locked: Locked5;
}
/**
 * Palkki (schema 1.4): vaakasuora, akseli pohjassa start → end. top_z_mm = yläpinnan korko
 * (None = ulkoseinien yläpinta). support_ids: tukevat pilarit / seinät (riippuvuudet).
 */
export interface Beam {
  id: Id9;
  start: Point2;
  end: Point2;
  top_z_mm: TopZMm;
  section_id: SectionId1;
  support_ids: SupportIds;
  purpose: Purpose1;
  locked: Locked6;
}
/**
 * Tontti (schema 1.5). Paikallinen koordinaatisto (mm): x itään ja y pohjoiseen, kun north_deg = 0 (D-003).
 */
export interface Site {
  boundary: Boundary;
  boundary_source: BoundarySource;
  north_deg: NorthDeg;
  latitude_deg: LatitudeDeg;
  longitude_deg: LongitudeDeg;
  building_areas: BuildingAreas;
  rules: SiteRules;
  terrain: Terrain | null;
  placement: SitePlacement;
  buildings: Buildings;
}
/**
 * Rakennusala (kaavan rakennusala käyttäjän piirtämänä) monikulmiona tontin koordinaatistossa.
 */
export interface SiteArea {
  id: Id10;
  polygon: Polygon2;
  label: SiteAreaLabel;
}
/**
 * Käyttäjän syöttämät kaavamääräykset ja rajat. EI ohjelman päättelemiä arvoja: None = ei annettu (ei tarkisteta).
 */
export interface SiteRules {
  building_rights_m2: BuildingRightsM2;
  building_rights_source: BuildingRightsSource;
  min_boundary_distance_mm: MinBoundaryDistanceMm;
  min_building_distance_mm: MinBuildingDistanceMm;
  fire_distance_mm: FireDistanceMm;
  max_floors: MaxFloors;
  max_height_mm: MaxHeightMm;
  notes: Notes;
  source: Source;
  status: DataStatus;
}
/**
 * Maasto luonnoksena: korkeuspisteet (interpoloidaan) tai tasainen kaltevuus. Ei maastomallia (OQ-SITE-002).
 */
export interface Terrain {
  points: Points;
  slope_pct: SlopePct;
  slope_direction_deg: SlopeDirectionDeg;
  source: Source1;
  status: DataStatus1;
}
export interface TerrainPoint {
  x: X2;
  y: Y2;
  z_mm: ZMm;
}
/**
 * Rakennuksen sijainti tontilla: tonttipiste = R(rotation_deg) · paikallinen piste + (x_mm, y_mm).
 * Kierto vastapäivään paikallisen origon ympäri (sama suunta kuin Fixture.rotation_deg).
 */
export interface SitePlacement {
  x_mm: XMm2;
  y_mm: YMm2;
  rotation_deg: RotationDeg1;
}
/**
 * Muu rakennus samalla tontilla massamallina (ääriviiva paikallisessa koordinaatistossa + sijainti).
 * linked_project_id: ääriviiva ja korkeus kopioitu toisesta projektista (tilannekuva lisäyshetkellä).
 */
export interface SiteBuilding {
  id: Id11;
  name: Name2;
  kind: Kind;
  outline: Outline1;
  x_mm: XMm3;
  y_mm: YMm3;
  rotation_deg: RotationDeg2;
  height_mm: HeightMm3;
  floors: Floors1;
  linked_project_id: LinkedProjectId;
}
/**
 * Parvi tai 1,5-kerroksen yläkerta (schema 1.6). Alue on päärungon (katon siipi A / ulkoseinien suorakaide)
 * sisäpintojen rajaama suorakaide: side = start/end = parvi harjan suuntaisen akselin alku-/loppupäädyssä
 * (depth_mm sisäpinnasta), full = koko sisäala. None-arvot = luonnosoletukset (LoftParams, rakennekirjasto
 * system_defaults.joists). Välipohjapalkit (vasat) tukeutuvat räystässeiniin. EI rakennelaskentaa.
 * Ks. docs/GEOMETRY_ENGINE.md "Parvi ja 1,5-kerros".
 */
export interface Loft {
  id: Id12;
  kind: Kind1;
  side: Side;
  depth_mm: DepthMm1;
  floor_z_mm: FloorZMm;
  joist_section: JoistSection;
  joist_spacing_mm: JoistSpacingMm;
  floor_build_up_mm: FloorBuildUpMm;
  roof_build_up_mm: RoofBuildUpMm;
  railing: Railing;
  railing_height_mm: RailingHeightMm;
  access: LoftAccess | null;
  rooms: Rooms1;
  locked: Locked7;
}
/**
 * Parven kulkuaukko (tikkaat / porras) suorakaiteena pohjassa: keskipiste ja mitat x- ja y-suunnassa.
 * Parven sisäpuolinen osa on välipohjan aukko (vasat katkaistaan, vaihtopalkit); parven avoimen reunan ylittävä osa
 * jättää kaiteeseen aukon. Itse tikkaita/porrasta ei mallinneta (vain varaus).
 */
export interface LoftAccess {
  kind: Kind2;
  x_mm: XMm4;
  y_mm: YMm4;
  size_x_mm: SizeXMm;
  size_y_mm: SizeYMm;
}
export interface CostBreakdown {
  currency: Currency;
  internal_lines: InternalLines;
  internal_total_eur: InternalTotalEur;
  margin_pct: MarginPct;
  vat_pct: VatPct;
  customer_total_excl_vat_eur: CustomerTotalExclVatEur;
  customer_total_incl_vat_eur: CustomerTotalInclVatEur;
  contains_example_prices: ContainsExamplePrices;
  issues: Issues;
}
export interface CostLine {
  category: Category;
  description: Description;
  quantity: Quantity;
  unit: Unit;
  unit_price_eur: UnitPriceEur;
  total_eur: TotalEur;
  is_example_price: IsExamplePrice;
}
export interface Issue {
  code: Code;
  severity: Severity;
  message: Message;
  entity_id: EntityId;
}
export interface CuttingPlan {
  params: CuttingParams;
  bars: Bars;
  purchased_volume_m3: PurchasedVolumeM3;
  nominal_volume_m3: NominalVolumeM3;
  actual_volume_m3: ActualVolumeM3;
  waste_volume_m3: WasteVolumeM3;
  reusable_offcut_volume_m3: ReusableOffcutVolumeM3;
  baseline_bars: BaselineBars;
  savings_eur: SavingsEur;
  savings_pct: SavingsPct;
  issues: Issues1;
}
export interface CuttingParams {
  kerf_mm: KerfMm;
  end_allowance_mm: EndAllowanceMm;
  min_reusable_offcut_mm: MinReusableOffcutMm;
  stock_length_mm: StockLengthMm;
}
export interface StockBar {
  id: Id13;
  raw_material_id: RawMaterialId;
  profile_id: ProfileId1;
  stock_length_mm: StockLengthMm1;
  pieces: Pieces;
  waste_mm: WasteMm;
  offcut_mm: OffcutMm;
  offcut_reusable: OffcutReusable;
}
export interface CutPiece {
  log_id: LogId;
  length_mm: LengthMm;
  offset_mm: OffsetMm1;
}
export interface GeneratedModel {
  schema_version: SchemaVersion1;
  engine_version: EngineVersion;
  spec_id: SpecId;
  spec_hash: SpecHash;
  library_version: LibraryVersion;
  walls: Walls1;
  logs: Logs;
  joints: Joints;
  issues: Issues2;
  production_blocked: ProductionBlocked;
  roof: RoofResult | null;
  rooms: Rooms2;
  terraces: Terraces1;
  fixtures?: Fixtures1;
  opening_details?: OpeningDetails;
  component_catalog?: ComponentCatalog;
  finish?: FinishResult | null;
  structure?: StructureResult | null;
  site?: SiteResult | null;
  loft: LoftResult | null;
  terrace_roofs: TerraceRoofs;
  foundation: FoundationResult | null;
}
export interface WallResult {
  wall_id: WallId1;
  length_mm: LengthMm1;
  courses: Courses;
  top_z_mm: TopZMm1;
  effective_course_height_mm: EffectiveCourseHeightMm;
  effective_course_height_status: DataStatus2;
}
export interface Log {
  id: Id14;
  number: Number;
  floor_id: FloorId;
  wall_id: WallId2;
  course: Course;
  segment: Segment;
  profile_id: ProfileId2;
  length_mm: LengthMm2;
  start_mm: StartMm;
  origin: Point3;
  direction: Point2;
  height_mm: HeightMm4;
  top_cut: TopCut;
  volume_m3: VolumeM3;
  weight_kg: WeightKg;
  machining: Machining;
  joint_ids: JointIds;
  assembly_order: AssemblyOrder;
  qr_payload: QrPayload;
  cost_eur: CostEur;
}
export interface Point3 {
  x: X3;
  y: Y3;
  z: Z;
}
export interface MachiningOperation {
  id: Id15;
  kind: MachiningKind;
  position_mm: PositionMm;
  length_mm: LengthMm3;
  params: Params1;
}
export interface Params1 {
  [k: string]: number | string;
}
export interface Joint {
  id: Id16;
  kind: JointKind;
  wall_ids: WallIds1;
  position: Point2;
}
export interface RoofResult {
  type: RoofType1;
  pitch_deg: PitchDeg2;
  overhang_mm: OverhangMm2;
  base_z_mm: BaseZMm1;
  eave_z_mm: EaveZMm1;
  ridge_z_mm: RidgeZMm;
  planes: Planes;
  lines: Lines;
  area_m2: AreaM21;
  plan_area_m2: PlanAreaM21;
  rafters: Rafters;
  gable_wall_ids: GableWallIds;
  status: DataStatus4;
}
export interface RoofPlane {
  id: Id17;
  wing_id: WingId;
  kind: Kind3;
  polygon: Polygon3;
  slope_deg: SlopeDeg;
  plan_area_m2: PlanAreaM2;
  area_m2: AreaM2;
}
export interface RoofLine {
  id: Id18;
  kind: Kind4;
  wing_id: WingId1;
  start: Point3;
  end: Point3;
  length_mm: LengthMm4;
}
/**
 * Kattotuolien/vasojen ALUSTAVA jako. Luonnosarvo: status aina simulated (ei rakennelaskentaa).
 */
export interface RafterLayout {
  wing_id: WingId2;
  kind: Kind5;
  axis: Axis;
  spacing_mm: SpacingMm1;
  count: Count;
  length_mm: LengthMm5;
  status: DataStatus3;
  note: Note;
}
export interface RoomResult {
  room_id: RoomId1;
  floor_id: FloorId1;
  name: Name3;
  function: Function1;
  area_m2: AreaM22;
  perimeter_mm: PerimeterMm;
}
export interface TerraceResult {
  terrace_id: TerraceId;
  area_m2: AreaM23;
  perimeter_mm: PerimeterMm1;
  level_mm: LevelMm1;
  bbox: Bbox;
  materials: Materials;
}
export interface TerraceMaterial {
  item: Item;
  description: Description1;
  quantity: Quantity1;
  unit: Unit1;
  status: DataStatus5;
  note: Note1;
}
export interface FixtureResult {
  fixture_id: FixtureId;
  floor_id: FloorId2;
  kind: FixtureKind;
  product_ref: ProductRef2;
  room_id: RoomId2;
  center: Point2;
  rotation_deg: RotationDeg3;
  footprint: Footprint1;
  bbox: Box3;
  height_mm: HeightMm5;
  round: Round;
  parts: Parts;
  params_used: ParamsUsed;
  roof_z_mm: RoofZMm;
  room_volume_m3: RoomVolumeM3;
  effective_room_volume_m3: EffectiveRoomVolumeM3;
  connects_to: ConnectsTo;
  status: DataStatus6;
  notes: Notes1;
}
/**
 * Akselinsuuntainen laatikko (maailman koordinaatit, mm).
 */
export interface Box3 {
  min: Point3;
  max: Point3;
}
export interface FixturePart {
  id: Id19;
  kind: Kind6;
  box: Box3;
  tier: Tier;
}
export interface ParamsUsed {
  [k: string]: number | string;
}
/**
 * Aukon tuote-, karmi- ja vuorilautageometria (vain aukoille, joilla on product_ref tai trim-viite).
 */
export interface OpeningDetailResult {
  opening_id: OpeningId;
  floor_id: FloorId3;
  wall_id: WallId3;
  kind: OpeningKind;
  product_ref: ProductRef3;
  product_category: ProductCategory;
  frame: Box3 | null;
  frame_depth_mm: FrameDepthMm;
  frame_depth_status: DataStatus7;
  trims: Trims;
}
export interface OpeningTrimResult {
  side: Side1;
  trim_ref: TrimRef;
  face_normal: Point2;
  width_mm: WidthMm2;
  thickness_mm: ThicknessMm;
  pieces: Pieces1;
  total_length_mm: TotalLengthMm;
  status: DataStatus8;
}
export interface TrimPiece {
  id: Id20;
  position: Position;
  length_mm: LengthMm6;
  box: Box3;
}
/**
 * Pintakäsittely ja kate (schema 1.3). render_colors: 3D-näkymän värit (hex tai None = ei tiedossa).
 */
export interface FinishResult {
  render_colors: RenderColors;
  surfaces: Surfaces;
  roofing: RoofingResult | null;
}
export interface RenderColors {
  [k: string]: string | null;
}
/**
 * Kuullotteen määrä yhdelle pintaryhmälle (luonnos). liters = area_m2 × coats / coverage_m2_per_l.
 */
export interface FinishSurface {
  side: Side2;
  product_ref: ProductRef4;
  product_category: ProductCategory1;
  color_code: ColorCode;
  color_name: ColorName;
  hex: Hex;
  hex_status: HexStatus;
  area_m2: AreaM24;
  gross_area_m2: GrossAreaM2;
  openings_area_m2: OpeningsAreaM2;
  coats: Coats;
  coats_status: DataStatus9;
  coverage_m2_per_l: CoverageM2PerL;
  coverage_range_m2_per_l: CoverageRangeM2PerL;
  liters: Liters;
  liters_range: LitersRange;
  packs: Packs;
  status: DataStatus10;
  notes: Notes2;
}
export interface RoofingResult {
  product_ref: ProductRef5;
  type: Type2;
  color_code: ColorCode1;
  color_name: ColorName1;
  hex: Hex1;
  hex_status: HexStatus1;
  color_family: ColorFamily;
  roof_area_m2: RoofAreaM2;
  waste_pct: WastePct;
  waste_status: DataStatus11;
  area_m2: AreaM25;
  weight_kg: WeightKg1;
  pitch_deg: PitchDeg3;
  min_pitch_deg: MinPitchDeg;
  max_pitch_deg: MaxPitchDeg;
  status: DataStatus12;
}
export interface StructureResult {
  system: RoofStructureSystem | null;
  spacing_mm: SpacingMm2;
  sheathing: Sheathing1;
  underlay: Underlay1;
  members: Members;
  trusses: Trusses;
  materials: Materials1;
  sizing: Sizing;
  snow_load_kn_m2: SnowLoadKnM22;
  snow_load_status: DataStatus16;
  snow_load_source: SnowLoadSource1;
  roof_snow_load: RoofSnowLoad | null;
  library_version: LibraryVersion1;
  status: DataStatus19;
  notes: Notes3;
  preliminary: PreliminaryDesign | null;
}
/**
 * Kantava osa 3D-piirtoon ja luetteloihin (docs/GEOMETRY_ENGINE.md "Kantavat rakenteet").
 *
 * Laatikko-osat (kaikki paitsi ristikot): start/end = poikkileikkauksen keskiöakseli, `up` = poikkileikkauksen
 * korkeuden (height_mm) suunta (yksikkövektori), leveys (width_mm) = akselin ja up-vektorin ristitulon suuntaan.
 * Ristikot (kind = truss): `outline` = yläpaarteen yläpinta (räystään pää → harja → räystään pää; pulpetissa ja
 * tasakatossa kaksi pistettä) ja `bottom_chord` = alapaarteen alapinta tukiseinien ulkopintojen välillä; start/end =
 * bottom_chord. Ristikoiden width/height ovat None (valmistaja mitoittaa); piirtopaksuus `render_*`.
 */
export interface StructuralMember {
  id: Id21;
  kind: Kind7;
  source: Source2;
  wing_id: WingId3;
  section_id: SectionId2;
  material: Material;
  width_mm: WidthMm3;
  height_mm: HeightMm6;
  render_width_mm: RenderWidthMm;
  render_height_mm: RenderHeightMm;
  start: Point3;
  end: Point3;
  up: Point3;
  length_mm: LengthMm7;
  volume_m3: VolumeM31;
  outline: Outline2;
  bottom_chord: BottomChord;
  span_mm: SpanMm;
  pitch_deg: PitchDeg4;
  depends_on: DependsOn;
  status: DataStatus13;
}
/**
 * Ristikkovalmistajan tilausluonnokseen: EI mitoitusta (valmistaja mitoittaa).
 */
export interface TrussScheduleRow {
  wing_id: WingId4;
  truss_type: TrussType;
  count: Count1;
  span_mm: SpanMm1;
  pitch_deg: PitchDeg5;
  spacing_mm: SpacingMm3;
  actual_spacing_mm: ActualSpacingMm;
  overhang_mm: OverhangMm3;
  top_chord_length_mm: TopChordLengthMm;
  status: DataStatus14;
  note: Note2;
  type_name_fi: TypeNameFi;
  height_mm: HeightMm7;
  two_part: TwoPart;
  min_thickness_mm: MinThicknessMm;
  min_chord_height_mm: MinChordHeightMm;
  min_web_height_mm: MinWebHeightMm;
  ground_snow_load_kn_m2: GroundSnowLoadKnM2;
  roof_snow_load_kn_m2: RoofSnowLoadKnM2;
}
/**
 * Määrärivi materiaaliluetteloon ja hankintaan. ref = poikkileikkaus-, kiinnike-, laudoitus- tai ristikkotyyppi.
 */
export interface StructureMaterial {
  key: Key;
  group: Group;
  category: Category1;
  ref: Ref;
  description: Description2;
  quantity: Quantity2;
  unit: Unit2;
  count: Count2;
  volume_m3: VolumeM32;
  pieces: Pieces2;
  span_mm: SpanMm2;
  status: DataStatus15;
  note: Note3;
}
/**
 * Alustava sääntöpohjainen tarkistus. allowed_span_mm vain julkisesta nimetystä taulukosta; muuten None ja
 * result = not_checked (vaatii rakennesuunnittelijan mitoituksen). EI rakennelaskentaa eikä hyväksyntää.
 */
export interface SizingCheck {
  target: Target;
  member_kind: MemberKind;
  section_id: SectionId3;
  span_mm: SpanMm3;
  spacing_mm: SpacingMm4;
  snow_load_kn_m2: SnowLoadKnM21;
  allowed_span_mm: AllowedSpanMm;
  table_id: TableId;
  result: Result;
  note: Note4;
}
/**
 * Katon lumikuorma s = μ1 · Ce · Ct · s_k (SFS-EN 1991-1-3 §5.3.2, taulukko 5.2). ALUSTAVA tieto
 * ristikkovalmistajalle ja rakennesuunnittelijalle: ei mitoitus, ei kinostumaa eikä epäsymmetrisiä
 * kuormitustapauksia.
 */
export interface RoofSnowLoad {
  ground_kn_m2: GroundKnM2;
  ground_status: DataStatus17;
  ground_source: GroundSource;
  country: Country;
  pitch_deg: PitchDeg6;
  mu1: Mu1;
  ce: Ce;
  ct: Ct;
  roof_kn_m2: RoofKnM2;
  status: DataStatus18;
  method: Method;
  source: Source3;
}
/**
 * Alustava mitoitus suunnittelun ja hinnoittelun tueksi. EI rakennesuunnittelijan mitoitus eikä hyväksyntä.
 */
export interface PreliminaryDesign {
  version: Version;
  loads: PreliminaryLoads;
  checks: Checks;
  openings: Openings1;
  assumptions: Assumptions;
  open_items: OpenItems;
  sources: Sources;
  status: DataStatus20;
}
export interface PreliminaryLoads {
  snow_ground_kn_m2: SnowGroundKnM2;
  snow_roof_kn_m2: SnowRoofKnM2;
  snow_canopy_kn_m2: SnowCanopyKnM2;
  wind_terrain: WindTerrain1;
  wind_basic_ms: WindBasicMs;
  wind_peak_kn_m2: WindPeakKnM2;
  wind_height_mm: WindHeightMm;
  dead_roof_kn_m2: DeadRoofKnM2;
  dead_canopy_kn_m2: DeadCanopyKnM2;
  dead_floor_kn_m2: DeadFloorKnM2;
  imposed_floor_kn_m2: ImposedFloorKnM2;
}
/**
 * Yhden kantavan osan ALUSTAVA mitoitus (sizing.py). Käyttöasteet: 1,0 = koko kapasiteetti käytössä.
 */
export interface PreliminaryCheck {
  target: Target1;
  member_kind: MemberKind1;
  section_id: SectionId4;
  span_mm: SpanMm4;
  spacing_mm: SpacingMm5;
  load_width_mm: LoadWidthMm;
  load_uls_kn_m: LoadUlsKnM;
  force_uls_kn: ForceUlsKn;
  utilization: Utilization;
  governing: Governing;
  ok: Ok;
  recommended_section_id: RecommendedSectionId;
  recommended_spacing_mm: RecommendedSpacingMm;
  max_span_mm: MaxSpanMm;
  note: Note5;
}
export interface PreliminaryOpening {
  opening_id: OpeningId1;
  wall_id: WallId4;
  width_mm: WidthMm4;
  lintel_section_id: LintelSectionId;
  utilization: Utilization1;
  note: Note6;
  max_width_mm: MaxWidthMm;
}
/**
 * Tontin luonnosanalyysi (schema 1.5). EI määräystenmukaisuustarkastus: tarkistukset koskevat vain käyttäjän
 * syöttämiä rajoja; ks. disclaimer ja docs/GEOMETRY_ENGINE.md "Tontti".
 */
export interface SiteResult {
  disclaimer: Disclaimer;
  north_deg: NorthDeg1;
  boundary_area_m2: BoundaryAreaM2;
  boundary_perimeter_mm: BoundaryPerimeterMm;
  boundary_valid: BoundaryValid;
  buildings: Buildings1;
  distances: Distances;
  floor_area_total_m2: FloorAreaTotalM2;
  floor_area_method: FloorAreaMethod;
  floor_area_status: DataStatus21;
  building_rights_m2: BuildingRightsM21;
  building_rights_used_pct: BuildingRightsUsedPct;
  rules_status: DataStatus22;
  terrain_status: DataStatus2 | null;
  status: DataStatus23;
}
export interface SiteBuildingResult {
  id: Id22;
  name: Name4;
  is_main: IsMain;
  kind: Kind8;
  polygon: Polygon4;
  footprint_area_m2: FootprintAreaM2;
  floors: Floors2;
  floor_area_m2: FloorAreaM2;
  height_mm: HeightMm8;
  inside_boundary: InsideBoundary;
  inside_building_area: InsideBuildingArea;
  boundary_distance: SiteDistance | null;
  terrain_min_z_mm: TerrainMinZMm;
  terrain_max_z_mm: TerrainMaxZMm;
}
/**
 * Lyhin etäisyys kahden kohteen välillä (tontin koordinaatisto). a/b = lähimmät pisteet mittaviivaa varten.
 */
export interface SiteDistance {
  from_id: FromId;
  to_id: ToId;
  distance_mm: DistanceMm;
  a: Point2;
  b: Point2;
  overlaps: Overlaps;
}
/**
 * Parven / yläkerran luonnostulos. Kaikki korot z = 0:sta (alimman hirsikerran alapinta). status simulated.
 */
export interface LoftResult {
  loft_id: LoftId;
  kind: Kind9;
  side: Side3;
  region: Region;
  open_edges: OpenEdges;
  ground_storey_top_z_mm: GroundStoreyTopZMm;
  joist_top_z_mm: JoistTopZMm;
  floor_z_mm: FloorZMm1;
  floor_z_status: DataStatus24;
  floor_build_up_mm: FloorBuildUpMm1;
  roof_build_up_mm: RoofBuildUpMm1;
  wall_top_z_mm: WallTopZMm;
  knee_wall_mm: KneeWallMm1;
  knee_height_above_floor_mm: KneeHeightAboveFloorMm;
  gross_area_m2: GrossAreaM21;
  clear_height_max_mm: ClearHeightMaxMm;
  zones: Zones;
  usable_area_m2: UsableAreaM2;
  full_height_area_m2: FullHeightAreaM2;
  railing_height_mm: RailingHeightMm1;
  railings: Railings;
  access: LoftAccessResult | null;
  rooms: Rooms3;
  status: DataStatus25;
  notes: Notes4;
}
/**
 * Parven alue, jossa vapaa korkeus (lattiapinnasta kattorakenteen alapintaan) ≥ min_clear_height_mm.
 */
export interface LoftZone {
  min_clear_height_mm: MinClearHeightMm;
  polygons: Polygons;
  area_m2: AreaM26;
}
export interface LoftRailing {
  id: Id23;
  start: Point2;
  end: Point2;
  length_mm: LengthMm8;
}
export interface LoftAccessResult {
  kind: Kind10;
  polygon: Polygon5;
  hole: Hole;
  hole_area_m2: HoleAreaM2;
  railing_gap_mm: RailingGapMm;
}
export interface TerraceRoofResult {
  terrace_id: TerraceId1;
  type: Type3;
  requested_type: RequestedType;
  pitch_deg: PitchDeg7;
  pitch_status: DataStatus26;
  overhang_mm: OverhangMm4;
  attached_side: AttachedSide;
  attached_wall_ids: AttachedWallIds;
  planes: Planes1;
  lines: Lines1;
  area_m2: AreaM27;
  plan_area_m2: PlanAreaM22;
  high_z_mm: HighZMm;
  eave_z_mm: EaveZMm2;
  clear_height_mm: ClearHeightMm;
  posts: Posts;
  status: DataStatus27;
  notes: Notes5;
}
/**
 * Perustuksen luonnosmäärät hinta-arviota ja kuvaa varten. EI mitoitusta (FOUNDATION_SIZING_REQUIRED).
 */
export interface FoundationResult {
  system: FoundationSystem;
  name: Name5;
  height_mm: HeightMm9;
  area_m2: AreaM28;
  perimeter_m: PerimeterM;
  outline: Outline3;
  outline_approximate: OutlineApproximate;
  piers: Piers;
  includes_floor: IncludesFloor;
  quantities: Quantities;
}
export interface FoundationQuantity {
  key: Key1;
  unit: Unit3;
  quantity: Quantity3;
  description: Description3;
}
export interface Library {
  manufacturer: Manufacturer1;
  version: Version1;
  profiles: Profiles;
  raw_materials: RawMaterials;
  components?: ComponentLibrary | null;
  structural: StructuralLibrary | null;
}
export interface LogProfile {
  id: Id24;
  product_code: ProductCode;
  name: Name6;
  width_mm: WidthMm5;
  height_mm: HeightMm10;
  effective_course_height: SourcedValue;
  raw_material_id: RawMaterialId1;
  species: Species;
  density_kg_m3: SourcedValue1;
  status: DataStatus29;
}
export interface SourcedValue {
  value: Value;
  unit: Unit4;
  status: DataStatus28;
  source: Source4;
  note: Note7;
}
export interface SourcedValue1 {
  value: Value;
  unit: Unit4;
  status: DataStatus28;
  source: Source4;
  note: Note7;
}
export interface RawMaterialProfile {
  id: Id25;
  width_mm: WidthMm6;
  height_mm: HeightMm11;
  standard_lengths_mm: StandardLengthsMm;
  status: DataStatus30;
}
/**
 * Komponenttikirjasto. `version` = luettujen tiedostojen versiot; `digest` = sisällön sha256 (spec_hash).
 */
export interface ComponentLibrary {
  version: Version2;
  digest: Digest;
  catalogs: Catalogs;
  windows: Windows;
  doors: Doors;
  trims: Trims1;
  chimneys: Chimneys;
  sauna_heaters: SaunaHeaters;
  sauna_benches: SaunaBenches;
  finishes: Finishes;
  roofing: Roofing;
  load_issues: LoadIssues;
}
export interface ComponentCatalogInfo {
  category: Category2;
  catalog: Catalog;
  catalog_version: CatalogVersion;
  checked: Checked;
  item_count: ItemCount;
}
export interface WindowProduct {
  id: Id26;
  manufacturer: Manufacturer2;
  model: Model;
  category: Category3;
  source: unknown;
  status: Status;
  price_eur: PriceEur;
  price_status: PriceStatus;
  price_unit: PriceUnit;
  type: Type4;
  width_mm: WidthMm7;
  height_mm: HeightMm12;
  size_range: SizeRange | null;
  frame_depth_mm: FrameDepthMm1;
  u_value: UValue;
  glazing: unknown;
  suitable_for: unknown;
}
export interface SizeRange {
  min_w: MinW;
  max_w: MaxW;
  min_h: MinH;
  max_h: MaxH;
}
export interface DoorProduct {
  id: Id27;
  manufacturer: Manufacturer3;
  model: Model1;
  category: Category4;
  source: unknown;
  status: Status1;
  price_eur: PriceEur1;
  price_status: PriceStatus1;
  price_unit: PriceUnit1;
  type: Type5;
  width_mm: WidthMm8;
  height_mm: HeightMm13;
  size_range: SizeRange | null;
  frame_depth_mm: FrameDepthMm2;
  u_value: UValue1;
}
export interface TrimProduct {
  id: Id28;
  manufacturer: Manufacturer4;
  model: Model2;
  category: Category5;
  source: unknown;
  status: Status2;
  price_eur: PriceEur2;
  price_status: PriceStatus2;
  price_unit: PriceUnit2;
  use: Use;
  width_mm: WidthMm9;
  thickness_mm: ThicknessMm1;
  profile: Profile;
  wood: Wood;
  length_mm: LengthMm9;
}
export interface ChimneyProduct {
  id: Id29;
  manufacturer: Manufacturer5;
  model: Model3;
  category: Category6;
  source: unknown;
  status: Status3;
  price_eur: PriceEur3;
  price_status: PriceStatus3;
  price_unit: PriceUnit3;
  type: Type6;
  flue_diameter_mm: FlueDiameterMm;
  outer_w_mm: OuterWMm;
  outer_d_mm: OuterDMm;
  outer_diameter_mm: OuterDiameterMm;
  temp_class: TempClass;
  clearance_combustible_mm: ClearanceCombustibleMm;
  weight_kg_per_m: WeightKgPerM;
}
export interface SaunaHeaterProduct {
  id: Id30;
  manufacturer: Manufacturer6;
  model: Model4;
  category: Category7;
  source: unknown;
  status: Status4;
  price_eur: PriceEur4;
  price_status: PriceStatus4;
  price_unit: PriceUnit4;
  type: Type7;
  power_kw: PowerKw;
  room_min_m3: RoomMinM3;
  room_max_m3: RoomMaxM3;
  width_mm: WidthMm10;
  depth_mm: DepthMm2;
  height_mm: HeightMm14;
  stones_kg: StonesKg;
  clearance_side_mm: ClearanceSideMm;
  clearance_front_mm: ClearanceFrontMm;
  clearance_back_mm: ClearanceBackMm;
  clearance_ceiling_mm: ClearanceCeilingMm;
  flue_connection: FlueConnection;
  flue_diameter_mm: FlueDiameterMm1;
  outer_diameter_mm: OuterDiameterMm1;
  min_room_height_mm: MinRoomHeightMm;
}
export interface SaunaBenchProduct {
  id: Id31;
  manufacturer: Manufacturer7;
  model: Model5;
  category: Category8;
  source: unknown;
  status: Status5;
  price_eur: PriceEur5;
  price_status: PriceStatus5;
  price_unit: PriceUnit5;
  type: Type8;
  tiers: Tiers;
  top_bench_height_mm: TopBenchHeightMm;
  top_bench_to_ceiling_mm: TopBenchToCeilingMm;
  depth_mm: DepthMm3;
  length_mm: LengthMm10;
  step_mm: StepMm;
  tier_rise_range_mm: TierRiseRangeMm;
  step_rise_range_mm: StepRiseRangeMm;
  wood: Wood1;
  parametric: Parametric;
}
/**
 * Pintakäsittelytuote yhdellä värisävyllä (finishes.json; category wall_stain | interior_stain).
 */
export interface FinishProduct {
  id: Id32;
  manufacturer: Manufacturer8;
  model: Model6;
  category: Category9;
  source: unknown;
  status: Status6;
  price_eur: PriceEur6;
  price_status: PriceStatus6;
  price_unit: PriceUnit6;
  color_code: ColorCode2;
  color_name: ColorName2;
  hex: Hex2;
  hex_status: HexStatus2;
  use: Use1;
  coverage_m2_per_l: CoverageM2PerL1;
  coverage_range_m2_per_l: CoverageRangeM2PerL1;
  coverage_basis: CoverageBasis;
  pack_sizes_l: PackSizesL;
}
/**
 * Katemateriaali (roofing.json). type: felt | metal | tile | shingle | other.
 */
export interface RoofingProduct {
  id: Id33;
  manufacturer: Manufacturer9;
  model: Model7;
  category: Category10;
  source: unknown;
  status: Status7;
  price_eur: PriceEur7;
  price_status: PriceStatus7;
  price_unit: PriceUnit7;
  type: Type9;
  min_pitch_deg: MinPitchDeg1;
  max_pitch_deg: MaxPitchDeg1;
  weight_kg_m2: WeightKgM2;
  cover_width_mm: CoverWidthMm;
  colors: Colors;
}
export interface RoofingColor {
  code: Code1;
  name: Name7;
  hex: Hex3;
  hex_status: HexStatus3;
  color_family: ColorFamily1;
  code_from_name: CodeFromName;
}
export interface StructuralLibrary {
  version: Version3;
  digest: Digest1;
  sections: Sections;
  connectors: Connectors;
  sheathing: Sheathing2;
  underlays: Underlays;
  system_defaults: SystemDefaults;
  spacing_choices_mm: SpacingChoicesMm;
  span_tables: SpanTables;
  truss_rules: TrussRules;
  snow_rules: SnowRules;
  design: Design;
  design_digest: DesignDigest;
  load_issues: LoadIssues1;
}
export interface StructuralSection {
  id: Id34;
  name: Name8;
  kind: Kind11;
  material: Material1;
  width_mm: WidthMm11;
  height_mm: HeightMm15;
  status: Status8;
  source: Source13;
  uses: Uses;
}
/**
 * Liitosdetalji, aluslaudoitus tai aluskate (määräsääntö luonnos).
 */
export interface StructuralItem {
  id: Id35;
  name: Name9;
  kind: Kind12;
  unit: Unit5;
  waste_pct: WastePct1;
  spacing_mm: SpacingMm6;
  status: Status9;
  rule: Rule;
  note: Note8;
}
export interface SystemDefaults {
  [k: string]: {
    [k: string]: unknown;
  };
}
export interface SpanTable {
  id: Id36;
  name: Name10;
  source: Source14;
  status: Status10;
  member_kind: MemberKind2;
  rows: Rows;
}
export interface SpanTableRow {
  section_id: SectionId5;
  spacing_mm: SpacingMm7;
  snow_load_kn_m2: SnowLoadKnM23;
  max_span_mm: MaxSpanMm1;
}
export interface TrussRules {
  [k: string]: unknown;
}
export interface SnowRules {
  [k: string]: unknown;
}
export interface Design {
  [k: string]: unknown;
}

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
export type Locked1 = boolean;
export type Openings = Opening[];
export type Id4 = string;
export type Name1 = string;
export type Function = string | null;
export type Polygon = Point2[];
export type Rooms = Room[];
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
export type Id5 = string;
export type X0 = number;
export type Y0 = number;
export type X1 = number;
export type Y1 = number;
export type RidgeAxis1 = "x" | "y";
export type Role = "main" | "wing";
export type Wings = RoofWing[];
export type Locked2 = boolean;
export type Type = "plinth" | "slab" | "strip";
export type Id6 = string;
export type Polygon1 = Point2[];
export type LevelMm = number;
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
/**
 * Rakennustason lukitut ominaisuudet JSON-polkuina
 */
export type LockedFields = string[];
export type Currency = "EUR";
export type Category = string;
export type Description = string;
export type Quantity = number;
export type Unit = "m3" | "jm" | "m2" | "kpl" | "h" | "km" | "tyosto" | "erä";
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
export type KerfMm = number;
export type EndAllowanceMm = number;
export type MinReusableOffcutMm = number;
export type StockLengthMm = number | null;
export type Id7 = string;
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
export type Code = string;
export type Severity = "info" | "warning" | "error" | "blocks_production";
export type Message = string;
export type EntityId = string | null;
export type Issues = Issue[];
export type SchemaVersion1 = string;
export type EngineVersion = string;
export type SpecId = string;
export type SpecHash = string;
export type LibraryVersion = string;
export type WallId1 = string;
export type LengthMm1 = number;
export type Courses = number;
export type TopZMm = number;
export type EffectiveCourseHeightMm = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus = "verified" | "preliminary" | "simulated" | "missing";
export type Walls1 = WallResult[];
export type Id8 = string;
export type Number = number;
export type FloorId = string;
export type WallId2 = string;
export type Course = number;
export type Segment = number;
export type ProfileId2 = string;
export type LengthMm2 = number;
export type StartMm = number;
export type X2 = number;
export type Y2 = number;
export type Z = number;
export type HeightMm1 = number;
export type TopCut = {
  [k: string]: number;
} | null;
export type VolumeM3 = number;
export type WeightKg = number | null;
export type Id9 = string;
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
export type Id10 = string;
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
export type Issues1 = Issue[];
export type ProductionBlocked = boolean;
export type RoofType1 = "gable" | "shed" | "flat";
export type PitchDeg1 = number;
export type OverhangMm1 = number;
export type BaseZMm = number;
export type EaveZMm = number;
export type RidgeZMm = number;
export type Id11 = string;
export type WingId = string | null;
export type Kind = "slope" | "flat";
export type Polygon2 = Point3[];
export type SlopeDeg = number;
export type PlanAreaM2 = number;
export type AreaM2 = number;
export type Planes = RoofPlane[];
export type Id12 = string;
export type Kind1 = "ridge" | "valley" | "eave" | "verge";
export type WingId1 = string | null;
export type LengthMm4 = number;
export type Lines = RoofLine[];
export type AreaM21 = number;
export type PlanAreaM21 = number;
export type WingId2 = string;
export type Kind2 = "rafter_pair" | "rafter" | "joist";
export type Axis = "x" | "y";
export type SpacingMm = number;
export type Count = number;
export type LengthMm5 = number;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus1 = "verified" | "preliminary" | "simulated" | "missing";
export type Note = string;
export type Rafters = RafterLayout[];
export type GableWallIds = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus2 = "verified" | "preliminary" | "simulated" | "missing";
export type RoomId = string;
export type FloorId1 = string;
export type Name2 = string;
export type Function1 = string | null;
export type AreaM22 = number;
export type PerimeterMm = number;
export type Rooms1 = RoomResult[];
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
export type DataStatus3 = "verified" | "preliminary" | "simulated" | "missing";
export type Note1 = string;
export type Materials = TerraceMaterial[];
export type Terraces1 = TerraceResult[];
export type Manufacturer1 = string;
export type Version = string;
export type Id13 = string;
export type ProductCode = string | null;
export type Name3 = string;
export type WidthMm2 = number;
export type HeightMm2 = number;
export type Value = number | null;
export type Unit2 = string | null;
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus4 = "verified" | "preliminary" | "simulated" | "missing";
export type Source = string | null;
export type Note2 = string | null;
export type RawMaterialId1 = string;
export type Species = string[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus5 = "verified" | "preliminary" | "simulated" | "missing";
export type Profiles = LogProfile[];
export type Id14 = string;
export type WidthMm3 = number;
export type HeightMm3 = number;
export type StandardLengthsMm = number[];
/**
 * Teknisen tiedon vahvistusstatus (CLAUDE.md §2, §13).
 */
export type DataStatus6 = "verified" | "preliminary" | "simulated" | "missing";
export type RawMaterials = RawMaterialProfile[];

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
  locked_fields: LockedFields;
}
export interface Floor {
  id: Id1;
  level: Level;
  walls: Walls;
  openings: Openings;
  rooms: Rooms;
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
  locked: Locked1;
}
export interface Room {
  id: Id4;
  name: Name1;
  function: Function;
  polygon: Polygon;
}
export interface Roof {
  type: RoofType;
  pitch_deg: PitchDeg;
  ridge_axis: RidgeAxis;
  overhang_mm: OverhangMm;
  gable_logs: GableLogs;
  shed_high_side: ShedHighSide;
  wings: Wings;
  locked: Locked2;
}
/**
 * Katon siipi (vaihe 2): suorakaide seinien ULKOPINTOJEN mukaan (ilman räystäitä) ja oma harjan suunta.
 *
 * Ensimmäinen siipi (role = main) on päärunko, jonka harja kulkee koko rungon läpi. Muut siivet (role = wing)
 * liittyvät päärungon räystäänpuoleiseen sivuun ristipäätynä: harja kohtisuoraan päärungon harjaa vastaan, kattolaaksot
 * liittymäkohdassa. Tyhjä lista = katto johdetaan ulkoseinien suorakaiteesta (MVP-käytös).
 */
export interface RoofWing {
  id: Id5;
  x0: X0;
  y0: Y0;
  x1: X1;
  y1: Y1;
  ridge_axis: RidgeAxis1;
  role: Role;
}
export interface Foundation {
  type: Type;
}
export interface Terrace {
  id: Id6;
  polygon: Polygon1;
  level_mm: LevelMm;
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
export interface CostBreakdown {
  currency: Currency;
  internal_lines: InternalLines;
  internal_total_eur: InternalTotalEur;
  margin_pct: MarginPct;
  vat_pct: VatPct;
  customer_total_excl_vat_eur: CustomerTotalExclVatEur;
  customer_total_incl_vat_eur: CustomerTotalInclVatEur;
  contains_example_prices: ContainsExamplePrices;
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
  issues: Issues;
}
export interface CuttingParams {
  kerf_mm: KerfMm;
  end_allowance_mm: EndAllowanceMm;
  min_reusable_offcut_mm: MinReusableOffcutMm;
  stock_length_mm: StockLengthMm;
}
export interface StockBar {
  id: Id7;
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
export interface Issue {
  code: Code;
  severity: Severity;
  message: Message;
  entity_id: EntityId;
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
  issues: Issues1;
  production_blocked: ProductionBlocked;
  roof: RoofResult | null;
  rooms: Rooms1;
  terraces: Terraces1;
}
export interface WallResult {
  wall_id: WallId1;
  length_mm: LengthMm1;
  courses: Courses;
  top_z_mm: TopZMm;
  effective_course_height_mm: EffectiveCourseHeightMm;
  effective_course_height_status: DataStatus;
}
export interface Log {
  id: Id8;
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
  height_mm: HeightMm1;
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
  x: X2;
  y: Y2;
  z: Z;
}
export interface MachiningOperation {
  id: Id9;
  kind: MachiningKind;
  position_mm: PositionMm;
  length_mm: LengthMm3;
  params: Params;
}
export interface Params {
  [k: string]: number | string;
}
export interface Joint {
  id: Id10;
  kind: JointKind;
  wall_ids: WallIds1;
  position: Point2;
}
export interface RoofResult {
  type: RoofType1;
  pitch_deg: PitchDeg1;
  overhang_mm: OverhangMm1;
  base_z_mm: BaseZMm;
  eave_z_mm: EaveZMm;
  ridge_z_mm: RidgeZMm;
  planes: Planes;
  lines: Lines;
  area_m2: AreaM21;
  plan_area_m2: PlanAreaM21;
  rafters: Rafters;
  gable_wall_ids: GableWallIds;
  status: DataStatus2;
}
export interface RoofPlane {
  id: Id11;
  wing_id: WingId;
  kind: Kind;
  polygon: Polygon2;
  slope_deg: SlopeDeg;
  plan_area_m2: PlanAreaM2;
  area_m2: AreaM2;
}
export interface RoofLine {
  id: Id12;
  kind: Kind1;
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
  kind: Kind2;
  axis: Axis;
  spacing_mm: SpacingMm;
  count: Count;
  length_mm: LengthMm5;
  status: DataStatus1;
  note: Note;
}
export interface RoomResult {
  room_id: RoomId;
  floor_id: FloorId1;
  name: Name2;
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
  status: DataStatus3;
  note: Note1;
}
export interface Library {
  manufacturer: Manufacturer1;
  version: Version;
  profiles: Profiles;
  raw_materials: RawMaterials;
}
export interface LogProfile {
  id: Id13;
  product_code: ProductCode;
  name: Name3;
  width_mm: WidthMm2;
  height_mm: HeightMm2;
  effective_course_height: SourcedValue;
  raw_material_id: RawMaterialId1;
  species: Species;
  density_kg_m3: SourcedValue1;
  status: DataStatus5;
}
export interface SourcedValue {
  value: Value;
  unit: Unit2;
  status: DataStatus4;
  source: Source;
  note: Note2;
}
export interface SourcedValue1 {
  value: Value;
  unit: Unit2;
  status: DataStatus4;
  source: Source;
  note: Note2;
}
export interface RawMaterialProfile {
  id: Id14;
  width_mm: WidthMm3;
  height_mm: HeightMm3;
  standard_lengths_mm: StandardLengthsMm;
  status: DataStatus6;
}

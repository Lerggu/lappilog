/** Työkalukutsujen argumenttien rakentajat. Argumenttien nimet noudattavat docs/API.md:tä ja GET /api/tools -skeemoja. */
import { t } from "@/i18n";
import type { CornerType, ToolName } from "@/types";

export interface ToolCall { tool: ToolName; args: Record<string, unknown> }

export const moveOpening = (opening_id: string, offset_mm: number): ToolCall =>
  ({ tool: "move_opening", args: { opening_id, offset_mm } });

export const updateOpening = (opening_id: string, patch: { width_mm?: number; height_mm?: number; sill_mm?: number; offset_mm?: number }): ToolCall =>
  ({ tool: "update_opening", args: { opening_id, ...patch } });

export const removeOpening = (opening_id: string): ToolCall => ({ tool: "remove_opening", args: { opening_id } });

export const setLogProfile = (wall_id: string, profile_id: string): ToolCall =>
  ({ tool: "set_log_profile", args: { wall_id, profile_id } });

export const setRoofPitch = (pitch_deg: number): ToolCall => ({ tool: "set_roof_pitch", args: { pitch_deg } });

export const updateDimensions = (patch: { width_mm?: number; depth_mm?: number; target_wall_height_mm?: number }): ToolCall =>
  ({ tool: "update_building_dimensions", args: patch });

export const addOpening = (kind: "window" | "door", wall_id: string, offset_mm: number): ToolCall =>
  ({ tool: kind === "door" ? "add_door" : "add_window", args: { wall_id, offset_mm } });

export const setLock = (target: "wall" | "opening" | "roof", id: string | undefined, locked: boolean): ToolCall =>
  ({ tool: "set_lock", args: id ? { target, id, locked } : { target, locked } });

export const setCornerType = (corner_type: CornerType, corner_overhang_mm?: number): ToolCall =>
  ({ tool: "set_corner_type", args: corner_overhang_mm === undefined ? { corner_type } : { corner_type, corner_overhang_mm } });

export const addInteriorWall = (start: { x: number; y: number }, end: { x: number; y: number }, profile_id?: string): ToolCall =>
  ({ tool: "add_interior_wall", args: profile_id ? { start, end, profile_id } : { start, end } });

export const removeWallMessage = (id: string, exterior: boolean): string =>
  t("tools.remove_wall", { id }) + (exterior ? ` ${t("tools.remove_wall_ext")}` : "");

export const removeWall = (wall_id: string, remove_openings = true, allow_exterior = false): ToolCall =>
  ({ tool: "remove_wall", args: allow_exterior ? { wall_id, remove_openings, allow_exterior: true } : { wall_id, remove_openings } });

export const setRoofOverhang = (overhang_mm: number): ToolCall => ({ tool: "set_roof_overhang", args: { overhang_mm } });

export const setRoofType = (type: "gable" | "shed" | "flat", extra: { ridge_axis?: "x" | "y"; overhang_mm?: number; shed_high_side?: "min" | "max" } = {}): ToolCall =>
  ({ tool: "set_roof_type", args: { type, ...extra } });

export const updateTerrace = (terrace_id: string, patch: { level_mm?: number; x_mm?: number; y_mm?: number; width_mm?: number; depth_mm?: number }): ToolCall =>
  ({ tool: "update_terrace", args: { terrace_id, ...patch } });

export const removeTerrace = (terrace_id: string): ToolCall => ({ tool: "remove_terrace", args: { terrace_id } });

export interface NewBuildingForm {
  shape: "rectangle" | "L" | "T" | "U";
  width_mm: number; depth_mm: number;
  main_depth_mm?: number; wing_width_mm?: number;
  wing_position?: "left" | "right"; wing_offset_mm?: number;
  wing_direction: "north" | "south" | "east" | "west";
  target_wall_height_mm: number; roof_pitch_deg: number; corner_type: CornerType; exterior_profile_id?: string;
}

/** create_building-argumentit lomakkeesta: parametrit lähetetään vain muodolle, jota ne koskevat (muuten API hylkää ne). */
export function createBuildingArgs(f: NewBuildingForm): Record<string, unknown> {
  const a: Record<string, unknown> = {
    width_mm: f.width_mm, depth_mm: f.depth_mm, target_wall_height_mm: f.target_wall_height_mm,
    roof_pitch_deg: f.roof_pitch_deg, corner_type: f.corner_type,
  };
  if (f.exterior_profile_id) a.exterior_profile_id = f.exterior_profile_id;
  if (f.shape !== "rectangle") {
    a.shape = f.shape;
    a.main_depth_mm = f.main_depth_mm;
    a.wing_width_mm = f.wing_width_mm;
    a.wing_direction = f.wing_direction;
    if (f.shape === "L" && f.wing_position) a.wing_position = f.wing_position;
    if (f.shape === "T" && f.wing_offset_mm !== undefined && Number.isFinite(f.wing_offset_mm)) a.wing_offset_mm = f.wing_offset_mm;
  }
  return a;
}

/** Lomakkeen perustarkistus ennen API-kutsua (palvelin tarkistaa lopullisesti ja virheet näytetään bannerissa). */
export function validateNewBuilding(f: NewBuildingForm): string | null {
  if (f.width_mm < 2000 || f.width_mm > 30000) return t("tools.v_width");
  if (f.depth_mm < 2000 || f.depth_mm > 30000) return t("tools.v_depth");
  if (f.shape !== "rectangle") {
    if (!f.main_depth_mm || !f.wing_width_mm) return t("tools.v_main");
    if (f.main_depth_mm < 1500 || f.wing_width_mm < 1500) return t("tools.v_min");
    const along = f.wing_direction === "north" || f.wing_direction === "south" ? f.depth_mm : f.width_mm;
    if (f.main_depth_mm >= along) return t("tools.v_along");
  }
  if (f.roof_pitch_deg <= 0 || f.roof_pitch_deg >= 60) return t("tools.v_pitch");
  return null;
}

// ---- Komponentit, kalusteet, pintakäsittely (schema 1.2–1.3, docs/API.md) ----
export const setOpeningProduct = (opening_id: string, product_ref: string | null, resize = false): ToolCall =>
  ({ tool: "set_opening_product", args: resize ? { opening_id, product_ref, resize: true } : { opening_id, product_ref } });

/** Puuttuva avain = ei muutosta; null poistaa. */
export const setOpeningTrim = (opening_id: string, trims: { exterior_ref?: string | null; interior_ref?: string | null }): ToolCall =>
  ({ tool: "set_opening_trim", args: { opening_id, ...trims } });

export type FixtureKind = "chimney" | "sauna_heater" | "sauna_bench";

export const addFixture = (a: { kind: FixtureKind; x_mm: number; y_mm: number; product_ref?: string | null; room_id?: string | null; rotation_deg?: number; params?: Record<string, number> }): ToolCall => {
  const args: Record<string, unknown> = { kind: a.kind, x_mm: Math.round(a.x_mm), y_mm: Math.round(a.y_mm) };
  if (a.product_ref) args.product_ref = a.product_ref;
  if (a.room_id) args.room_id = a.room_id;
  if (a.rotation_deg) args.rotation_deg = a.rotation_deg;
  if (a.params && Object.keys(a.params).length) args.params = a.params;
  return { tool: "add_fixture", args };
};
export const updateFixture = (fixture_id: string, patch: { product_ref?: string; x_mm?: number; y_mm?: number; rotation_deg?: number; params?: Record<string, number | null> }): ToolCall =>
  ({ tool: "update_fixture", args: { fixture_id, ...patch } });
export type BenchShape = "straight" | "l_shape" | "u_shape" | "stepped";
export const BENCH_SHAPE_IDS: BenchShape[] = ["straight", "l_shape", "u_shape", "stepped"];
/** Saunan lauteet muotoon (docs/GEOMETRY_ENGINE.md "Saunan lauteet"). Puuttuva tiers/wall = moottorin oletus. */
export const setSaunaBench = (room_id: string, shape: BenchShape, opts: { tiers?: number | null; wall?: "n" | "e" | "s" | "w" | null; wing_side?: "left" | "right" | null } = {}): ToolCall => {
  const args: Record<string, unknown> = { room_id, shape };
  if (opts.tiers != null) args.tiers = opts.tiers;
  if (opts.wall) args.wall = opts.wall;
  if (opts.wing_side) args.wing_side = opts.wing_side;
  return { tool: "set_sauna_bench", args };
};
/** Lisää ikkunan ulkoseinän vapaaseen kohtaan (place_window). */
export const placeWindow = (wall_id: string, opts: { bench_window?: boolean; width_mm?: number; height_mm?: number; product_ref?: string | null } = {}): ToolCall => {
  const args: Record<string, unknown> = { wall_id };
  if (opts.bench_window) args.bench_window = true;
  if (opts.width_mm) args.width_mm = opts.width_mm;
  if (opts.height_mm) args.height_mm = opts.height_mm;
  if (opts.product_ref) args.product_ref = opts.product_ref;
  return { tool: "place_window", args };
};
/** Lauteen osan väri 2D:ssä: tasot vuorotellen tason numeron mukaan (T{k}, T{k}L, T{k}R), askelma omalla värillään. */
export const benchPartFill = (partId: string, kind: string): string => {
  if (kind === "bench_step") return "#b07d43";
  const m = /-T(\d+)[LR]?$/.exec(partId);
  return m && Number(m[1]) % 2 === 0 ? "#e6bf88" : "#c99655";
};
export const removeFixture = (fixture_id: string): ToolCall => ({ tool: "remove_fixture", args: { fixture_id } });
/** Kierto 90° vastapäivään (0 → 90 → 180 → 270 → 0). */
export const rotate90 = (deg: number): number => (((Math.round(deg / 90) * 90 + 90) % 360) + 360) % 360;
/** Sijainti 10 mm:n ruudukkoon (raahaus). */
export const snap10 = (v: number): number => Math.round(v / 10) * 10;

export const setWallFinish = (f: { exterior_stain_ref?: string | null; interior_stain_ref?: string | null }): ToolCall =>
  ({ tool: "set_wall_finish", args: { ...f } });
export const setRoofMaterial = (roof_material_ref: string | null, color_code?: string): ToolCall =>
  ({ tool: "set_roof_material", args: color_code ? { roof_material_ref, color_code } : { roof_material_ref } });

// ---- Kantavat rakenteet (schema 1.4; docs/API.md). Lumikuorma vain käyttäjän valitsemana (AI ei syötä).
export type RoofSystem = "trusses" | "rafters" | "purlins" | "none";
export interface RoofStructurePatch {
  spacing_mm?: number | null; member_section?: string | null; ridge_section?: string | null; purlin_section?: string | null;
  sheathing?: "boards" | "battens" | "none"; underlay?: "membrane" | "none";
  /** Vain käyttäjän valinta kansallisesta arvojoukosta (FI: YM:n asetus 6/16 -kartta); AI ei syötä. */
  snow_load_kn_m2?: number | null; snow_load_source?: string | null; snow_load_country?: string | null;
}
export const setRoofStructure = (system: RoofSystem, patch: RoofStructurePatch = {}): ToolCall =>
  ({ tool: "set_roof_structure", args: { system, ...patch } });

export type MemberPurpose = "terrace_canopy" | "open_space" | "ridge_support" | "other";
export const addColumn = (x_mm: number, y_mm: number, section_id: string, extra: { height_mm?: number | null; base_z_mm?: number; purpose?: MemberPurpose | null } = {}): ToolCall =>
  ({ tool: "add_column", args: { x_mm, y_mm, section_id, ...extra } });
export const addBeam = (start: { x: number; y: number }, end: { x: number; y: number }, section_id: string, extra: { top_z_mm?: number | null; support_ids?: string[]; purpose?: MemberPurpose | null } = {}): ToolCall =>
  ({ tool: "add_beam", args: { start, end, section_id, ...extra } });
export const updateStructuralMember = (member_id: string, patch: Record<string, unknown>): ToolCall =>
  ({ tool: "update_structural_member", args: { member_id, ...patch } });
export const removeStructuralMember = (member_id: string): ToolCall => ({ tool: "remove_structural_member", args: { member_id } });
// ---- Parvi, polviseinä ja terassikatos (engine ops.py set_loft / remove_loft / set_knee_wall / set_terrace_roof;
// docs/GEOMETRY_ENGINE.md "Parvi ja 1,5-kerros", "Katettu terassi"). Puuttuvat kentät = palvelimen oletukset.
export type LoftKind = "loft" | "half_storey";
export type LoftSide = "start" | "end" | "full";
export type LoftAccessKind = "ladder" | "stair" | "none";
export interface LoftPatch {
  kind?: LoftKind; side?: LoftSide; depth_mm?: number | null; floor_z_mm?: number | null;
  railing?: boolean; railing_height_mm?: number | null; access_kind?: LoftAccessKind;
  joist_section?: string | null; joist_spacing_mm?: number | null;
}
export const setLoft = (patch: LoftPatch = {}): ToolCall => {
  const args: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(patch)) if (v !== undefined && v !== null) args[k] = v;
  return { tool: "set_loft", args };
};
export const removeLoft = (): ToolCall => ({ tool: "remove_loft", args: {} });
export const setKneeWall = (knee_wall_mm: number | null): ToolCall =>
  ({ tool: "set_knee_wall", args: { knee_wall_mm: knee_wall_mm && knee_wall_mm > 0 ? knee_wall_mm : null } });
export type TerraceRoofKind = "extension" | "shed" | "gable" | "none";
export const setTerraceRoof = (terrace_id: string, type: TerraceRoofKind, extra: { pitch_deg?: number | null; overhang_mm?: number | null } = {}): ToolCall => {
  const args: Record<string, unknown> = { terrace_id, type };
  if (type !== "none" && type !== "extension" && extra.pitch_deg != null) args.pitch_deg = extra.pitch_deg;
  if (type !== "none" && extra.overhang_mm != null) args.overhang_mm = extra.overhang_mm;
  return { tool: "set_terrace_roof", args };
};
/** Pilarin/palkin lukitus: set_lock ei tunne kohdetta member, joten lukitaan polku (columns[C1] / beams[B1]; engine ops.py _t_set_lock target=field). */
export const memberLockPath = (member_id: string): string => `${member_id.startsWith("B") ? "beams" : "columns"}[${member_id}]`;
export const setMemberLock = (member_id: string, locked: boolean): ToolCall =>
  ({ tool: "set_lock", args: { target: "field", path: memberLockPath(member_id), locked } });

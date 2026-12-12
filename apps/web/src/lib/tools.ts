/** Työkalukutsujen argumenttien rakentajat. Argumenttien nimet noudattavat docs/API.md:tä ja GET /api/tools -skeemoja. */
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
  `Seinä ${id} ja sen aukot poistetaan. Muutos on kumottavissa (Kumoa).` +
  (exterior ? " Ulkoseinän poisto muuttaa rakennuksen muodon vapaaksi ja voi poistaa katon." : "");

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
  if (f.width_mm < 2000 || f.width_mm > 30000) return "Kokonaisleveyden on oltava 2 000–30 000 mm.";
  if (f.depth_mm < 2000 || f.depth_mm > 30000) return "Kokonaissyvyyden on oltava 2 000–30 000 mm.";
  if (f.shape !== "rectangle") {
    if (!f.main_depth_mm || !f.wing_width_mm) return "Anna päärungon syvyys ja siiven leveys.";
    if (f.main_depth_mm < 1500 || f.wing_width_mm < 1500) return "Päärungon syvyyden ja siiven leveyden on oltava vähintään 1 500 mm.";
    const along = f.wing_direction === "north" || f.wing_direction === "south" ? f.depth_mm : f.width_mm;
    if (f.main_depth_mm >= along) return "Päärungon syvyyden on oltava pienempi kuin kokonaismitta siipien suunnassa (siipi ulkonee erotuksen verran).";
  }
  if (f.roof_pitch_deg <= 0 || f.roof_pitch_deg >= 60) return "Kattokaltevuuden on oltava välillä 0–60°.";
  return null;
}

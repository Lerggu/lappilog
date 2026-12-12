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

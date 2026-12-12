export * from "./generated";
import type { BuildingSpec, CostBreakdown, CuttingPlan, GeneratedModel, Issue } from "./generated";

export type Role = "owner" | "designer" | "viewer";

/** Projektin perustiedot (API:n `Project`). */
export interface Project {
  id: string;
  name: string;
  manufacturer?: string;
  status?: string | null;
  current_version?: number;
  customer_id?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
}

export interface ProjectDetail {
  project: Project;
  spec: BuildingSpec;
  version: number;
  role: Role;
  can_undo: boolean;
  can_redo: boolean;
}

export interface MaterialBalance {
  purchased_m3?: number; pieces_raw_m3?: number; kerf_and_allowances_m3?: number; reusable_offcuts_m3?: number;
  non_reusable_offcuts_m3?: number; balance_residual_m3?: number; nominal_m3?: number; planing_loss_m3?: number;
  [k: string]: unknown;
}

export interface Materials {
  cutting_plan: CuttingPlan;
  costs: CostBreakdown | null;
  material_balance?: MaterialBalance | null;
  pricing?: { version?: string; is_example?: boolean; warning?: string | null } | null;
  cost_error?: string | null;
  spec_hash?: string;
  version?: number;
}

export interface VersionEntry {
  version: number;
  event_id?: string;
  summary?: string | null;
  tool?: string | null;
  kind?: string | null;
  source?: string | null;
  undone?: boolean;
  status?: string | null;
  created_at?: string | null;
  current?: boolean;
}

export interface ToolResult {
  event_id: string;
  version: number;
  spec: BuildingSpec;
  model: GeneratedModel;
  issues: Issue[];
  summary?: string;
  changed_paths?: string[];
  can_undo: boolean;
  can_redo: boolean;
  result?: unknown;
}

export interface ChatToolCall {
  name: string;
  args: Record<string, unknown>;
  ok: boolean;
  result_summary?: string | null;
}

export interface PendingApproval {
  name: string;
  args: Record<string, unknown>;
  reason?: string;
}

export interface ChatResponse {
  reply: string;
  tool_calls: ChatToolCall[];
  mode: "claude" | "simulator";
  pending_approvals: PendingApproval[];
  spec: BuildingSpec;
  model: GeneratedModel;
  version: number;
  issues: Issue[];
  can_undo?: boolean;
  can_redo?: boolean;
}

export type ToolName =
  | "create_building" | "update_building_dimensions" | "create_room" | "update_room" | "add_wall" | "update_wall"
  | "set_log_profile" | "add_window" | "add_door" | "move_opening" | "update_opening" | "remove_opening"
  | "set_roof_type" | "set_roof_pitch" | "add_terrace" | "set_corner_type" | "set_lock" | "regenerate_geometry"
  | "generate_logs" | "calculate_materials" | "optimize_raw_material" | "calculate_costs" | "generate_quotation"
  | "generate_drawings" | "validate_design" | "create_purchase_order_draft" | "generate_production_plan"
  | "export_manufacturing_data";

export type ViewTab = "3d" | "plan" | "elevations" | "diagrams" | "exploded";

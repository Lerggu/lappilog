export * from "./generated";
import type { BuildingSpec, CostBreakdown, CuttingPlan, GeneratedModel, Issue } from "./generated";

/** Projektin perustiedot (API:n `project`-objekti; kentät kevyesti tyypitetty, koska sopimus ei määrää kaikkea). */
export interface Project {
  id: string;
  name: string;
  status?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
  [k: string]: unknown;
}

export interface ProjectDetail {
  project: Project;
  spec: BuildingSpec;
  version: number | string;
}

export interface Materials {
  cutting_plan: CuttingPlan;
  costs: CostBreakdown;
}

export interface VersionEntry {
  version?: number | string;
  event_id?: string;
  summary?: string | null;
  tool?: string | null;
  created_at?: string | null;
  [k: string]: unknown;
}

export interface ToolResult {
  event_id: string;
  spec: BuildingSpec;
  model: GeneratedModel;
  issues: Issue[];
}

export interface ChatToolCall {
  name: string;
  args: Record<string, unknown>;
  result_summary?: string;
}

export interface ChatResponse {
  reply: string;
  tool_calls: ChatToolCall[];
  spec: BuildingSpec;
  model: GeneratedModel;
}

export type ToolName =
  | "create_building" | "update_building_dimensions" | "create_room" | "update_room" | "add_wall" | "update_wall"
  | "set_log_profile" | "add_window" | "add_door" | "move_opening" | "update_opening" | "remove_opening"
  | "set_roof_type" | "set_roof_pitch" | "add_terrace" | "regenerate_geometry" | "generate_logs"
  | "calculate_materials" | "optimize_raw_material" | "calculate_costs" | "generate_quotation"
  | "generate_drawings" | "validate_design" | "create_purchase_order_draft" | "generate_production_plan"
  | "export_manufacturing_data";

export type ViewTab = "3d" | "plan" | "elevations" | "diagrams" | "exploded";

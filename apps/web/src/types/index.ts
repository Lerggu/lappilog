export * from "./generated";
export type { ComponentItem, ComponentPage, ComponentQuery, TemplateInfo, TemplateParam, TemplatesResponse } from "@/lib/components";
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

/** Viewer / asiakasorganisaatio: vain asiakashinta (docs/API.md P1). Sisäiset kentät puuttuvat. */
export interface CustomerCosts {
  vat_pct: CostBreakdown["vat_pct"];
  customer_total_excl_vat_eur: CostBreakdown["customer_total_excl_vat_eur"];
  customer_total_incl_vat_eur: CostBreakdown["customer_total_incl_vat_eur"];
  contains_example_prices: boolean;
}
export type MaterialCosts = CostBreakdown | CustomerCosts;

export interface Page<T> { items: T[]; total: number | null }

export interface Materials {
  cutting_plan: CuttingPlan;
  costs: MaterialCosts | null;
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
  | "export_manufacturing_data" | "add_interior_wall" | "remove_wall" | "set_roof_overhang" | "update_terrace"
  | "remove_terrace" | "set_opening_product" | "set_opening_trim" | "add_fixture" | "update_fixture" | "remove_fixture"
  | "set_wall_finish" | "set_roof_material" | "create_from_template" | "list_components" | "list_templates"
  | "set_roof_structure" | "add_column" | "add_beam" | "update_structural_member" | "remove_structural_member"
  | "set_site_boundary" | "set_north" | "set_building_area" | "set_site_rules" | "set_terrain" | "place_building"
  | "add_site_building" | "update_site_building" | "remove_site_building" | "set_sauna_bench" | "place_window"
  | "set_loft" | "remove_loft" | "set_knee_wall" | "set_terrace_roof" | "set_foundation";

export type ViewTab = "3d" | "plan" | "site" | "scene" | "elevations" | "section" | "diagrams" | "exploded" | "quotations" | "share";

// ---- Tarjoukset (vaihe 2, docs/API.md "Tarjoukset (vaihe 2)"). Raha kokonaislukusentteinä, prosentit/määrät merkkijonoja.
export type QuotationStatus = "draft" | "reviewed" | "sent" | "accepted" | "rejected" | "expired" | "stale" | "superseded";
export type QuotationVariant = "customer" | "internal";
export type QuotationAction = "review" | "send" | "accept" | "reject";

export interface DeliveryScope { code: string; label: string; description?: string | null; includes?: string[]; excludes?: string[] }

export interface QuotationLine {
  id: string; category: string; category_label: string; description: string;
  quantity: string | number; unit: string; net_cents: number; vat_pct: string | number; is_example_price: boolean;
  // vain sisäinen versio
  source?: "engine" | "manual"; unit_cost_eur?: string | number | null; cost_cents?: number; margin_pct?: string | number | null; margin_overridden?: boolean;
}

export interface QuotationTotals {
  net_cents: number; vat_cents: number; gross_cents: number;
  vat_breakdown?: { vat_pct: string | number; net_cents: number; vat_cents: number; gross_cents: number }[];
  cost_cents?: number; margin_cents?: number;
}

export interface QuotationData {
  customer_name?: string | null; notes?: string | null; terms?: string | null; delivery_scope?: DeliveryScope | null;
  valid_until?: string | null; vat_pct: string | number; currency: string;
  lines: QuotationLine[];
  category_totals: { category: string; label: string; net_cents: number }[];
  totals: QuotationTotals;
  project_version?: number; design_status?: string; production_blocked?: boolean;
  contains_example_prices: boolean; example_price_notice?: string | null; disclaimer?: string | null; disclaimers?: string[];
  // vain sisäinen
  general_margin_pct?: string | number | null; internal_notes?: string | null; warnings?: string[];
  /** Kentät, joiden tekstin AI on kirjoittanut (customer_name, notes, terms); vain sisäinen näkymä. */
  ai_authored_fields?: string[];
}

export interface Quotation {
  id: string; project_id: string; number: string | number; version: number; revision: number; supersedes_id: string | null;
  status: QuotationStatus; status_label: string; variant: QuotationVariant;
  valid_until: string | null; spec_hash: string;
  total_excl_vat_eur: number | string | null; total_incl_vat_eur: number | string | null;
  contains_example_prices: boolean; example_price_notice: string | null;
  created_at: string | null; updated_at: string | null; sent_at: string | null; decided_at: string | null;
  decision_note?: string | null;
  data: QuotationData;
}

export interface ManualLineInput {
  category: string; description: string; quantity: number | string; unit: string; unit_cost_eur: number | string;
  margin_pct?: number | string | null; vat_pct?: number | string | null; is_example_price?: boolean;
}

export interface QuotationCreateBody {
  customer_name?: string; notes?: string; internal_notes?: string; valid_days?: number; terms?: string;
  delivery_scope?: DeliveryScope; vat_pct?: number | string; margin_pct?: number | string;
  manual_lines?: ManualLineInput[]; supersedes_id?: string;
  /** Vastaanottaja (projektin aktiivinen jako); usean jaon projektilla pakollinen viimeistään lähetyksessä. */
  customer_org_id?: string;
}
export interface QuotationPatchBody extends Omit<QuotationCreateBody, "valid_days" | "supersedes_id"> {
  valid_days?: number; line_margins?: Record<string, number | string | null>;
}

export * from "./sales";
export * from "./production";

/** Vaiheen 4 tyypit (docs/API.md "Vaihe 4", docs/PRODUCTION.md). */
export type JobStatus = "draft" | "released" | "in_progress" | "on_hold" | "completed" | "cancelled";
export type StepKind = "cutting" | "planing" | "machining" | "quality" | "packing" | "loading";
export type StepStatus = "pending" | "in_progress" | "done" | "skipped";

export interface ReleaseReason { code: string; message?: string; details?: Record<string, unknown> | null }
export interface ReleaseCheck { ready: boolean; reasons: ReleaseReason[] }
export interface Step {
  id: string; kind: StepKind; label: string; seq: number; status: StepStatus; status_label: string;
  machine_profile_id: string | null; machine_name: string | null; queue_position: number | null;
  estimated_minutes: number | null; estimate_basis: "simulated" | string; progress: { done: number; total: number };
  started_at: string | null; finished_at: string | null; skip_reason: string | null;
}
export interface ProductionJob {
  id: string; number: string; status: JobStatus; status_label: string; order_id: string; order_number: string | null; project_id: string;
  version: number; spec_hash: string; stale: boolean; note: string | null; planned_start: string | null; species: "pine" | "spruce" | "any" | null;
  released_at: string | null; hold_reason: string | null; cancel_reason: string | null; completed_at: string | null;
  created_at: string; updated_at: string | null; current_step?: string | null;
  steps?: Step[]; labels_total?: number; stock?: { cutting_plan_saved: boolean; issued_at: string | null; offcuts_returned_at: string | null };
  packing_plan_saved?: boolean; open_deviations?: number; release_check?: ReleaseCheck;
}
export interface JobEvent {
  id: string; kind: "job" | "step" | "scan" | "stock" | "quality" | "logistics"; action: string; from_status: string | null; to_status: string | null;
  step: string | null; note: string | null; data: Record<string, unknown> | null; user_id: string | null; created_at: string;
}

export type MachineKind = "saw" | "planer" | "joinery_cnc" | "packing" | "other";
export interface MachineProfile {
  id: string; name: string; kind: MachineKind; max_length_mm: number | null; max_width_mm: number | null; max_height_mm: number | null;
  supported_operations: string[]; status: "unverified" | "verified"; verification_source: string | null; verified_at: string | null;
  active: boolean; adapter: null | string; created_at: string; updated_at: string | null;
}
export interface QueueItem {
  machine: { id: string; name: string; kind: string; status: string }; position: number; job_id: string; job_number: string; job_status: string;
  step: StepKind; step_label: string; step_status: string; estimated_minutes: number | null; estimate_basis: string;
}
export interface Queues { items: QueueItem[]; estimated_minutes_by_machine: Record<string, number>; estimate_basis: string; note?: string }

export interface DesignApproval {
  id: string; project_id: string; version: number; spec_hash: string; kind: "structural" | "manufacturing"; approver_name: string;
  qualification: string | null; note: string | null; approved_at: string; invalidated_at: string | null; invalidated_reason: string | null; valid: boolean;
}
export type CheckStatus = "ok" | "failed" | "unverified" | "manual";
export interface ValidationCheck { code: string; status: CheckStatus; message: string; details?: unknown }
export interface ProductionValidation {
  id: string; project_id: string; version: number; spec_hash: string; machine_profile_id: string | null; status: "passed" | "incomplete" | "failed";
  checks: ValidationCheck[]; manual_checks: string[]; created_at: string; approved_at: string | null; manual_confirmed: boolean;
  invalidated_at: string | null; valid: boolean; approved: boolean;
}

export interface InventoryItem {
  id: string; kind: "raw" | "profile"; raw_material_id: string | null; profile_id: string | null; species: "pine" | "spruce" | null; length_mm: number;
  quantity_on_hand: number; quantity_reserved: number; quantity_available: number; location: string | null; batch: string | null;
  source: "purchase" | "offcut" | "adjustment"; created_at: string; updated_at: string | null; duplicate?: boolean;
}
export interface StockMovement {
  id: string; item_id: string; kind: "receipt" | "reserve" | "unreserve" | "issue" | "scrap" | "return_offcut"; kind_label: string; quantity: number;
  job_id: string | null; reason: string | null; on_hand_after: number; reserved_after: number; created_at: string;
}
export interface PlanPiece { log_id: string; length_mm: number; offset_mm: number }
export interface PlanBar { id: string; inventory_item_id?: string; raw_material_id?: string; profile_id?: string | null; stock_length_mm: number; pieces: PlanPiece[]; waste_mm?: number; offcut_mm?: number; offcut_reusable?: boolean }
export interface JobCuttingPlan {
  use_inventory: boolean; params: Record<string, unknown>; inventory_bars: PlanBar[]; new_bars: PlanBar[];
  summary: {
    logs: number; new_bars: number; inventory_bars_used: number; pieces_from_inventory: number; inventory_used: Record<string, number>;
    to_purchase: { raw_material_id: string; length_mm: number; quantity: number; volume_m3: number }[];
    purchased_volume_m3?: number; nominal_volume_m3?: number; reusable_offcuts: { source: string; bar_id: string; kind?: "raw" | "profile"; raw_material_id: string | null; profile_id?: string | null; length_mm: number }[];
    inventory_truncated?: boolean; inventory_max_pieces?: number | null;
  };
  issues: unknown[]; spec_hash: string; draft: boolean; stamp: string;
}
export interface JobStock {
  reservations: { item_id: string; quantity: number; status: "reserved" | "issued" | "released" }[]; plan: JobCuttingPlan | null;
  issued_at: string | null; offcuts_returned_at: string | null;
}

export interface Label {
  id: string; log_id: string; number: string | number; floor_id: string; wall_id: string; course: number; assembly_order: number;
  profile_id: string; length_mm: number; token: string; qr_url: string;
}
export interface ScanResult {
  duplicate: boolean; label: Omit<Label, "token" | "qr_url"> & { [k: string]: unknown }; step: StepKind; step_status: StepStatus;
  progress: { done: number; total: number }; job: { id: string; number: string; status: JobStatus };
}

export interface ChecklistItem { code: string; label: string; type: "measure" | "check"; tolerance_field?: string }
export interface Checklist { step: StepKind; label: string; items: ChecklistItem[] }
export type InspectionStatus = "passed" | "failed" | "tolerance_missing" | "incomplete";
export interface InspectionItem {
  code: string; label: string; type: "measure" | "check"; result: "pass" | "fail" | "tolerance_missing" | "not_measured";
  expected_mm: number | null; measured_mm: number | null; tolerance_mm: number | null; deviation_mm: number | null; message: string | null;
}
export interface Inspection {
  id: string; step: StepKind; log_number: string | number | null; status: InspectionStatus; items: InspectionItem[]; tolerance_missing: boolean;
  deviation: unknown | null; created_at?: string; note?: string | null;
}
export interface InspectionItemInput { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean; note?: string }
export type DeviationStatus = "open" | "rework" | "rejected" | "resolved";
export interface Deviation {
  id: string; job_id: string; step: StepKind; log_number: string | number | null; inspection_id: string | null; description: string;
  severity: "minor" | "major" | "critical"; status: DeviationStatus; status_label: string; disposition_note: string | null; resolution_note: string | null;
  created_at: string; updated_at: string | null;
}

export interface Bundle {
  number: number; floor_id: string; log_ids: string[]; log_numbers: (string | number)[]; assembly_from: number; assembly_to: number;
  max_length_mm: number; volume_m3: number; weight_kg: number | null; over_limit?: boolean;
}
export interface PackingPlan {
  bundles: Bundle[]; logs_total: number; volume_m3: number; weight_kg: number | null; draft: boolean; notes: string[]; params: Record<string, unknown>;
  stamp: string; weight_note?: string | null;
}
export interface Load {
  id: string; load_no: number; bundle_numbers: number[]; logs_count: number; max_length_mm: number; volume_m3: number; weight_kg: number | null;
  over_limit: boolean; shipment_id: string | null;
}
export interface LoadPlan {
  loads: Load[]; limits: Record<string, number | null> | null; limits_source: "request" | "mixed" | "default_example" | null; draft: boolean; stamp: string | null; notes: string[];
}
export interface Assembly {
  stamp: string; job_number: string; version: number;
  sequence: { floor_id: string; courses: { course: number; walls: { wall_id: string; logs: { number: string | number; log_id: string; assembly_order: number; length_mm: number; segment?: unknown }[] }[] }[] }[];
}

export type ClaimStatus = "open" | "in_progress" | "resolved" | "rejected";
export interface ClaimEvent { id: string; from_status: string | null; to_status: string; note: string | null; created_at: string }
export interface Claim {
  id: string; number: string; order_id: string; order_number: string | null; shipment_id: string | null; log_number: string | number | null;
  description: string; status: ClaimStatus; status_label: string; resolution: string | null; created_at: string; updated_at: string | null;
  resolved_at: string | null; events?: ClaimEvent[]; internal_notes?: string | null; customer_org_id?: string | null; filed_via?: "staff" | "customer";
}

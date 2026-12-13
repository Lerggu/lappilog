/** Vaiheen 4 API-kutsut (docs/API.md "Vaihe 4"). Mitään ei lähetetä ulkoisiin järjestelmiin. */
import { request, API_URL } from "./api";
import { list, qs, enc, type Paged } from "./sales";
import type {
  Assembly, Checklist, Claim, JobCuttingPlan, DesignApproval, Deviation, DeviationStatus, InspectionItemInput, Inspection, InventoryItem, JobEvent,
  JobStock, Label, LoadPlan, MachineProfile, PackingPlan, ProductionJob, ProductionValidation, Queues, ScanResult, StepKind, StockMovement, Load,
} from "@/types";

const PR = "/api/production";

// koneet ja jonot
export const listMachines = (active?: boolean) => request<MachineProfile[]>("GET", `${PR}/machines${qs({ active: active === undefined ? undefined : String(active) })}`);
export const createMachine = (b: { name: string; kind: string; max_length_mm?: number; max_width_mm?: number; max_height_mm?: number; supported_operations?: string[] }) =>
  request<MachineProfile>("POST", `${PR}/machines`, b);
export const patchMachine = (id: string, b: Record<string, unknown>) => request<MachineProfile>("PATCH", `${PR}/machines/${enc(id)}`, b);
export const getQueues = (machineId?: string) => request<Queues>("GET", `${PR}/queues${qs({ machine_id: machineId })}`);
export const assignStep = (jobId: string, kind: StepKind, machine_profile_id: string | null) =>
  request<ProductionJob>("POST", `${PR}/jobs/${enc(jobId)}/steps/${kind}/assign`, { machine_profile_id });

// hyväksynnät ja validointi
export const listApprovals = (pid: string) => request<DesignApproval[]>("GET", `${PR}/projects/${enc(pid)}/approvals`);
export const createApproval = (pid: string, b: { kind: "structural" | "manufacturing"; approver_name: string; qualification?: string; note?: string }) =>
  request<DesignApproval>("POST", `${PR}/projects/${enc(pid)}/approvals`, b);
export const revokeApproval = (id: string, reason?: string) => request<DesignApproval>("POST", `${PR}/approvals/${enc(id)}/revoke`, reason ? { reason } : {});
export const listValidations = (pid: string) => request<ProductionValidation[]>("GET", `${PR}/projects/${enc(pid)}/validations`);
export const runValidation = (pid: string, machine_profile_id?: string) =>
  request<ProductionValidation>("POST", `${PR}/projects/${enc(pid)}/validations`, machine_profile_id ? { machine_profile_id } : {});
export const approveValidation = (id: string, confirm_manual_checks: boolean) =>
  request<ProductionValidation>("POST", `${PR}/validations/${enc(id)}/approve`, { confirm_manual_checks });

// työt
export const createJob = (b: { order_id: string; note?: string; planned_start?: string; species?: "pine" | "spruce" | "any" }) => request<ProductionJob>("POST", `${PR}/jobs`, b);
export const listJobs = (status: string | undefined, offset: number) => list<ProductionJob>(`${PR}/jobs`, { status }, offset);
export const getJob = (id: string) => request<ProductionJob>("GET", `${PR}/jobs/${enc(id)}`);
export interface JobActionExtra { species?: "pine" | "spruce" | "any"; acknowledge_missing_tolerances?: boolean }
export const jobAction = (id: string, action: "release" | "hold" | "cancel" | "complete", note?: string, extra?: JobActionExtra) =>
  request<ProductionJob>("POST", `${PR}/jobs/${enc(id)}/${action}`, { ...(note ? { note } : {}), ...(extra?.species && action === "release" ? { species: extra.species } : {}), ...(extra?.acknowledge_missing_tolerances && action === "complete" ? { acknowledge_missing_tolerances: true } : {}) });
export const listJobEvents = (id: string, offset = 0) => list<JobEvent>(`${PR}/jobs/${enc(id)}/events`, {}, offset);
export const manufacturingFiles = (id: string, format: "btlx" | "dxf" | "step" | "ifc" | "cnc") => request<unknown>("POST", `${PR}/jobs/${enc(id)}/manufacturing-files`, { format });
export const stepAction = (id: string, kind: StepKind, action: "start" | "finish" | "skip", note?: string) =>
  request<ProductionJob>("POST", `${PR}/jobs/${enc(id)}/steps/${kind}/${action}`, note ? { note } : {});

// tarrat ja skannaus
export const listLabels = (id: string, offset = 0, limit = 500) => list<Label>(`${PR}/jobs/${enc(id)}/labels`, {}, offset, limit);
export const labelsPdfUrl = (id: string, layout: "a4" | "roll", offset = 0, limit = 2000) => `${API_URL}${PR}/jobs/${enc(id)}/labels.pdf?layout=${layout}&offset=${offset}&limit=${limit}`;
export const scan = (code: string, step: StepKind, note?: string) => request<ScanResult>("POST", `${PR}/scan`, { code, step, ...(note ? { note } : {}) });

// varasto
export interface ItemFilter { raw_material_id?: string; profile_id?: string; species?: string; location?: string; min_length_mm?: number; available_only?: boolean }
export const listInventory = (f: ItemFilter, offset: number) => list<InventoryItem>(`${PR}/inventory/items`, { ...f, available_only: f.available_only ? "true" : undefined }, offset);
export interface ReceiveBody { kind: "raw" | "profile"; raw_material_id?: string; profile_id?: string; species?: "pine" | "spruce"; length_mm: number; quantity: number; location?: string; batch?: string; note?: string; idempotency_key?: string }
export const receiveStock = (b: ReceiveBody) => request<InventoryItem>("POST", `${PR}/inventory/receive`, b);
export const scrapStock = (id: string, quantity: number, reason: string) => request<InventoryItem>("POST", `${PR}/inventory/items/${enc(id)}/scrap`, { quantity, reason });
export const listMovements = (f: { item_id?: string; job_id?: string }, offset: number) => list<StockMovement>(`${PR}/inventory/movements`, f, offset);
export const getCuttingPlan = (id: string, useInventory: boolean) => request<JobCuttingPlan>("GET", `${PR}/jobs/${enc(id)}/cutting-plan${qs({ use_inventory: String(useInventory) })}`);
export const getJobStock = (id: string) => request<JobStock>("GET", `${PR}/jobs/${enc(id)}/stock`);
export const stockAction = (id: string, action: "reserve" | "release-reservation" | "issue" | "return-offcuts") => request<unknown>("POST", `${PR}/jobs/${enc(id)}/stock/${action}`, {});

// laatu
export const getChecklists = () => request<Checklist[]>("GET", `${PR}/checklists`);
export const createInspection = (id: string, b: { step: StepKind; log_number?: string; items: InspectionItemInput[]; note?: string }) => request<Inspection>("POST", `${PR}/jobs/${enc(id)}/inspections`, b);
export const listInspections = (id: string, step?: string) => request<Inspection[]>("GET", `${PR}/jobs/${enc(id)}/inspections${qs({ step })}`);
export const listDeviations = (id: string, status?: DeviationStatus) => request<Deviation[]>("GET", `${PR}/jobs/${enc(id)}/deviations${qs({ status })}`);
export const createDeviation = (id: string, b: { step: StepKind; log_number?: string; description: string; severity: "minor" | "major" | "critical" }) => request<Deviation>("POST", `${PR}/jobs/${enc(id)}/deviations`, b);
export const dispositionDeviation = (id: string, action: "rework" | "reject" | "resolve", note: string) => request<Deviation>("POST", `${PR}/deviations/${enc(id)}/disposition`, { action, note });

// pakkaus, kuormat, kokoonpano, viennit
export const getPackingPlan = (id: string) => request<PackingPlan>("GET", `${PR}/jobs/${enc(id)}/packing-plan`);
export const createPackingPlan = (id: string, b: { max_logs_per_bundle?: number }) => request<PackingPlan>("POST", `${PR}/jobs/${enc(id)}/packing-plan`, b);
export const getLoadPlan = (id: string) => request<LoadPlan>("GET", `${PR}/jobs/${enc(id)}/load-plan`);
export const createLoadPlan = (id: string, b: { max_length_mm?: number; max_weight_kg?: number; max_volume_m3?: number }) => request<LoadPlan>("POST", `${PR}/jobs/${enc(id)}/load-plan`, b);
export const linkShipments = (id: string) => request<{ loads: Load[] }>("POST", `${PR}/jobs/${enc(id)}/load-plan/link-shipments`, {});
export const getAssembly = (id: string) => request<Assembly>("GET", `${PR}/jobs/${enc(id)}/assembly`);
export const assemblyPdfUrl = (id: string) => `${API_URL}${PR}/jobs/${enc(id)}/assembly-instructions.pdf`;
export const EXPORT_KINDS = ["cutting.csv", "machining.csv", "packing.csv", "cutting.json", "machining.json"] as const;
export type ExportKindP = (typeof EXPORT_KINDS)[number];
export const jobExportUrl = (id: string, kind: ExportKindP) => `${API_URL}${PR}/jobs/${enc(id)}/export/${kind}`;

// reklamaatiot
export const listClaims = (status: string | undefined, offset: number): Promise<Paged<Claim>> => list<Claim>("/api/claims", { status }, offset);
export const getClaim = (id: string) => request<Claim>("GET", `/api/claims/${enc(id)}`);
export const claimAction = (id: string, action: "start" | "resolve" | "reject", b: { note?: string; internal_notes?: string }) => request<Claim>("POST", `/api/claims/${enc(id)}/${action}`, b);
export const createStaffClaim = (b: { order_id: string; description: string; shipment_id?: string; log_number?: string; internal_notes?: string }) => request<Claim>("POST", "/api/claims", b);
export const createPortalClaim = (orderId: string, b: { description: string; shipment_id?: string; log_number?: string }) => request<Claim>("POST", `/api/portal/orders/${enc(orderId)}/claims`, b);

/** Vaiheen 4 puhtaat apufunktiot (testattu): syyt, roolit, skannauksen tulkinta, tilanapit. */
import type { ClaimStatus, DeviationStatus, InspectionStatus, JobStatus, MachineKind, MemberRole, OrgKind, ReleaseReason, ScanResult, StepKind, StepStatus, CheckStatus } from "@/types";
import { ApiError } from "./api";
import { fmtNumber, t, tmap } from "@/i18n";

export const STAMP = () => t("prod.stamp");

/** Vapautusportin syykoodit suomeksi (docs/PRODUCTION.md). Portti on sama vapautukselle ja valmistustiedostoille; ei ohitusta. */
export const RELEASE_REASON_CODES = ["ORDER_NOT_CONFIRMED", "STALE", "PRODUCTION_BLOCKED", "VALIDATION_NOT_APPROVED", "APPROVAL_MISSING_STRUCTURAL", "APPROVAL_MISSING_MANUFACTURING", "VALIDATION_MACHINE_CHANGED", "SPECIES_MISSING", "CUSTOMER_APPROVAL_MISSING"] as const;
/** Syykoodin otsikko ja ohje nykyisellä kielellä (avaimet release.<KOODI>.title / .help). */
export const RELEASE_REASON_FI: Record<string, { title: string; help: string }> = Object.defineProperties({} as Record<string, { title: string; help: string }>,
  Object.fromEntries(RELEASE_REASON_CODES.map((c) => [c, { enumerable: true, get: () => ({ title: t(`release.${c}.title`), help: t(`release.${c}.help`) }) }])));
export function releaseReasonText(r: ReleaseReason): { code: string; title: string; help: string; message: string } {
  const f = RELEASE_REASON_FI[r.code];
  return { code: r.code, title: f?.title ?? r.code, help: f?.help ?? "", message: r.message ?? "" };
}
/** PRODUCTION_BLOCKED-syyn sisäiset estosyyt (details.reasons[]). */
export function nestedBlockers(r: ReleaseReason): { code: string; message: string }[] {
  const d = r.details && typeof r.details === "object" ? (r.details as { reasons?: unknown }).reasons : undefined;
  if (!Array.isArray(d)) return [];
  return d.map((x) => (typeof x === "string" ? { code: "", message: x } : { code: String((x as { code?: string }).code ?? ""), message: String((x as { message?: string }).message ?? "") }));
}
/** Vapautuksen / viennin virhe → syylista (details.reasons[]). */
export function reasonsFromError(e: unknown): ReleaseReason[] {
  if (!(e instanceof ApiError)) return [];
  const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { reasons?: unknown } }).details : undefined;
  const r = d?.reasons;
  if (!Array.isArray(r)) return [];
  return r.filter((x): x is ReleaseReason => !!x && typeof x === "object" && typeof (x as ReleaseReason).code === "string");
}

/** Valmistustiedostojen virhe → selkeä tilanne. */
export function manufacturingFilesOutcome(e: unknown): { kind: "not_implemented" | "gate" | "other"; text: string; reasons: ReleaseReason[] } {
  if (e instanceof ApiError && e.status === 501) return { kind: "not_implemented", text: t("mfg.not_impl"), reasons: [] };
  if (e instanceof ApiError && (e.code === "PRODUCTION_BLOCKED" || e.code === "RELEASE_BLOCKED" || e.code === "JOB_NOT_RELEASED")) {
    const reasons = reasonsFromError(e);
    const text = e.code === "JOB_NOT_RELEASED" ? t("mfg.not_released") : t("mfg.gate_closed");
    return { kind: "gate", text, reasons };
  }
  return { kind: "other", text: e instanceof Error ? e.message : t("err.unknown"), reasons: [] };
}

export const JOB_STATUS_FI: Record<JobStatus, string> = tmap("jobstatus");
export const STEP_STATUS_FI: Record<StepStatus, string> = tmap("stepstatus");
export const STEP_FI: Record<StepKind, string> = tmap("step");
export const MACHINE_KIND_FI: Record<MachineKind, string> = tmap("machinekind");
export const DEVIATION_STATUS_FI: Record<DeviationStatus, string> = tmap("devstatus");
export const SEVERITY_FI = tmap("severity");
export const INSPECTION_FI: Record<InspectionStatus, string> = tmap("inspection");
export const CHECK_STATUS_FI: Record<CheckStatus, string> = tmap("check");
export const CLAIM_STATUS_FI: Record<ClaimStatus, string> = tmap("claimstatus");
export const MOVEMENT_FI: Record<string, string> = tmap("movement");
export const APPROVAL_KIND_FI = tmap("approvalkind");
export const SPECIES_FI = tmap("species");
export type JobSpecies = "pine" | "spruce" | "any";
export const JOB_SPECIES_OPTIONS = (): [JobSpecies, string][] => [["pine", t("species.pine")], ["spruce", t("species.spruce")], ["any", t("species.any_long")]];
export const isJobSpecies = (v: string): v is JobSpecies => v === "pine" || v === "spruce" || v === "any";

export const TOLERANCE_MISSING_TEXT = () => t("prod.tolerance_missing");

/** Rooli → oikeudet (docs/PRODUCTION.md "Luottamusrajat"). Tuotanto vain valmistajaorganisaatiolle. */
export interface ProdRights { read: boolean; field: boolean; edit: boolean; owner: boolean }
export function productionRights(kind: OrgKind | undefined, role: MemberRole | undefined): ProdRights {
  if (kind !== "manufacturer" || !role) return { read: false, field: false, edit: false, owner: false };
  const owner = role === "owner";
  const edit = owner || role === "designer";
  const field = edit || role === "production";
  return { read: field, field, edit, owner };
}

export type JobAction = "release" | "hold" | "cancel" | "complete";
export const JOB_ACTION_FI: Record<JobAction, string> = tmap("jobaction");
/** Työn siirtymät (tilakone): vain omistaja. */
export function jobActions(status: JobStatus, rights: ProdRights): JobAction[] {
  if (!rights.owner) return [];
  switch (status) {
    case "draft": return ["release", "cancel"];
    case "released": return ["hold", "cancel"];
    case "in_progress": return ["hold", "complete", "cancel"];
    case "on_hold": return ["release", "cancel"];
    default: return [];
  }
}
export const ACTION_NEEDS_NOTE: Record<JobAction, boolean> = { release: false, hold: true, cancel: true, complete: false };

/** Skannaus: vaiheet, joihin hirren voi kirjata edistymistä (kaikki vaiheet). Syöte: URL tai token → token. */
export function tokenFromCode(code: string): string {
  const c = code.trim();
  const m = c.match(/\/q\/([A-Za-z0-9_-]+)\/?(?:[?#].*)?$/);
  return m ? m[1] : c;
}
export const TOKEN_RE = /^[A-Za-z0-9_-]{6,64}$/;

/** Skannausvirheet suomeksi (409-koodit docs/API.md). */
export function scanErrorText(e: unknown): string {
  if (!(e instanceof ApiError)) return e instanceof Error ? e.message : t("err.unknown");
  switch (e.code) {
    case "JOB_NOT_ACTIVE": return t("scan.JOB_NOT_ACTIVE");
    case "STALE": return t("scan.STALE");
    case "PREVIOUS_STEP_MISSING": {
      const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { missing_steps?: unknown } }).details : undefined;
      const miss = Array.isArray(d?.missing_steps) ? (d.missing_steps as string[]).map((s) => STEP_FI[s as StepKind] ?? s).join(", ") : "";
      return t("scan.PREVIOUS_STEP_MISSING", { miss: miss ? `: ${miss}` : "" });
    }
    case "OPEN_DEVIATION": return t("scan.OPEN_DEVIATION");
    case "INSPECTION_REQUIRED": return t("scan.INSPECTION_REQUIRED");
    case "STEP_SKIPPED": return t("scan.STEP_SKIPPED");
    default: return e.status === 404 ? t("scan.not_found") : e.message;
  }
}
/** Skannauksen tulos → yhteenveto. */
export function scanSummary(r: ScanResult): { text: string; tone: "ok" | "dup" | "done" } {
  const where = `${STEP_FI[r.step] ?? r.step}: ${r.progress.done}/${r.progress.total}`;
  if (r.duplicate) return { text: t("scan.dup", { where }), tone: "dup" };
  if (r.step_status === "done") return { text: t("scan.done", { where }), tone: "done" };
  return { text: t("scan.ok", { where }), tone: "ok" };
}
export const pct = (done: number, total: number) => (total > 0 ? Math.round((done / total) * 100) : 0);

/** Arvioitu kesto tunteina ja minuutteina ("simuloitu"). */
export function fmtMinutes(m: number | null | undefined): string {
  if (m == null) return "–";
  const h = Math.floor(m / 60), r = Math.round(m % 60);
  return h ? `${h} h ${r} min` : `${r} min`;
}
export const fmtMm = (n: number | null | undefined) => (n == null ? "–" : `${fmtNumber(n)} mm`);
export const fmtKg = (n: number | null | undefined) => (n == null ? t("prod.kg_missing") : `${fmtNumber(n)} kg`);

/** Hylkäysten ja ohitusten perustelu (≥ 3 merkkiä). */
export const noteOk = (s: string) => s.trim().length >= 3;

/** Varaston vastaanotto: validointi ennen lähetystä. */
export function receiveError(f: { id: string; length: string; qty: string }): string | null {
  if (!f.id.trim()) return t("inv.err_id");
  const l = Number(f.length), q = Number(f.qty);
  if (!Number.isInteger(l) || l < 100 || l > 30000) return t("inv.err_len");
  if (!Number.isInteger(q) || q < 1 || q > 10000) return t("inv.err_qty");
  return null;
}
/** Sama lähetys → sama avain (estää tuplan, kun nappia painetaan uudelleen); uusi lomakeversio → uusi avain. */
export function newIdempotencyKey(): string {
  const c = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `fe-${c}`;
}

/** Tarkastuslomake → API-rivit: tyhjät mittaukset jätetään pois (not_measured). */
export function inspectionItems(vals: Record<string, { expected?: string; measured?: string; ok?: boolean }>): { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean }[] {
  const out: { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean }[] = [];
  for (const [code, v] of Object.entries(vals)) {
    const row: { code: string; expected_mm?: number; measured_mm?: number; ok?: boolean } = { code };
    const nz = (s?: string) => (s != null && s.trim() !== "" && Number.isFinite(Number(s.replace(",", "."))) ? Number(s.replace(",", ".")) : undefined);
    const e = nz(v.expected), m = nz(v.measured);
    if (e !== undefined) row.expected_mm = e;
    if (m !== undefined) row.measured_mm = m;
    if (v.ok !== undefined) row.ok = v.ok;
    if (Object.keys(row).length > 1) out.push(row);
  }
  return out;
}

/** complete-toiminnon 409 TOLERANCES_UNACKNOWLEDGED → tarvitaan kuittaus (SEC-039). */
export const TOLERANCES_ACK_TEXT = () => t("prod.tol_ack");
export const isTolerancesUnacknowledged = (e: unknown) => e instanceof ApiError && e.status === 409 && e.code === "TOLERANCES_UNACKNOWLEDGED";

/** start_step 409 PREVIOUS_STEP_MISSING suomeksi (BUG-045). */
export function stepStartErrorText(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.code !== "PREVIOUS_STEP_MISSING") return null;
  const d = e.detail && typeof e.detail === "object" ? (e.detail as { details?: { missing_steps?: unknown } }).details : undefined;
  const miss = Array.isArray(d?.missing_steps) ? (d.missing_steps as string[]).map((s) => STEP_FI[s as StepKind] ?? s).join(", ") : "";
  return t("scan.step_start", { miss: miss ? `: ${miss}` : "" });
}

/** Validoinnin MACHINE_KIND-tarkistus (BUG-035): selite. */
export const MACHINE_KIND_EXPLAIN = () => t("prod.machine_kind_explain");

/** Katkaisusuunnitelman huomautukset: varaston katkaisu (BUG-040). */
export function inventoryTruncatedText(max: number | null | undefined): string {
  return t("prod.inv_truncated", { max: max != null ? ` (${fmtNumber(max)})` : "" });
}

/** labels.pdf: sivujen määrä, kun tarroja on yli rajan (SEC-040). */
export const LABELS_PDF_PAGE = 2000;
export function labelPdfPages(total: number | null | undefined, per = LABELS_PDF_PAGE): { offset: number; limit: number; label: string }[] {
  if (!total || total <= per) return [];
  const out: { offset: number; limit: number; label: string }[] = [];
  for (let o = 0; o < total; o += per) out.push({ offset: o, limit: per, label: `${o + 1}–${Math.min(o + per, total)}` });
  return out;
}

/** Reklamaation log_number 422 (BUG-043): hirsinumeron on oltava tilauksen tuotantotyön tarroissa tai tilatun version mallissa. */
export function logNumberError(e: unknown): string | null {
  if (!(e instanceof ApiError) || e.status !== 422) return null;
  const raw = JSON.stringify(e.detail ?? "") + e.message;
  if (!/log_number|hirsi/i.test(raw)) return null;
  return t("claim.lognumber");
}

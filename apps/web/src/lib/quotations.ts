/** Tarjousnäkymän puhtaat apufunktiot (testattu). Raha on kokonaislukusentteinä; prosentit ja määrät voivat olla merkkijonoja. */
import { tmap, fmtMoney, fmtMoneyMinor, fmtNumber, t } from "@/i18n";
import type { Quotation, QuotationAction, QuotationData, QuotationStatus, Role } from "@/types";

export const EXAMPLE_PRICE_FALLBACK = () => t("quote.example_fallback");

export function fmtCents(c: number | null | undefined): string {
  if (c == null || !Number.isFinite(c)) return "–";
  return fmtMoneyMinor(c, "EUR");
}

/** €-arvo (luku tai merkkijono, esim. "1234.50") muotoiltuna; null → "–". */
export function fmtEurAny(v: number | string | null | undefined): string {
  if (v == null || v === "") return "–";
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? fmtMoney(n, "EUR") : "–";
}

export function fmtPct(v: number | string | null | undefined): string {
  if (v == null || v === "") return "–";
  const n = Number(v);
  return Number.isFinite(n) ? `${fmtNumber(n, { maximumFractionDigits: 2 })} %` : "–";
}

export function fmtQty(v: number | string): string {
  const n = Number(v);
  return Number.isFinite(n) ? fmtNumber(n, { maximumFractionDigits: 3 }) : String(v);
}

const STATUS_CLS: Record<QuotationStatus, string> = {
  draft: "bg-slate-200 text-slate-800", reviewed: "bg-sky-100 text-sky-900", sent: "bg-indigo-100 text-indigo-900", accepted: "bg-emerald-100 text-emerald-900",
  rejected: "bg-red-100 text-red-900", expired: "bg-orange-100 text-orange-900", stale: "bg-orange-100 text-orange-900", superseded: "bg-slate-100 text-slate-500",
};
/** Tarjouksen tila: otsikko nykyisellä kielellä (qstatus.*) ja luokka. */
export const STATUS_FI: Record<QuotationStatus, { label: string; cls: string }> = Object.defineProperties({} as Record<QuotationStatus, { label: string; cls: string }>,
  Object.fromEntries((Object.keys(STATUS_CLS) as QuotationStatus[]).map((k) => [k, { enumerable: true, get: () => ({ label: t(`qstatus.${k}`), cls: STATUS_CLS[k] }) }])));

/** Sallitut tilanapit roolin ja tilan mukaan (docs/API.md P3: kaikki siirtymät vain owner). */
export function allowedActions(role: Role | null, status: QuotationStatus): QuotationAction[] {
  const out: QuotationAction[] = [];
  if (role === "owner" && status === "draft") out.push("review");
  if (role === "owner" && status === "reviewed") out.push("send");
  if (role === "owner" && (status === "reviewed" || status === "sent")) out.push("accept", "reject");
  return out;
}

export const AI_TEXT_WARNING = () => t("quote.ai_warning");
export const isAiAuthored = (d: Pick<QuotationData, "ai_authored_fields">, field: string) => !!d.ai_authored_fields?.includes(field);

export const ACTION_FI: Record<QuotationAction, string> = tmap("qaction");

export const canEditDraft = (role: Role | null, status: QuotationStatus) => role !== "viewer" && role !== null && status === "draft";
export const needsRevision = (status: QuotationStatus) => status === "stale" || status === "expired";

/** Tarjoukselle ei voi tehdä enää tilanappeja: päätetty tai korvattu. */
export const isClosed = (status: QuotationStatus) => ["accepted", "rejected", "superseded"].includes(status);

export interface TotalsCheck { linesNet: number; totalsNet: number; consistent: boolean; vatPlusNet: boolean }

/** Tarkistaa, että rivien summa vastaa loppusummaa ja net + alv = brutto (tarjouslaskennan näytön eheys). */
export function checkTotals(d: QuotationData): TotalsCheck {
  const linesNet = d.lines.reduce((s, l) => s + l.net_cents, 0);
  return { linesNet, totalsNet: d.totals.net_cents, consistent: linesNet === d.totals.net_cents, vatPlusNet: d.totals.net_cents + d.totals.vat_cents === d.totals.gross_cents };
}

export function exampleNotice(q: Pick<Quotation, "contains_example_prices" | "example_price_notice">): string | null {
  return q.contains_example_prices ? (q.example_price_notice || EXAMPLE_PRICE_FALLBACK()) : null;
}

/** Lomakkeen toimitussisältö -> API:n delivery_scope. Tyhjä koodi = ei toimitussisältöä (ei oletettua valikoimaa). */
const SCOPE_CODES = ["log_package", "weathertight", "turnkey"] as const;
export const SCOPE_OPTIONS: readonly { code: (typeof SCOPE_CODES)[number]; label: string }[] = SCOPE_CODES.map((code) =>
  Object.defineProperty({ code } as { code: (typeof SCOPE_CODES)[number]; label: string }, "label", { enumerable: true, get: () => t(`scope.${code}`) }));

export function scopeFromForm(code: string, includes: string, excludes: string): { code: string; label: string; includes: string[]; excludes: string[] } | undefined {
  if (!code) return undefined;
  const label = SCOPE_OPTIONS.find((o) => o.code === code)?.label ?? code;
  const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
  return { code, label, includes: lines(includes), excludes: lines(excludes) };
}

const CATEGORY_CODES = ["raw_material", "planing", "cross_cutting", "cnc", "openings", "windows", "doors", "roof", "floor", "foundation", "insulation", "accessories", "hvac_electrical", "labour", "packaging", "transport", "terrace", "overhead", "other"];
/** [koodi, otsikko]; otsikko luetaan nykyisellä kielellä (cat.*). */
export const CATEGORY_OPTIONS: [string, string][] = CATEGORY_CODES.map((c) => Object.defineProperty([c, ""] as [string, string], "1", { enumerable: true, get: () => t(`cat.${c}`) }));

/** Voimassaolo: jäljellä olevat päivät (negatiivinen = päättynyt) tai null. */
export function daysLeft(validUntil: string | null | undefined, now = new Date()): number | null {
  if (!validUntil) return null;
  const t = Date.parse(validUntil);
  if (!Number.isFinite(t)) return null;
  return Math.ceil((t - now.getTime()) / 86_400_000);
}

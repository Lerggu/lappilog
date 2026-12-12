/** Tarjousnäkymän puhtaat apufunktiot (testattu). Raha on kokonaislukusentteinä; prosentit ja määrät voivat olla merkkijonoja. */
import type { Quotation, QuotationAction, QuotationData, QuotationStatus, Role } from "@/types";

export const EXAMPLE_PRICE_FALLBACK = "ESIMERKKIHINTA – EI SITOVA";

export function fmtCents(c: number | null | undefined): string {
  if (c == null || !Number.isFinite(c)) return "–";
  return (c / 100).toLocaleString("fi-FI", { style: "currency", currency: "EUR" });
}

/** €-arvo (luku tai merkkijono, esim. "1234.50") muotoiltuna; null → "–". */
export function fmtEurAny(v: number | string | null | undefined): string {
  if (v == null || v === "") return "–";
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n.toLocaleString("fi-FI", { style: "currency", currency: "EUR" }) : "–";
}

export function fmtPct(v: number | string | null | undefined): string {
  if (v == null || v === "") return "–";
  const n = Number(v);
  return Number.isFinite(n) ? `${n.toLocaleString("fi-FI", { maximumFractionDigits: 2 })} %` : "–";
}

export function fmtQty(v: number | string): string {
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("fi-FI", { maximumFractionDigits: 3 }) : String(v);
}

export const STATUS_FI: Record<QuotationStatus, { label: string; cls: string }> = {
  draft: { label: "Luonnos", cls: "bg-slate-200 text-slate-800" },
  reviewed: { label: "Tarkastettu", cls: "bg-sky-100 text-sky-900" },
  sent: { label: "Lähetetty (merkitty)", cls: "bg-indigo-100 text-indigo-900" },
  accepted: { label: "Hyväksytty", cls: "bg-emerald-100 text-emerald-900" },
  rejected: { label: "Hylätty", cls: "bg-red-100 text-red-900" },
  expired: { label: "Vanhentunut", cls: "bg-orange-100 text-orange-900" },
  stale: { label: "Vanhentunut malli (stale)", cls: "bg-orange-100 text-orange-900" },
  superseded: { label: "Korvattu uudella", cls: "bg-slate-100 text-slate-500" },
};

/** Sallitut tilanapit roolin ja tilan mukaan (docs/API.md P3: kaikki siirtymät vain owner). */
export function allowedActions(role: Role | null, status: QuotationStatus): QuotationAction[] {
  const out: QuotationAction[] = [];
  if (role === "owner" && status === "draft") out.push("review");
  if (role === "owner" && status === "reviewed") out.push("send");
  if (role === "owner" && (status === "reviewed" || status === "sent")) out.push("accept", "reject");
  return out;
}

export const AI_TEXT_WARNING = "AI:n kirjoittama teksti – tarkasta";
export const isAiAuthored = (d: Pick<QuotationData, "ai_authored_fields">, field: string) => !!d.ai_authored_fields?.includes(field);

export const ACTION_FI: Record<QuotationAction, string> = {
  review: "Merkitse tarkastetuksi", send: "Merkitse lähetetyksi", accept: "Hyväksy", reject: "Hylkää",
};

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
  return q.contains_example_prices ? (q.example_price_notice || EXAMPLE_PRICE_FALLBACK) : null;
}

/** Lomakkeen toimitussisältö -> API:n delivery_scope. Tyhjä koodi = ei toimitussisältöä (ei oletettua valikoimaa). */
export const SCOPE_OPTIONS = [
  { code: "log_package", label: "Hirsipaketti" },
  { code: "weathertight", label: "Sääsuojattu runko" },
  { code: "turnkey", label: "Avaimet käteen" },
] as const;

export function scopeFromForm(code: string, includes: string, excludes: string): { code: string; label: string; includes: string[]; excludes: string[] } | undefined {
  if (!code) return undefined;
  const label = SCOPE_OPTIONS.find((o) => o.code === code)?.label ?? code;
  const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
  return { code, label, includes: lines(includes), excludes: lines(excludes) };
}

export const CATEGORY_OPTIONS: [string, string][] = [
  ["raw_material", "Raaka-aine"], ["planing", "Höyläys"], ["cross_cutting", "Katkaisu"], ["cnc", "CNC"], ["openings", "Aukot"],
  ["windows", "Ikkunat"], ["doors", "Ovet"], ["roof", "Katto"], ["floor", "Lattia"], ["foundation", "Perustukset"], ["insulation", "Eristeet"],
  ["accessories", "Tarvikkeet"], ["hvac_electrical", "LVI/sähkövaraukset"], ["labour", "Työ"], ["packaging", "Pakkaus"], ["transport", "Kuljetus"],
  ["terrace", "Terassi"], ["overhead", "Yleiskulut"], ["other", "Muu"],
];

/** Voimassaolo: jäljellä olevat päivät (negatiivinen = päättynyt) tai null. */
export function daysLeft(validUntil: string | null | undefined, now = new Date()): number | null {
  if (!validUntil) return null;
  const t = Date.parse(validUntil);
  if (!Number.isFinite(t)) return null;
  return Math.ceil((t - now.getTime()) / 86_400_000);
}

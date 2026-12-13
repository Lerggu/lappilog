/**
 * Kuluttajakonfiguraattori (docs/CONFIGURATOR.md): tyypit, API-kutsut ja puhtaat apufunktiot (hinnan muotoilu, deltat,
 * parametrien rajaus, lomakkeen validointi). Julkinen, ei kirjautumista; sessiotoken kulkee otsakkeessa X-Configurator-Session.
 *
 * Raha: sentteinä API:sta (`*_cents`). Näyttö pyöristetään kokonaisiin euroihin VAIN esityksessä säännöllä
 * DISPLAY_ROUND_EUR (puolikas poispäin nollasta); erittelyssä summat näytetään senttitarkasti. Puuttuva hinta (null) näytetään
 * aina "tarjouksella", ei koskaan nollana. Kielimalli ei tuota hintoja: kaikki luvut tulevat palvelimelta.
 */
import { fmtMoneyMinor, getLocale, intlTag, lookup } from "@/i18n";
import { request } from "./api";
import type { BuildingSpec, GeneratedModel } from "@/types";

// ---- tyypit (sopimus §4, §5)
export interface CfgParams { [name: string]: number | string | boolean | null }
export interface CfgConfig {
  template_id: string;
  params: CfgParams;
  windows: { product_ref: string | null };
  doors: { product_ref: string | null };
  roof: { material_ref: string | null; color_code: string | null; structure?: string | null };
  finish: { exterior_ref: string | null; interior_ref: string | null };
  delivery_level: string;
}
export type CfgPatch = Partial<{
  template_id: string;
  params: CfgParams;
  windows: { product_ref: string | null };
  doors: { product_ref: string | null };
  roof: { material_ref?: string | null; color_code?: string | null; structure?: string | null };
  finish: { exterior_ref?: string | null; interior_ref?: string | null };
  delivery_level: string;
}>;

export type PriceStatus = "priced" | "partial" | "quote" | "none";
export interface CfgGroup { id: string; label: string; net_cents: number | null; gross_cents: number | null; price_status: PriceStatus }
export interface CfgDisclaimer { code: string; text: string }
export interface CfgTotals { net_cents: number; vat_cents: number; gross_cents: number; vat_pct: string; vat_source?: string; vat_status?: string }
export interface CfgPrice {
  show_prices: boolean;
  available: boolean;
  reason?: string;
  currency?: string;
  is_example?: boolean;
  totals?: CfgTotals;
  groups?: CfgGroup[];
  quote_only_items?: { id: string; group: string; label: string }[];
  partial?: boolean;
  delivery_level?: { id: string; label: string; price_status: PriceStatus };
  level_quote_only?: boolean;
  disclaimers?: CfgDisclaimer[];
}
export interface CfgIssue { code: string; severity: "info" | "warning" | "error"; message: string; entity_id?: string | null }
export interface CfgLimits { expires_at: string; locked: boolean; tool_calls_used: number; tool_calls_max: number | null; tool_calls_per_minute?: number | null }
export interface CfgState {
  session_token?: string;
  config: CfgConfig;
  config_hash: string;
  version: number;
  spec: BuildingSpec;
  model: GeneratedModel;
  issues: CfgIssue[];
  can_undo: boolean;
  can_redo: boolean;
  locked: boolean;
  price: CfgPrice;
  limits: CfgLimits;
}

export interface CfgParamDef {
  name: string; label: string; kind: "number" | "choice" | "profile"; default: number | string;
  min?: number; max?: number; step?: number; unit?: string; step_id: string;
  choices?: { id: string; label: string }[] | string;
}
export interface CfgTemplate {
  id: string; name: string; description: string; category: string; shape: string; rooms: string[]; features: string[];
  preview: { area_m2?: number; width_mm?: number; depth_mm?: number; terrace_m2?: number };
  params: CfgParamDef[];
  roof_structure_default?: string | null;
  price_from: { net_cents: number; gross_cents: number; partial: boolean } | null;
}
export interface CfgColor { code: string; name: string; hex: string; hex_status?: string }
export interface CfgRoofMaterial { id: string; label: string; type: string; min_pitch_deg: number | null; max_pitch_deg: number | null; price_known: boolean; colors: CfgColor[] }
export interface CfgOpeningProduct { id: string; label: string; type: string; u_value?: number | null; price_known: boolean; size_range?: { min_w: number; max_w: number; min_h: number; max_h: number } }
export interface CfgFinish { id: string; label: string; color_code: string; color_name: string; hex: string; hex_status?: string; price_known: boolean }
export interface CfgDeliveryLevel { id: string; label: string; includes: string[]; price_status: PriceStatus }
export interface CfgRoofStructure { id: string; label: string; description?: string; roof_types: string[] }
export interface CfgOptions {
  manufacturer: string; currency: string; show_prices: boolean; default_template_id: string;
  steps: { id: string; label: string }[];
  price_groups: { id: string; label: string }[];
  templates: CfgTemplate[];
  profiles: { id: string; name: string; width_mm: number; height_mm: number; species: string[]; status: string }[];
  roof: { types: { id: string; label: string }[]; pitch: { min: number; max: number; step: number; unit: string }; materials: CfgRoofMaterial[]; structures?: CfgRoofStructure[] };
  windows: CfgOpeningProduct[]; doors: CfgOpeningProduct[];
  finishes: { exterior: CfgFinish[]; interior: CfgFinish[] };
  delivery_levels: CfgDeliveryLevel[];
  delta_steps: string[];
  disclaimers: CfgDisclaimer[];
}
export interface CfgDeltaItem { option_id: string; delta_net_cents: number | null; delta_gross_cents: number | null; total_gross_cents: number | null; status: "priced" | "quote" | "unavailable" }
export interface CfgDeltas { show_prices: boolean; step: string; currency?: string; is_example?: boolean; base_gross_cents?: number; base_net_cents?: number; items: CfgDeltaItem[] }
export interface CfgShare { code: string; path: string; expires_at: string }
export interface CfgQuoteBody {
  name: string; email: string; phone?: string; message?: string; country?: string; language?: string; consent: boolean;
  desired_delivery_month?: string; site_municipality?: string;
}
export interface CfgOrgSettings { slug: string | null; enabled: boolean; configurator_show_prices: boolean; allowed_origins: string[] }

// ---- API (sopimus §3)
export const CFG_SESSION_HEADER = "X-Configurator-Session";
const base = (slug: string) => `/api/public/configurator/${encodeURIComponent(slug)}`;
const anon = (token?: string) => ({ anonymous: true, headers: token ? { [CFG_SESSION_HEADER]: token } : undefined });
const sess = (slug: string) => `${base(slug)}/session`;

export const getDefaultSlug = () => request<{ default_slug: string }>("GET", "/api/public/configurator", undefined, anon());
export const getCfgOptions = (slug: string, lang: string) => request<CfgOptions>("GET", `${base(slug)}/options?lang=${encodeURIComponent(lang)}`, undefined, anon());
export const createCfgSession = (slug: string, body: { language?: string; config?: CfgPatch; share_code?: string }) =>
  request<CfgState & { session_token: string }>("POST", `${base(slug)}/sessions`, body, anon());
export const getCfgSession = (slug: string, token: string) => request<CfgState>("GET", sess(slug), undefined, anon(token));
export const patchCfgConfig = (slug: string, token: string, patch: CfgPatch) => request<CfgState>("PATCH", `${sess(slug)}/config`, patch, anon(token));
export const cfgUndo = (slug: string, token: string) => request<CfgState>("POST", `${sess(slug)}/undo`, {}, anon(token));
export const cfgRedo = (slug: string, token: string) => request<CfgState>("POST", `${sess(slug)}/redo`, {}, anon(token));
export const getCfgDeltas = (slug: string, token: string, step: string) => request<CfgDeltas>("GET", `${sess(slug)}/deltas?step=${encodeURIComponent(step)}`, undefined, anon(token));
export const createCfgShare = (slug: string, token: string) => request<CfgShare>("POST", `${sess(slug)}/share`, {}, anon(token));
export const submitCfgQuote = (slug: string, token: string, body: CfgQuoteBody) =>
  request<{ status: string; reference: string; created_at: string }>("POST", `${sess(slug)}/quote-request`, body, anon(token));
export const getOrgConfigurator = () => request<CfgOrgSettings>("GET", "/api/org/configurator");
export const patchOrgConfigurator = (b: Partial<Pick<CfgOrgSettings, "enabled" | "configurator_show_prices" | "allowed_origins">>) =>
  request<CfgOrgSettings>("PATCH", "/api/org/configurator", b);

// ---- käännös: oma käännös vaihtoehdon id:lle, muuten API:n otsikko (sopimus §2 "Kieli")
export const trOr = (key: string, fallback: string): string => lookup(key, getLocale()) ?? fallback;

// ---- hinnan muotoilu
/** Näyttöpyöristys (nimetty sääntö DISPLAY_ROUND_EUR): sentit → kokonaiset eurot, puolikas poispäin nollasta. Vain esitys. */
export function roundEur(cents: number): number {
  const a = Math.abs(cents);
  const eur = Math.floor((a + 50) / 100);
  return cents < 0 && eur > 0 ? -eur : eur;
}
/** "40 730 €"; sign=true → "+1 240 €" / "−3 575 €" (oikea miinusmerkki). null/NaN → null (kutsuja näyttää "tarjouksella", ei 0 €). */
export function fmtEur(cents: number | null | undefined, currency = "EUR", sign = false): string | null {
  if (cents == null || !Number.isFinite(cents)) return null;
  const eur = roundEur(cents);
  const body = new Intl.NumberFormat(intlTag(), { style: "currency", currency, maximumFractionDigits: 0, minimumFractionDigits: 0 }).format(Math.abs(eur));
  if (!sign) return eur < 0 ? `−${body}` : body;
  return `${eur < 0 ? "−" : eur > 0 ? "+" : "±"}${body}`;
}
/** Senttitarkka summa erittelyyn ("40 730,00 €"). */
export const fmtExact = (cents: number | null | undefined, currency = "EUR"): string | null => (cents == null ? null : fmtMoneyMinor(cents, currency));

export type PriceView =
  | { kind: "hidden" }
  | { kind: "quote" }
  | { kind: "ok"; gross: number; net: number; vat: number; vatPct: string; example: boolean; partial: boolean; provisionalVat: boolean; currency: string };
/** Hinnan näkymä: show_prices=false → hidden; available=false tai summat puuttuvat → quote ("tarjouksella"); muuten luvut. */
export function priceView(price: CfgPrice | null | undefined, showPrices: boolean): PriceView {
  if (!showPrices || (price && price.show_prices === false)) return { kind: "hidden" };
  if (!price || !price.available || !price.totals || !Number.isFinite(price.totals.gross_cents)) return { kind: "quote" };
  const t = price.totals;
  return { kind: "ok", gross: t.gross_cents, net: t.net_cents, vat: t.vat_cents, vatPct: t.vat_pct, example: price.is_example === true, partial: price.partial === true, provisionalVat: t.vat_status === "provisional", currency: price.currency ?? "EUR" };
}

export type GroupView = { kind: "none" } | { kind: "quote" } | { kind: "amount"; net: number; gross: number; partial: boolean };
/** Ryhmärivi: none = ei valintaa (piilotetaan), quote tai null → tarjouksella, muuten summat. */
export function groupView(g: CfgGroup): GroupView {
  if (g.price_status === "none") return { kind: "none" };
  if (g.price_status === "quote" || g.net_cents == null || g.gross_cents == null) return { kind: "quote" };
  return { kind: "amount", net: g.net_cents, gross: g.gross_cents, partial: g.price_status === "partial" };
}

export type DeltaView = { kind: "hidden" } | { kind: "none" } | { kind: "current" } | { kind: "unavailable" } | { kind: "quote" } | { kind: "delta"; cents: number };
/** Vaihtoehdon hintavaikutus. showPrices=false → hidden; ei tietoa (ei vielä haettu) → none; nykyinen valinta → current. */
export function deltaView(item: CfgDeltaItem | undefined, showPrices: boolean, isCurrent: boolean): DeltaView {
  if (!showPrices) return { kind: "hidden" };
  if (isCurrent) return { kind: "current" };
  if (!item) return { kind: "none" };
  if (item.status === "unavailable") return { kind: "unavailable" };
  if (item.status === "quote" || item.delta_gross_cents == null) return { kind: "quote" };
  return { kind: "delta", cents: item.delta_gross_cents };
}
export function deltaMap(d: CfgDeltas | null | undefined): Map<string, CfgDeltaItem> {
  return new Map((d?.items ?? []).map((i) => [i.option_id, i]));
}
/** Delta-askeleet: vaihe → API:n delta-vaihe (null = ei deltoja, esim. jatkuvat mitat). */
export function deltaStepFor(stepId: string, deltaSteps: readonly string[]): string | null {
  return deltaSteps.includes(stepId) ? stepId : null;
}

// ---- parametrit
export const round6 = (n: number) => Math.round(n * 1e6) / 1e6;
/** Rajaa arvon [min, max]-väliin ja pyöristää askelruudukkoon (min + n × step). */
export function snapParam(p: Pick<CfgParamDef, "min" | "max" | "step">, v: number): number {
  const min = p.min ?? Number.NEGATIVE_INFINITY, max = p.max ?? Number.POSITIVE_INFINITY;
  if (!Number.isFinite(v)) return Number.isFinite(min) ? min : 0;
  let x = Math.min(max, Math.max(min, v));
  const step = p.step && p.step > 0 ? p.step : 0;
  if (step && Number.isFinite(min)) x = Math.min(max, min + Math.round((x - min) / step) * step);
  return round6(x);
}
/** Askel ylös/alas (−/+ -napit), rajattuna. */
export const stepParam = (p: Pick<CfgParamDef, "min" | "max" | "step">, cur: number, dir: 1 | -1) => snapParam(p, cur + dir * (p.step ?? 1));
export const numParam = (cfg: CfgConfig | null | undefined, name: string, fallback: number): number => {
  const v = cfg?.params?.[name];
  return typeof v === "number" && Number.isFinite(v) ? v : fallback;
};
export const outerAreaM2 = (w: number, d: number) => Math.round((w * d) / 1e5) / 10;

// ---- jaettu linkki
const SHARE_CODE_RE = /^[a-z0-9]{6,32}$/;
/** ?c=<koodi> (sopimus) tai ?k=<koodi>; virheellinen muoto → null. */
export function readShareCode(search: string): string | null {
  const p = new URLSearchParams(search);
  const v = (p.get("c") ?? p.get("k") ?? "").trim().toLowerCase();
  return SHARE_CODE_RE.test(v) ? v : null;
}
/** Linkin polku: oletusvalmistajan reitillä /rakenna, muuten /rakenna/<slug>. */
export function sharePath(slug: string, viaDefaultRoute: boolean, code: string): string {
  return `${viaDefaultRoute ? "/rakenna" : `/rakenna/${encodeURIComponent(slug)}`}?c=${encodeURIComponent(code)}`;
}

// ---- tarjouspyyntölomake (sopimus §5.6)
export type QuoteErrorKey = "name" | "email" | "consent" | "month" | "municipality" | "message";
export interface QuoteForm { name: string; email: string; phone: string; message: string; consent: boolean; month: string; municipality: string }
export const EMPTY_QUOTE_FORM: QuoteForm = { name: "", email: "", phone: "", message: "", consent: false, month: "", municipality: "" };
const MONTH_RE = /^(\d{4})-(0[1-9]|1[0-2])$/;
/** Toivottu kuukausi: tyhjä sallittu; muuten YYYY-MM, ei menneisyydessä, enintään 5 v päässä. */
export function monthOk(v: string, now = new Date()): boolean {
  if (!v) return true;
  const m = MONTH_RE.exec(v);
  if (!m) return false;
  const idx = Number(m[1]) * 12 + Number(m[2]) - 1;
  const cur = now.getFullYear() * 12 + now.getMonth();
  return idx >= cur && idx <= cur + 60;
}
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
export function validateQuote(f: QuoteForm, now = new Date()): QuoteErrorKey[] {
  const e: QuoteErrorKey[] = [];
  if (f.name.trim().length < 2) e.push("name");
  if (!EMAIL_RE.test(f.email.trim())) e.push("email");
  if (!f.consent) e.push("consent");
  if (!monthOk(f.month, now)) e.push("month");
  if (f.municipality.trim().length > 120) e.push("municipality");
  if (f.message.trim().length > 2000) e.push("message");
  return e;
}
export function quoteBody(f: QuoteForm, language: string, country?: string | null): CfgQuoteBody {
  const o = (s: string) => (s.trim() ? s.trim() : undefined);
  return {
    name: f.name.trim(), email: f.email.trim(), phone: o(f.phone), message: o(f.message), consent: f.consent === true, language,
    ...(country ? { country } : {}), desired_delivery_month: o(f.month), site_municipality: o(f.municipality),
  };
}
/** Seuraavat n kuukautta (YYYY-MM) alkaen nykyisestä. */
export function monthChoices(n = 36, now = new Date()): string[] {
  const out: string[] = [];
  for (let i = 0; i < n; i++) { const d = new Date(now.getFullYear(), now.getMonth() + i, 1); out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`); }
  return out;
}

// ---- varoitukset: näytetään vähintään warning ja error (sopimus §5.1)
export const visibleIssues = (issues: readonly CfgIssue[] | undefined): CfgIssue[] => (issues ?? []).filter((i) => i.severity === "warning" || i.severity === "error");

// ---- 3D-kuvakulmat (Vieskan Elementti: nurkka, edestä, takaa, päädyt, ylhäältä)
export const VIEW_PRESETS = ["corner", "front", "back", "left", "right", "top"] as const;
export type ViewPreset = (typeof VIEW_PRESETS)[number];
/** Kameran suunta kohteesta (maailmakoordinaatit: x oikea, y ylös, z = −pohjan y; etuseinä on pohjan y-min = +z). Yksikkövektori kerrotaan etäisyydellä. */
export const VIEW_DIRS: Record<ViewPreset, [number, number, number]> = {
  corner: [0.6, 0.5, 0.9], front: [0, 0.3, 1], back: [0, 0.3, -1], left: [-1, 0.3, 0], right: [1, 0.3, 0], top: [0.001, 1, 0.001],
};
export function cameraFor(preset: ViewPreset, target: [number, number, number], dist: number): [number, number, number] {
  const d = VIEW_DIRS[preset];
  const n = Math.hypot(d[0], d[1], d[2]) || 1;
  return [target[0] + (d[0] / n) * dist, target[1] + (d[1] / n) * dist, target[2] + (d[2] / n) * dist];
}

/** Kattorakennevaihtoehdon saatavuus: kattotyyppi ei kuulu sallittuihin (orret + tasakatto) tai deltan status on unavailable. */
export function structureAvailable(s: CfgRoofStructure, roofType: string): boolean {
  return s.roof_types.length === 0 || s.roof_types.includes(roofType);
}
/** Voimassa oleva kattorakenne: valinta tai pohjamallin oletus. */
export const effectiveStructure = (cfg: Pick<CfgConfig, "roof">, tpl: Pick<CfgTemplate, "roof_structure_default"> | undefined): string | null =>
  cfg.roof.structure ?? tpl?.roof_structure_default ?? null;

/** Vaiheen 3 puhtaat apufunktiot (testattu): roolireititys, tilanapit, virhesyyt. */
import { fmtDateIso, t, tmap } from "@/i18n";
import type { Blocker, MemberRole, OrderStatus, OrgInfo, OrgKind, QuoteRequestStatus, ShipmentStatus } from "@/types";

export type Surface = "staff" | "reseller" | "portal" | "production";
export type SectionKey = "design" | "requests" | "orders" | "resellers" | "customers" | "projects" | "summary" | "portal" | "production" | "approvals" | "claims" | "settings" | "marketplace";

/** Mihin näkymään organisaatiolaji ohjaa. Tuntematon laji → portaali (suppein oikeus). */
export function surfaceFor(org: Pick<OrgInfo, "kind" | "role"> | null): Surface | null {
  if (!org) return null;
  if (org.kind === "manufacturer") return org.role === "customer" ? "portal" : org.role === "production" ? "production" : "staff";
  if (org.kind === "reseller") return org.role === "customer" ? "portal" : "reseller";
  return "portal";
}

const SECTION_KEYS: Record<Surface, SectionKey[]> = {
  staff: ["design", "requests", "orders", "production", "claims", "resellers", "customers", "settings"],
  reseller: ["customers", "design", "requests", "orders", "summary", "marketplace", "settings"],
  portal: ["portal", "marketplace", "requests", "orders", "claims", "settings"],
  production: ["production", "settings"],
};
/** Valikon osiot [avain, otsikko]; otsikko luetaan nykyisellä kielellä (avaimet nav.<pinta>.<osio>). */
export const SECTIONS: Record<Surface, [SectionKey, string][]> = Object.defineProperties({} as Record<Surface, [SectionKey, string][]>,
  Object.fromEntries((Object.keys(SECTION_KEYS) as Surface[]).map((sf) => [sf, { enumerable: true, get: () => SECTION_KEYS[sf].map((k) => [k, t(`nav.${sf}.${k}`)] as [SectionKey, string]) }])));

export const KIND_FI: Record<OrgKind, string> = tmap("kind");
export const ROLE_FI: Record<MemberRole, string> = tmap("role");

export const QR_STATUS_FI: Record<QuoteRequestStatus, string> = tmap("qrstatus");
export const QR_CLOSED_FI: Record<string, string> = tmap("qrclosed");
export const ORDER_STATUS_FI: Record<OrderStatus, string> = tmap("orderstatus");
export const SHIPMENT_STATUS_FI: Record<ShipmentStatus, string> = tmap("shipstatus");
export const INVITE_STATUS_FI = tmap("invitestatus");

/** Tarjouspyynnön siirtymät valmistajalle (docs/PHASE3.md): aloita new → in_progress; sulje new|in_progress|quoted. */
export function requestActions(status: QuoteRequestStatus): ("start" | "close")[] {
  if (status === "new") return ["start", "close"];
  if (status === "in_progress" || status === "quoted") return ["close"];
  return [];
}

export type OrderAction = "confirm" | "start-work" | "mark-delivered" | "complete" | "cancel";
export const ORDER_ACTION_FI: Record<OrderAction, string> = tmap("orderaction");
/** Tilasiirtonapit: vain valmistajan owner (docs/API.md Tilaukset). */
export function orderActions(status: OrderStatus, kind: OrgKind | undefined, role: MemberRole | undefined): OrderAction[] {
  if (kind !== "manufacturer" || role !== "owner") return [];
  switch (status) {
    case "draft": return ["confirm", "cancel"];
    case "confirmed": return ["start-work", "cancel"];
    case "in_production": return ["mark-delivered", "cancel"];
    case "delivered": return ["complete"];
    default: return [];
  }
}
export const canCreateShipment = (status: OrderStatus) => status === "confirmed" || status === "in_production";
export type ShipmentAction = "dispatch" | "deliver" | "cancel";
export const SHIPMENT_ACTION_FI: Record<ShipmentAction, string> = tmap("shipaction");
export function shipmentActions(status: ShipmentStatus): ShipmentAction[] {
  if (status === "planned") return ["dispatch", "cancel"];
  if (status === "dispatched") return ["deliver", "cancel"];
  return [];
}
/** Tilauksen voi luoda vain valmistaja (designer+) hyväksytystä tarjouksesta. */
export const canCreateOrder = (kind: OrgKind | undefined, role: MemberRole | undefined, quotationStatus: string) =>
  kind === "manufacturer" && (role === "owner" || role === "designer") && quotationStatus === "accepted";

/** Poimii PRODUCTION_BLOCKED-syyt virheen detail-rakenteesta (`detail.details.reasons[]`, merkkijonoja tai olioita). */
export function blockerReasons(detail: unknown): string[] {
  const d = detail && typeof detail === "object" ? (detail as { details?: { reasons?: unknown } }).details : undefined;
  const r = d?.reasons;
  if (!Array.isArray(r)) return [];
  return r.map((x) => {
    if (typeof x === "string") return x;
    const b = x as Blocker;
    return [b.code ? `[${b.code}]` : "", b.message ?? ""].filter(Boolean).join(" ") || t("err.unknown_reason");
  });
}
export function blockerLine(b: Blocker): string { return [b.code ? `[${b.code}]` : "", b.message ?? ""].filter(Boolean).join(" ") || t("err.unknown_reason"); }

export const MIN_PASSWORD = 10;
export function invitePasswordError(pw: string, pw2: string): string | null {
  if (pw.length < MIN_PASSWORD) return t("invite.pw_short", { n: MIN_PASSWORD });
  if (pw !== pw2) return t("invite.pw_mismatch");
  return null;
}

export const fmtDate = (iso: string | null | undefined): string => fmtDateIso(iso, false);
export const fmtDateTime = (iso: string | null | undefined): string => fmtDateIso(iso, true);
export function addressText(a: Record<string, unknown> | null | undefined): string {
  if (!a) return "–";
  const v = Object.values(a).filter((x) => x != null && x !== "").map(String);
  return v.length ? v.join(", ") : "–";
}
/** Sivutus: onko lisää ladattavaa (X-Total-Count tai pyydetyn sivun täyttyminen kun kokonaismäärä puuttuu). */
export function hasMore(loaded: number, total: number | null, pageSize: number): boolean {
  return total != null ? loaded < total : loaded > 0 && loaded % pageSize === 0;
}
/** Luo kutsun voimassaolo → viesti, joka kertoo ettei sähköpostia lähetetä. */
export const NO_EMAIL_NOTICE = () => t("invite.no_email");
export const SENT_MARK_NOTICE = () => t("order.sent_mark");

/** CUSTOMER_REQUIRED: `detail.details.customer_org_ids` (usea jako → vastaanottaja on valittava). */
export function customerOrgIds(detail: unknown): string[] {
  const d = detail && typeof detail === "object" ? (detail as { details?: { customer_org_ids?: unknown } }).details : undefined;
  const ids = d?.customer_org_ids;
  return Array.isArray(ids) ? ids.filter((x): x is string => typeof x === "string") : [];
}
export const UNVERIFIED_FI = () => t("invite.unverified");

/** Vaiheen 3 puhtaat apufunktiot (testattu): roolireititys, tilanapit, virhesyyt. */
import type { Blocker, MemberRole, OrderStatus, OrgInfo, OrgKind, QuoteRequestStatus, ShipmentStatus } from "@/types";

export type Surface = "staff" | "reseller" | "portal" | "production";
export type SectionKey = "design" | "requests" | "orders" | "resellers" | "customers" | "projects" | "summary" | "portal" | "production" | "approvals" | "claims";

/** Mihin näkymään organisaatiolaji ohjaa. Tuntematon laji → portaali (suppein oikeus). */
export function surfaceFor(org: Pick<OrgInfo, "kind" | "role"> | null): Surface | null {
  if (!org) return null;
  if (org.kind === "manufacturer") return org.role === "customer" ? "portal" : org.role === "production" ? "production" : "staff";
  if (org.kind === "reseller") return org.role === "customer" ? "portal" : "reseller";
  return "portal";
}

export const SECTIONS: Record<Surface, [SectionKey, string][]> = {
  staff: [["design", "Suunnittelu"], ["requests", "Tarjouspyynnöt"], ["orders", "Tilaukset"], ["production", "Tuotanto"], ["claims", "Reklamaatiot"], ["resellers", "Jälleenmyyjät"], ["customers", "Asiakkaat ja kutsut"]],
  reseller: [["customers", "Asiakkaat"], ["design", "Projektit"], ["requests", "Tarjouspyynnöt"], ["orders", "Tilaukset"], ["summary", "Provisiot"]],
  portal: [["portal", "Projektini"], ["requests", "Tarjouspyyntöni"], ["orders", "Tilaukset"], ["claims", "Reklamaatiot"]],
  production: [["production", "Tuotanto"]],
};

export const KIND_FI: Record<OrgKind, string> = { manufacturer: "Valmistaja", reseller: "Jälleenmyyjä", customer: "Asiakas" };
export const ROLE_FI: Record<MemberRole, string> = { owner: "Omistaja", designer: "Suunnittelija", viewer: "Katselija", customer: "Asiakas", production: "Tuotanto" };

export const QR_STATUS_FI: Record<QuoteRequestStatus, string> = { new: "Uusi", in_progress: "Käsittelyssä", quoted: "Tarjottu", closed: "Suljettu" };
export const QR_CLOSED_FI: Record<string, string> = { accepted: "Tarjous hyväksytty", rejected: "Tarjous hylätty", declined: "Valmistaja hylkäsi pyynnön", withdrawn: "Pyytäjä peruutti", other: "Muu syy" };
export const ORDER_STATUS_FI: Record<OrderStatus, string> = {
  draft: "Luonnos", confirmed: "Vahvistettu", in_production: "Tuotannossa", delivered: "Toimitettu", completed: "Valmis", cancelled: "Peruttu",
};
export const SHIPMENT_STATUS_FI: Record<ShipmentStatus, string> = { planned: "Suunniteltu", dispatched: "Lähetetty", delivered: "Toimitettu", cancelled: "Peruttu" };
export const INVITE_STATUS_FI = { pending: "Odottaa", accepted: "Hyväksytty", expired: "Vanhentunut", revoked: "Peruttu" } as const;

/** Tarjouspyynnön siirtymät valmistajalle (docs/PHASE3.md): aloita new → in_progress; sulje new|in_progress|quoted. */
export function requestActions(status: QuoteRequestStatus): ("start" | "close")[] {
  if (status === "new") return ["start", "close"];
  if (status === "in_progress" || status === "quoted") return ["close"];
  return [];
}

export type OrderAction = "confirm" | "start-work" | "mark-delivered" | "complete" | "cancel";
export const ORDER_ACTION_FI: Record<OrderAction, string> = {
  confirm: "Vahvista tilaus", "start-work": "Aloita tuotanto", "mark-delivered": "Merkitse toimitetuksi", complete: "Merkitse valmiiksi", cancel: "Peru tilaus",
};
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
export const SHIPMENT_ACTION_FI: Record<ShipmentAction, string> = { dispatch: "Merkitse lähetetyksi", deliver: "Merkitse toimitetuksi", cancel: "Peru toimitus" };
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
    return [b.code ? `[${b.code}]` : "", b.message ?? ""].filter(Boolean).join(" ") || "Tuntematon syy";
  });
}
export function blockerLine(b: Blocker): string { return [b.code ? `[${b.code}]` : "", b.message ?? ""].filter(Boolean).join(" ") || "Tuntematon syy"; }

export const MIN_PASSWORD = 10;
export function invitePasswordError(pw: string, pw2: string): string | null {
  if (pw.length < MIN_PASSWORD) return `Salasanan on oltava vähintään ${MIN_PASSWORD} merkkiä.`;
  if (pw !== pw2) return "Salasanat eivät täsmää.";
  return null;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "–" : d.toLocaleDateString("fi-FI");
}
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "–" : d.toLocaleString("fi-FI");
}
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
export const NO_EMAIL_NOTICE = "Sähköpostia ei lähetetä. Kopioi linkki ja toimita se vastaanottajalle itse. Linkki näytetään vain nyt; sitä ei voi hakea myöhemmin.";
export const SENT_MARK_NOTICE = "Merkintä ei lähetä mitään: tilausluonnosta ei toimiteta Vaaralle tai muille ulkoisille osapuolille. Se on pelkkä tilamerkintä.";

/** CUSTOMER_REQUIRED: `detail.details.customer_org_ids` (usea jako → vastaanottaja on valittava). */
export function customerOrgIds(detail: unknown): string[] {
  const d = detail && typeof detail === "object" ? (detail as { details?: { customer_org_ids?: unknown } }).details : undefined;
  const ids = d?.customer_org_ids;
  return Array.isArray(ids) ? ids.filter((x): x is string => typeof x === "string") : [];
}
export const UNVERIFIED_FI = "Sähköpostia ei vahvistettu";

/** Vaiheen 3 tyypit (docs/API.md "Vaihe 3"). Raha kokonaislukusentteinä (*_cents). */
export type OrgKind = "manufacturer" | "customer" | "reseller";
export type MemberRole = "owner" | "designer" | "viewer" | "customer" | "production";

export interface OrgInfo {
  id: string; name: string; kind: OrgKind; accepts_quote_requests: boolean; role: MemberRole;
  /** Vaihe 5 (GET /api/org): organisaation maa (ISO 3166-1 alpha-2), näyttövaluutta (ISO 4217, null = maan oletus), oletuskieli ja slug. */
  country?: string | null; display_currency?: string | null; language?: string | null; slug?: string | null;
}

export type InviteStatus = "pending" | "accepted" | "expired" | "revoked";
export interface Invitation {
  id: string; purpose: "customer" | "reseller" | "production"; kind: "individual" | "organization"; email: string; name: string | null;
  organization_name: string | null; project_id: string | null; customer_id: string | null; target_org_id: string | null;
  commission_pct: string | number | null; status: InviteStatus; expires_at: string; created_at: string;
  accepted_at: string | null; created_org_id: string | null;
  account_email_verified?: boolean | null; email_unverified_notice?: string | null;
  /** vain luontivastauksessa */
  token?: string; link?: string;
}
export interface InviteCreateBody {
  email: string; name?: string; purpose?: "customer" | "reseller" | "production"; kind?: "individual" | "organization"; organization_name?: string;
  project_id?: string; customer_id?: string; target_org_id?: string; commission_pct?: number; expires_days?: number;
}
export interface InvitePreview {
  purpose: "customer" | "reseller" | "production"; kind: "individual" | "organization"; email: string; name: string | null;
  organization_name: string | null; invited_by_organization: string | null; expires_at: string;
}

export interface Share { id: string; project_id: string; customer_org_id: string; customer_organization: string | null; role: string; created_at: string; revoked_at: string | null;
  customer_email_verified?: boolean | null; customer_email_unverified_notice?: string | null }
export interface Comment { id: string; project_id: string; author_kind: "staff" | "customer"; author_name: string; author_organization: string | null; body: string; created_at: string; customer_org_id?: string | null }

export interface PortalProject {
  id: string; name: string; status: string; current_version: number; owner_organization: string | null;
  shared_at: string | null; updated_at: string | null; quotations_count: number;
}

export type QuoteRequestStatus = "new" | "in_progress" | "quoted" | "closed";
export interface QuoteRequest {
  id: string; number: string; status: QuoteRequestStatus; status_label: string; project_id: string; project_name: string | null;
  version: number | null; message: string | null; customer_name: string | null; closed_reason: string | null;
  created_at: string; updated_at: string | null; closed_at: string | null; spec_hash?: string; quotation_id: string | null;
  requester_organization?: string | { id?: string; name?: string } | null; reseller?: { id: string; name: string } | null; assigned_to?: string | null;
  manufacturer?: { id: string; name: string } | null;
  requester_email_verified?: boolean | null; requester_email_unverified_notice?: string | null;
  quotation?: { id: string; number: string | number; status: string; total_excl_vat_eur?: number | string; total_incl_vat_eur?: number | string; contains_example_prices?: boolean; valid_until?: string | null } | null;
}
export interface QuoteRequestBody { project_id: string; manufacturer_org_id?: string; message?: string; customer_id?: string }

export type OrderStatus = "draft" | "confirmed" | "in_production" | "delivered" | "completed" | "cancelled";
export interface OrderEvent { id: string; kind: string; shipment_id: string | null; from_status: string | null; to_status: string | null; note: string | null; created_at: string }
export type ShipmentStatus = "planned" | "dispatched" | "delivered" | "cancelled";
export interface Shipment {
  id: string; order_id: string; status: ShipmentStatus; status_label: string; planned_date: string | null;
  delivery_address: Record<string, unknown> | null; tracking_note: string | null; dispatched_at: string | null; delivered_at: string | null;
  created_at: string; events: OrderEvent[];
}
export interface Blocker { code?: string; severity?: string; message?: string; entity_id?: string | null }
export interface Order {
  id: string; number: string; status: OrderStatus; status_label: string; project_id: string; quotation_id: string; quotation_number: string | null;
  version: number; currency: string; net_cents: number; vat_cents: number; gross_cents: number; contains_example_prices: boolean;
  example_price_notice: string | null; customer_name: string | null; delivery_address: Record<string, unknown> | null; notes: string | null; customer_notes?: string | null; internal_notes?: string | null;
  customer_email_verified?: boolean | null; customer_email_unverified_notice?: string | null; customer_org_id?: string | null;
  created_at: string; updated_at: string | null; confirmed_at: string | null; cancel_reason: string | null;
  shipments?: Shipment[]; events?: OrderEvent[];
  commission_pct?: string | number | null; commission_cents?: number | null;
  reseller?: { id: string; name: string } | null; purchase_order_id?: string | null; quote_request_id?: string | null;
  production_blocked?: boolean; production_blockers?: Blocker[];
}
export interface PurchaseDraftResult { order_id: string; purchase_order_id: string; number: string | number; status: string; sent: boolean }
export interface PurchaseOrder { id: string; project_id: string; number: string | number; status: "draft" | "stale" | "approved" | "sent"; sent: boolean; sent_at: string | null; approved_at: string | null }

export interface ResellerAgreement {
  id: string; manufacturer: { id: string; name: string }; reseller: { id: string; name: string };
  commission_pct: string; active: boolean; created_at: string; updated_at: string | null;
}
export interface ResellerSummary { orders: number; net_cents: number; commission_cents: number; currency: string }
export interface SalesReport {
  from: string; to: string; currency: string;
  resellers: { reseller_org_id: string; reseller: string; commission_pct: string | number; active: boolean; orders: number; net_cents: number; commission_cents: number }[];
  direct: { orders: number; net_cents: number };
  totals: { orders?: number; net_cents?: number; commission_cents?: number } & Record<string, unknown>;
}
export interface Customer { id: string; name: string; email: string | null; phone: string | null }
export interface ManufacturerRef { id: string; name: string }

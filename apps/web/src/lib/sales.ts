/** Vaiheen 3 API-kutsut (docs/API.md "Vaihe 3"). Listat palauttavat X-Total-Count-kokonaismäärän. */
import { request, requestFull, API_URL, getToken, ApiError } from "./api";
import type {
  Comment, Customer, InviteCreateBody, Invitation, InvitePreview, ManufacturerRef, Order, OrgInfo, PortalProject, PurchaseDraftResult,
  PurchaseOrder, QuoteRequest, QuoteRequestBody, ResellerAgreement, ResellerSummary, SalesReport, Share, Shipment,
  Quotation, GeneratedModel, BuildingSpec, Project,
} from "@/types";
import { t } from "@/i18n";

export const PAGE = 50;
export interface Paged<T> { items: T[]; total: number | null }

export function qs(o: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
export async function list<T>(path: string, params: Record<string, string | number | undefined | null> = {}, offset = 0, limit = PAGE): Promise<Paged<T>> {
  const { data, total } = await requestFull<T[]>("GET", `${path}${qs({ ...params, limit, offset })}`);
  return { items: data, total };
}
export const enc = encodeURIComponent;

export const getOrg = () => request<OrgInfo>("GET", "/api/org");
export const patchOrgSettings = (accepts_quote_requests: boolean) => request<OrgInfo>("PATCH", "/api/org/settings", { accepts_quote_requests });
export const listManufacturers = () => list<ManufacturerRef>("/api/manufacturers", {}, 0, 200);
export const listCustomers = () => request<Customer[]>("GET", "/api/customers");
export const createCustomer = (name: string, email?: string) => request<Customer>("POST", "/api/customers", { name, ...(email ? { email } : {}) });
export const listProjectsAll = () => request<Project[] | { projects: Project[] }>("GET", "/api/projects").then((r) => (Array.isArray(r) ? r : r.projects));

// kutsut
export const createInvitation = (b: InviteCreateBody) => request<Invitation>("POST", "/api/invitations", b);
export const listInvitations = (status: string | undefined, offset: number) => list<Invitation>("/api/invitations", { status }, offset);
export const revokeInvitation = (id: string) => request<void>("DELETE", `/api/invitations/${enc(id)}`);
export const previewInvite = (token: string) => request<InvitePreview>("GET", `/api/invite/${enc(token)}`);
export const acceptInvite = (token: string, password: string, display_name?: string) =>
  request<{ token: string; role: string }>("POST", `/api/invite/${enc(token)}/accept`, { password, ...(display_name ? { display_name } : {}) });

// jako ja kommentit
export const listShares = (pid: string) => request<Share[]>("GET", `/api/projects/${enc(pid)}/shares`);
export const createShare = (pid: string, customer_org_id: string) => request<Share>("POST", `/api/projects/${enc(pid)}/shares`, { customer_org_id });
export const revokeShare = (pid: string, sid: string) => request<void>("DELETE", `/api/projects/${enc(pid)}/shares/${enc(sid)}`);
export const listComments = (pid: string, portal: boolean, offset = 0, customerOrgId?: string) =>
  list<Comment>(`/api/${portal ? "portal/" : ""}projects/${enc(pid)}/comments`, portal ? {} : { customer_org_id: customerOrgId }, offset);
/** Henkilökunta: customer_org_id = ketju (pakollinen, kun projekti on jaettu usealle; muuten 422 CUSTOMER_REQUIRED). */
export const addComment = (pid: string, portal: boolean, body: string, customerOrgId?: string) =>
  request<Comment>("POST", `/api/${portal ? "portal/" : ""}projects/${enc(pid)}/comments`, { body, ...(!portal && customerOrgId ? { customer_org_id: customerOrgId } : {}) });

// portaali
export const listPortalProjects = (offset = 0) => list<PortalProject>("/api/portal/projects", {}, offset);
export const getPortalProject = (id: string) => request<{ project: { id: string; name: string }; spec: BuildingSpec; version: number; role: string }>("GET", `/api/portal/projects/${enc(id)}`);
export const getPortalModel = (id: string) => request<GeneratedModel>("GET", `/api/portal/projects/${enc(id)}/model`);
export const listPortalQuotations = (id: string, offset = 0) => list<Quotation>(`/api/portal/projects/${enc(id)}/quotations`, {}, offset);
export const portalQuotationAction = (pid: string, qid: string, action: "accept" | "reject", opts: { note?: string; ack?: boolean }) =>
  request<Quotation>("POST", `/api/portal/projects/${enc(pid)}/quotations/${enc(qid)}/${action}`,
    { ...(opts.note ? { note: opts.note } : {}), ...(action === "accept" && opts.ack ? { acknowledge_example_prices: true } : {}) });
export const portalPdfUrl = (pid: string, qid: string) => `${API_URL}/api/portal/projects/${enc(pid)}/quotations/${enc(qid)}/pdf`;

// tarjouspyynnöt
export const createQuoteRequest = (b: QuoteRequestBody) => request<QuoteRequest>("POST", "/api/quote-requests", b);
export const listQuoteRequests = (status: string | undefined, offset: number) => list<QuoteRequest>("/api/quote-requests", { status }, offset);
export const startQuoteRequest = (id: string) => request<QuoteRequest>("POST", `/api/quote-requests/${enc(id)}/start`);
export const closeQuoteRequest = (id: string, reason: "declined" | "other", note?: string) =>
  request<QuoteRequest>("POST", `/api/quote-requests/${enc(id)}/close`, { reason, ...(note ? { note } : {}) });
export const withdrawQuoteRequest = (id: string) => request<QuoteRequest>("POST", `/api/quote-requests/${enc(id)}/withdraw`);

// tilaukset
export const createOrder = (pid: string, qid: string, body: { delivery_address?: Record<string, string>; customer_name?: string; notes?: string }) =>
  request<Order>("POST", `/api/projects/${enc(pid)}/quotations/${enc(qid)}/order`, body);
export const listOrders = (status: string | undefined, offset: number) => list<Order>("/api/orders", { status }, offset);
export const getOrder = (id: string) => request<Order>("GET", `/api/orders/${enc(id)}`);
export const orderAction = (id: string, action: string, body?: { note?: string; acknowledge_example_prices?: boolean }) =>
  request<Order>("POST", `/api/orders/${enc(id)}/${action}`, body ?? {});
export const createPurchaseDraft = (id: string, body: { delivery_address?: string; notes?: string }) =>
  request<PurchaseDraftResult>("POST", `/api/orders/${enc(id)}/purchase-order-draft`, body);
export const approvePurchaseOrder = (id: string) => request<PurchaseOrder>("POST", `/api/purchase-orders/${enc(id)}/approve`);
export const markPurchaseOrderSent = (id: string) => request<PurchaseOrder>("POST", `/api/purchase-orders/${enc(id)}/mark-sent`);
export const listProjectPurchaseOrders = (pid: string) => request<PurchaseOrder[]>("GET", `/api/projects/${enc(pid)}/purchase-orders`);
export const listShipments = (oid: string) => request<Shipment[]>("GET", `/api/orders/${enc(oid)}/shipments`);
export const createShipment = (oid: string, b: { planned_date?: string; tracking_note?: string }) => request<Shipment>("POST", `/api/orders/${enc(oid)}/shipments`, b);
export const shipmentAction = (oid: string, sid: string, action: "dispatch" | "deliver" | "cancel", note?: string) =>
  request<Shipment>("POST", `/api/orders/${enc(oid)}/shipments/${enc(sid)}/${action}`, note ? { note } : {});

// jälleenmyyjät
export const listResellers = (offset = 0) => list<ResellerAgreement>("/api/resellers", {}, offset);
export const patchReseller = (id: string, b: { commission_pct?: string | number; active?: boolean }) => request<ResellerAgreement>("PATCH", `/api/resellers/${enc(id)}`, b);
export const resellerSummary = (from?: string, to?: string) => request<ResellerSummary>("GET", `/api/resellers/summary${qs({ from, to })}`);
export const salesReport = (from?: string, to?: string) => request<SalesReport>("GET", `/api/reports/reseller-sales${qs({ from, to })}`);

/** Lataa portaalin PDF (Bearer) ja avaa sen uudessa välilehdessä/tallentaa. */
export async function downloadPortalPdf(url: string, filename: string): Promise<void> {
  const tok = getToken();
  let res: Response;
  try { res = await fetch(url, { headers: tok ? { Authorization: `Bearer ${tok}` } : {} }); } catch { throw new ApiError(0, "NETWORK", t("err.network")); }
  if (!res.ok) throw new ApiError(res.status, `HTTP_${res.status}`, t("salesapi.pdf_n_lataus_epaonnistui", { status: res.status }));
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

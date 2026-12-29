import { formatApiError } from "./errors";
import { getLocale, t } from "@/i18n";
import type {
  Page, Quotation, QuotationAction, QuotationCreateBody, QuotationPatchBody, QuotationVariant,
  ChatResponse, Library, Materials, Project, ProjectDetail, ToolName, ToolResult, VersionEntry,
  GeneratedModel, ComponentItem, ComponentPage, ComponentQuery, TemplatesResponse,
} from "@/types";
import { buildComponentQuery } from "./components";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const FORCE_MOCK = process.env.NEXT_PUBLIC_MOCK === "1";
const TOKEN_KEY = "lappilog.token";

/** Tyypitetty virhe. code vastaa API:n `detail.code`-kenttää tai on paikallinen (NETWORK, UNAUTHORIZED ...). */
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail?: unknown) {
    super(message);
    this.name = "ApiError";
  }
  get isLocked() { return this.status === 409 && this.code === "LOCKED_FIELD"; }
  get isNetwork() { return this.status === 0; }
  get isStale() { return this.code === "STALE"; }
}

/** Accept-Language: valittu kieli ensin, sitten en ja fi varalle (palvelin voi lokalisoida viestit ja PDF:t). */
export function acceptLanguage(): string {
  const l = getLocale();
  return [l, "en;q=0.5", "fi;q=0.3"].filter((v, i, a) => a.findIndex((x) => x.split(";")[0] === v.split(";")[0]) === i).join(", ");
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}
export function setToken(t: string | null) {
  if (typeof window === "undefined") return;
  if (t) window.localStorage.setItem(TOKEN_KEY, t); else window.localStorage.removeItem(TOKEN_KEY);
}

async function parseError(res: Response): Promise<ApiError> {
  let code = `HTTP_${res.status}`;
  let message = `${t("err.server_prefix")} (${res.status})`;
  let detail: unknown;
  try {
    const body = await res.json();
    detail = body?.detail;
    if (detail && typeof detail === "object" && "code" in detail) {
      const d = detail as { code?: string; message?: string };
      code = d.code ?? code;
      message = d.message ?? message;
    } else if (typeof detail === "string") message = detail;
  } catch { /* ei JSON-runkoa */ }
  if (res.status === 401 && code.startsWith("HTTP_")) code = "UNAUTHORIZED";
  return new ApiError(res.status, code, formatApiError(res.status, code, message, detail), detail);
}

/** anonymous: ei Bearer-tunnusta (julkiset reitit); headers: lisäotsakkeet (esim. X-Embed-Session). */
export interface RequestOpts { anonymous?: boolean; headers?: Record<string, string> }

export async function requestFull<T>(method: string, path: string, body?: unknown, opts?: RequestOpts): Promise<{ data: T; total: number | null }> {
  const headers: Record<string, string> = { "Accept-Language": acceptLanguage(), ...(opts?.headers ?? {}) };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const tok = opts?.anonymous ? null : getToken();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "NETWORK", t("err.network"));
  }
  if (!res.ok) throw await parseError(res);
  const th = res.headers.get("X-Total-Count");
  const total = th != null && th !== "" && Number.isFinite(Number(th)) ? Number(th) : null;
  if (res.status === 204) return { data: undefined as T, total };
  return { data: (await res.json()) as T, total };
}

export async function request<T>(method: string, path: string, body?: unknown, opts?: RequestOpts): Promise<T> {
  return (await requestFull<T>(method, path, body, opts)).data;
}

export type ExportKind = "logs.csv" | "cutting.csv" | "report.pdf" | "model.json" | "purchase-order-draft.pdf" | "site-plan.svg" | "site-plan.pdf" | "model.ifc" | "permit-drawings.pdf" | "wall-drawings.pdf" | "structural-brief.pdf" | "materials.xlsx";

/** Yhteinen rajapinta, jonka sekä oikea API että mock toteuttavat. */
export interface Backend {
  readonly mock: boolean;
  login(email: string, password: string): Promise<{ token: string }>;
  listProjects(): Promise<Project[]>;
  createProject(name: string, template?: "test_building" | "empty"): Promise<Project>;
  getProject(id: string): Promise<ProjectDetail>;
  getModel(id: string): Promise<GeneratedModel>;
  getMaterials(id: string): Promise<Materials>;
  getVersions(id: string): Promise<VersionEntry[]>;
  restoreVersion(id: string, version: number): Promise<ToolResult>;
  undo(id: string): Promise<ToolResult>;
  redo(id: string): Promise<ToolResult>;
  callTool(id: string, tool: ToolName, args: Record<string, unknown>): Promise<ToolResult>;
  chat(id: string, message: string): Promise<ChatResponse>;
  getLibrary(manufacturer: string): Promise<Library>;
  listComponents(q: ComponentQuery): Promise<ComponentPage>;
  getComponent(id: string): Promise<ComponentItem>;
  listTemplates(): Promise<TemplatesResponse>;
  createProjectFromTemplate(name: string, templateId: string, params?: Record<string, number | string>): Promise<Project>;
  listQuotations(id: string, variant?: QuotationVariant, paging?: { limit?: number; offset?: number }): Promise<Page<Quotation>>;
  createQuotation(id: string, body: QuotationCreateBody): Promise<Quotation>;
  getQuotation(id: string, qid: string, variant?: QuotationVariant): Promise<Quotation>;
  patchQuotation(id: string, qid: string, body: QuotationPatchBody): Promise<Quotation>;
  quotationAction(id: string, qid: string, action: QuotationAction, opts?: { note?: string; acknowledgeExamplePrices?: boolean; customerOrgId?: string }): Promise<Quotation>;
  quotationPdfUrl(id: string, qid: string, variant: QuotationVariant): string;
  exportUrl(id: string, kind: ExportKind): string;
}

const P = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const realBackend: Backend = {
  mock: false,
  login: (email, password) => request("POST", "/api/auth/login", { email, password }),
  listProjects: async () => {
    const r = await request<Project[] | { projects: Project[] }>("GET", "/api/projects");
    return Array.isArray(r) ? r : r.projects;
  },
  createProject: (name, template = "test_building") => request("POST", "/api/projects", { name, template }),
  getProject: (id) => request("GET", P(id)),
  getModel: (id) => request("GET", `${P(id)}/model`),
  getMaterials: (id) => request("GET", `${P(id)}/materials`),
  getVersions: async (id) => {
    const r = await request<VersionEntry[] | { versions: VersionEntry[] }>("GET", `${P(id)}/versions`);
    return Array.isArray(r) ? r : r.versions;
  },
  restoreVersion: (id, n) => request("POST", `${P(id)}/versions/${n}/restore`),
  undo: (id) => request("POST", `${P(id)}/undo`),
  redo: (id) => request("POST", `${P(id)}/redo`),
  callTool: (id, tool, args) => request("POST", `${P(id)}/tools/${tool}`, args),
  chat: (id, message) => request("POST", `${P(id)}/chat`, { message }),
  getLibrary: (m) => request("GET", `/api/library/${encodeURIComponent(m)}`),
  listComponents: (q) => request("GET", `/api/components?${buildComponentQuery(q)}`),
  getComponent: async (id) => (await request<{ item: ComponentItem; library_category?: string }>("GET", `/api/components/${encodeURIComponent(id)}`)).item,
  listTemplates: () => request("GET", "/api/templates"),
  createProjectFromTemplate: (name, templateId, params) =>
    request("POST", "/api/projects", { name, from_template: templateId, ...(params && Object.keys(params).length ? { template_params: params } : {}) }),
  listQuotations: async (id, variant, paging) => {
    const q = new URLSearchParams();
    if (variant) q.set("variant", variant);
    if (paging?.limit != null) q.set("limit", String(paging.limit));
    if (paging?.offset != null) q.set("offset", String(paging.offset));
    const qs = q.toString();
    const { data: r, total } = await requestFull<Quotation[] | { quotations: Quotation[] }>("GET", `${P(id)}/quotations${qs ? `?${qs}` : ""}`);
    return { items: Array.isArray(r) ? r : r.quotations, total };
  },
  createQuotation: (id, body) => request("POST", `${P(id)}/quotations`, body),
  getQuotation: (id, qid, variant) => request("GET", `${P(id)}/quotations/${encodeURIComponent(qid)}${variant ? `?variant=${variant}` : ""}`),
  patchQuotation: (id, qid, body) => request("PATCH", `${P(id)}/quotations/${encodeURIComponent(qid)}`, body),
  quotationAction: (id, qid, action, opts) => {
    const body: Record<string, unknown> = {};
    if (opts?.note) body.note = opts.note;
    if (action === "accept" && opts?.acknowledgeExamplePrices) body.acknowledge_example_prices = true;
    if (action === "send" && opts?.customerOrgId) body.customer_org_id = opts.customerOrgId;
    return request("POST", `${P(id)}/quotations/${encodeURIComponent(qid)}/${action}`, action === "accept" || action === "reject" || opts?.note || Object.keys(body).length ? body : undefined);
  },
  quotationPdfUrl: (id, qid, variant) => `${API_URL}${P(id)}/quotations/${encodeURIComponent(qid)}/pdf?variant=${variant}`,
  exportUrl: (id, kind) => `${API_URL}${P(id)}/export/${kind}`,
};

/** Lataa suojatun viennin (Bearer-tunnus) ja tallentaa tiedostona. */
export async function downloadExport(url: string, filename: string): Promise<void> {
  const tok = getToken();
  let res: Response;
  try {
    res = await fetch(url, { headers: { "Accept-Language": acceptLanguage(), ...(tok ? { Authorization: `Bearer ${tok}` } : {}) } });
  } catch {
    throw new ApiError(0, "NETWORK", t("err.network"));
  }
  if (!res.ok) throw await parseError(res);
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/** Staging-demo: salasanaton kirjautuminen, jos taustapalvelu sallii (DEMO_AUTOLOGIN, ei koskaan tuotannossa).
 *  Palauttaa tokenin tai null. Virheet niellään: silloin näytetään tavallinen kirjautumislomake. */
export async function demoLogin(): Promise<string | null> {
  try {
    const info = await request<{ enabled: boolean }>("GET", "/api/auth/demo");
    if (!info.enabled) return null;
    const { token } = await request<{ token: string }>("POST", "/api/auth/demo-login");
    return token ?? null;
  } catch { return null; }
}

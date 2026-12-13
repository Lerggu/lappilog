/**
 * Vaihe 5 API-kutsut (docs/PHASE5.md, docs/API.md "Vaihe 5"). Reitit on koottu yhteen paikkaan (P5).
 * Julkiset reitit (brändi, hakemisto, upotus) kutsutaan ilman Bearer-tunnusta.
 */
import { API_URL, ApiError, request, requestFull } from "./api";
import { sanitizeBrand } from "./brand";
import { qs } from "./sales";
import type {
  Brand, BrandAdmin, BrandPatch, CountryProfile, EmbedLeadBody, EmbedLeadResult, EmbedSettings, MarketplaceManufacturer,
  MarketplaceProfile, MarketplaceProfilePatch, OrgLocale, OrgLocalePatch,
} from "@/types/phase5";
import type { BuildingSpec, GeneratedModel, ManufacturerRef } from "@/types";

export const P5 = {
  brand: "/api/branding", // GET ?domain= | ?slug= (täsmälleen yksi; julkinen)
  orgBranding: "/api/org/branding", // GET (owner/designer), PATCH (owner)
  orgLogo: "/api/org/branding/logo", // POST {content_type, data_base64}, DELETE
  orgEmbed: "/api/org/embed", // GET (valmistajan editor), PATCH (valmistajan owner)
  orgLocale: "/api/org/locale", // GET, PATCH (owner)
  orgMarketplace: "/api/org/marketplace-profile",
  countries: "/api/countries", // julkinen
  publicManufacturers: "/api/public/manufacturers", // julkinen: ?country=&language=&q=
  manufacturers: "/api/manufacturers", // kirjautunut asiakas/jälleenmyyjä: ?country=
  embedPublic: (slug: string) => `/api/public/orgs/${encodeURIComponent(slug)}/embed`,
  embedSessions: (slug: string) => `/api/public/embed/${encodeURIComponent(slug)}/sessions`,
  embedSession: (slug: string) => `/api/public/embed/${encodeURIComponent(slug)}/session`,
} as const;

export const EMBED_SESSION_HEADER = "X-Embed-Session";

/** Julkinen brändi domainin tai org-slugin perusteella; ei brändiä (404/virhe) → null. */
export async function fetchBrand(by: { domain?: string; slug?: string }): Promise<Brand | null> {
  if ((by.domain ? 1 : 0) + (by.slug ? 1 : 0) !== 1) return null;
  try {
    return sanitizeBrand(await request<unknown>("GET", `${P5.brand}${qs({ domain: by.domain, slug: by.slug })}`, undefined, { anonymous: true }));
  } catch (e) {
    if (e instanceof ApiError) return null;
    throw e;
  }
}

export const getOrgBranding = () => request<BrandAdmin>("GET", P5.orgBranding);
export const patchOrgBranding = (b: BrandPatch) => request<BrandAdmin>("PATCH", P5.orgBranding, b);
export const uploadOrgLogo = (content_type: "image/png" | "image/jpeg" | "image/webp", data_base64: string) => request<BrandAdmin>("POST", P5.orgLogo, { content_type, data_base64 });
export const deleteOrgLogo = () => request<BrandAdmin>("DELETE", P5.orgLogo);
export const getOrgEmbed = () => request<EmbedSettings>("GET", P5.orgEmbed);
export const patchOrgEmbed = (b: { enabled?: boolean; allowed_origins?: string[] }) => request<EmbedSettings>("PATCH", P5.orgEmbed, b);
export const getOrgLocale = () => request<OrgLocale>("GET", P5.orgLocale);
export const patchOrgLocale = (b: OrgLocalePatch) => request<OrgLocale>("PATCH", P5.orgLocale, b);
export const getMarketplaceProfile = () => request<MarketplaceProfile>("GET", P5.orgMarketplace);
export const patchMarketplaceProfile = (b: MarketplaceProfilePatch) => request<MarketplaceProfile>("PATCH", P5.orgMarketplace, b);

export async function listCountries(): Promise<CountryProfile[]> {
  const r = await request<{ countries?: CountryProfile[] }>("GET", P5.countries, undefined, { anonymous: true });
  return Array.isArray(r.countries) ? r.countries : [];
}

const strOrNull = (v: unknown) => (typeof v === "string" && v ? v : null);
const strList = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

/** Julkinen hakemistorivi → yhteinen muoto (id puuttuu: julkinen rajapinta ei paljasta organisaation id:tä). */
export function normalizePublicManufacturer(x: unknown): MarketplaceManufacturer | null {
  if (!x || typeof x !== "object") return null;
  const o = x as Record<string, unknown>;
  const name = strOrNull(o.name);
  if (!name) return null;
  return {
    id: strOrNull(o.id), slug: strOrNull(o.slug), name, country: strOrNull(o.country), ships_to_countries: strList(o.ships_to_countries),
    languages: strList(o.languages), accepts_quote_requests: o.accepts_quote_requests !== false, logo_url: strOrNull(o.logo_url),
    description: strOrNull(o.description), website: strOrNull(o.website),
  };
}
/** Kirjautuneen käyttäjän valmistajalista (GET /api/manufacturers) → yhteinen muoto. */
export function normalizeOwnManufacturer(x: unknown): MarketplaceManufacturer | null {
  const m = normalizePublicManufacturer(x);
  return m ? { ...m, id: strOrNull((x as Record<string, unknown>).id), accepts_quote_requests: true } : null;
}
/** Yhdistää listat slugin mukaan: kirjautuneen lista määrää joukon (vain ne, joille voi lähettää pyynnön), julkinen täydentää kuvauksen ja logon. */
export function mergeManufacturers(own: MarketplaceManufacturer[], pub: MarketplaceManufacturer[]): MarketplaceManufacturer[] {
  const bySlug = new Map(pub.filter((p) => p.slug).map((p) => [p.slug as string, p]));
  return own.map((m) => {
    const p = m.slug ? bySlug.get(m.slug) : undefined;
    return p ? { ...m, description: p.description, website: p.website, logo_url: p.logo_url, languages: m.languages.length ? m.languages : p.languages } : m;
  });
}

/** Hakemisto kirjautuneelle (id mukana tarjouspyyntöä varten) + julkinen täydennys (kuvaus, logo). Julkisen haun virhe ei estä listaa. */
export async function listMarketplace(f: { country?: string; language?: string }): Promise<{ items: MarketplaceManufacturer[]; total: number | null }> {
  const [own, pub] = await Promise.all([
    requestFull<unknown[]>("GET", `${P5.manufacturers}${qs({ country: f.country, limit: 200 })}`),
    request<unknown[]>("GET", `${P5.publicManufacturers}${qs({ country: f.country, language: f.language, limit: 100 })}`, undefined, { anonymous: true }).catch(() => [] as unknown[]),
  ]);
  const ownItems = (Array.isArray(own.data) ? own.data : []).map(normalizeOwnManufacturer).filter((m): m is MarketplaceManufacturer => !!m);
  const pubItems = (Array.isArray(pub) ? pub : []).map(normalizePublicManufacturer).filter((m): m is MarketplaceManufacturer => !!m);
  return { items: mergeManufacturers(ownItems, pubItems), total: own.total };
}
export const manufacturerRef = (m: MarketplaceManufacturer): ManufacturerRef | null => (m.id ? { id: m.id, name: m.name } : null);

// ---- upotettu suunnittelija (anonyymi sessio; token otsakkeessa X-Embed-Session)
export interface EmbedSessionState { version: number; spec: BuildingSpec; model: GeneratedModel; issues: unknown[]; limits: { expires_at: string; locked: boolean; tool_calls_used: number; tool_calls_max: number | null } }
export interface EmbedSessionCreated extends EmbedSessionState { session_token: string; header: string; language: string }
const anon = (token?: string) => ({ anonymous: true, headers: token ? { [EMBED_SESSION_HEADER]: token } : undefined });
export const createEmbedSession = (slug: string, language: string) => request<EmbedSessionCreated>("POST", P5.embedSessions(slug), { language }, anon());
export const getEmbedSession = (slug: string, token: string) => request<EmbedSessionState>("GET", P5.embedSession(slug), undefined, anon(token));
export const callEmbedTool = (slug: string, token: string, tool: string, args: Record<string, unknown>) =>
  request<EmbedSessionState & { ok?: boolean }>("POST", `${P5.embedSession(slug)}/tools/${encodeURIComponent(tool)}`, args, anon(token));
export const submitEmbedLead = (slug: string, token: string, body: EmbedLeadBody) =>
  request<EmbedLeadResult>("POST", `${P5.embedSession(slug)}/quote-request`, body, anon(token));
export const getEmbedConfig = (slug: string) => request<EmbedSettings>("GET", P5.embedPublic(slug), undefined, { anonymous: true });

/** Absoluuttinen logo-URL (suhteellinen → API-origin). */
export const absoluteUrl = (u: string | null | undefined) => (u ? (u.startsWith("/") ? `${API_URL}${u}` : u) : null);

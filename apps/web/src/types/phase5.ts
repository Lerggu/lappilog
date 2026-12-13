/** Vaihe 5: kansainvälistyminen, white label, upotus ja markkinapaikka (sopimus: docs/PHASE5.md ja docs/API.md "Vaihe 5"). */

/** Julkinen brändi (GET /api/branding?domain=|slug=). Värit hex (#rgb/#rrggbb) tai null = oletus. */
export interface Brand {
  slug: string | null;
  name: string;
  logo_url: string | null;
  primary_color: string | null;
  secondary_color: string | null;
  accent_color: string | null;
  language: string | null;
  country: string | null;
  embed_enabled: boolean;
}

/** Omistajan/suunnittelijan brändinäkymä (GET/PATCH /api/org/branding). */
export interface BrandAdmin {
  slug: string | null; custom_domain: string | null; custom_domain_verified: boolean;
  brand_name: string | null; logo_url: string | null; logo_uploaded: boolean; logo_content_type: string | null; logo_path: string | null;
  primary_color: string | null; secondary_color: string | null; accent_color: string | null;
  email_signature: string | null; published: boolean;
}
export type BrandPatch = Partial<Pick<BrandAdmin, "slug" | "custom_domain" | "brand_name" | "logo_url" | "primary_color" | "secondary_color" | "accent_color" | "email_signature" | "published">>;

export interface EmbedSettings { slug: string | null; enabled: boolean; allowed_origins: string[]; csp_frame_ancestors: string; cors_allowed_origins: string[] }

export interface OrgLocale { language: string; country: string | null; display_currency: string | null; effective_display_currency: string; country_profile_available: boolean }
export type OrgLocalePatch = Partial<Pick<OrgLocale, "language" | "country" | "display_currency">>;

export interface MarketplaceProfile { listed: boolean; description: string | null; website: string | null; ships_to_countries: string[]; languages: string[]; accepts_quote_requests: boolean; country: string | null; slug: string | null }
export type MarketplaceProfilePatch = Partial<Pick<MarketplaceProfile, "listed" | "description" | "website" | "ships_to_countries" | "languages">>;

/** Maaprofiili (GET /api/countries). Rakennusmääräyksiä ei ole; ALV-kanta on alustava (status). */
export interface CountryProfile {
  code: string; name: string; currency: string; default_language: string;
  vat?: { standard_pct: string | null; status: string };
}

/** Hakemistorivi: authenticated GET /api/manufacturers (id) yhdistettynä julkiseen GET /api/public/manufacturers (kuvaus, logo). */
export interface MarketplaceManufacturer {
  id: string | null;
  slug: string | null;
  name: string;
  country: string | null;
  ships_to_countries: string[];
  languages: string[];
  accepts_quote_requests: boolean;
  logo_url: string | null;
  description: string | null;
  website: string | null;
}

/** Upotuksen tarjouspyyntö (POST /api/public/embed/{slug}/session/quote-request). Ei hintoja. */
export interface EmbedLeadBody { name: string; email: string; phone?: string; message?: string; country?: string; language?: string; consent: boolean }
export interface EmbedLeadResult { status: string; reference: string; created_at: string }

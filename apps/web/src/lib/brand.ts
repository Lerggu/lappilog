/** White label: brändin validointi ja CSS-muuttujat (puhdas, testattu). Käyttäjän syöttämää väriä ei koskaan viedä CSS:ään validoimatta (CSS-injektion esto). */
import type { Brand } from "@/types/phase5";

const HEX_RE = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;
export const isHexColor = (v: unknown): v is string => typeof v === "string" && HEX_RE.test(v.trim());
export const normalizeHex = (v: string): string => {
  const h = v.trim().toLowerCase();
  return h.length === 4 ? `#${h[1]}${h[1]}${h[2]}${h[2]}${h[3]}${h[3]}` : h;
};

export const DEFAULT_PRIMARY = "#047857"; // emerald-700 (nykyinen oletus)
export const DEFAULT_SECONDARY = "#1e293b"; // slate-800 (päävalikko)

/** Suhteellinen luminanssi (WCAG) → luettava tekstiväri taustalle. */
export function textOn(hex: string): "#ffffff" | "#0f172a" {
  const h = normalizeHex(hex).slice(1);
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const L = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return L > 0.4 ? "#0f172a" : "#ffffff";
}

/** Palvelimen vastaus → turvallinen Brand (tuntemattomat kentät pois, virheelliset värit null). Tukee `colors`-sisäkkäisiä ja litteitä kenttiä. */
export function sanitizeBrand(raw: unknown): Brand | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const colors = (o.colors && typeof o.colors === "object" ? o.colors : {}) as Record<string, unknown>;
  const color = (...c: unknown[]) => { const v = c.find((x) => isHexColor(x)) as string | undefined; return v ? normalizeHex(v) : null; };
  const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);
  const name = str(o.name) ?? str(o.brand_name);
  if (!name) return null;
  const logo = str(o.logo_url);
  return {
    slug: str(o.slug),
    name,
    logo_url: logo && safeLogoUrl(logo) ? logo : null,
    primary_color: color(o.primary_color, colors.primary),
    secondary_color: color(o.secondary_color, colors.secondary),
    accent_color: color(o.accent_color, colors.accent),
    language: str(o.language),
    country: str(o.country),
    embed_enabled: o.embed_enabled === true,
  };
}

/** Logo: vain https-, http-(localhost), data:image/(png|jpeg|webp|svg+xml)- tai suhteellinen /-URL. Ei javascript:-URL:eja. */
export function safeLogoUrl(u: string): boolean {
  if (u.startsWith("/") && !u.startsWith("//")) return true;
  if (/^data:image\/(png|jpeg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$/.test(u)) return true;
  try {
    const x = new URL(u);
    return x.protocol === "https:" || (x.protocol === "http:" && (x.hostname === "localhost" || x.hostname === "127.0.0.1"));
  } catch { return false; }
}

/** Brändi → CSS-muuttujat (:root). Vain validoidut värit. */
export function brandCssVars(b: Pick<Brand, "primary_color" | "secondary_color"> | null): Record<string, string> {
  const primary = b?.primary_color && isHexColor(b.primary_color) ? normalizeHex(b.primary_color) : DEFAULT_PRIMARY;
  const secondary = b?.secondary_color && isHexColor(b.secondary_color) ? normalizeHex(b.secondary_color) : DEFAULT_SECONDARY;
  return {
    "--brand-primary": primary,
    "--brand-on-primary": textOn(primary),
    "--brand-secondary": secondary,
    "--brand-on-secondary": textOn(secondary),
  };
}

/** Upotuksen sallittu origin: https://host[:port] tai http://localhost[:port]; ei polkua, kyselyä, jokerimerkkejä tai tunnuksia. */
export function isValidOrigin(v: string): boolean {
  const s = v.trim();
  if (!/^https?:\/\/[A-Za-z0-9.-]+(?::\d{1,5})?$/.test(s)) return false;
  try {
    const u = new URL(s);
    if (u.origin !== s.toLowerCase().replace(/\/$/, "") && u.origin !== s) return false;
    return u.protocol === "https:" || u.hostname === "localhost" || u.hostname === "127.0.0.1";
  } catch { return false; }
}
export function parseOrigins(text: string): { origins: string[]; invalid: string[] } {
  const parts = text.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
  const origins: string[] = [], invalid: string[] = [];
  for (const p of parts) (isValidOrigin(p) ? origins : invalid).push(p);
  return { origins: Array.from(new Set(origins.map((o) => new URL(o).origin))), invalid };
}

/** Verkkotunnus (ei skeemaa/polkua), esim. suunnittelu.example.fi. */
export const isValidDomain = (v: string) => /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$/i.test(v.trim());

/** frame-ancestors-arvo upotukselle: tyhjä/virheellinen lista → 'none' (fail closed); vain validoidut originit. */
export function frameAncestors(origins: readonly string[] | null | undefined): string {
  const ok = (origins ?? []).filter((o) => typeof o === "string" && isValidOrigin(o)).map((o) => new URL(o).origin);
  return ok.length ? `frame-ancestors ${Array.from(new Set(ok)).join(" ")}` : "frame-ancestors 'none'";
}

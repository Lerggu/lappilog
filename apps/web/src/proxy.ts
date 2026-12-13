import { NextResponse, type NextRequest } from "next/server";
import { apiOriginOf, buildCsp } from "@/lib/csp";
import { frameAncestors } from "@/lib/brand";

/**
 * Upotusreitti /embed/[slug]: organisaatiokohtainen frame-ancestors-allowlist (docs/PHASE5.md).
 * - Allowlist haetaan API:sta (julkinen brändivastaus, `embed_origins`) ja välimuistitetaan 60 s (virhe/ei käytössä 5 s).
 * - Fail closed: tuntematon slug, API-virhe, aikakatkaisu tai virheelliset originit → frame-ancestors 'none'.
 * - Vain validoidut originit (https://host[:port]; http vain localhost) päätyvät otsikkoon (frameAncestors).
 * - X-Frame-Options jätetään pois tältä reitiltä (config ei aseta sitä); kaikilla muilla reiteillä DENY.
 */
const TTL_MS = 60_000;
const cache = new Map<string, { at: number; ttl: number; origins: string[] }>();
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,62}$/i;

async function allowlist(slug: string, api: string): Promise<string[]> {
  const hit = cache.get(slug);
  if (hit && Date.now() - hit.at < hit.ttl) return hit.origins;
  let origins: string[] = [];
  let ttl = 5_000; // virhe/ei käytössä: lyhyt välimuisti, jotta käyttöönotto näkyy nopeasti
  try {
    // GET /api/public/orgs/{slug}/embed → { enabled, allowed_origins, csp_frame_ancestors, ... }; käytämme vain enabled + allowed_origins ja validoimme itse.
    const res = await fetch(`${api}/api/public/orgs/${encodeURIComponent(slug)}/embed`, { signal: AbortSignal.timeout(2500), cache: "no-store" });
    if (res.ok) {
      const body = (await res.json()) as { enabled?: unknown; allowed_origins?: unknown };
      if (body.enabled === true && Array.isArray(body.allowed_origins)) { origins = body.allowed_origins.filter((x): x is string => typeof x === "string"); ttl = TTL_MS; }
    }
  } catch { /* fail closed */ }
  if (cache.size > 500) cache.clear();
  cache.set(slug, { at: Date.now(), ttl, origins });
  return origins;
}

export async function proxy(req: NextRequest) {
  const m = req.nextUrl.pathname.match(/^\/embed\/([^/]+)/);
  const slug = m?.[1] ?? "";
  const apiUrl = process.env.INTERNAL_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
  const origins = SLUG_RE.test(slug) ? await allowlist(slug, apiUrl.replace(/\/$/, "")) : [];
  const res = NextResponse.next();
  res.headers.set("Content-Security-Policy", buildCsp({ apiOrigin: apiOriginOf(process.env.NEXT_PUBLIC_API_URL), isDev: process.env.NODE_ENV !== "production", frameAncestors: frameAncestors(origins) }));
  res.headers.delete("X-Frame-Options");
  return res;
}

export const config = { matcher: ["/embed/:path*"] };

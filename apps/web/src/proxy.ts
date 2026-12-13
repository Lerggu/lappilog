import { NextResponse, type NextRequest } from "next/server";
import { AllowlistCache, apiOriginOf, buildCsp, type Fetched } from "@/lib/csp";
import { frameAncestors } from "@/lib/brand";

/**
 * Upotusreitit /embed/[slug] ja /rakenna/[slug] (konfiguraattori; sama allowlist): organisaatiokohtainen frame-ancestors-allowlist (docs/PHASE5.md).
 * - Allowlist haetaan API:sta ja välimuistitetaan (AllowlistCache: LRU, negatiivinen välimuisti tuntemattomille slugeille,
 *   stale-while-error: API-virheessä/429:ssä käytetään viimeisintä hyvää arvoa, SEC-045).
 * - Haku kantaa jaetun salaisuuden `X-Internal-Token` (INTERNAL_API_TOKEN, vain ympäristöstä), jolloin API ei kuristaa sitä
 *   julkisella IP-rajalla. Ilman muuttujaa haku kuluttaa normaalia rajaa.
 * - Fail closed: tuntematon slug tai virhe ilman aiempaa hyvää arvoa, aikakatkaisu tai virheelliset originit → frame-ancestors 'none'.
 * - Vain validoidut originit (https://host[:port]; http vain localhost) päätyvät otsikkoon (frameAncestors).
 * - X-Frame-Options jätetään pois tältä reitiltä (config ei aseta sitä); kaikilla muilla reiteillä DENY.
 */
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,62}$/i;

async function fetchAllowlist(slug: string): Promise<Fetched> {
  const api = (process.env.INTERNAL_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
  const token = process.env.INTERNAL_API_TOKEN;
  const res = await fetch(`${api}/api/public/orgs/${encodeURIComponent(slug)}/embed`, {
    signal: AbortSignal.timeout(2500), cache: "no-store", headers: token ? { "X-Internal-Token": token } : undefined,
  });
  if (res.status === 404) return { kind: "missing" };
  if (!res.ok) return { kind: "error" };
  // { enabled, allowed_origins, csp_frame_ancestors, ... }; käytämme vain enabled + allowed_origins ja validoimme itse.
  const body = (await res.json()) as { enabled?: unknown; allowed_origins?: unknown };
  if (body.enabled === true && Array.isArray(body.allowed_origins)) return { kind: "ok", origins: body.allowed_origins.filter((x): x is string => typeof x === "string") };
  return { kind: "ok", origins: [] };
}

const allowlists = new AllowlistCache(fetchAllowlist);

export async function proxy(req: NextRequest) {
  const m = req.nextUrl.pathname.match(/^\/(?:embed|rakenna)\/([^/]+)/);
  const slug = m?.[1] ?? "";
  const origins = SLUG_RE.test(slug) ? await allowlists.get(slug) : [];
  const res = NextResponse.next();
  res.headers.set("Content-Security-Policy", buildCsp({ apiOrigin: apiOriginOf(process.env.NEXT_PUBLIC_API_URL), isDev: process.env.NODE_ENV !== "production", frameAncestors: frameAncestors(origins) }));
  res.headers.delete("X-Frame-Options");
  return res;
}

export const config = { matcher: ["/embed/:path*", "/rakenna/:path*"] };

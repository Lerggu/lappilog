/**
 * Content-Security-Policy ja frame-ancestors (SEC-013 + vaihe 5, docs/PHASE5.md "Upotus").
 * Puhdas funktio, jota käyttävät sekä next.config.ts (staattinen oletus: frame-ancestors 'none') että src/proxy.ts
 * (upotusreitti /embed/[slug]: organisaatiokohtainen allowlist, haetaan palvelimelta pyyntöhetkellä).
 */
export function apiOriginOf(url: string | undefined): string {
  try { return new URL(url ?? "http://localhost:8000").origin; } catch { return ""; }
}

export function buildCsp(o: { apiOrigin: string; isDev: boolean; frameAncestors?: string }): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'unsafe-inline'${o.isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    // logot: omasta originista, API:sta (brändin logo) ja data:/blob:
    `img-src 'self' data: blob: ${o.apiOrigin}`.trim(),
    "font-src 'self' data:",
    `connect-src 'self' ${o.apiOrigin}${o.isDev ? " ws: wss:" : ""}`.trim(),
    "worker-src 'self' blob:",
    "media-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    o.frameAncestors ?? "frame-ancestors 'none'",
    // vain kun API on HTTPS:ssä (paikallinen tuotantobuild http-API:lla toimii edelleen)
    ...(!o.isDev && o.apiOrigin.startsWith("https:") ? ["upgrade-insecure-requests"] : []),
  ].join("; ");
}

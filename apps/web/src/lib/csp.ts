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

/**
 * SEC-045: frame-ancestors-allowlistin välimuisti (proxy /embed/[slug]). Puhdas, testattava luokka.
 * - LRU (ei koko välimuistin tyhjennystä): hyvät arvot ja negatiiviset (tuntematon slug) erillisissä LRU-kartoissa, joten
 *   anonyymi slug-tulva täyttää vain negatiivisen kartan eikä syrjäytä aitojen tenanttien merkintöjä.
 * - Stale-while-error: API-virhe, 429 tai aikakatkaisu → viimeisin hyvä arvo (enintään staleMs vanha). Ilman hyvää arvoa
 *   fail closed (tyhjä lista → frame-ancestors 'none').
 * - Samanaikaiset haut samalle slugille yhdistetään (yksi API-kutsu).
 */
export type Fetched = { kind: "ok"; origins: string[] } | { kind: "missing" } | { kind: "error" };

export class AllowlistCache {
  private good = new Map<string, { at: number; origins: string[] }>();
  private neg = new Map<string, number>();
  private inflight = new Map<string, Promise<string[]>>();
  constructor(
    private fetcher: (slug: string) => Promise<Fetched>,
    private o: { goodTtlMs?: number; negTtlMs?: number; errTtlMs?: number; staleMs?: number; maxGood?: number; maxNeg?: number; now?: () => number } = {},
  ) {}
  private get now() { return this.o.now ?? Date.now; }
  private touch<V>(m: Map<string, V>, k: string, v: V, max: number) {
    m.delete(k); m.set(k, v);
    while (m.size > max) { const first = m.keys().next().value; if (first === undefined) break; m.delete(first); }
  }
  async get(rawSlug: string): Promise<string[]> {
    const slug = rawSlug.toLowerCase();
    const t = this.now();
    const g = this.good.get(slug);
    if (g && t - g.at < (this.o.goodTtlMs ?? 60_000)) { this.touch(this.good, slug, g, this.o.maxGood ?? 500); return g.origins; }
    const n = this.neg.get(slug);
    if (n !== undefined && t < n) return [];
    const pending = this.inflight.get(slug);
    if (pending) return pending;
    const p = this.refresh(slug, g).finally(() => this.inflight.delete(slug));
    this.inflight.set(slug, p);
    return p;
  }
  private async refresh(slug: string, g: { at: number; origins: string[] } | undefined): Promise<string[]> {
    let r: Fetched;
    try { r = await this.fetcher(slug); } catch { r = { kind: "error" }; }
    const t = this.now();
    if (r.kind === "ok") { this.neg.delete(slug); this.touch(this.good, slug, { at: t, origins: r.origins }, this.o.maxGood ?? 500); return r.origins; }
    if (r.kind === "missing") {
      this.good.delete(slug);   // organisaatio poistettu/julkaisu peruttu: ei vanhaa arvoa
      this.touch(this.neg, slug, t + (this.o.negTtlMs ?? 60_000), this.o.maxNeg ?? 5_000);
      return [];
    }
    // virhe: stale-while-error
    if (g && t - g.at < (this.o.staleMs ?? 3_600_000)) return g.origins;
    this.touch(this.neg, slug, t + (this.o.errTtlMs ?? 5_000), this.o.maxNeg ?? 5_000);
    return [];
  }
}

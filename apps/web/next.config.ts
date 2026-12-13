import type { NextConfig } from "next";
import { apiOriginOf, buildCsp } from "./src/lib/csp";

// Turvaotsikot (docs/SECURITY_REVIEW.md SEC-013). CSP on yhteensopiva Next.js:n (inline-käynnistysskriptit ilman
// nonceja → 'unsafe-inline' skripteille) ja React Three Fiberin kanssa (WebGL, blob:/data:-tekstuurit).
// connect-src sallii vain oman originin ja API:n (NEXT_PUBLIC_API_URL, luetaan build-aikana).
const isDev = process.env.NODE_ENV !== "production";
const apiOrigin = apiOriginOf(process.env.NEXT_PUBLIC_API_URL);

const csp = buildCsp({ apiOrigin, isDev });

// Kaikilla muilla reiteillä: upotus kielletty (CSP frame-ancestors 'none' + X-Frame-Options DENY).
// /embed/[slug]: staattinen oletus on sama 'none' (fail closed) ilman X-Frame-Options-otsikkoa; organisaatiokohtainen
// /rakenna/[slug] (konfiguraattori valmistajan tunnuksella): sama käytäntö kuin /embed/[slug]; /rakenna (oletusvalmistaja) ei ole upotettavissa.
// allowlist asetetaan src/proxy.ts:ssä pyyntöhetkellä (docs/PHASE5.md "Upotus ja frame-ancestors").
const commonHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self), payment=()" },
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

const nextConfig: NextConfig = {
  /* config options here */
  output: "standalone",
  // Rinnakkaiset buildit (esim. e2e omalla portilla) eivät ylikirjoita käynnissä olevaa .next-hakemistoa.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      { source: "/((?!embed/|embed$|rakenna/).*)", headers: [{ key: "Content-Security-Policy", value: csp }, { key: "X-Frame-Options", value: "DENY" }, ...commonHeaders] },
      { source: "/embed/:path*", headers: [{ key: "Content-Security-Policy", value: csp }, ...commonHeaders] },
      { source: "/rakenna/:path*", headers: [{ key: "Content-Security-Policy", value: csp }, ...commonHeaders] },
      { source: "/embed", headers: [{ key: "Content-Security-Policy", value: csp }, { key: "X-Frame-Options", value: "DENY" }, ...commonHeaders] },
    ];
  },
};

export default nextConfig;

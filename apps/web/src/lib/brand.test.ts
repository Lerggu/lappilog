import { describe, expect, it } from "vitest";
import { DEFAULT_PRIMARY, DEFAULT_SECONDARY, brandCssVars, frameAncestors, isHexColor, isValidDomain, isValidOrigin, normalizeHex, parseOrigins, safeLogoUrl, sanitizeBrand, textOn } from "./brand";
import { filterManufacturers } from "./marketplace";
import { validateEmbed } from "./embed";
import { apiOriginOf, buildCsp } from "./csp";
import type { MarketplaceManufacturer } from "@/types/phase5";

describe("brändin värivalidointi", () => {
  it("hyväksyy #rgb ja #rrggbb, hylkää muun", () => {
    for (const ok of ["#fff", "#FFFFFF", "#0a7a5c", " #abc "]) expect(isHexColor(ok), ok).toBe(true);
    for (const bad of ["fff", "#ff", "#ffff", "#ggg000", "red", "rgb(0,0,0)", "#fff;background:url(x)", "#fff } body { display:none", "", null, 5]) expect(isHexColor(bad), String(bad)).toBe(false);
  });
  it("normalisoi lyhyen muodon", () => { expect(normalizeHex("#ABC")).toBe("#aabbcc"); });
  it("CSS-muuttujiin vain validit värit; virheellinen → oletus", () => {
    const v = brandCssVars({ primary_color: "#0a7a5c", secondary_color: "javascript:alert(1)" });
    expect(v["--brand-primary"]).toBe("#0a7a5c");
    expect(v["--brand-secondary"]).toBe(DEFAULT_SECONDARY);
    expect(brandCssVars(null)["--brand-primary"]).toBe(DEFAULT_PRIMARY);
    for (const val of Object.values(v)) expect(val).toMatch(/^#[0-9a-f]{6}$/);
  });
  it("tekstin väri kontrastin mukaan", () => {
    expect(textOn("#ffffff")).toBe("#0f172a");
    expect(textOn("#000000")).toBe("#ffffff");
    expect(textOn("#047857")).toBe("#ffffff");
  });
  it("sanitizeBrand pudottaa virheelliset värit ja vaarallisen logon", () => {
    const b = sanitizeBrand({ name: "Testi", slug: "testi", primary_color: "#12ab34", secondary_color: "oops", logo_url: "javascript:alert(1)", extra: "x" });
    expect(b).toMatchObject({ name: "Testi", slug: "testi", primary_color: "#12ab34", secondary_color: null, logo_url: null });
    expect(sanitizeBrand({ name: "N", colors: { primary: "#abc", secondary: "#000" } })).toMatchObject({ primary_color: "#aabbcc", secondary_color: "#000000" });
    expect(sanitizeBrand({ primary_color: "#fff" })).toBeNull();
    expect(sanitizeBrand(null)).toBeNull();
  });
  it("logon osoite", () => {
    expect(safeLogoUrl("https://cdn.example.fi/l.png")).toBe(true);
    expect(safeLogoUrl("/api/brand/x/logo")).toBe(true);
    expect(safeLogoUrl("//evil.example/x.png")).toBe(false);
    expect(safeLogoUrl("javascript:alert(1)")).toBe(false);
    expect(safeLogoUrl("http://evil.example/x.png")).toBe(false);
    expect(safeLogoUrl("data:image/png;base64,AAAA")).toBe(true);
    expect(safeLogoUrl("data:text/html;base64,AAAA")).toBe(false);
  });
});

describe("upotuksen origin-allowlist ja frame-ancestors", () => {
  it("validit originit", () => {
    for (const ok of ["https://www.example.fi", "https://a.b.example.com:8443", "http://localhost:3000", "https://Example.FI"]) expect(isValidOrigin(ok), ok).toBe(true);
    for (const bad of ["http://example.fi", "https://example.fi/polku", "https://*.example.fi", "https://example.fi;script-src *", "*", "https://", "ftp://x.fi", "https://user@example.fi", "https://example.fi?x=1", "https://exa mple.fi"]) expect(isValidOrigin(bad), bad).toBe(false);
  });
  it("parseOrigins erottelee ja poistaa duplikaatit", () => {
    const r = parseOrigins("https://a.fi, https://a.fi\nhttps://b.fi/x  http://c.fi");
    expect(r.origins).toEqual(["https://a.fi"]);
    expect(r.invalid).toEqual(["https://b.fi/x", "http://c.fi"]);
  });
  it("frame-ancestors: tyhjä tai virheellinen → 'none' (fail closed)", () => {
    expect(frameAncestors([])).toBe("frame-ancestors 'none'");
    expect(frameAncestors(null)).toBe("frame-ancestors 'none'");
    expect(frameAncestors(["*", "https://x.fi;evil"])).toBe("frame-ancestors 'none'");
    expect(frameAncestors(["https://www.example.fi", "https://www.example.fi", "javascript:1"])).toBe("frame-ancestors https://www.example.fi");
  });
  it("CSP: oletus 'none', upotusreitillä allowlist, API sallittu kuville ja yhteyksille", () => {
    const base = buildCsp({ apiOrigin: "http://localhost:8000", isDev: false });
    expect(base).toContain("frame-ancestors 'none'");
    expect(base).toContain("img-src 'self' data: blob: http://localhost:8000");
    expect(base).toContain("connect-src 'self' http://localhost:8000");
    expect(buildCsp({ apiOrigin: "", isDev: false, frameAncestors: frameAncestors(["https://www.example.fi"]) })).toContain("frame-ancestors https://www.example.fi");
    expect(apiOriginOf("https://api.example.fi/v1")).toBe("https://api.example.fi");
    expect(apiOriginOf("rikki")).toBe("");
  });
  it("verkkotunnus", () => {
    expect(isValidDomain("suunnittelu.example.fi")).toBe(true);
    for (const bad of ["https://x.fi", "x.fi/polku", "x", "-x.fi", "x .fi", ""]) expect(isValidDomain(bad), bad).toBe(false);
  });
});

const M = (o: Partial<MarketplaceManufacturer>): MarketplaceManufacturer => ({ id: "1", name: "A", slug: null, country: null, ships_to_countries: [], languages: [], accepts_quote_requests: true, logo_url: null, description: null, website: null, ...o });
describe("markkinapaikan suodatus", () => {
  const list = [M({ id: "a", name: "Vaara", country: "FI", ships_to_countries: ["FI", "SE"], languages: ["fi", "en"] }), M({ id: "b", name: "Timmerhus", country: "SE", ships_to_countries: ["SE", "NO"], languages: ["sv"] }), M({ id: "c", name: "Holzbau", country: "DE", ships_to_countries: ["DE", "AT"], languages: ["de", "en-GB"] }), M({ id: "d", name: "Tuntematon" })];
  it("toimitusmaa", () => expect(filterManufacturers(list, { country: "se" }).map((m) => m.id)).toEqual(["b", "a"]));
  it("kieli (myös alueellinen en-GB)", () => expect(filterManufacturers(list, { language: "en" }).map((m) => m.id)).toEqual(["c", "a"]));
  it("maa + kieli", () => { expect(filterManufacturers(list, { country: "FI", language: "sv" })).toEqual([]); expect(filterManufacturers(list, { country: "SE", language: "sv" }).map((m) => m.id)).toEqual(["b"]); });
  it("ei suodatinta: kaikki aakkosjärjestyksessä", () => expect(filterManufacturers(list, {}).map((m) => m.name)).toEqual(["Holzbau", "Timmerhus", "Tuntematon", "Vaara"]));
});

describe("upotuksen lomake", () => {
  const ok = { width_mm: 6000, depth_mm: 8000, wall_height_mm: 2600, roof_pitch_deg: 30, profile: "vaara-stabil-202x260", name: "Mikko", email: "m@example.fi", consent: true };
  it("kelvollinen", () => expect(validateEmbed(ok)).toEqual([]));
  it("virheet", () => {
    expect(validateEmbed({ ...ok, width_mm: 100, email: "x", consent: false, name: "" }).sort()).toEqual(["consent", "email", "name", "width"]);
    expect(validateEmbed({ ...ok, roof_pitch_deg: NaN })).toEqual(["pitch"]);
  });
});

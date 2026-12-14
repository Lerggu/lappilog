import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { join } from "node:path";

// Vaihe 5: kielenvaihto, brändi (white label), upotettava suunnittelija, markkinapaikka.
// Ympäristö: API (E2E_API_URL, APP_ENV=dev + seed), web (E2E_WEB_URL). Upotuksen sallitut originit: E2E_PARENT_OK ja web itse (ks. README).
const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/phase5/
const API = process.env.E2E_API_URL ?? "http://localhost:8000";
const WEB = process.env.E2E_WEB_URL ?? "http://localhost:3000";
const PARENT_OK = process.env.E2E_PARENT_OK ?? "http://localhost:3999"; // upotussivuston origin, joka on allowlistalla
const PARENT_BAD = process.env.E2E_PARENT_BAD ?? "http://localhost:3998"; // origin, joka EI ole allowlistalla
const SLUG = "demo-hirsi";
test.use({ deviceScaleFactor: 2 });

async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
async function api<T = unknown>(r: APIRequestContext, method: string, path: string, token: string | null, data?: unknown): Promise<T> {
  const res = await r.fetch(`${API}${path}`, { method, data, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return (await res.json()) as T;
}
async function login(page: Page, email: string, pw: string) {
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill(email);
  await page.getByLabel("Salasana").fill(pw);
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("app-root")).toBeVisible({ timeout: 30_000 });
}
const lang = (page: Page, l: string) => page.getByTestId("lang-select").first().selectOption(l);
const hostPage = () => `<!doctype html><html><body style="margin:0"><h1>Asiakkaan sivusto</h1><iframe id="designer" src="${WEB}/embed/${SLUG}?lang=en" title="designer" style="width:1100px;height:1100px;border:0"></iframe></body></html>`;

test.describe.configure({ mode: "serial" });
let owner = "";
const servers: Server[] = [];
/** Pieni oikea HTTP-palvelin upottavan sivuston esittämiseen (Chromen verkkosaantitarkistukset estävät route-täytteisen sivun kehyksen). */
const serveHost = (origin: string) => new Promise<void>((res) => {
  const srv = createServer((_q, r) => { r.setHeader("content-type", "text/html"); r.end(hostPage()); });
  srv.listen(Number(new URL(origin).port), "127.0.0.1", () => res());
  servers.push(srv);
});
test.afterAll(async () => { await Promise.all(servers.map((s) => new Promise((r) => s.close(r)))); });

test.beforeAll(async ({ request }) => {
  await serveHost(PARENT_OK);
  await serveHost(PARENT_BAD);
  owner = (await api<{ token: string }>(request, "POST", "/api/auth/login", null, { email: "demo@lappilog.local", password: "demo" })).token;
  // Esivalmistelu: julkaistu brändi, upotus käytössä (upotussivusto + oma origin), hakemistoprofiili, vastaanottaa tarjouspyyntöjä
  await api(request, "PATCH", "/api/org/branding", owner, { slug: SLUG, brand_name: "Demo Hirsi Oy", primary_color: "#b45309", secondary_color: "#1c1917", published: true });
  await api(request, "PATCH", "/api/org/embed", owner, { enabled: true, allowed_origins: [PARENT_OK, WEB] });
  await api(request, "PATCH", "/api/org/settings", owner, { accepts_quote_requests: true });
  await api(request, "PATCH", "/api/org/marketplace-profile", owner, { listed: true, description: "Esimerkkivalmistaja (e2e)", ships_to_countries: ["FI", "SE"], languages: ["fi", "en"] });
});

test("kielen vaihto englanniksi näkyy keskeisissä näkymissä, Accept-Language lähtee, valinta säilyy", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const langs: string[] = [];
  page.on("request", (r) => { if (r.url().startsWith(API + "/api/")) langs.push(r.headers()["accept-language"] ?? ""); });
  await login(page, "demo@lappilog.local", "demo");
  await expect(page.getByTestId("nav-design")).toHaveText("Suunnittelu");
  await expect(page.getByTestId("brand-name")).toHaveText("Demo Hirsi Oy"); // brändi organisaation slugilla
  await page.getByTestId("nav-design").click();
  await expect(page.getByRole("button", { name: "Hirsikaaviot" })).toBeVisible();
  await shot(page, "01-fi-suunnittelu.png");

  await lang(page, "en");
  await expect(page.getByTestId("nav-design")).toHaveText("Design");
  await expect(page.getByTestId("nav-orders")).toHaveText("Orders");
  await expect(page.getByTestId("nav-settings")).toHaveText("Settings");
  await expect(page.getByRole("button", { name: "Elevations" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Log diagrams" })).toBeVisible();
  await expect(page.getByRole("button", { name: "↶ Undo" }).first()).toBeVisible();
  await expect(page.getByText("DRAFT – not for production")).toBeVisible();
  await expect(page.getByRole("button", { name: "Projects" })).toBeVisible();
  await expect(page.getByPlaceholder("Type a command…")).toBeVisible();
  await expect(page.getByText("Dimensions", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Warnings \(/)).toBeVisible();
  await expect(page.getByTestId("org-badge")).toContainText("Manufacturer");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await shot(page, "02-en-design.png");

  // Tarjouspyynnöt-näkymä ja tilat englanniksi
  await page.getByTestId("nav-orders").click();
  await expect(page.getByRole("heading").first()).toBeVisible();
  await page.getByTestId("nav-requests").click();
  await expect(page.getByText("Quote requests").first()).toBeVisible();

  // Accept-Language: valittu kieli ensin
  expect(langs.some((l) => l.startsWith("en,"))).toBe(true);
  expect(langs.some((l) => l.startsWith("fi,"))).toBe(true);

  // Valinta säilyy uudelleenlatauksessa (localStorage)
  await page.reload();
  await expect(page.getByTestId("app-root")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("nav-design")).toHaveText("Design");

  // Ruotsi ja saksa: luonnoskäännös-merkintä asetuksissa
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("settings-view")).toBeVisible();
  await expect(page.getByTestId("draft-sv")).toHaveText("draft translation");
  await expect(page.getByTestId("draft-de")).toBeVisible();
  await expect(page.getByTestId("draft-en")).toHaveCount(0);
  await lang(page, "sv");
  await expect(page.getByTestId("nav-settings")).toHaveText("Inställningar");
  await expect(page.getByTestId("draft-notice")).toBeVisible();
  await shot(page, "03-sv-asetukset-luonnoskaannos.png");
  await lang(page, "de");
  await expect(page.getByTestId("nav-design")).toHaveText("Planung");
  await lang(page, "fi");
  await expect(page.getByTestId("nav-design")).toHaveText("Suunnittelu");
  expect(errors).toEqual([]);
});

test("valmistajan asetukset: brändi hex-validoituna, värit käytössä, upotusasetukset", async ({ page }) => {
  await login(page, "demo@lappilog.local", "demo");
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("brand-editor")).toBeVisible();
  await expect(page.getByTestId("brand-primary")).toHaveValue("#b45309");
  // Virheellinen väri estää tallennuksen
  await page.getByTestId("brand-primary").fill("punainen");
  await expect(page.getByTestId("brand-primary-error")).toBeVisible();
  await expect(page.getByTestId("brand-save")).toBeDisabled();
  await page.getByTestId("brand-primary").fill("#fff;background:url(x)");
  await expect(page.getByTestId("brand-save")).toBeDisabled();
  // Virheellinen verkkotunnus ja origin
  await page.getByTestId("brand-domain").fill("https://x.fi/polku");
  await expect(page.getByTestId("brand-domain-error")).toBeVisible();
  await page.getByTestId("brand-domain").fill("");
  await page.getByTestId("brand-origins").fill("https://*.example.fi\nhttp://example.fi");
  await expect(page.getByTestId("brand-origins-error")).toBeVisible();
  await expect(page.getByTestId("embed-save")).toBeDisabled();
  await shot(page, "04-brandiasetukset-virheet.png");
  // Kelvollinen väri tallentuu ja tulee käyttöön CSS-muuttujina
  await page.getByTestId("brand-origins").fill(PARENT_OK);
  await page.getByTestId("brand-primary").fill("#0e7490");
  await expect(page.getByTestId("brand-save")).toBeEnabled();
  await page.getByTestId("brand-save").click();
  await expect(page.getByTestId("brand-saved")).toBeVisible();
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--brand-primary").trim())).toBe("#0e7490");
  const saveBtnColor = await page.getByTestId("brand-save").evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(saveBtnColor).toBe("rgb(14, 116, 144)");
  await page.getByTestId("embed-save").click();
  await expect(page.getByTestId("embed-saved")).toBeVisible();
  await expect(page.getByTestId("embed-csp")).toContainText(PARENT_OK);
  await expect(page.getByTestId("embed-snippet")).toContainText(`/embed/${SLUG}`);
  await shot(page, "05-brandi-kaytossa.png");
  // Palautus alkuperäiseen väriin
  await page.getByTestId("brand-primary").fill("#b45309");
  await page.getByTestId("brand-save").click();
  await expect(page.getByTestId("brand-saved")).toBeVisible();
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--brand-primary").trim())).toBe("#b45309");
  // Päävalikon tausta käyttää toissijaista väriä
  const nav = await page.getByRole("navigation").first().evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(nav).toBe("rgb(28, 25, 23)");
  // Maa ja valuutta näkyvät
  await expect(page.getByTestId("org-country")).toContainText("FI");
  await expect(page.getByTestId("org-currency")).toHaveText("EUR");
  await expect(page.getByTestId("org-badge")).toContainText("Suomi");
});

test("upotettava suunnittelija: latautuu sallitulta sivustolta, muokkaus toimii, liidi lähtee, ei hintoja; muu sivusto estetty", async ({ browser }) => {
  const ctx = await browser.newContext({ deviceScaleFactor: 2, locale: "fi-FI", viewport: { width: 1200, height: 1150 } });
  const page = await ctx.newPage();
  const consoleMsgs: string[] = [];
  page.on("console", (m) => consoleMsgs.push(m.text()));

  // 1) sallittu upotussivusto
  await page.goto(`${PARENT_OK}/`);
  const fr = page.frameLocator("#designer");
  await expect(fr.getByTestId("embed-root")).toBeVisible({ timeout: 40_000 });
  await expect(fr.getByTestId("embed-brand")).toHaveText("Demo Hirsi Oy");
  await expect(fr.getByTestId("embed-controls")).toBeVisible({ timeout: 40_000 }); // oikea malli ladattu sessiosta
  await expect(fr.getByRole("heading", { name: "Design a log building" })).toBeVisible(); // ?lang=en
  await expect(fr.getByTestId("embed-area")).toContainText("48"); // 6 000 × 8 000 mm
  // brändivärit: pääpainike käyttää brändin pääväriä
  await expect.poll(() => fr.getByTestId("embed-submit").evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgb(180, 83, 9)");
  // muokkaus: leveys 7 000 → pinta-ala 56 (työkalukutsu palvelimelle)
  await fr.getByTestId("embed-width").fill("7000");
  await fr.getByTestId("embed-width").blur();
  await expect(fr.getByTestId("embed-area")).toContainText("56");
  await fr.getByTestId("embed-tab-plan").click();
  await expect(fr.getByTestId("embed-view").locator("svg").first()).toBeVisible();
  // virheellinen mitta ei lähde palvelimelle
  await fr.getByTestId("embed-depth").fill("100");
  await fr.getByTestId("embed-depth").blur();
  await expect(fr.getByTestId("embed-design-error")).toBeVisible();
  await fr.getByTestId("embed-depth").fill("8000");
  await fr.getByTestId("embed-depth").blur();
  await expect(fr.getByTestId("embed-design-error")).toHaveCount(0);
  // ei sisäisiä hintoja
  const body = (await fr.locator("body").innerText()).toLowerCase();
  expect(body).not.toContain("€");
  expect(body).not.toMatch(/€|\balv\b|\bvat\b|unit price|\bcost|kustannus|\bhinta\b/);
  await shot(page, "06-embed-sallittu-sivusto.png");
  // liidi: validointi ja lähetys
  await fr.getByTestId("embed-submit").click();
  await expect(fr.getByTestId("embed-form-error")).toBeVisible();
  await fr.getByTestId("embed-name").fill("Testi Asiakas");
  await fr.getByTestId("embed-email").fill("testi.asiakas@example.test");
  await fr.getByTestId("embed-consent").check();
  await fr.getByTestId("embed-submit").click();
  await expect(fr.getByTestId("embed-sent")).toBeVisible({ timeout: 20_000 });
  await shot(page, "07-embed-liidi-lahetetty.png");

  // 2) ei-sallittu upotussivusto: selain estää kehyksen (frame-ancestors)
  const bad = await ctx.newPage();
  const badMsgs: string[] = [];
  bad.on("console", (m) => badMsgs.push(m.text()));
  await bad.goto(`${PARENT_BAD}/`);
  await bad.waitForTimeout(4000);
  await expect(bad.frameLocator("#designer").getByTestId("embed-root")).toHaveCount(0);
  expect(badMsgs.join("\n")).toMatch(/frame-ancestors|Refused to frame/i);
  await ctx.close();
});

test("upotus: palvelin lähettää organisaatiokohtaisen frame-ancestors-otsakkeen; muut reitit 'none' + DENY", async ({ request }) => {
  const embed = await request.get(`${WEB}/embed/${SLUG}`);
  const csp = embed.headers()["content-security-policy"] ?? "";
  expect(csp).toContain(`frame-ancestors ${PARENT_OK}`);
  expect(csp.match(/frame-ancestors[^;]*/)?.[0]).not.toContain("'none'");
  expect(embed.headers()["x-frame-options"]).toBeUndefined();
  const unknown = await request.get(`${WEB}/embed/ei-ole-olemassa`);
  expect(unknown.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  const root = await request.get(`${WEB}/`);
  expect(root.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(root.headers()["x-frame-options"]).toBe("DENY");
});

test("markkinapaikka: valmistajahakemisto suodattuu maan ja kielen mukaan ja valinta vie tarjouspyyntöön", async ({ page, request }) => {
  const stamp = Date.now();
  const email = `markkina.asiakas.${stamp}@example.test`;
  const pw = "asiakas-salasana-1";
  const proj = await api<{ id: string }>(request, "POST", "/api/projects", owner, { name: `Markkinatesti ${stamp}`, template: "test_building" });
  const inv = await api<{ token: string }>(request, "POST", "/api/invitations", owner, { email, name: "Mari Markkina", purpose: "customer", kind: "individual", project_id: proj.id });
  await api(request, "POST", `/api/invite/${inv.token}/accept`, null, { password: pw });
  await login(page, email, pw);
  await page.getByTestId("nav-marketplace").click();
  await expect(page.getByTestId("marketplace")).toBeVisible();
  await expect(page.getByTestId("market-item").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("market-item").first()).toContainText("Esimerkkivalmistaja (e2e)");
  await shot(page, "08-markkinapaikka.png");
  // suodatus: toimitusmaa
  await page.getByTestId("market-country").selectOption("DE");
  await expect(page.getByTestId("market-empty")).toBeVisible();
  await page.getByTestId("market-country").selectOption("SE");
  await expect(page.getByTestId("market-item").first()).toBeVisible();
  // suodatus: kieli
  await page.getByTestId("market-language").selectOption("sv");
  await expect(page.getByTestId("market-empty")).toBeVisible();
  await page.getByTestId("market-language").selectOption("en");
  await expect(page.getByTestId("market-item").first()).toBeVisible();
  // valinta tarjouspyyntöön
  await page.getByTestId("market-choose").first().click();
  await expect(page.getByTestId("market-request")).toBeVisible();
  await page.getByTestId("market-send").click();
  await expect(page.getByTestId("market-sent")).toBeVisible({ timeout: 20_000 });
  await shot(page, "09-markkinapaikka-pyynto-lahetetty.png");
  // englanniksi
  await lang(page, "en");
  await expect(page.getByRole("heading", { name: "Manufacturers" })).toBeVisible();
  const reqs = await api<{ project_id: string; manufacturer_org_id?: string }[]>(request, "GET", "/api/quote-requests", owner);
  expect(reqs.some((r) => r.project_id === proj.id)).toBe(true);
});

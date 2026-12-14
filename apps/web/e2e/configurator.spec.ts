import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Kuluttajakonfiguraattori /rakenna (docs/CONFIGURATOR.md). Ympäristö: API (E2E_API_URL, APP_ENV=dev, BOOTSTRAP: valmistaja `lappilog`,
// konfiguraattori päällä, web-origin sallittu) ja web (E2E_WEB_URL). Omistaja: E2E_BOOT_EMAIL / E2E_BOOT_PASSWORD.
const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/configurator/
const API = process.env.E2E_API_URL ?? "http://localhost:8000";
const BOOT_EMAIL = process.env.E2E_BOOT_EMAIL ?? "boot@lappilog.local";
const BOOT_PW = process.env.E2E_BOOT_PASSWORD ?? "bootstrap-pass-123";
test.use({ deviceScaleFactor: 2 });
test.describe.configure({ mode: "serial" });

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
const cents = async (page: Page) => Number(await page.getByTestId("price-gross").getAttribute("data-cents"));
/** Odottaa, että hinta on vakiintunut (ei "päivitetään") ja palauttaa sen. */
async function settled(page: Page) {
  await expect(page.getByTestId("price-gross")).toBeVisible();
  await expect(page.getByText("Päivitetään…")).toHaveCount(0);
  return cents(page);
}
const step = (page: Page, id: string) => page.getByTestId(`step-tab-${id}`).click();
async function open(page: Page, path = "/rakenna") {
  await page.goto(path);
  await expect(page.getByTestId("cfg-root")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByTestId("price-gross")).toBeVisible();
  await expect(page.getByTestId("cfg-canvas").locator("canvas")).toBeVisible({ timeout: 30_000 });
}

let owner = "";
test.beforeAll(async ({ request }) => {
  owner = (await api<{ token: string }>(request, "POST", "/api/auth/login", null, { email: BOOT_EMAIL, password: BOOT_PW })).token;
  await api(request, "PATCH", "/api/org/configurator", owner, { enabled: true, configurator_show_prices: true });
  // Toinen valmistaja (demo-org) brändin testaamiseen: varattu slug `lappilog` ei kelpaa julkiselle brändihaulle (ks. raportti)
  const demo = (await api<{ token: string }>(request, "POST", "/api/auth/login", null, { email: "demo@lappilog.local", password: "demo" })).token;
  await api(request, "PATCH", "/api/org/branding", demo, { slug: "demo-hirsi", brand_name: "Demo Hirsi Oy", primary_color: "#b45309", secondary_color: "#1c1917", published: true });
  await api(request, "PATCH", "/api/org/configurator", demo, { enabled: true, configurator_show_prices: true });
});

test("kirjautumissivulla on linkki konfiguraattoriin", async ({ page }) => {
  await page.goto("/app");
  await page.getByTestId("login-build-link").click();
  await expect(page).toHaveURL(/\/rakenna$/);
  await expect(page.getByTestId("cfg-root")).toBeVisible({ timeout: 40_000 });
});

test("valmistajan brändi: /rakenna/[slug] käyttää nimeä ja väriä", async ({ page }) => {
  await open(page, "/rakenna/demo-hirsi");
  await expect(page.getByTestId("cfg-brand")).toHaveText("Demo Hirsi Oy");
  expect(await page.evaluate(() => document.documentElement.style.getPropertyValue("--brand-primary"))).toBe("#b45309");
  await shot(page, "00-desktop-valmistajan-brandi.png");
});

test("työpöytä: malli, mitat → hinta muuttuu, varuste → delta näkyy, kumoa, erittely", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await open(page);
  await expect(page.getByTestId("cfg-root")).toHaveAttribute("data-slug", "lappilog");
  await expect(page.getByTestId("price-example")).toHaveText("esimerkkihinta");
  await expect(page.getByTestId("price-disclaimer")).toContainText("ei sitova");
  // 01 Malli: kuvakortit lähtöhinnalla
  await expect(page.locator("[data-testid^=tpl-]:not([data-testid$=-from])")).toHaveCount(18);
  await expect(page.getByTestId("tpl-saunamokki-from")).toContainText("alk.");
  await expect(page.getByTestId("tpl-saunamokki-from")).toContainText("€");
  await shot(page, "01-desktop-mallivalinta.png");
  const p0 = await settled(page);
  await page.getByTestId("tpl-saunamokki").click();
  await expect(page.getByTestId("tpl-saunamokki")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => cents(page)).not.toBe(p0);
  const p1 = await settled(page);

  // 02 Koko: leveys + napilla → hinta nousee
  await step(page, "size");
  const w0 = await page.getByTestId("param-width_mm-value").innerText();
  await page.getByTestId("param-width_mm-inc").click();
  await page.getByTestId("param-width_mm-inc").click();
  await expect(page.getByTestId("param-width_mm-value")).not.toHaveText(w0);
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBeGreaterThan(p1);
  const p2 = await settled(page);
  await expect(page.getByTestId("size-summary")).toContainText("m²");
  await shot(page, "02-desktop-mitat-ja-hinta.png");

  // kuvakulma ja kytkimet (Vieska)
  await page.getByTestId("cfg-view-front").click();
  await expect(page.getByTestId("cfg-canvas")).toHaveAttribute("data-view", "front");
  await page.getByTestId("cfg-toggle-human").click();
  await page.getByTestId("cfg-toggle-roof").click();
  await expect(page.getByTestId("cfg-toggle-roof")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("cfg-toggle-roof").click();
  await page.getByTestId("cfg-view-corner").click();

  // 08 Varusteet: terassin lisäys / poisto, delta näkyy ennen valintaa
  await step(page, "extras");
  await expect(page.getByTestId("step-extras").getByTestId("delta").first()).toBeVisible({ timeout: 20_000 });
  const deltas = page.getByTestId("step-extras").locator("[data-testid=delta][data-kind=delta]");
  await expect(deltas.first()).toHaveText(/^[+−±]\d/);
  await shot(page, "03-desktop-varusteet-deltoineen.png");
  const none = page.locator("[data-testid^='extra-terrace_depth_mm-']").filter({ hasText: "Ei terassia" });
  await expect(none).toHaveCount(1);
  await none.click();
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBeLessThan(p2);
  const p3 = await settled(page);
  // kumoa palauttaa hinnan, palauta vie takaisin
  await page.getByTestId("cfg-undo").click();
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBe(p2);
  await page.getByTestId("cfg-redo").click();
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBe(p3);
  await page.getByTestId("cfg-undo").click();
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBe(p2);

  // erittely auki: ryhmät, yhteensä, alv, vastuuvapaus
  await page.getByTestId("breakdown-toggle").click();
  await expect(page.getByTestId("breakdown-panel")).toBeVisible();
  await expect(page.getByTestId("breakdown-panel").getByTestId("group-log_frame")).toBeVisible();
  await expect(page.getByTestId("breakdown-panel").getByTestId("group-delivery")).toContainText("Tarjouksella");
  await expect(page.getByTestId("breakdown-panel").getByTestId("breakdown-total")).toContainText("€");
  await expect(page.getByTestId("breakdown-panel").getByTestId("disclaimers")).toContainText("rakennesuunnittelijan");
  await shot(page, "04-desktop-erittely-auki.png");
  await page.getByTestId("breakdown-toggle").click();
  expect(errors).toEqual([]);
});

test("sauna: kylpytupamalli, L-lauteet, ikkunan lisäys ja poisto muuttavat hintaa", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await open(page);
  await expect(page.getByTestId("cfg-sizes-saunamokki-kylpytupa")).toContainText("XXL");
  await page.getByTestId("tpl-saunamokki-kylpytupa").click();
  await expect(page.getByTestId("tpl-saunamokki-kylpytupa")).toHaveAttribute("aria-pressed", "true");
  const p0 = await settled(page);
  await shot(page, "01-kylpytupa-mallivalinta.png");

  // kokoluokka XL (vastaa kokoluokaltaan vertailumallia; mitat johdettu, alustava)
  await step(page, "size");
  await page.getByTestId("choice-size-XL").click();
  await expect(page.getByTestId("choice-size-XL")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBeGreaterThan(p0);
  const p1 = await settled(page);
  await shot(page, "02-kokoluokka-XL.png");

  // saunavaihe: lauteiden muoto ja tasot
  await step(page, "sauna");
  await expect(page.getByTestId("bench-shape-straight")).toBeVisible();
  await page.getByTestId("bench-shape-l_shape").click();
  await expect(page.getByTestId("bench-shape-l_shape")).toHaveAttribute("aria-pressed", "true");
  await settled(page);
  await page.getByTestId("bench-tiers-2").click();
  await expect(page.getByTestId("bench-tiers-2")).toHaveAttribute("aria-pressed", "true");
  const p2 = await settled(page);
  await shot(page, "03-saunavaihe-L-lauteet.png");
  await page.getByTestId("cfg-view-top").click();
  await page.getByTestId("cfg-toggle-roof").click();
  await expect(page.getByTestId("cfg-toggle-roof")).toHaveAttribute("aria-pressed", "true");
  const structure = page.getByTestId("cfg-toggle-structure");
  if (await structure.count() && (await structure.getAttribute("aria-pressed")) === "true") await structure.click();
  await settled(page);
  await shot(page, "04-L-lauteet-ylhaalta-katto-pois.png");
  await page.getByTestId("cfg-toggle-roof").click();
  await page.getByTestId("cfg-view-corner").click();

  // ikkunat: lisäys nostaa hintaa, poisto laskee; ovia ei voi poistaa
  await step(page, "windows_doors");
  await expect(page.getByTestId("window-list")).toBeVisible();
  await expect(page.locator("[data-testid^=window-remove-D]")).toHaveCount(0);
  const before = await page.locator("[data-testid^=window-row-]").count();
  await page.getByTestId("window-add").click();
  await expect(page.getByTestId("window-row-OX1")).toBeVisible({ timeout: 15_000 });
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBeGreaterThan(p2);
  const p3 = await settled(page);
  await expect(page.locator("[data-testid^=window-row-]")).toHaveCount(before + 1);
  await shot(page, "05-ikkuna-lisatty.png");
  await page.getByTestId("window-remove-OX1").click();
  await expect(page.getByTestId("window-row-OX1")).toHaveCount(0);
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBe(p2);
  // pohjamallin ikkunan poisto
  const first = (await page.locator("[data-testid^=window-remove-]").first().getAttribute("data-testid"))!.replace("window-remove-", "");
  await page.getByTestId(`window-remove-${first}`).click();
  await expect(page.getByTestId(`window-row-${first}`)).toHaveCount(0);
  await expect.poll(() => cents(page), { timeout: 15_000 }).toBeLessThan(p2);
  await settled(page);
  await shot(page, "06-ikkuna-poistettu.png");
  expect(p3).toBeGreaterThan(p1);
  expect(errors).toEqual([]);
});

test("kattorakenne: kuvakortit deltoineen, vaihto muuttaa hintaa, erittelyssä Kattorakenne, rakenne näkyy katon ollessa sivussa", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await open(page);
  await page.getByTestId("tpl-saunamokki").click();
  await settled(page);
  await step(page, "roof");
  const box = page.getByTestId("roof-structures");
  await expect(box).toBeVisible();
  await expect(box.locator("[data-testid^=roof-structure-]:not([data-testid$=-why])")).toHaveCount(3);
  await expect(box.getByTestId("delta").first()).toBeVisible({ timeout: 20_000 });
  const cur = box.locator("button[aria-pressed=true]");
  await expect(cur).toHaveCount(1);
  const p0 = await settled(page);
  const other = box.locator("button[aria-pressed=false]:not([disabled])").first();
  await expect(other.getByTestId("delta")).toHaveAttribute("data-kind", /delta|quote/, { timeout: 20_000 });
  await shot(page, "05-desktop-kattorakenne-deltoineen.png");
  await other.click();
  await expect.poll(() => cents(page), { timeout: 20_000 }).not.toBe(p0);
  await settled(page);
  // erittelyssä ryhmä Kattorakenne
  await page.getByTestId("breakdown-toggle").click();
  await expect(page.getByTestId("breakdown-panel").getByTestId("group-roof_structure")).toContainText("Kattorakenne");
  await page.getByTestId("breakdown-toggle").click();
  // viewer: katto sivuun, rakenne näkyy (kytkin päällä)
  await expect(page.getByTestId("cfg-toggle-structure")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("cfg-toggle-roof-aside").click();
  await page.getByTestId("cfg-view-corner").click();
  await page.waitForTimeout(1500);
  await shot(page, "06-desktop-katto-sivussa-rakenne-nakyy.png");
  // kumoa palauttaa hinnan
  await page.getByTestId("cfg-undo").click();
  await expect.poll(() => cents(page), { timeout: 20_000 }).toBe(p0);
  expect(errors).toEqual([]);
});

test("nurkkatyyppi: valintakortit deltoineen, huomautus, vaihto päivittää yhteenvedon ja kumoa palauttaa", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await open(page);
  await step(page, "profile");
  const box = page.getByTestId("corner-types");
  await expect(box).toBeVisible();
  await expect(box.locator("[data-testid^=corner-]:not([data-testid=corner-types]):not([data-testid=corner-note])")).toHaveCount(5);
  await expect(box.getByTestId("corner-note")).toContainText("simuloituja");
  await expect(box.locator("button[aria-pressed=true]")).toHaveAttribute("data-option-id", "corner_type:cross");
  await expect(box.getByTestId("delta").first()).toBeVisible({ timeout: 20_000 });
  const p0 = await settled(page);
  await page.getByTestId("corner-miter").click();
  await expect(box.locator("button[aria-pressed=true]")).toHaveAttribute("data-option-id", "corner_type:miter", { timeout: 20_000 });
  await settled(page);
  await page.getByTestId("step-tab-summary").click();
  await expect(page.getByTestId("step-summary").getByTestId("design-summary")).toContainText("Jiirinurkka");
  await page.getByTestId("cfg-undo").click();
  await expect.poll(() => cents(page), { timeout: 20_000 }).toBe(p0);
  expect(errors).toEqual([]);
});

test("jaa linkki ja avaa se; tarjouspyyntö lähtee ja vahvistus näkyy", async ({ page, browser }) => {
  await open(page);
  await page.getByTestId("tpl-autotalli").click();
  await expect(page.getByTestId("tpl-autotalli")).toHaveAttribute("aria-pressed", "true");
  await step(page, "size");
  const before = await settled(page);
  await page.getByTestId("param-width_mm-inc").click();
  // odota, että hinta on päivittynyt muutoksen jälkeen (muuten luettaisiin vanha hinta ennen "Päivitetään…"-tilaa)
  await expect.poll(async () => (await page.getByText("Päivitetään…").count()) === 0 && (await cents(page)) !== before, { timeout: 15_000 }).toBe(true);
  const price = await settled(page);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]).catch(() => {});
  await page.getByTestId("cfg-share").click();
  const url = await page.getByTestId("cfg-share-url").inputValue();
  expect(url).toMatch(/\/rakenna\?c=[a-z0-9]{12}$/);
  const ctx2 = await browser.newContext({ viewport: { width: 1600, height: 950 }, locale: "fi-FI" });
  const p2 = await ctx2.newPage();
  await open(p2, url.replace(/^https?:\/\/[^/]+/, ""));
  await expect(p2.getByTestId("tpl-autotalli")).toHaveAttribute("aria-pressed", "true");
  expect(await settled(p2)).toBe(price);
  expect(p2.url()).not.toContain("c="); // koodi poistuu osoitteesta
  await ctx2.close();

  // 04 yhteenveto + tarjouspyyntö
  await page.getByTestId("step-tab-summary").click();
  await expect(page.getByTestId("step-summary").getByTestId("design-summary")).toContainText("Autotalli");
  await page.getByTestId("cfg-submit").click();
  await expect(page.getByTestId("cfg-form-error")).toBeVisible(); // suostumus ym. puuttuu
  await page.getByTestId("cfg-municipality").fill("Ylivieska");
  await page.getByTestId("cfg-month").selectOption({ index: 6 });
  await page.getByTestId("cfg-name").fill("Matti Meikäläinen");
  await page.getByTestId("cfg-email").fill("matti@example.fi");
  await page.getByTestId("cfg-consent").check();
  await shot(page, "05-desktop-yhteenveto-tarjouspyynto.png");
  await page.getByTestId("cfg-submit").click();
  await expect(page.getByTestId("cfg-sent")).toBeVisible();
  await expect(page.getByTestId("cfg-reference")).not.toBeEmpty();
  await shot(page, "06-desktop-vahvistus.png");
  // lukitus: jatka uutena luonnoksena
  await page.getByTestId("cfg-continue").click();
  await expect(page.getByTestId("cfg-quote-form")).toBeVisible();
});

test("hinnat piilossa: ei hintoja eikä deltoja, 'Hinta tarjouksella'", async ({ page, request }) => {
  await api(request, "PATCH", "/api/org/configurator", owner, { configurator_show_prices: false });
  try {
    await page.goto("/rakenna");
    await expect(page.getByTestId("cfg-root")).toBeVisible({ timeout: 40_000 });
    await expect(page.getByTestId("price-quote")).toHaveText("Hinta tarjouksella");
    await expect(page.getByTestId("price-gross")).toHaveCount(0);
    await expect(page.getByTestId("tpl-saunamokki-from")).toHaveCount(0);
    await expect(page.getByTestId("delta")).toHaveCount(0);
    await page.getByTestId("breakdown-toggle").click();
    await expect(page.getByTestId("breakdown-panel")).toContainText("Hinnat annetaan tarjouksessa");
    await expect(page.getByText("€")).toHaveCount(0);
  } finally {
    await api(request, "PATCH", "/api/org/configurator", owner, { configurator_show_prices: true });
  }
});

test("tuntematon valmistaja: selkeä virhe; asetukset-osio owner-roolille", async ({ page }) => {
  await page.goto("/rakenna/ei-ole-olemassa");
  await expect(page.getByTestId("cfg-fatal")).toBeVisible({ timeout: 30_000 });
  // asetukset
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill(BOOT_EMAIL);
  await page.getByLabel("Salasana").fill(BOOT_PW);
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("app-root")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("configurator-editor")).toBeVisible();
  await expect(page.getByTestId("cfg-set-enabled")).toBeChecked();
  await expect(page.getByTestId("cfg-set-prices")).toBeChecked();
  await expect(page.getByTestId("cfg-set-link")).toHaveText(/\/rakenna\/lappilog$/);
  await page.getByTestId("cfg-set-prices").uncheck();
  await page.getByTestId("cfg-set-save").click();
  await expect(page.getByTestId("cfg-set-saved")).toBeVisible();
  await page.getByTestId("cfg-set-prices").check();
  await page.getByTestId("cfg-set-save").click();
  await expect(page.getByTestId("cfg-set-saved")).toBeVisible();
});

test.describe("puhelin", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test("malli ylhäällä, vaiheet alla, hintapalkki alareunassa", async ({ page }) => {
    await open(page);
    const viewer = await page.getByTestId("cfg-viewer-wrap").boundingBox();
    const bar = await page.getByTestId("price-bar").boundingBox();
    const panel = await page.getByTestId("cfg-panel").boundingBox();
    expect(viewer!.y).toBeLessThan(panel!.y);
    expect(bar!.y + bar!.height).toBeGreaterThan(844 - 2);
    expect(panel!.height).toBeGreaterThan(200);
    await shot(page, "07-puhelin-mallivalinta.png");
    await page.getByTestId("tpl-saunamokki").tap();
    await step(page, "size");
    await page.getByTestId("param-depth_mm-inc").tap();
    await expect(page.getByTestId("price-gross")).toBeVisible();
    await settled(page);
    await shot(page, "08-puhelin-mitat-ja-hinta.png");
    await step(page, "extras");
    await expect(page.getByTestId("step-extras").locator("[data-testid=delta][data-kind=delta]").first()).toBeVisible({ timeout: 20_000 });
    await shot(page, "09-puhelin-varusteet-deltoineen.png");
    await page.getByTestId("breakdown-toggle").tap();
    await expect(page.getByTestId("breakdown-panel")).toBeVisible();
    await shot(page, "10-puhelin-erittely-auki.png");
    await page.getByTestId("breakdown-toggle").tap();
    await page.getByTestId("step-tab-summary").tap();
    await expect(page.getByTestId("step-summary").getByTestId("design-summary")).toBeVisible();
    await shot(page, "11-puhelin-yhteenveto.png");
  });
});

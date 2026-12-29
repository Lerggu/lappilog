import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Rakennuspaikka ja alustava mitoitus /rakenna-konfiguraattorissa. Ympäristö kuten configurator.spec.ts:ssä.
const SHOT_DIR = process.env.SHOT_DIR;
const API = process.env.E2E_API_URL ?? "http://localhost:8000";
test.use({ deviceScaleFactor: 2 });

async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const cents = async (page: Page) => Number(await page.getByTestId("price-gross").getAttribute("data-cents"));

test.beforeAll(async ({ request }) => {
  const r = await request.post(`${API}/api/auth/login`, { data: { email: process.env.E2E_BOOT_EMAIL ?? "boot@lappilog.local", password: process.env.E2E_BOOT_PASSWORD ?? "bootstrap-pass-123" } });
  const { token } = await r.json();
  const p = await request.patch(`${API}/api/org/configurator`, { headers: { Authorization: `Bearer ${token}` }, data: { enabled: true, configurator_show_prices: true } });
  expect(p.ok()).toBe(true);
});

async function open(page: Page) {
  await page.goto("/rakenna");
  await expect(page.getByTestId("cfg-root")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByTestId("price-gross")).toBeVisible();
  await expect(page.getByTestId("cfg-canvas").locator("canvas")).toBeVisible({ timeout: 30_000 });
}

test("lumikuorma muuttaa kokoja ja hintaa; liian pitkälle jännevälille tarjotaan toimiva vaihtoehto", async ({ page }) => {
  await open(page);
  await page.getByTestId("tpl-vierasmaja").click();
  await page.getByTestId("step-tab-site").click();
  await expect(page.getByTestId("structural-card")).toHaveCount(0);
  await page.getByTestId("snow-2").click();
  await page.getByTestId("terrain-II").click();
  await expect(page.getByTestId("structural-card")).toHaveAttribute("data-status", "ok");
  await expect(page.getByText("Päivitetään…")).toHaveCount(0);
  const low = await cents(page);
  await page.getByTestId("snow-3.5").click();
  await expect.poll(() => cents(page)).toBeGreaterThan(low);
  await shot(page, "01-rakennuspaikka-ok.png");

  await page.getByTestId("step-tab-template").click();
  await page.getByTestId("tpl-saunamokki").click();
  await expect(page.getByTestId("structural-alert")).toBeVisible();
  await page.getByTestId("step-tab-site").click();
  await expect(page.getByTestId("structural-card")).toHaveAttribute("data-status", "exceeds");
  await page.getByTestId("structural-alternatives").scrollIntoViewIfNeeded();
  await shot(page, "02-liian-pitka-jannevali.png");
  await page.getByTestId("alt-trusses").click();
  await expect(page.getByTestId("structural-card")).toHaveAttribute("data-status", "ok");
  await page.getByTestId("step-tab-summary").click();
  await expect(page.getByTestId("step-summary")).toBeVisible();
  await shot(page, "03-yhteenveto.png");
});

test.describe("puhelin", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  test("rakennuspaikka puhelimella", async ({ page }) => {
    await open(page);
    await page.getByTestId("tpl-saunamokki").tap();
    await page.getByTestId("step-tab-site").tap();
    await shot(page, "04-puhelin-valinta.png");
    await page.getByTestId("snow-2.75").tap();
    await expect(page.getByTestId("structural-card")).toHaveAttribute("data-status", "exceeds");
    await page.getByTestId("structural-card").scrollIntoViewIfNeeded();
    await shot(page, "05-puhelin-ylitys.png");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
});

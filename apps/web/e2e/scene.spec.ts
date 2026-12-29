import { expect, test, type Page } from "@playwright/test";
import { existsSync } from "node:fs";
import { join } from "node:path";

// Maisemanäkymä (docs/SCENE.md) konfiguraattorissa ja suunnittelijassa. Vaatii API:n ja webin kuten configurator.spec.ts.
const SHOT_DIR = process.env.SHOT_DIR;
const shot = async (page: Page, name: string) => { if (SHOT_DIR) { await page.waitForTimeout(2500); await page.screenshot({ path: join(SHOT_DIR, name) }); } };
const PHOTO = process.env.E2E_PHOTO && existsSync(process.env.E2E_PHOTO) ? process.env.E2E_PHOTO : null;

/** Testikuva selaimen canvasista: ei tiedostoja repossa. */
async function photo(page: Page) {
  if (PHOTO) return PHOTO;
  const b64 = await page.evaluate(() => { const c = document.createElement("canvas"); c.width = 900; c.height = 600; const g = c.getContext("2d")!; g.fillStyle = "#9cc3e6"; g.fillRect(0, 0, 900, 270); g.fillStyle = "#6f8f45"; g.fillRect(0, 270, 900, 330); return c.toDataURL("image/jpeg").split(",")[1]; });
  return { name: "tontti.jpg", mimeType: "image/jpeg", buffer: Buffer.from(b64, "base64") };
}
async function openScene(page: Page) {
  await page.goto("/rakenna");
  await expect(page.getByTestId("cfg-root")).toBeVisible({ timeout: 40_000 });
  await page.getByTestId("cfg-tab-scene").click();
  await expect(page.getByTestId("scene-stage").locator("canvas")).toBeVisible();
}

test("konfiguraattori: maisema, perustus ja hinta-arvio", async ({ page }) => {
  await openScene(page);
  await expect(page.getByTestId("price-gross")).toBeVisible();
  const total = () => page.getByTestId("price-gross").getAttribute("data-cents").then(Number);
  const before = await total();
  const pick = page.getByTestId("scene-view").getByTestId("foundation-select");
  await pick.selectOption("piers");
  await expect(page.getByTestId("foundation-price")).toContainText(/\d.*€/);
  await expect.poll(total).toBeGreaterThan(before);
  for (const k of ["fell", "autumn", "winter", "lake"]) { await page.getByTestId(`scene-kind-${k}`).click(); await expect(page.getByTestId("scene-view")).toHaveAttribute("data-kind", k); await shot(page, `maisema-${k}.png`); }
  await page.getByTestId("step-tab-foundation").click();
  await expect(page.getByTestId("foundation-piers")).toHaveAttribute("aria-pressed", "true");
  await page.getByTestId("foundation-slab").click();
  await expect(pick).toHaveValue("slab");
  await page.getByTestId("foundation-none").click();
  await expect.poll(total).toBe(before);
});

test("oma kuva: lataus, etuala, siirto, vienti ja säilyminen", async ({ page }) => {
  await openScene(page);
  await page.getByTestId("scene-kind-photo").click();
  await page.getByTestId("scene-file").setInputFiles({ name: "x.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
  await expect(page.getByTestId("scene-error")).toBeVisible();
  await page.getByTestId("scene-file").setInputFiles(await photo(page));
  await expect(page.getByTestId("scene-horizon-line")).toBeVisible();
  await page.getByTestId("scene-horizon-line").press("ArrowDown");
  await expect(page.getByTestId("scene-horizon-line")).toHaveAttribute("aria-valuenow", "46");
  await page.getByTestId("scene-tool-paint").click();
  const b = (await page.getByTestId("scene-mask").boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.8, b.y + 50); await page.mouse.down(); await page.mouse.move(b.x + b.width * 0.8, b.y + b.height - 20, { steps: 4 }); await page.mouse.up();
  await expect(page.getByTestId("scene-mask-clear")).toBeVisible();
  await page.getByTestId("scene-tool-move").click();
  await page.waitForTimeout(1500);
  await page.mouse.move(b.x + b.width / 2, b.y + b.height * 0.5); await page.mouse.down(); await page.mouse.move(b.x + b.width / 2 + 90, b.y + b.height * 0.5, { steps: 5 }); await page.mouse.up();
  expect(Number(await page.getByTestId("scene-x").inputValue())).toBeGreaterThan(0.5);
  await shot(page, "oma-kuva.png");
  const [d] = await Promise.all([page.waitForEvent("download"), page.getByTestId("scene-download").click()]);
  expect(d.suggestedFilename()).toBe("rakennus-maisemassa.png");
  await page.waitForTimeout(700);
  await page.reload();
  await page.getByTestId("cfg-tab-scene").click();
  await expect(page.getByTestId("scene-stage")).toBeVisible();
  await expect(page.getByTestId("scene-mask-clear")).toBeVisible();
  await page.getByTestId("scene-photo-remove").click();
  await expect(page.getByTestId("scene-drop")).toBeVisible();
});

test("suunnittelija: maisemavälilehti ja perustus omassa projektissa", async ({ page }) => {
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await page.getByTestId("tab-scene").click();
  await expect(page.getByTestId("scene-stage").locator("canvas")).toBeVisible({ timeout: 40_000 });
  const pick = page.getByTestId("scene-view").getByTestId("foundation-select");
  await expect(pick).toBeEnabled({ timeout: 20_000 });
  await pick.selectOption("crawl_space");
  await expect(page.getByTestId("scene-view").getByTestId("foundation-price")).toContainText(/\d.*€/, { timeout: 30_000 });
  await shot(page, "suunnittelija.png");
});

test("puhelinkoko: maisema ja säätimet mahtuvat", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openScene(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect((await page.getByTestId("scene-stage").boundingBox())!.height).toBeGreaterThan(110);
  await shot(page, "puhelin.png");
});

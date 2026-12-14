import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/
async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}

const tab = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).first();
const offsetInput = (page: Page) => page.locator("label", { hasText: "Siirtymä (mm)" }).locator("input");

test("savutesti: kirjautuminen, 3D, muokkaus, kumoa, chat, materiaalit, CSV", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  // 1. Kirjautuminen
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });

  // 2. Oma testiprojekti (ei riko muita projekteja)
  await tab(page, "Projektit").click();
  await page.getByLabel("Uuden projektin nimi").fill(`E2E ${Date.now()}`);
  await page.getByRole("button", { name: "Luo", exact: true }).click();
  await expect(page.getByTestId("log-count")).toHaveText("Hirsiä: 99", { timeout: 30_000 });
  await expect(page.locator("canvas")).toBeVisible();
  await page.waitForTimeout(2500); // anna 3D-näkymän piirtyä
  await shot(page, "01-3d.png");

  // 3. Pohja: vedä ikkunaa O1 -> malli päivittyy
  await tab(page, "2D-pohja").click();
  const win = page.locator("svg polygon[fill='#38bdf8']").first();
  await expect(win).toBeVisible();
  const box = (await win.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await expect(offsetInput(page)).toBeVisible();
  const before = Number(await offsetInput(page).inputValue());
  await page.mouse.move(box.x + box.width / 2 + 25, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect(async () => expect(Number(await offsetInput(page).inputValue())).not.toBe(before)).toPass({ timeout: 15_000 });
  const moved = Number(await offsetInput(page).inputValue());
  expect(moved).toBeGreaterThan(before);
  await shot(page, "02-plan.png");

  // 4. Kumoa palauttaa alkuperäisen
  const undo = page.getByRole("button", { name: /Kumoa/ }).first();
  await expect(undo).toBeEnabled();
  await undo.click();
  await expect(async () => expect(Number(await offsetInput(page).inputValue())).toBe(before)).toPass({ timeout: 15_000 });

  // 5. Julkisivut ja hirsikaaviot
  await tab(page, "Julkisivut").click();
  await expect(page.locator("figure svg polygon").first()).toBeVisible();
  await page.waitForTimeout(300);
  await shot(page, "03-elevations.png");
  await tab(page, "Hirsikaaviot").click();
  await expect(page.getByText(/Hirsiluettelo \(99 kpl\)/)).toBeVisible();
  await shot(page, "04-diagrams.png");

  // 6. Chat: kattokaltevuus 25 astetta
  await tab(page, "3D").click();
  const roofInput = page.locator("label", { hasText: "Kattokaltevuus" }).locator("input");
  await expect(roofInput).toHaveValue("30");
  await tab(page, "Chat").click();
  await page.getByPlaceholder("Kirjoita käsky…").fill("muuta katon kaltevuudeksi 25 astetta");
  await page.getByRole("button", { name: "Lähetä" }).click();
  await expect(roofInput).toHaveValue("25", { timeout: 30_000 });
  await expect(page.getByTestId("tool-call").first()).toContainText("set_roof_pitch");
  await expect(page.getByTestId("sim-badge")).toBeVisible();
  await shot(page, "06-chat.png");

  // 7. Materiaalit ja ESIMERKKIHINTA
  await expect(page.getByTestId("bars").locator("svg").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("costs").getByText("ESIMERKKIHINTA").first()).toBeVisible();
  await expect(page.getByTestId("materials-loading")).toHaveCount(0, { timeout: 30_000 });
  await page.setViewportSize({ width: 1600, height: 1500 });
  await page.waitForTimeout(500);
  await shot(page, "05-materials.png");

  // 8. CSV-vienti
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-cutting.csv").click()]);
  expect(dl.suggestedFilename()).toMatch(/\.csv$/);

  expect(errors).toEqual([]);
});

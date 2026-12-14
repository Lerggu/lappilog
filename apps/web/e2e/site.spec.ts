import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Tontti ja sijoittelu (schema 1.5; docs/GEOMETRY_ENGINE.md "Tontti"). Kaava-arvot ovat TESTIARVOJA; tarkistukset eivät ole
// määräystenmukaisuustarkastus.
const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/site/
test.use({ deviceScaleFactor: 2 });
async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const tab = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).first();
async function commit(page: Page, testId: string, value: string) {
  const f = page.getByTestId(testId);
  await f.fill(value);
  await f.press("Enter");
}

test("tontti: raja, sijoittelu vetämällä, varoitus, kumoa, toinen rakennus ja 3D", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await tab(page, "Projektit").click();
  await page.getByLabel("Uuden projektin nimi").fill(`E2E tontti ${Date.now()}`);
  await page.getByRole("button", { name: "Luo", exact: true }).click();
  await expect(page.getByTestId("log-count")).toHaveText("Hirsiä: 99", { timeout: 30_000 });

  await page.getByTestId("tab-site").click();
  await expect(page.getByTestId("site-disclaimer")).toContainText("Ei määräystenmukaisuustarkastus");
  await expect(page.getByTestId("site-empty")).toBeVisible();

  // tonttiraja lomakkeella (20 × 30 m)
  await page.getByTestId("site-points").fill("0;0\n20000;0\n20000;30000\n0;30000");
  await page.getByTestId("site-save-boundary").click();
  await expect(page.getByTestId("site-boundary")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("site-summary")).toContainText("600");
  await expect(page.getByTestId("site-building-main")).toBeVisible();

  // päärakennus kentillä tontin keskelle, pohjoissuunta ja kaavan raja (TESTIARVO)
  await commit(page, "site-x", "7000");
  await expect(page.getByTestId("site-x")).toHaveValue("7000", { timeout: 20_000 });
  await commit(page, "site-y", "11000");
  await expect(page.getByTestId("site-y")).toHaveValue("11000", { timeout: 20_000 });
  await commit(page, "site-north-deg", "15");
  await expect(page.getByTestId("site-north")).toHaveAttribute("transform", /rotate\(15\)/, { timeout: 20_000 });
  await commit(page, "site-rule-min_boundary_distance_mm", "4000");
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_RULES_MISSING]")).toHaveCount(0, { timeout: 20_000 });
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_BOUNDARY_DISTANCE_BELOW_MIN]")).toHaveCount(0);
  await page.waitForTimeout(800);
  await shot(page, "01-tontti-raja-ja-rakennus.png");

  // siirto vetämällä kohti länsirajaa → etäisyysvaroitus
  const poly = page.getByTestId("site-building-main").locator("polygon");
  const box = (await poly.boundingBox())!;
  const svg = (await page.getByTestId("site-svg").boundingBox())!;
  const pxPerMm = svg.height / 37000; // näkymän korkeus ≈ tontti 30 m + 2 × 3 m reunus (+ pienet erot leveyssuhteessa)
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 5000 * pxPerMm, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_BOUNDARY_DISTANCE_BELOW_MIN]")).toBeVisible({ timeout: 20_000 });
  const movedX = Number(await page.getByTestId("site-x").inputValue());
  expect(movedX).toBeLessThan(4000);
  await page.waitForTimeout(800);
  await shot(page, "02-tontti-siirretty-varoitus.png");

  // kumoa → rakennus takaisin, varoitus poistuu
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /Kumoa/ }).first().click();
  await expect(page.getByTestId("site-x")).toHaveValue("7000", { timeout: 20_000 });
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_BOUNDARY_DISTANCE_BELOW_MIN]")).toHaveCount(0);

  // kierto ja toinen rakennus (sauna) lähelle → paloetäisyysvaroitus vain käyttäjän arvolla
  await page.getByTestId("site-rot-ccw").click();
  await expect(page.getByTestId("site-rot")).toHaveValue("15", { timeout: 20_000 });
  await page.getByText("Lisää muu rakennus").click();
  await page.getByTestId("site-new-name").fill("Sauna");
  await page.getByTestId("site-add-building").click();
  await expect(page.getByTestId("site-building-SB1")).toBeVisible({ timeout: 20_000 });
  // lisätty tontin keskelle päällekkäin → varoitus; siirretään kentillä vapaalle paikalle
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_BUILDINGS_OVERLAP]")).toBeVisible({ timeout: 20_000 });
  await page.getByTestId("site-select-SB1").click();
  await commit(page, "site-x", "15500");
  await expect(page.getByTestId("site-x")).toHaveValue("15500", { timeout: 20_000 });
  await commit(page, "site-y", "22000");
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_BUILDINGS_OVERLAP]")).toHaveCount(0, { timeout: 20_000 });
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_FIRE_DISTANCE_BELOW_USER_VALUE]")).toHaveCount(0);
  await commit(page, "site-rule-fire_distance_mm", "8000");
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_FIRE_DISTANCE_BELOW_USER_VALUE]")).toBeVisible({ timeout: 20_000 });
  await commit(page, "site-rule-building_rights_m2", "50");
  await expect(page.getByTestId("site-warnings").locator("[data-issue=SITE_FLOOR_AREA_EXCEEDS_RIGHTS]")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("site-rights-used")).toBeVisible();
  // aurinko: sijainti (Rovaniemi, TESTI)
  await commit(page, "site-lat", "66.5");
  await expect(page.getByTestId("site-lat")).toHaveValue("66.5", { timeout: 20_000 });
  await commit(page, "site-lon", "25.7");
  await expect(page.getByTestId("site-sun")).toContainText("Atsimuutti", { timeout: 20_000 });
  await page.waitForTimeout(800);
  await shot(page, "03-tontti-sauna-varoitukset-aurinko.png");

  // 3D: maanpinta tontin muotoisena ja muut rakennukset
  await tab(page, "3D").click();
  await page.waitForTimeout(2000);
  const cv = (await page.locator("canvas").first().boundingBox())!;
  await page.mouse.move(cv.x + cv.width / 2, cv.y + cv.height / 2);
  for (let i = 0; i < 12; i++) { await page.mouse.wheel(0, 400); await page.waitForTimeout(80); }
  await page.waitForTimeout(1500);
  await shot(page, "04-tontti-3d.png");
  expect(errors).toEqual([]);
});

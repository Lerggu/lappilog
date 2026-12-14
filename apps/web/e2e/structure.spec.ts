import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Kantavat rakenteet suunnittelijassa (schema 1.4; docs/GEOMETRY_ENGINE.md "Kantavat rakenteet"). Ei rakennelaskentaa: paneeli näyttää "alustava, vaatii rakennesuunnittelijan mitoituksen".
const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/structure/
test.use({ deviceScaleFactor: 2 });
async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const tab = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).first();
const system = (page: Page, v: string) => page.getByTestId("structure-system").selectOption(v);
const members = (page: Page) => page.getByTestId("structure-materials").locator("tbody tr");

test("kattorakenne: järjestelmän vaihto, varoitukset, pilari ja kumoa", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await tab(page, "Projektit").click();
  await page.getByLabel("Uuden projektin nimi").fill(`E2E rakenne ${Date.now()}`);
  await page.getByRole("button", { name: "Luo", exact: true }).click();
  await expect(page.getByTestId("log-count")).toHaveText("Hirsiä: 99", { timeout: 30_000 });
  await page.waitForTimeout(1500);

  const section = page.getByTestId("structure-section");
  await expect(section).toBeVisible();
  await expect(page.getByTestId("structure-disclaimer")).toContainText("rakennesuunnittelijan mitoituksen");
  // orret eivät kuulu tasakatolle: harjakatolla orsi on valittavissa
  await expect(page.getByTestId("structure-system").locator("option[value=purlins]")).toHaveCount(1);

  // kattoparret
  await system(page, "rafters");
  await expect(page.getByTestId("structure-materials")).toBeVisible({ timeout: 20_000 });
  expect(await members(page).count()).toBeGreaterThan(0);
  await expect(page.getByTestId("structure-issues").locator("[data-issue=STRUCTURE_SIZING_REQUIRED]")).toBeVisible();
  await expect(page.getByTestId("structure-issues").locator("[data-issue=SNOW_LOAD_UNKNOWN]")).toBeVisible();
  await expect(page.getByTestId("structure-toggle")).toBeVisible();
  await section.scrollIntoViewIfNeeded();
  await page.getByTestId("structure-issues").scrollIntoViewIfNeeded();
  await page.waitForTimeout(1500);
  await shot(page, "01-suunnittelija-parret-paneeli-varoituksineen.png");

  // ristikot: ristikkorivit ja valmistajavaroitus
  await system(page, "trusses");
  await expect(page.getByTestId("structure-trusses")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("structure-issues").locator("[data-issue=STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER]")).toBeVisible();
  await page.waitForTimeout(1500);
  await shot(page, "02-suunnittelija-ristikot.png");

  // k-jako vaihtuu
  await page.getByTestId("structure-spacing").selectOption("600");
  await expect(page.getByTestId("structure-trusses")).toContainText(/jako 5\d\d mm|jako 6\d\d mm/, { timeout: 20_000 });

  // orsikatto
  await system(page, "purlins");
  await expect(page.getByTestId("structure-materials")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("structure-purlin-section")).toBeVisible();
  await page.waitForTimeout(1500);
  await shot(page, "03-suunnittelija-orsikatto.png");

  // katto pois: rakenne näkyy omalla paikallaan
  await page.getByTestId("roof-toggle").uncheck();
  await page.waitForTimeout(1500);
  await shot(page, "04-suunnittelija-katto-pois-rakenne-nakyy.png");
  await page.getByTestId("roof-toggle").check();

  // pilari lomakkeella
  await expect(page.getByTestId("member-list")).toContainText("Ei lisättyjä");
  await page.getByTestId("member-x").fill("6600");
  await page.getByTestId("member-x").blur();
  await page.getByTestId("member-add").click();
  await expect(page.getByTestId("member-list")).toContainText("C1", { timeout: 20_000 });
  await expect(page.getByTestId("member-detail")).toBeVisible();
  await expect(page.getByTestId("column-editor")).toBeVisible();
  await page.getByTestId("col-height").count();
  // pohjassa pilari näkyy ja on valittavissa
  await tab(page, "2D-pohja").click();
  await expect(page.locator("[data-member=C1]")).toBeVisible();
  await page.getByTestId("plan-structure-toggle").check();
  await shot(page, "05-suunnittelija-pohja-pilari-ja-jako.png");
  await tab(page, "3D").click();
  await page.waitForTimeout(1500);
  await shot(page, "06-suunnittelija-pilari-3d.png");

  // kumoa poistaa pilarin
  const undo = page.getByRole("button", { name: /Kumoa/ }).first();
  await expect(undo).toBeEnabled();
  await undo.click();
  await expect(page.getByTestId("member-list")).toContainText("Ei lisättyjä", { timeout: 20_000 });
  // pilari terassilla: terassi + pilari terassin kulmaan (lomake), valinta näyttää muokkauksen
  await page.getByText("Lisää terassi").click();
  await page.getByRole("button", { name: "+ Terassi" }).click();
  await expect(page.getByTestId("terrace-list").locator("li").first()).toContainText("T1", { timeout: 20_000 });
  await page.getByTestId("member-x").fill("3600");
  await page.getByTestId("member-x").blur();
  await page.getByTestId("member-y").fill("-2800");
  await page.getByTestId("member-y").blur();
  await page.getByTestId("member-add").click();
  await expect(page.getByTestId("member-list")).toContainText("C1", { timeout: 20_000 });
  await page.getByTestId("col-x").fill("3500");
  await page.getByTestId("col-x").blur();
  await expect(page.getByTestId("member-list")).toContainText("C1", { timeout: 20_000 });
  await page.getByTestId("member-detail").scrollIntoViewIfNeeded();
  await page.waitForTimeout(1500);
  await shot(page, "07-suunnittelija-pilari-terassilla.png");
  expect(errors).toEqual([]);
});

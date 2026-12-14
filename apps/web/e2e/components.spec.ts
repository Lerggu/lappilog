import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Vaihe 3: komponenttikirjastot, kalusteet, pintakäsittely, kate ja pohjamallit. Odottaa API:a (E2E_API_URL, oletus :8310) ja webiä.
const SHOT_DIR = process.env.SHOT_DIR;
test.use({ deviceScaleFactor: 2 });
async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const tab = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).first();
const settle = (page: Page) => page.waitForTimeout(700);

test("vaihe 3: rantasauna-malli, kiuas, kuullote, kate, ikkunatuote", async ({ page }) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });

  // --- Mallikirjasto: kortit, grillikota "ei vielä tuettu"
  await tab(page, "Mallit").click();
  await expect(page.locator("[data-template]")).toHaveCount(18, { timeout: 15_000 });
  await expect(page.locator("[data-template-unsupported='grillikota']")).toContainText("Ei vielä tuettu");
  await page.getByTestId("template-open-rantasauna").click();
  await shot(page, "01-mallikirjasto.png");

  // parametrilomake: raja-arvon alitus estää luonnin
  const width = page.getByTestId("param-width_mm");
  await width.fill("4100");
  await expect(page.getByTestId("param-error-width_mm")).toContainText("vähintään");
  await expect(page.getByTestId("template-create")).toBeDisabled();
  await width.fill("4400");
  await page.getByLabel("Projektin nimi").fill(`E2E rantasauna ${Date.now()}`);
  await page.getByTestId("template-create").click();
  await expect(page.getByTestId("fixture-list").locator("li").first()).toContainText("FX1", { timeout: 40_000 });
  await expect(page.getByTestId("fixture-list")).toContainText("Savupiippu");
  await expect(page.getByTestId("fixture-list")).toContainText("Lauteet");

  // --- Kuullote (sävykartta) ulko + sisä
  await page.getByTestId("stain-toggle-exterior").click();
  await expect(page.locator("[data-testid='swatch-map-exterior'] button[data-color-code]").first()).toBeVisible({ timeout: 15_000 });
  const tiles = await page.locator("[data-testid='swatch-map-exterior'] button[data-color-code]").count();
  expect(tiles).toBeGreaterThanOrEqual(30);
  await page.locator("[data-testid='swatch-map-exterior'] button[data-color-code='5051']").click();
  await expect(page.getByTestId("stain-liters-exterior")).toContainText(/\d/, { timeout: 15_000 });
  await expect(page.getByTestId("stain-summary-exterior")).toContainText("Pihka");
  await shot(page, "05-savykartta.png");
  await page.getByTestId("stain-toggle-interior").click();
  await expect(page.locator("[data-testid='swatch-map-interior'] button[data-color-code]").first()).toBeVisible({ timeout: 15_000 });
  await page.locator("[data-testid='swatch-map-interior'] button[data-color-code]").first().click();
  await expect(page.getByTestId("stain-summary-interior")).toBeVisible({ timeout: 15_000 });

  // --- Kate: materiaali ja väri
  await page.getByTestId("choose-roof").click();
  await expect(page.getByTestId("product-list").locator("[data-product]").first()).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("product-picker").getByLabel("Tyyppi", { exact: true }).selectOption("metal");
  await expect(page.locator("[data-product='ruukki-classic']")).toBeVisible({ timeout: 15_000 });
  await page.locator("[data-product='ruukki-classic'] [data-testid='pick-product']").click();
  await expect(page.getByTestId("roof-colors")).toBeVisible({ timeout: 15_000 });
  await page.locator("[data-testid='roof-colors'] button[data-color-code='RR33']").click();
  await expect(page.getByTestId("roofing-area")).toContainText("m²", { timeout: 15_000 });
  await expect(page.getByTestId("roof-summary")).toContainText("RR33");

  // --- Kiuas: valitse, siirrä, käännä
  await page.getByTestId("fixture-list").getByRole("button", { name: /FX1/ }).click();
  await expect(page.getByTestId("fixture-detail")).toContainText("Kiuas FX1");
  const x0 = Number(await page.getByTestId("fx-x").inputValue());
  await page.getByRole("button", { name: "Vaihda tuote" }).click();
  await expect(page.getByTestId("product-list").locator("[data-product]").first()).toBeVisible({ timeout: 15_000 });
  await shot(page, "04-tuoteselain-kiukaat.png");
  const first = page.locator("[data-testid='product-list'] [data-product]").first();
  const firstId = await first.getAttribute("data-product");
  await first.getByTestId("pick-product").click();
  await expect(page.getByTestId("fixture-detail")).toContainText(firstId!.split("-")[0].slice(0, 3), { ignoreCase: true, timeout: 15_000 });

  // 2D: raahaa kiuasta
  await tab(page, "2D-pohja").click();
  await settle(page);
  const poly = page.locator("g[data-fixture='FX1'] polygon").last();
  const bb = (await poly.boundingBox())!;
  // tartu kiukaan nurkasta (savupiippu on kiukaan päällä keskellä)
  const gx = bb.x + bb.width * 0.15, gy = bb.y + bb.height * 0.85;
  await page.mouse.move(gx, gy);
  await page.mouse.down();
  await page.mouse.move(gx + 25, gy + 6, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => Number(await page.getByTestId("fx-x").inputValue()), { timeout: 15_000 }).not.toBe(x0);
  await expect(page.getByTestId("fixture-detail")).toContainText("Kiuas FX1");
  await page.getByTestId("fx-rotate").click();
  await expect(page.locator("g[data-fixture='FX1'] text").first()).toBeVisible();
  await expect(page.locator("[data-clearance='FX1']")).toBeVisible({ timeout: 15_000 });
  await settle(page);
  await shot(page, "03-2d-kalusteet.png");

  // varoitusteksti: siirrä kiuas seinän viereen → HEATER_CLEARANCE selkokielellä
  await page.getByTestId("fx-x").fill("120");
  await page.getByTestId("fx-x").press("Enter");
  await expect(page.locator("[data-issue='HEATER_CLEARANCE'], [data-issue='FIXTURE_COLLIDES_WALL'], [data-issue='FIXTURE_OUTSIDE_BUILDING']").first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("issue-list").getByTestId("issue-hint").first()).toContainText("Ohje");

  // --- Ikkunatuote: valitse aukolle tuote ja mitoita aukko
  const opening = page.getByRole("button", { name: /^O\d.*ikkuna/ }).first();
  await opening.click();
  await page.getByTestId("choose-product").click();
  await expect(page.getByTestId("product-list").locator("[data-product]").first()).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("resize-opening").check();
  const win = page.locator("[data-testid='product-list'] [data-product]").first();
  const winId = (await win.getAttribute("data-product"))!;
  await win.getByTestId("pick-product").click();
  await expect(page.getByTestId("opening-products")).toContainText(/Pihla|Lammin|Kaski|Harvia|Swedoor|Termo/i, { timeout: 15_000 });
  void winId;

  // --- Poisto vahvistusmodaalilla + lisäys (kiuas, huoneen keskelle)
  await page.getByTestId("fixture-list").getByRole("button", { name: /FX1/ }).click();
  await page.getByTestId("fx-remove").click();
  await expect(page.getByTestId("confirm-dialog")).toBeVisible();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("fixture-list")).not.toContainText("FX1 ·", { timeout: 15_000 });
  await page.getByTestId("add-sauna_heater").click();
  await expect(page.getByTestId("picker-count")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("product-list").locator("[data-product]").first()).toBeVisible();
  await page.getByTestId("pick-product").first().click();
  await expect(page.getByTestId("place-hint")).toBeVisible();
  await page.getByTestId("place-center").click();
  await expect(page.getByTestId("fixture-list")).toContainText("Kiuas", { timeout: 15_000 });

  // --- 3D väreineen
  await tab(page, "3D").click();
  await page.waitForTimeout(3000);
  await shot(page, "02-3d-rantasauna-varit.png");

  // kumoa toimii kalusteiden jälkeen
  await page.keyboard.press("Control+z");
  expect(errors, errors.join("\n")).toEqual([]);
});

test("sauna: kylpytupamalli suunnittelijassa, lauteiden muoto ja tasot oikeasta paneelista, 2D piirtää muodon", async ({ page }) => {
  test.setTimeout(180_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await tab(page, "Mallit").click();
  await page.getByTestId("template-open-saunamokki-kylpytupa").click();
  await page.getByLabel("Projektin nimi").fill(`E2E kylpytupa ${Date.now()}`);
  await page.getByTestId("template-create").click();
  await expect(page.getByTestId("fixture-list")).toContainText("Lauteet", { timeout: 40_000 });
  await tab(page, "2D-pohja").click();
  await settle(page);
  await page.getByTestId("fixture-list").getByRole("button", { name: /Lauteet/ }).first().click();
  await expect(page.getByTestId("fx-bench-shape")).toHaveValue("straight");
  const benchId = (await page.getByTestId("fixture-detail").innerText()).match(/FX\d+/)![0];
  const parts = page.locator(`g[data-fixture='${benchId}'] rect`);
  await expect(parts).toHaveCount(2);                                   // suora, 2 tasoa
  await page.getByTestId("fx-bench-shape").selectOption("l_shape");
  await expect(page.getByTestId("fx-bench-shape")).toHaveValue("l_shape", { timeout: 15_000 });
  await expect(parts).toHaveCount(4, { timeout: 15_000 });              // T1, T1L, T2, T2L
  await expect(page.getByTestId("fx-bench-wing")).toBeVisible();
  await settle(page);
  await shot(page, "07-suunnittelija-2d-L-lauteet.png");
  await page.getByTestId("fx-bench-shape").selectOption("stepped");
  await expect(page.getByTestId("fx-bench-shape")).toHaveValue("stepped", { timeout: 15_000 });
  await expect(page.getByTestId("fx-bench-tiers")).toHaveValue("2");
  await expect(parts).toHaveCount(2, { timeout: 15_000 });              // istuin + askelma
  await settle(page);
  await shot(page, "08-suunnittelija-2d-porraslaude.png");
  // 3 tasoa ei mahdu 2,2 m löylyhuoneeseen kiukaan suojaetäisyyden vuoksi → selkeä virhe, malli ennallaan
  await page.getByTestId("fx-bench-tiers").selectOption("3");
  await expect(page.getByTestId("error-banner")).toContainText("suojaetäisyyden", { timeout: 15_000 });
  await expect(page.getByTestId("fx-bench-tiers")).toHaveValue("2");
  await expect(parts).toHaveCount(2);
  await shot(page, "10-suunnittelija-3-tasoa-ei-mahdu.png");
  await tab(page, "3D").click();
  await page.waitForTimeout(3000);
  await shot(page, "09-suunnittelija-3d-porraslaude.png");
  expect(errors, errors.join("\n")).toEqual([]);
});

test("vaihe 3: katon kaltevuus ja kate (ROOF_PITCH_MATERIAL) aitta-mallilla", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await tab(page, "Mallit").click();
  await page.getByTestId("template-open-aitta").click();
  await page.getByLabel("Projektin nimi").fill(`E2E aitta ${Date.now()}`);
  await page.getByTestId("template-create").click();
  await expect(page.getByTestId("roof-material")).toBeVisible({ timeout: 40_000 });
  await page.getByTestId("choose-roof").click();
  await page.getByTestId("product-picker").getByLabel("Tyyppi", { exact: true }).selectOption("tile");
  await expect(page.getByTestId("product-list").locator("[data-product]").first()).toBeVisible({ timeout: 15_000 });
  await page.getByTestId("pick-product").first().click();
  // loiva katto, jota tiili ei salli
  const pitch = page.locator("label", { hasText: "Kattokaltevuus (°)" }).locator("input");
  await pitch.fill("6");
  await pitch.press("Enter");
  await expect(page.getByTestId("roof-issue-ROOF_PITCH_MATERIAL")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("roof-issue-ROOF_PITCH_MATERIAL")).toContainText("Kattokaltevuus ei sovi");
});

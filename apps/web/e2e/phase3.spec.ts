import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/phase3/
test.use({ deviceScaleFactor: 2 });
async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const nav = (page: Page, key: string) => page.getByTestId(`nav-${key}`).click();
async function login(page: Page, email: string, pw: string) {
  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill(email);
  await page.getByLabel("Salasana").fill(pw);
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("app-root")).toBeVisible({ timeout: 30_000 });
}
async function logout(page: Page) {
  await page.getByRole("button", { name: "Kirjaudu ulos" }).click();
  await expect(page.getByLabel("Sähköposti")).toBeVisible({ timeout: 15_000 });
}

test("vaihe 3: kutsu → asiakas → tarjouspyyntö → tarjous → hyväksyntä → tilaus → PRODUCTION_BLOCKED", async ({ page }) => {
  test.setTimeout(300_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const stamp = Date.now();
  const email = `asiakas.${stamp}@example.test`;
  const pw = "asiakas-salasana-1";

  // 1. Valmistaja kutsuu asiakkaan ja jakaa projektin
  await login(page, "demo@lappilog.local", "demo");
  await expect(page.getByTestId("app-root")).toHaveAttribute("data-surface", "staff");
  for (const k of ["design", "requests", "orders", "resellers", "customers"]) await expect(page.getByTestId(`nav-${k}`)).toBeVisible();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await shot(page, "01-valmistaja-suunnittelu.png");
  await nav(page, "customers");
  await page.getByLabel("Kutsuttavan sähköposti").fill(email);
  await page.getByLabel("Kutsuttavan nimi").fill("Matti Mökkeilijä");
  await page.getByLabel("Jaettava projekti").selectOption({ index: 1 });
  await page.getByTestId("invite-create").click();
  const link = await page.getByTestId("invite-link").inputValue();
  expect(link).toMatch(/\/invite\/[A-Za-z0-9_-]{20,}$/);
  await expect(page.getByTestId("invite-link-box")).toContainText("Sähköpostia ei lähetetty");
  await shot(page, "02-kutsu-luotu-linkki.png");
  await expect(page.getByTestId("invite-row").first()).toHaveAttribute("data-status", "pending");
  await logout(page);

  // 2. Kutsusivu: esikatselu, lyhyt salasana hylätään, hyväksyntä → kirjautuminen portaaliin
  const path = new URL(link).pathname;
  await page.goto(path);
  await expect(page.getByTestId("invite-preview")).toContainText(email);
  await expect(page.getByTestId("invite-existing-hint")).toContainText("nykyinen salasana");
  await shot(page, "03-kutsusivu.png");
  await page.getByLabel("Salasana", { exact: true }).fill("lyhyt");
  await page.getByLabel("Salasana uudelleen").fill("lyhyt");
  await page.getByTestId("invite-accept").click();
  await expect(page.getByTestId("sales-error")).toContainText("vähintään 10");
  await page.getByLabel("Salasana", { exact: true }).fill(pw);
  await page.getByLabel("Salasana uudelleen").fill(pw);
  await page.getByTestId("invite-accept").click();
  await expect(page.getByTestId("app-root")).toHaveAttribute("data-surface", "portal", { timeout: 30_000 });
  await expect(page.getByTestId("portal-project-item").first()).toBeVisible();
  await expect(page.getByTestId("nav-design")).toHaveCount(0);
  await expect(page.getByTestId("portal-viewer").locator("canvas")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(2500);
  await shot(page, "04-portaali-projekti-3d.png");
  await page.getByTestId("pv-plan").click();
  await expect(page.locator("svg.bg-white").first()).toBeVisible();
  await shot(page, "05-portaali-2d.png");

  // 3. Käytetty kutsu → virheteksti
  await page.evaluate(() => localStorage.clear());
  await page.goto(path);
  await expect(page.getByTestId("invite-error")).toContainText("Kutsu on jo käytetty");
  await shot(page, "06-kutsu-kaytetty.png");

  // 4. Asiakas pyytää tarjouksen ja kommentoi
  await login(page, email, pw);
  await page.getByTestId("portal-request-send").scrollIntoViewIfNeeded();
  await page.getByLabel("Viesti valmistajalle").fill("Haluaisin tarjouksen tästä mökistä.");
  await page.getByTestId("portal-request-send").click();
  await expect(page.getByTestId("portal-request-ok")).toContainText("TPY-");
  await page.getByLabel("Uusi kommentti").fill("Voisiko terassi olla isompi?");
  await page.getByTestId("comment-send").click();
  await expect(page.getByTestId("comment").first()).toContainText("Voisiko terassi olla isompi?");
  await shot(page, "07-portaali-pyynto-kommentti.png");
  await logout(page);

  // 5. Valmistaja: jono → aloita → avaa projekti → tarjous → tarkastus → lähetys
  await login(page, "demo@lappilog.local", "demo");
  await nav(page, "requests");
  await page.getByTestId("qr-filter-new").click();
  const row = page.getByTestId("qr-row").filter({ hasText: "Haluaisin tarjouksen" }).first();
  await expect(row).toBeVisible();
  await expect(row.getByTestId("email-unverified")).toContainText("Sähköpostia ei vahvistettu");
  await shot(page, "08-tarjouspyyntojono.png");
  await row.getByTestId("qr-start").click();
  await page.getByTestId("qr-filter-in_progress").click();
  const row2 = page.getByTestId("qr-row").filter({ hasText: "Haluaisin tarjouksen" }).first();
  await expect(row2.getByTestId("qr-status")).toHaveText("Käsittelyssä");
  await row2.getByTestId("qr-open-project").click();
  await expect(page.getByTestId("quotations-view")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("quotation-new").click();
  // BUG-023: vastaanottajan valinta näkyy, kun projekti on jaettu (yksi jako → oletus)
  await expect(page.getByTestId("quotation-recipient")).toBeVisible();
  await expect(page.getByTestId("quotation-recipient").locator("option").first()).toContainText("projektin ainoa jako");
  await page.getByLabel("Asiakkaan nimi").fill("Matti Mökkeilijä");
  await page.getByTestId("quotation-create").click();
  await expect(page.getByTestId("quotation-status")).toContainText("Luonnos", { timeout: 30_000 });
  await page.getByTestId("quotation-review").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("quotation-status")).toContainText("Tarkastettu");
  await page.getByTestId("quotation-send").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("quotation-status")).toContainText("Lähetetty");
  await shot(page, "09-valmistaja-tarjous-lahetetty.png");
  await nav(page, "requests");
  await page.getByTestId("qr-filter-quoted").click();
  await expect(page.getByTestId("qr-row").filter({ hasText: "Haluaisin tarjouksen" }).first()).toBeVisible();
  await logout(page);

  // 6. Asiakas hyväksyy kuittauksella (esimerkkihinnat)
  await login(page, email, pw);
  const q = page.getByTestId("portal-quotation").first();
  await expect(q).toBeVisible({ timeout: 30_000 });
  await expect(q.getByTestId("portal-totals")).toBeVisible();
  await expect(page.getByText("Sisäinen kustannus")).toHaveCount(0);
  await shot(page, "10-portaali-tarjous.png");
  await q.getByTestId("portal-accept").click();
  const ack = page.getByTestId("example-ack");
  if (await ack.count()) {
    await expect(page.getByTestId("decision-confirm")).toBeDisabled();
    await shot(page, "11-portaali-kuittausmodaali.png");
    await ack.check();
  }
  await page.getByTestId("decision-confirm").click();
  await expect(page.getByTestId("portal-quotation-status").first()).toHaveText("Hyväksytty", { timeout: 15_000 });
  await shot(page, "12-portaali-hyvaksytty.png");
  await logout(page);

  // 7. Valmistaja luo tilauksen, vahvistus → PRODUCTION_BLOCKED
  await login(page, "demo@lappilog.local", "demo");
  // SEC-035: kutsulla luotu tili on vahvistamaton → merkintä kutsulistassa
  await nav(page, "customers");
  await page.getByTestId("inv-filter-accepted").click();
  await expect(page.getByTestId("invite-row").filter({ hasText: email }).getByTestId("email-unverified")).toContainText("Sähköpostia ei vahvistettu");
  await shot(page, "12b-kutsulista-vahvistamaton.png");
  await nav(page, "requests");
  await page.getByTestId("qr-filter-closed").click();
  await expect(page.getByTestId("qr-row").filter({ hasText: "Haluaisin tarjouksen" }).first().getByTestId("qr-status")).toHaveText("Suljettu");
  await page.getByTestId("qr-row").filter({ hasText: "Haluaisin tarjouksen" }).first().getByText("Tarjous hyväksytty").waitFor();
  await nav(page, "design");
  await page.getByRole("button", { name: "Tarjoukset", exact: true }).first().click();
  const accepted = page.getByTestId("quotation-item").filter({ hasText: "Hyväksytty" }).first();
  await accepted.click();
  await page.getByTestId("order-create").click();
  await page.getByLabel("Tilauksen toimitusosoite").fill("Mökkitie 1, 96100 Rovaniemi");
  await page.getByLabel("Tilauksen huomiot").fill("Toimitus ennen juhannusta.");
  await page.getByLabel("Tilauksen sisäiset huomiot").fill("Asiakas hintatietoinen.");
  await page.getByTestId("order-create-confirm").click();
  await expect(page.getByTestId("order-created")).toContainText("TLK-");
  await nav(page, "orders");
  await expect(page.getByTestId("order-detail")).toHaveAttribute("data-status", "draft", { timeout: 15_000 });
  await expect(page.getByTestId("production-blocked")).toBeVisible();
  await expect(page.getByTestId("order-customer-notes")).toContainText("juhannusta");
  await expect(page.getByTestId("order-internal-notes")).toContainText("hintatietoinen");
  await shot(page, "13-tilaus-luonnos.png");
  await page.getByTestId("order-confirm").click();
  const ackO = page.getByTestId("order-ack");
  if (await ackO.count()) await ackO.check();
  await page.getByTestId("order-action-confirm").click();
  await expect(page.getByTestId("order-action-dialog").getByTestId("production-blocked")).toBeVisible();
  await expect(page.getByTestId("order-action-dialog").getByTestId("blocked-reasons")).toBeVisible();
  await shot(page, "14-tilaus-production-blocked.png");
  await page.getByRole("button", { name: "Sulje", exact: true }).click();
  await expect(page.getByTestId("order-detail")).toHaveAttribute("data-status", "draft");
  // hankintaluonnos (ei lähetä mitään)
  await page.getByTestId("po-create").click();
  await expect(page.getByTestId("po-info")).toContainText("Mitään ei ole lähetetty");
  await page.getByTestId("po-approve").click();
  await expect(page.getByTestId("po-status")).toHaveText("Hyväksytty");
  await page.getByTestId("po-mark-sent").click();
  await expect(page.getByTestId("po-info")).toContainText("mitään ei lähetetty");
  await shot(page, "15-hankintaluonnos-merkitty.png");
  await logout(page);

  // 8. Asiakas ei näe luonnostilausta
  await login(page, email, pw);
  await nav(page, "orders");
  await expect(page.getByTestId("order-list")).toContainText("Ei tilauksia");
  await nav(page, "requests");
  await expect(page.getByTestId("qr-row").first()).toBeVisible();
  await shot(page, "16-portaali-pyynnot.png");
  await expect(page.getByTestId("email-unverified")).toHaveCount(0); // asiakas ei näe omaa merkintäänsä
  expect(errors).toEqual([]);
});

test("vaihe 3: jälleenmyyjä kutsutaan, näkymät ja provisio-yhteenveto", async ({ page }) => {
  test.setTimeout(180_000);
  const stamp = Date.now();
  const email = `myyja.${stamp}@example.test`;
  const pw = "myyja-salasana-12";
  await login(page, "demo@lappilog.local", "demo");
  await nav(page, "customers");
  await page.getByLabel("Kutsun tarkoitus").selectOption("reseller");
  await page.getByLabel("Kutsuttavan sähköposti").fill(email);
  await page.getByLabel("Organisaation nimi").fill(`Pohjan Hirsi ${stamp}`);
  await page.getByLabel("Provisioprosentti").fill("7,5");
  await page.getByTestId("invite-create").click();
  const link = await page.getByTestId("invite-link").inputValue();
  await nav(page, "resellers");
  await expect(page.getByTestId("resellers-view")).toBeVisible();
  await logout(page);
  await page.goto(new URL(link).pathname);
  await page.getByLabel("Salasana", { exact: true }).fill(pw);
  await page.getByLabel("Salasana uudelleen").fill(pw);
  await page.getByTestId("invite-accept").click();
  await expect(page.getByTestId("app-root")).toHaveAttribute("data-surface", "reseller", { timeout: 30_000 });
  await expect(page.getByTestId("customers-view")).toBeVisible();
  await expect(page.getByTestId("nav-resellers")).toHaveCount(0);
  await shot(page, "17-jalleenmyyja-asiakkaat.png");
  await nav(page, "summary");
  await expect(page.getByTestId("summary-orders")).toHaveText("0");
  await shot(page, "18-jalleenmyyja-provisio.png");
  await nav(page, "requests");
  await page.getByTestId("request-new").click();
  await expect(page.getByTestId("request-form")).toBeVisible();
  await shot(page, "19-jalleenmyyja-tarjouspyynto.png");
  await logout(page);
  await login(page, "demo@lappilog.local", "demo");
  await nav(page, "resellers");
  await expect(page.getByTestId("reseller-row").first()).toBeVisible();
  await expect(page.getByTestId("report-table")).toBeVisible();
  await shot(page, "20-valmistaja-jalleenmyyjat.png");
});

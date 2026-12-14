import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { execSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const SHOT_DIR = process.env.SHOT_DIR; // esim. /mnt/project-files/lappilog/screenshots/phase4/
const API = process.env.E2E_API_URL ?? "http://localhost:8000";
// Testikanta: tilauksen tila `delivered` asetetaan suoraan kantaan, koska tilauksen vahvistus on estetty (PRODUCTION_BLOCKED).
const PSQL = process.env.E2E_PSQL ?? "";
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
async function api<T = unknown>(r: APIRequestContext, method: string, path: string, token: string | null, data?: unknown): Promise<T> {
  const res = await r.fetch(`${API}${path}`, { method, data, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  expect(res.status(), `${method} ${path}: ${await res.text()}`).toBeLessThan(300);
  return (await res.json()) as T;
}

test("vaihe 4: työ tilauksesta, portti, tarrat, skannaus, hyväksynnät, varasto, laatu, pakkaus, reklamaatio", async ({ page, request, browser }) => {
  test.setTimeout(420_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const stamp = Date.now();
  const custEmail = `tuotanto.asiakas.${stamp}@example.test`;
  const custPw = "asiakas-salasana-1";

  // --- Valmistelu rajapinnalla: oma projekti, asiakas (kutsu + jako), tarjous asiakkaalle, hyväksyntä, tilaus
  const owner = (await api<{ token: string }>(request, "POST", "/api/auth/login", null, { email: "demo@lappilog.local", password: "demo" })).token;
  const proj = await api<{ id: string }>(request, "POST", "/api/projects", owner, { name: `Tuotantotesti ${stamp}`, template: "test_building" });
  const inv = await api<{ token: string }>(request, "POST", "/api/invitations", owner, { email: custEmail, name: "Reka Reklamoija", purpose: "customer", kind: "individual", project_id: proj.id });
  const acc = await api<{ token: string }>(request, "POST", `/api/invite/${inv.token}/accept`, null, { password: custPw });
  const org = await api<{ id: string }>(request, "GET", "/api/org", acc.token);
  const q = await api<{ id: string }>(request, "POST", `/api/projects/${proj.id}/quotations`, owner, { customer_name: "Reka Reklamoija", customer_org_id: org.id });
  await api(request, "POST", `/api/projects/${proj.id}/quotations/${q.id}/review`, owner, {});
  await api(request, "POST", `/api/projects/${proj.id}/quotations/${q.id}/send`, owner, {});
  await api(request, "POST", `/api/portal/projects/${proj.id}/quotations/${q.id}/accept`, acc.token, { acknowledge_example_prices: true });
  const order = await api<{ id: string; number: string }>(request, "POST", `/api/projects/${proj.id}/quotations/${q.id}/order`, owner, { customer_notes: "Toimitus kesällä", internal_notes: "VIP" });
  // apu-työ vain aihiotunnuksen selvittämiseen; peruutetaan, jotta käyttöliittymän luonti ei törmää (JOB_EXISTS)
  const helperJob = await api<{ id: string }>(request, "POST", "/api/production/jobs", owner, { order_id: order.id });
  const plan = await api<{ summary: { to_purchase: { raw_material_id: string }[] } }>(request, "GET", `/api/production/jobs/${helperJob.id}/cutting-plan?use_inventory=false`, owner);
  const rawId = plan.summary.to_purchase[0].raw_material_id;
  await api(request, "POST", `/api/production/jobs/${helperJob.id}/cancel`, owner, { note: "e2e-valmistelu" });

  // --- 1. Omistaja: työ tilauksesta, vapautusportti
  await login(page, "demo@lappilog.local", "demo");
  for (const k of ["production", "claims"]) await expect(page.getByTestId(`nav-${k}`)).toBeVisible();
  await nav(page, "production");
  await expect(page.getByTestId("jobs-view")).toBeVisible();
  const optVal = await page.getByTestId("job-order-select").locator("option", { hasText: order.number }).getAttribute("value");
  await page.getByTestId("job-order-select").selectOption(optVal as string);
  await page.getByTestId("job-create").click();
  await expect(page.getByTestId("job-detail")).toHaveAttribute("data-status", "draft", { timeout: 20_000 });
  await expect(page.getByTestId("steps-table").getByTestId("step-row")).toHaveCount(6);
  const check = page.getByTestId("release-check");
  await expect(check).toBeVisible();
  for (const c of ["ORDER_NOT_CONFIRMED", "PRODUCTION_BLOCKED", "VALIDATION_NOT_APPROVED", "APPROVAL_MISSING_STRUCTURAL", "APPROVAL_MISSING_MANUFACTURING"]) {
    await expect(check.locator(`[data-code="${c}"]`)).toBeVisible();
  }
  await expect(check.locator('[data-code="SPECIES_MISSING"]')).toContainText("Puulajia ei ole valittu");
  await expect(page.getByTestId("job-species-select")).toBeVisible();
  await expect(check).toContainText("Tilausta ei ole vahvistettu");
  await expect(check).toContainText("Rakennesuunnittelijan hyväksyntä puuttuu");
  await expect(page.getByTestId("simulated").first()).toBeVisible();
  await shot(page, "01-tyo-vapautusportti.png");

  await page.getByTestId("job-release").click();
  await page.getByTestId("release-species").selectOption("any");
  await page.getByTestId("job-action-confirm").click();
  await expect(page.getByTestId("release-refused")).toBeVisible();
  await expect(page.getByTestId("release-refused-reasons").locator("[data-code]").first()).toBeVisible();
  await shot(page, "02-vapautus-estetty.png");
  await page.getByRole("button", { name: "Sulje", exact: true }).click();
  await expect(page.getByTestId("job-detail")).toHaveAttribute("data-status", "draft");

  await page.getByTestId("mfg-files-btn").click();
  await expect(page.getByTestId("mfg-files-result")).toHaveAttribute("data-kind", "gate");
  await shot(page, "03-valmistustiedostot-estetty.png");

  // --- 2. Tarrat: PDF ja rivit
  await page.getByTestId("jobtab-labels").click();
  await expect(page.getByTestId("label-row").first()).toBeVisible();
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("labels-pdf-a4").click()]);
  const pdfPath = await dl.path();
  expect(readFileSync(pdfPath!).subarray(0, 4).toString()).toBe("%PDF");
  expect(dl.suggestedFilename()).toMatch(/^tarrat-TYO-.*-a4\.pdf$/);
  const [dl2] = await Promise.all([page.waitForEvent("download"), page.getByTestId("labels-pdf-roll").click()]);
  expect(readFileSync((await dl2.path())!).subarray(0, 4).toString()).toBe("%PDF");
  await shot(page, "04-tarrat.png");
  const qrUrl = (await page.getByTestId("label-row").first().locator("td").last().textContent())!.trim();
  expect(qrUrl).toMatch(/\/q\/[A-Za-z0-9_-]{8,}$/);

  // --- 3. Skannaussivu mobiilinäkymässä: ilman kirjautumista kirjautuminen, sitten virhetila (työ ei vapautettu)
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const mob = await ctx.newPage();
  const qPath = new URL(qrUrl).pathname;
  await mob.goto(qPath);
  await expect(mob.getByLabel("Sähköposti")).toBeVisible();
  await mob.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await mob.getByLabel("Salasana").fill("demo");
  await mob.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(mob.getByTestId("scan-box")).toBeVisible({ timeout: 20_000 });
  await mob.getByTestId("scan-step-cutting").click();
  await mob.getByTestId("scan-submit").click();
  await expect(mob.getByTestId("scan-error")).toContainText("ei ole vapautettu");
  await shot(mob, "05-skannaus-mobiili-virhe.png");
  if (PSQL) {
    // Vain testikannassa: vapautusportti on aina kiinni (PRODUCTION_BLOCKED), joten työ merkitään vapautetuksi suoraan kantaan,
    // jotta skannaus-, tarkastus- ja varausnäkymiä voidaan testata. Tämä ei ohita sovelluksen porttia.
    execSync(`${PSQL} -c "update production_jobs set status='released', released_at=now() where order_id='${order.id}' and status='draft'"`);
    await mob.reload();
    await expect(mob.getByTestId("scan-box")).toBeVisible({ timeout: 20_000 });
    await mob.getByTestId("scan-step-cutting").click();
    await mob.getByTestId("scan-submit").click();
    await expect(mob.getByTestId("scan-result")).toHaveAttribute("data-duplicate", "false");
    await expect(mob.getByTestId("scan-result")).toContainText("1/");
    await shot(mob, "05b-skannaus-mobiili-kirjattu.png");
    await mob.getByTestId("scan-submit").click();
    await expect(mob.getByTestId("scan-result")).toHaveAttribute("data-duplicate", "true");
    await expect(mob.getByTestId("scan-result")).toContainText("Jo skannattu");
    await mob.getByTestId("scan-step-quality").click();
    await mob.getByTestId("scan-submit").click();
    await expect(mob.getByTestId("scan-error")).toContainText("aiemmissa vaiheissa");
    await shot(mob, "05c-skannaus-mobiili-edellinen-vaihe.png");
  }
  await ctx.close();

  // --- 4. Hyväksynnät ja validointi
  await page.getByTestId("ptab-approvals").click();
  await page.getByTestId("approval-project").selectOption(proj.id);
  await page.getByTestId("validation-run").click();
  await expect(page.getByTestId("validation").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("validation").first().getByTestId("check-row").first()).toBeVisible();
  expect(await page.getByTestId("validation").first().getByTestId("check-row").evaluateAll((els) => els.map((e) => e.getAttribute("data-status")))).toContain("unverified");
  await expect(page.getByTestId("validation-approve")).toHaveCount(0); // ei hyväksyttävissä ennen statusta "läpäisty"
  await page.getByTestId("approval-create").click(); // ilman nimeä → virhe
  await expect(page.getByTestId("sales-error")).toBeVisible();
  await page.getByLabel("Hyväksyjän nimi").fill("Rakenne Rauno");
  await page.getByTestId("approval-create").click(); // pätevyys puuttuu
  await expect(page.getByTestId("sales-error")).toContainText("pätevyyden");
  await page.getByLabel("Pätevyys").fill("RIL-pätevyys (esimerkki)");
  await page.getByTestId("approval-create").click();
  await expect(page.getByTestId("approval-row").first()).toHaveAttribute("data-valid", "true");
  await shot(page, "06-hyvaksynnat-validointi.png");

  // --- 5. Koneet ja jonot
  await page.getByTestId("ptab-machines").click();
  await page.getByLabel("Koneen nimi").fill(`Katkaisusaha ${stamp}`);
  await page.getByLabel("Max pituus").fill("13000");
  await page.getByTestId("machine-create").click();
  await expect(page.getByTestId("machine-row").filter({ hasText: `Katkaisusaha ${stamp}` }).getByTestId("machine-unverified")).toBeVisible();
  await expect(page.getByTestId("queue-simulated")).toContainText("simuloitu");
  await shot(page, "08-koneet-jonot.png");

  // --- 6. Varasto: vastaanotto, saldo, hylky, katkaisusuunnitelma varastopätkillä
  await page.getByTestId("ptab-inventory").click();
  await page.getByLabel("Aihion tai profiilin tunniste").fill("tuntematon-aihio-xyz");
  await page.getByLabel("Määrä", { exact: true }).fill("4");
  await page.getByTestId("receive-submit").click();
  await expect(page.getByTestId("sales-error")).toBeVisible(); // tuntematon tunniste → 422
  await page.getByLabel("Aihion tai profiilin tunniste").fill(rawId);
  await page.getByLabel("Sijainti").fill("Halli A");
  await page.getByLabel("Erä", { exact: true }).fill(`LAH-${stamp}`);
  await page.getByTestId("receive-submit").click();
  await expect(page.getByTestId("receive-info")).toContainText("Vastaanotettu 4 kpl");
  const row = page.getByTestId("inventory-row").filter({ hasText: `LAH-${stamp}` }).first();
  await expect(row.getByTestId("qty-on-hand")).toHaveText("4");
  await row.getByRole("button", { name: "Tapahtumat" }).click();
  await expect(page.getByTestId("movement").first()).toContainText("Vastaanotto");
  await page.getByLabel("Hylättävä määrä").fill("1");
  await page.getByLabel("Hylkäyksen syy").fill("Halkeama päässä");
  await page.getByTestId("scrap").click();
  await expect(row.getByTestId("qty-on-hand")).toHaveText("3");
  await shot(page, "09-varasto.png");

  await page.getByTestId("ptab-jobs").click();
  await page.getByTestId("job-item").filter({ hasText: order.number }).first().click();
  await page.getByTestId("jobtab-stock").click();
  await page.getByTestId("plan-calc").click();
  await expect(page.getByTestId("cutting-plan")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("plan-inventory-bars")).not.toHaveText(/^0 /);
  await expect(page.getByTestId("to-purchase")).toBeVisible();
  await page.getByTestId("stock-reserve").click();
  if (PSQL) {
    await expect(page.getByTestId("stock-info")).toContainText("Varastopätkät varattu");
    await expect(page.getByTestId("reservations")).toContainText("varattu");
  } else await expect(page.getByTestId("sales-error")).toBeVisible(); // varaus vaatii vapautetun työn
  await shot(page, "10-katkaisusuunnitelma-varasto.png");

  // --- 7. Laatu: tarkastus (toleranssi puuttuu) ja poikkeama
  await page.getByTestId("jobtab-quality").click();
  await expect(page.getByTestId("inspection-form")).toBeVisible();
  if (!PSQL) { await expect(page.getByTestId("quality-draft-note")).toBeVisible(); }
  const item = page.getByTestId("check-item").first();
  const inputs = item.locator("input");
  if ((await inputs.count()) >= 2) { await inputs.nth(0).fill("2600"); await inputs.nth(1).fill("2601"); } else { await inputs.first().check(); }
  await page.getByTestId("inspection-save").click();
  await expect(page.getByTestId("inspection").first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("tolerance-missing").first()).toContainText("Toleranssit puuttuvat");
  await shot(page, "11-laatu-tarkastus.png");
  await page.getByLabel("Poikkeaman kuvaus").fill("Naarmu pinnassa");
  await page.getByTestId("deviation-create").click();
  await expect(page.getByTestId("deviation").first()).toHaveAttribute("data-status", "open");
  await page.getByLabel("Käsittelyn perustelu").fill("Hiotaan");
  await page.getByRole("button", { name: "Ratkaise" }).click();
  await expect(page.getByTestId("deviation").first()).toHaveAttribute("data-status", "resolved");

  // --- 8. Pakkaus, kuormat, kokoonpano, viennit
  await page.getByTestId("jobtab-packing").click();
  await page.getByTestId("packing-create").click();
  await expect(page.getByTestId("bundles")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("weight-missing")).toContainText("tiheys puuttuu");
  await expect(page.getByTestId("packing").getByTestId("draft-stamp")).toContainText("LUONNOS");
  await page.getByTestId("loads-create").click();
  await expect(page.getByTestId("load-table")).toBeVisible();
  await page.getByTestId("link-shipments").click();
  await expect(page.getByTestId("sales-error")).toBeVisible(); // tilausta ei vahvistettu → toimituksia ei luoda
  await page.getByTestId("assembly-load").click();
  await expect(page.getByTestId("assembly-seq")).toBeVisible();
  const [dl3] = await Promise.all([page.waitForEvent("download"), page.getByTestId("assembly-pdf").click()]);
  expect(readFileSync((await dl3.path())!).subarray(0, 4).toString()).toBe("%PDF");
  const [dl4] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-cutting.csv").click()]);
  expect(readFileSync((await dl4.path())!).toString()).toContain("LUONNOS");
  await shot(page, "12-pakkaus-kuormat.png");

  // mitätöityminen: mallin muutos mitätöi hyväksynnän ja validoinnin
  await api(request, "POST", `/api/projects/${proj.id}/tools/update_building_dimensions`, owner, { width_mm: 6200 });
  await page.reload();
  await nav(page, "production");
  await page.getByTestId("ptab-approvals").click();
  await page.getByTestId("approval-project").selectOption(proj.id);
  await expect(page.getByTestId("approval-invalid").first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("invalidated").first()).toBeVisible();
  await shot(page, "07-hyvaksynnat-mitatoity.png");
  if (PSQL) {
    // mallin muutos pysäyttää vapautetun työn (auto_hold)
    await page.getByTestId("ptab-jobs").click();
    await page.getByTestId("job-item").filter({ hasText: order.number }).first().click();
    await expect(page.getByTestId("job-detail")).toHaveAttribute("data-status", "on_hold", { timeout: 15_000 });
    await expect(page.getByTestId("job-detail")).toContainText("Pysäytetty");
    await shot(page, "07b-tyo-pysaytetty.png");
  }

  await logout(page);

  // --- 9. Reklamaatio portaalista (tilaus asetetaan toimitetuksi suoraan testikantaan)
  if (PSQL) execSync(`${PSQL} -c "update orders set status='delivered' where id='${order.id}'"`);
  await login(page, custEmail, custPw);
  await nav(page, "orders");
  await page.getByTestId("order-item").first().click();
  if (PSQL) {
    await expect(page.getByTestId("portal-claim-form")).toBeVisible();
    await expect(page.getByTestId("order-customer-notes")).toContainText("Toimitus kesällä");
    await expect(page.getByTestId("order-internal-notes")).toHaveCount(0);
    await page.getByLabel("Reklamaation kuvaus").fill("Hirsi 12 on vääntynyt.");
    await page.getByTestId("portal-claim-submit").click();
    await expect(page.getByTestId("claim-created")).toContainText("REK-");
    await nav(page, "claims");
    await expect(page.getByTestId("claim-detail")).toHaveAttribute("data-status", "open");
    await shot(page, "13-portaali-reklamaatio.png");
    await logout(page);

    await login(page, "demo@lappilog.local", "demo");
    await nav(page, "claims");
    await page.getByTestId("claim-item").filter({ hasText: "vääntynyt" }).first().click();
    await page.getByTestId("claim-resolve").click(); // perustelu puuttuu
    await expect(page.getByTestId("sales-error")).toContainText("perustelu");
    await page.getByLabel("Päätöksen perustelu").fill("Hirsi vaihdetaan uuteen seuraavassa toimituksessa.");
    await page.getByLabel("Sisäinen huomautus").fill("Reklamaatio hyväksytty takuulla");
    await page.getByTestId("claim-resolve").click();
    await expect(page.getByTestId("claim-detail")).toHaveAttribute("data-status", "resolved");
    await shot(page, "14-valmistaja-reklamaatio.png");
    await logout(page);
    await login(page, custEmail, custPw);
    await nav(page, "claims");
    await expect(page.getByTestId("claim-resolution")).toContainText("vaihdetaan uuteen");
    await expect(page.getByText("takuulla")).toHaveCount(0); // sisäiset huomautukset eivät näy asiakkaalle
    await shot(page, "15-portaali-reklamaatio-ratkaistu.png");
  }
  expect(errors).toEqual([]);
});

test("vaihe 4: tuotantokäyttäjä (role production) näkee vain tuotantonäkymän, ei muokkausta", async ({ page, request }) => {
  test.setTimeout(120_000);
  const stamp = Date.now();
  const email = `tuotanto.${stamp}@example.test`;
  const pw = "tuotanto-salasana-1";
  const owner = (await api<{ token: string }>(request, "POST", "/api/auth/login", null, { email: "demo@lappilog.local", password: "demo" })).token;
  const inv = await api<{ token: string }>(request, "POST", "/api/invitations", owner, { email, name: "Tuula Tuotanto", purpose: "production", kind: "individual" });
  await api(request, "POST", `/api/invite/${inv.token}/accept`, null, { password: pw });
  await login(page, email, pw);
  await expect(page.getByTestId("app-root")).toHaveAttribute("data-surface", "production");
  await expect(page.getByTestId("nav-design")).toHaveCount(0);
  await expect(page.getByTestId("nav-orders")).toHaveCount(0);
  await expect(page.getByTestId("production-app")).toHaveAttribute("data-readonly", "true");
  await expect(page.getByTestId("job-new")).toHaveCount(0);
  await expect(page.getByTestId("ptab-approvals")).toHaveCount(0);
  await page.getByTestId("ptab-inventory").click();
  await expect(page.getByTestId("receive-form")).toBeVisible(); // vastaanotto sallittu
  await page.getByTestId("ptab-scan").click();
  await expect(page.getByTestId("manual-scan")).toBeVisible();
  await shot(page, "16-tuotantokayttaja.png");
});

import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const SHOT_DIR = process.env.SHOT_DIR;
const API_URL = process.env.E2E_API_URL ?? "http://localhost:8310"; // sama oletus kuin muissa speceissä
test.use({ deviceScaleFactor: 2 });

async function shot(page: Page, name: string) {
  if (!SHOT_DIR) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  writeFileSync(join(SHOT_DIR, name), await page.screenshot());
}
const tab = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).first();

/** Maailmankoordinaatit (mm) -> näyttökoordinaatit pohjakuvan SVG:ssä. */
async function worldToScreen(page: Page, x: number, y: number) {
  return page.evaluate(([wx, wy]) => {
    const svg = document.querySelector("svg.bg-white") as SVGSVGElement;
    const pt = svg.createSVGPoint();
    pt.x = wx; pt.y = -wy;
    const p = pt.matrixTransform(svg.getScreenCTM()!);
    return { x: p.x, y: p.y };
  }, [x, y]);
}

test("vaihe 2: L-muoto, katto, väliseinä, terassi, julkisivu, leikkaus, tarjous", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));

  await page.goto("/app");
  await page.getByLabel("Sähköposti").fill("demo@lappilog.local");
  await page.getByLabel("Salasana").fill("demo");
  await page.getByRole("button", { name: "Kirjaudu", exact: true }).click();
  await expect(page.getByTestId("log-count")).toBeVisible({ timeout: 30_000 });
  await tab(page, "Projektit").click();
  await page.getByLabel("Uuden projektin nimi").fill(`E2E vaihe 2 ${Date.now()}`);
  await page.getByRole("button", { name: "Luo", exact: true }).click();
  await expect(page.getByTestId("log-count")).toHaveText("Hirsiä: 99", { timeout: 30_000 });

  // --- Virheellinen muoto: API:n VALIDATION_ERROR näytetään selkeästi (siiven leveys > päärungon syvyys)
  await page.getByText("Rakennuksen muoto", { exact: false }).first().click();
  await page.getByTestId("nb-shape").selectOption("L");
  const setNum = async (key: string, v: string) => { const i = page.getByTestId(`nb-${key}`); await i.fill(v); await i.press("Enter"); };
  await setNum("main_depth_mm", "2000");
  await setNum("wing_width_mm", "4000");
  await page.getByTestId("nb-submit").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("error-banner")).toContainText(/Siiven leveys|siiven|päärungon/i, { timeout: 15_000 });
  const apiErr = await page.getByTestId("error-banner").innerText();
  console.log("API-virhe näytetty:", apiErr);
  await page.getByRole("button", { name: "Sulje" }).click();

  // --- Asiakaspuolen tarkistus: liian pieni mitta ei lähde palvelimelle
  await setNum("width_mm", "500");
  await page.getByTestId("nb-submit").click();
  await expect(page.getByTestId("nb-error")).toContainText("Kokonaisleveyden");
  await setNum("width_mm", "10000");
  await setNum("main_depth_mm", "5000");

  // --- Oikea L-muoto
  await page.getByTestId("nb-submit").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("roof-area")).toBeVisible({ timeout: 30_000 });
  await expect.poll(async () => page.getByTestId("roof-plane-row").count()).toBeGreaterThanOrEqual(3);
  const logs = await page.getByTestId("log-count").innerText();
  expect(logs).not.toBe("Hirsiä: 99");

  // --- Huoneet ja terassi chatilla/työkaluilla: lisää terassi lomakkeella
  await page.getByText("Lisää terassi").click();
  await page.getByRole("button", { name: "+ Terassi" }).click();
  await expect(page.getByTestId("terrace-list").locator("li").first()).toContainText("T1", { timeout: 20_000 });

  // --- Huoneet API:n kautta (sama työkalurajapinta kuin käyttöliittymällä)
  const info = await page.evaluate(async (api: string) => {
    const tok = localStorage.getItem("lappilog.token");
    const h = { Authorization: `Bearer ${tok}`, "Content-Type": "application/json" };
    const ps = await (await fetch(`${api}/api/projects`, { headers: h })).json();
    const list = Array.isArray(ps) ? ps : ps.projects;
    const p = list.sort((a: { updated_at: string }, b: { updated_at: string }) => (a.updated_at < b.updated_at ? 1 : -1))[0];
    const room = (name: string, x0: number, y0: number, x1: number, y1: number) => fetch(`${api}/api/projects/${p.id}/tools/create_room`, { method: "POST", headers: h,
      body: JSON.stringify({ name, function: name.toLowerCase(), polygon: [{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }] }) });
    await room("Olohuone", 201, 201, 9799, 2800);
    await room("Sauna", 201, 3000, 9799, 4799);
    return p.id as string;
  }, API_URL);
  expect(info).toBeTruthy();
  await page.reload();
  await expect(page.getByTestId("room-list")).toContainText("Olohuone", { timeout: 30_000 });

  // --- 3D: katto näkyvissä, kytkin toimii
  await tab(page, "3D").click();
  await expect(page.locator("canvas")).toBeVisible();
  await page.waitForTimeout(3000);
  await shot(page, "01-3d-L-katolla.png");
  await page.getByTestId("roof-toggle").uncheck();
  await page.waitForTimeout(400);
  await page.getByTestId("roof-toggle").check();

  // --- Pohja: piirrä väliseinä kahdella klikkauksella
  await tab(page, "2D-pohja").click();
  await expect(page.locator("[data-wall='W1']")).toBeVisible();
  expect(await page.locator("[data-roof-line]").count()).toBeGreaterThan(3);
  await page.getByTestId("draw-wall").click();
  await expect(page.getByTestId("draw-hint")).toContainText("ensimmäinen");
  const a = await worldToScreen(page, 101, 2900), b = await worldToScreen(page, 9899, 2900);
  await page.mouse.click(a.x, a.y);
  await expect(page.getByTestId("draw-hint")).toContainText("toinen");
  await page.mouse.move(b.x, b.y, { steps: 4 });
  await page.mouse.click(b.x, b.y);
  await expect(page.locator("[data-wall='W7']")).toBeVisible({ timeout: 20_000 });

  // --- Valitse seinä ja poista modaalin kautta; Peruuta ei poista
  const w7 = page.locator("[data-wall='W7']");
  await w7.click({ force: true });
  await page.getByTestId("remove-wall").click();
  await expect(page.getByTestId("confirm-dialog")).toBeVisible();
  await page.getByRole("button", { name: "Peruuta", exact: true }).click();
  await expect(page.locator("[data-wall='W7']")).toBeVisible();
  // Lisää toinen väliseinä (pystysuora) -> X-liitos, sitten kuvakaappaus
  await page.getByTestId("draw-wall").click();
  const c = await worldToScreen(page, 6500, 101), d = await worldToScreen(page, 6500, 4899);
  await page.mouse.click(c.x, c.y);
  await page.mouse.move(d.x, d.y, { steps: 4 });
  await page.mouse.click(d.x, d.y);
  await expect(page.locator("[data-wall='W8']")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(500);
  await shot(page, "02-pohja-L-huoneet-terassi-katto.png");
  await expect(page.getByText("X_JOINT_PRELIMINARY").first()).toBeVisible();
  const onW8 = await worldToScreen(page, 6500, 1500);
  await page.mouse.click(onW8.x, onW8.y);
  await expect(page.getByTestId("remove-wall")).toContainText("W8");
  await page.getByTestId("remove-wall").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.locator("[data-wall='W8']")).toHaveCount(0, { timeout: 20_000 });

  // --- Terassin muokkaus ja poisto
  await page.getByTestId("terrace-list").locator("button").first().click();
  const tw = page.getByTestId("terrace-width");
  await expect(tw).toBeVisible();
  await tw.fill("5000");
  await tw.press("Enter");
  await expect(page.getByTestId("terrace-editor")).toContainText("m²", { timeout: 20_000 });
  await page.getByTestId("remove-terrace").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("terrace-list")).toContainText("Ei terasseja", { timeout: 20_000 });

  // --- Räystäs
  const oh = page.getByTestId("roof-overhang");
  await oh.fill("700");
  await oh.press("Enter");
  await expect(oh).toHaveValue("700", { timeout: 20_000 });

  // --- Julkisivu
  await tab(page, "Julkisivut").click();
  await expect(page.getByTestId("elevation").first()).toBeVisible();
  await expect(page.locator("[data-roof-plane]").first()).toBeVisible();
  await expect(page.locator("[data-dim='overall-length']").first()).toBeVisible();
  await expect(page.getByTestId("title-block").first()).toContainText("Mittakaava");
  await page.waitForTimeout(300);
  await shot(page, "03-julkisivut.png");

  // --- Leikkaus
  await tab(page, "Leikkaus").click();
  await expect(page.getByTestId("section-svg")).toBeVisible();
  await expect.poll(async () => Number(await page.getByTestId("section-cut-count").innerText())).toBeGreaterThan(0);
  await expect(page.locator("[data-roof-cut]").first()).toBeVisible();
  await page.waitForTimeout(300);
  await shot(page, "04-leikkaus-pysty.png");
  await page.getByLabel("Leikkauslaji").selectOption("horizontal");
  await expect(page.getByTestId("section-svg-h")).toBeVisible();
  await shot(page, "05-leikkaus-vaaka.png");

  // --- Tarjous
  await tab(page, "Tarjoukset").click();
  await page.getByTestId("quotation-new").click();
  await page.getByLabel("Asiakkaan nimi").fill("Testi Asiakas");
  await page.getByLabel("Kate prosenttia").fill("18");
  await page.getByLabel("Toimitussisältö").selectOption("log_package");
  await page.getByRole("button", { name: "+ Lisää käsirivi" }).click();
  await page.getByLabel("Kuvaus").fill("Esimerkkirivi: kuljetus");
  await page.getByLabel("Yksikköhinta (€)").fill("500");
  await page.getByTestId("quotation-create").click();
  await expect(page.getByTestId("quotation-detail")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("example-stamp")).toContainText("ESIMERKKIHINTA");
  await expect(page.getByTestId("quotation-status")).toHaveText("Luonnos");
  const grossBefore = await page.getByTestId("quotation-gross").innerText();
  // rivikate
  const m = page.getByTestId("line-margin").first();
  await m.fill("40");
  await m.press("Enter");
  await expect.poll(async () => page.getByTestId("quotation-gross").innerText(), { timeout: 20_000 }).not.toBe(grossBefore);
  await page.waitForTimeout(300);
  await shot(page, "06-tarjous-luonnos.png");
  // tilanapit
  await page.getByTestId("quotation-review").click();
  await page.getByTestId("confirm-ok").click();
  await expect(page.getByTestId("quotation-status")).toHaveText("Tarkastettu", { timeout: 20_000 });
  // PDF (asiakas)
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("quotation-pdf-customer").click()]);
  expect(dl.suggestedFilename()).toMatch(/\.pdf$/);
  const [dl2] = await Promise.all([page.waitForEvent("download"), page.getByTestId("quotation-pdf-internal").click()]);
  expect(dl2.suggestedFilename()).toMatch(/internal\.pdf$/);
  // asiakasnäkymä ei sisällä kustannussaraketta
  await page.getByLabel("Asiakasnäkymä (ei kustannuksia)").check();
  await expect(page.getByTestId("quotation-lines")).not.toContainText("Kustannus", { timeout: 20_000 });
  await page.getByLabel("Asiakasnäkymä (ei kustannuksia)").uncheck();
  await expect(page.getByTestId("quotation-lines")).toContainText("Kustannus", { timeout: 20_000 });

  // --- Mallin muutos -> tarjous stale
  await tab(page, "3D").click();
  const pitch = page.locator("label", { hasText: "Kattokaltevuus" }).locator("input");
  await pitch.fill("35");
  await pitch.press("Enter");
  await expect(pitch).toHaveValue("35", { timeout: 20_000 });
  await tab(page, "Tarjoukset").click();
  await expect(page.getByTestId("quotation-status")).toContainText("stale", { timeout: 20_000 });
  await expect(page.getByTestId("stale-banner")).toBeVisible();
  await expect(page.getByTestId("quotation-accept")).toHaveCount(0);
  await shot(page, "07-tarjous-stale.png");
  await page.getByTestId("quotation-revise").click();
  await expect(page.getByTestId("quotation-status")).toHaveText("Luonnos", { timeout: 30_000 });

  expect(errors).toEqual([]);
});

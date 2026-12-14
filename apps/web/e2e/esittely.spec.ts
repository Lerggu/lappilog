import { expect, test } from "@playwright/test";

// Julkinen esittelysivu (/esittely): staattinen, ei vaadi API:a.
test("esittelysivu: otsikko, välilehdet, UKK ja linkit konfiguraattoriin", async ({ page }) => {
  await page.goto("/esittely");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Hirsitalo suunniteltuna");
  await expect(page).toHaveTitle(/Lappilog/);

  const tabs = page.getByRole("tab");
  await expect(tabs).toHaveCount(10);
  await page.getByRole("tab", { name: "Katkaisu ja hukka" }).click();
  await expect(page.getByRole("tab", { name: "Katkaisu ja hukka" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toContainText("Vähemmän hukkaa");
  await page.getByRole("button", { name: "Seuraava näkymä" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Tarjous, kuittaus ja tilaus");

  await page.getByText("Korvaako tekoäly suunnittelijan?").click();
  await expect(page.getByText("vaativat aina pätevän suunnittelijan hyväksynnän")).toBeVisible();

  await expect(page.getByTestId("site-demo-request")).toHaveAttribute("href", /^mailto:markku\.lehkonen@gmail\.com\?subject=/);
  const cta = page.getByRole("link", { name: /Suunnittele oma hirsitalo/ });
  await expect(cta).toHaveAttribute("href", "/rakenna");
  // kaikki kuvat latautuvat
  for (const img of await page.locator("main img, section img").all()) {
    await img.scrollIntoViewIfNeeded();
    await expect.poll(() => img.evaluate((e) => (e as HTMLImageElement).complete && (e as HTMLImageElement).naturalWidth > 0)).toBe(true);
  }
});

test("esittelysivu: puhelinnäkymä ilman vaakavieritystä", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/esittely");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("esittelysivu: kielivalinta vaihtaa tekstit", async ({ page }) => {
  await page.goto("/esittely");
  await page.getByTestId("lang-select").first().selectOption("en");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Your log house designed");
  await expect(page.getByRole("tab", { name: "Cutting and waste" })).toBeVisible();
  await page.getByTestId("lang-select").first().selectOption("fi");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Hirsitalo suunniteltuna");
});

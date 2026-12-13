import { defineConfig } from "@playwright/test";

// Odottaa, että API (localhost:8000) ja web (localhost:3000) ovat jo käynnissä. Ks. README: npm run e2e.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_WEB_URL ?? "http://localhost:3000",
    viewport: { width: 1600, height: 950 },
    acceptDownloads: true,
    locale: "fi-FI", // oletuskieli; kielen vaihdon testit vaihtavat käyttöliittymästä
    actionTimeout: 20_000,
    navigationTimeout: 30_000,
    launchOptions: {
      executablePath: process.env.E2E_CHROME_PATH ?? "/usr/bin/google-chrome",
      args: ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
    },
  },
});

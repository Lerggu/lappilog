import { afterEach, describe, expect, it } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { DICTS, LOCALES, fmtDateIso, fmtMoney, fmtMoneyMinor, fmtNumber, intlTag, isDraftTranslation, lookup, matchLocale, setCountry, setLocale, t, tmap, translate } from "@/i18n";
import { acceptLanguage } from "@/lib/api";
import { formatApiError } from "@/lib/errors";
import { issueHint, issueTitle } from "@/lib/issues";
import { fmtMm } from "@/lib/geometry";
import { RELEASE_REASON_FI, JOB_STATUS_FI, releaseReasonText } from "@/lib/productionLogic";
import { ORDER_STATUS_FI, SECTIONS } from "@/lib/salesLogic";
import { STATUS_FI } from "@/lib/quotations";

const fiKeys = Object.keys(DICTS.fi.messages);
const placeholders = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join(",");

afterEach(() => { setLocale("fi", false); setCountry(null); });

describe("sanastojen kattavuus (docs/PHASE5.md: fi ja en 100 %)", () => {
  it("en kattaa kaikki fi-avaimet, ei tyhjiä arvoja", () => {
    const missing = fiKeys.filter((k) => !(k in DICTS.en.messages) || !DICTS.en.messages[k].trim());
    expect(missing).toEqual([]);
    expect(Object.keys(DICTS.en.messages).filter((k) => !(k in DICTS.fi.messages))).toEqual([]);
  });
  it("fi-arvot eivät ole tyhjiä", () => {
    expect(fiKeys.filter((k) => !DICTS.fi.messages[k].trim())).toEqual([]);
  });
  it("sv ja de: ei tuntemattomia avaimia; kattavuus raportoidaan", () => {
    for (const l of ["sv", "de"] as const) {
      const unknown = Object.keys(DICTS[l].messages).filter((k) => !(k in DICTS.fi.messages));
      expect(unknown, l).toEqual([]);
      const cov = Object.keys(DICTS[l].messages).length / fiKeys.length;
      expect(cov, `${l} kattavuus`).toBeGreaterThan(0.95);
    }
  });
  it("jokaisessa kielessä samat {parametrit} kuin suomessa", () => {
    const bad: string[] = [];
    for (const l of LOCALES) for (const k of Object.keys(DICTS[l].messages)) if (placeholders(DICTS[l].messages[k]) !== placeholders(DICTS.fi.messages[k] ?? "")) bad.push(`${l}:${k}`);
    expect(bad).toEqual([]);
  });
  it("metatiedot: sv ja de ovat luonnoskäännöksiä, fi/en eivät", () => {
    expect(DICTS.sv._meta.status).toBe("draft_translation");
    expect(DICTS.de._meta.status).toBe("draft_translation");
    expect(isDraftTranslation("sv")).toBe(true);
    expect(isDraftTranslation("en")).toBe(false);
    expect(isDraftTranslation("fi")).toBe(false);
  });
  it("lähdekoodin kaikki t(\"avain\")-kutsut löytyvät suomen sanastosta", () => {
    const root = join(__dirname, "..");
    const files: string[] = [];
    const walk = (d: string) => { for (const f of readdirSync(d)) { const p = join(d, f); if (statSync(p).isDirectory()) walk(p); else if (/\.(ts|tsx)$/.test(f) && !/\.test\./.test(f)) files.push(p); } };
    walk(root);
    const used = new Set<string>();
    for (const f of files) for (const m of readFileSync(f, "utf8").matchAll(/\b(?:t|tr|tt|tl|tx)\(\s*"([a-zA-Z0-9_.-]+)"/g)) used.add(m[1]);
    expect(used.size).toBeGreaterThan(100);
    expect([...used].filter((k) => !(k in DICTS.fi.messages))).toEqual([]);
  });
});

describe("fallback: kieli → en → fi → avain", () => {
  it("puuttuva avain sv:ssä palauttaa englannin, sitten suomen", () => {
    DICTS.fi.messages.__only_fi = "vain suomi";
    DICTS.en.messages.__fi_en = "english";
    DICTS.fi.messages.__fi_en = "suomi";
    expect(lookup("__only_fi", "sv")).toBe("vain suomi");
    expect(lookup("__fi_en", "sv")).toBe("english");
    expect(translate("de", "__fi_en")).toBe("english");
    expect(translate("de", "__ei_ole_missaan")).toBe("__ei_ole_missaan");
    delete DICTS.fi.messages.__only_fi; delete DICTS.fi.messages.__fi_en; delete DICTS.en.messages.__fi_en;
  });
  it("interpolaatio", () => {
    expect(translate("en", "invite.pw_short", { n: 10 })).toContain("10");
    expect(translate("en", "err.LIMIT", {})).toContain("{message}");
  });
  it("matchLocale: selaimen kieli → tuettu kieli", () => {
    expect(matchLocale(["sv-FI", "en"])).toBe("sv");
    expect(matchLocale(["fr-FR", "de-AT"])).toBe("de");
    expect(matchLocale(["fr"])).toBe("fi");
    expect(matchLocale(undefined)).toBe("fi");
  });
});

describe("virhe-, issue- ja syykoodit seuraavat kieltä", () => {
  it("virheviesti suomeksi ja englanniksi", () => {
    expect(formatApiError(409, "STALE", "x")).toMatch(/vanhentuneet/);
    setLocale("en", false);
    expect(formatApiError(409, "STALE", "x")).toMatch(/out of date/);
    expect(formatApiError(500, "HTTP_500", "Server error (500)")).toBe("Server error (500)");
    expect(formatApiError(409, "HTTP_409", "Palvelinvirhe (409)")).toMatch(/Conflict/);
    setLocale("de", false);
    expect(formatApiError(429, "RATE_LIMITED", "x")).toMatch(/Zu viele Anfragen/);
  });
  it("issue-koodit", () => {
    expect(issueTitle({ code: "HEATER_CLEARANCE" })).toMatch(/suojaetäisyys/);
    setLocale("en", false);
    expect(issueTitle({ code: "HEATER_CLEARANCE" })).toMatch(/safety distance/);
    expect(issueHint({ code: "HEATER_CLEARANCE" })).toMatch(/Move the heater/);
    expect(issueTitle({ code: "TUNTEMATON" })).toBeNull();
  });
  it("syykoodit ja tilat (tuotanto, myynti, tarjous)", () => {
    expect(RELEASE_REASON_FI.ORDER_NOT_CONFIRMED.title).toBe("Tilausta ei ole vahvistettu");
    expect(JOB_STATUS_FI.released).toBe("Vapautettu");
    setLocale("en", false);
    expect(RELEASE_REASON_FI.ORDER_NOT_CONFIRMED.title).toBe("The order has not been confirmed");
    expect(releaseReasonText({ code: "STALE" } as never).title).toMatch(/plan has changed/);
    expect(JOB_STATUS_FI.released).toBe("Released");
    expect(ORDER_STATUS_FI.confirmed).toBe("Confirmed");
    expect(STATUS_FI.accepted.label).toBe("Accepted");
    expect(SECTIONS.portal.map(([, l]) => l)).toContain("Manufacturers");
    expect(tmap("kind").manufacturer).toBe("Manufacturer");
    expect(tmap("kind").tuntematon).toBeUndefined();
  });
  it("Accept-Language-otsikko", () => {
    expect(acceptLanguage()).toBe("fi, en;q=0.5");
    setLocale("sv", false);
    expect(acceptLanguage()).toBe("sv, en;q=0.5, fi;q=0.3");
    setLocale("en", false);
    expect(acceptLanguage()).toBe("en, fi;q=0.3");
  });
});

describe("Intl-muotoilu kielen ja maan mukaan", () => {
  const norm = (s: string) => s.replace(/[  ]/g, " ");
  it("numerot", () => {
    expect(norm(fmtNumber(1234.5, { maximumFractionDigits: 1 }, "fi"))).toBe("1 234,5");
    expect(fmtNumber(1234.5, { maximumFractionDigits: 1 }, "en")).toBe("1,234.5");
    expect(fmtNumber(1234.5, { maximumFractionDigits: 1 }, "de")).toBe("1.234,5");
    expect(fmtNumber(null)).toBe("–");
  });
  it("valuutat: raha senteistä ilman liukulukuvirhettä", () => {
    expect(norm(fmtMoney(1234.5, "EUR", "fi"))).toBe("1 234,50 €");
    expect(fmtMoney(1234.5, "EUR", "en")).toBe("€1,234.50");
    expect(norm(fmtMoney(1234.5, "SEK", "sv"))).toMatch(/1 234,50\s*kr/);
    expect(norm(fmtMoney(1234.5, "EUR", "de"))).toBe("1.234,50 €");
    expect(norm(fmtMoneyMinor(123456, "EUR", "fi"))).toBe("1 234,56 €");
    expect(fmtMoney(5, "XXX_VIRHE" as string, "en")).toContain("XXX_VIRHE");
  });
  it("päivämäärät", () => {
    const d = "2026-12-13T12:00:00Z";
    expect(fmtDateIso(d, false, "fi")).toBe("13.12.2026");
    expect(fmtDateIso(d, false, "en")).toBe("13/12/2026");
    expect(fmtDateIso(d, false, "de")).toBe("13.12.26");
    expect(fmtDateIso(null)).toBe("–");
    expect(fmtDateIso("ei päivä")).toBe("–");
  });
  it("maa vaikuttaa tunnisteeseen, ei kieleen", () => {
    expect(intlTag("fi", null)).toBe("fi-FI");
    expect(intlTag("en", "SE")).toBe("en-SE");
    setCountry("de");
    expect(intlTag("en")).toBe("en-DE");
    setCountry("liian-pitkä");
    expect(intlTag("en")).toBe("en-GB");
  });
  it("mittayksikkö pysyy millimetreinä kaikilla kielillä", () => {
    expect(norm(fmtMm(6000))).toBe("6 000 mm");
    setLocale("en", false);
    expect(fmtMm(6000)).toBe("6,000 mm");
    setLocale("de", false);
    expect(fmtMm(6000)).toBe("6.000 mm");
    expect(t("embed.width")).toContain("(mm)");
  });
});

describe("tmap säilyttää luettelon (Object.keys/entries) ja järjestyksen", () => {
  it("STEP_FI-avaimet samassa järjestyksessä kuin ennen", () => {
    expect(Object.keys(tmap("step"))).toEqual(["cutting", "planing", "machining", "quality", "packing", "loading"]);
    expect(Object.entries(tmap("species")).map(([k]) => k)).toContain("pine");
    expect({ ...tmap("species") }.pine).toBe("Mänty");
    setLocale("en", false);
    expect(Object.values(tmap("step"))[0]).toBe("Cutting");
  });
});

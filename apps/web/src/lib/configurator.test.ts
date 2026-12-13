import { beforeEach, describe, expect, it } from "vitest";
import { setLocale } from "@/i18n";
import {
  cameraFor, deltaView, fmtEur, groupView, monthChoices, monthOk, priceView, quoteBody, readShareCode, roundEur, sharePath, snapParam, stepParam,
  validateQuote, EMPTY_QUOTE_FORM, visibleIssues, type CfgPrice, type CfgDeltaItem,
} from "./configurator";

const price = (over: Partial<CfgPrice> = {}): CfgPrice => ({
  show_prices: true, available: true, currency: "EUR", is_example: true,
  totals: { net_cents: 3354953, vat_cents: 855513, gross_cents: 4210466, vat_pct: "25.50" }, partial: false, ...over,
});
const nbsp = (s: string | null) => s?.replace(/[  ]/g, " ");

describe("hinnan muotoilu (sentit → euroa, näyttöpyöristys DISPLAY_ROUND_EUR)", () => {
  beforeEach(() => setLocale("fi", false));
  it("pyöristää puolikkaan poispäin nollasta ja kunnioittaa etumerkkiä", () => {
    expect(roundEur(124049)).toBe(1240);
    expect(roundEur(124050)).toBe(1241);
    expect(roundEur(-124050)).toBe(-1241);
    expect(roundEur(-49)).toBe(0);
    expect(roundEur(0)).toBe(0);
  });
  it("muotoilee suomeksi ilman senttejä; delta saa +/− -merkin", () => {
    expect(nbsp(fmtEur(4210466))).toBe("42 105 €");
    expect(nbsp(fmtEur(124000, "EUR", true))).toBe("+1 240 €");
    expect(nbsp(fmtEur(-357519, "EUR", true))).toBe("−3 575 €");
    expect(nbsp(fmtEur(0, "EUR", true))).toBe("±0 €");
  });
  it("kieli vaikuttaa muotoon (en)", () => {
    setLocale("en", false);
    expect(fmtEur(124000, "EUR", true)).toMatch(/^\+.*1,?240/);
    setLocale("fi", false);
  });
  it("null/NaN ei koskaan muutu nollaksi", () => {
    expect(fmtEur(null)).toBeNull();
    expect(fmtEur(undefined)).toBeNull();
    expect(fmtEur(Number.NaN)).toBeNull();
  });
});

describe("hinnan näkymä: null-hinnat ja show_prices=false", () => {
  it("normaali hinta, esimerkkimerkki ja osittaisuus", () => {
    const v = priceView(price({ partial: true }), true);
    expect(v).toMatchObject({ kind: "ok", gross: 4210466, net: 3354953, vat: 855513, vatPct: "25.50", example: true, partial: true });
  });
  it("show_prices=false (asetus tai vastaus) piilottaa hinnat kokonaan", () => {
    expect(priceView(price(), false).kind).toBe("hidden");
    expect(priceView({ show_prices: false, available: false, reason: "PRICES_HIDDEN" }, true).kind).toBe("hidden");
  });
  it("available=false tai puuttuva summa → tarjouksella, ei nollaa", () => {
    expect(priceView(price({ available: false, reason: "PRICE_UNAVAILABLE", totals: undefined }), true).kind).toBe("quote");
    expect(priceView(null, true).kind).toBe("quote");
    expect(priceView(price({ totals: undefined }), true).kind).toBe("quote");
  });
  it("ryhmät: none piilotetaan, quote/null → tarjouksella, partial säilyy", () => {
    expect(groupView({ id: "a", label: "A", net_cents: 0, gross_cents: 0, price_status: "none" }).kind).toBe("none");
    expect(groupView({ id: "d", label: "D", net_cents: null, gross_cents: null, price_status: "quote" }).kind).toBe("quote");
    expect(groupView({ id: "d", label: "D", net_cents: null, gross_cents: 5, price_status: "priced" }).kind).toBe("quote");
    expect(groupView({ id: "f", label: "F", net_cents: 10, gross_cents: 12, price_status: "partial" })).toEqual({ kind: "amount", net: 10, gross: 12, partial: true });
  });
});

describe("vaihtoehdon hintavaikutus", () => {
  const item = (o: Partial<CfgDeltaItem>): CfgDeltaItem => ({ option_id: "x", delta_net_cents: 1, delta_gross_cents: 124000, total_gross_cents: 5, status: "priced", ...o });
  it("priced → delta; quote → tarjouksella (null, ei 0 €); unavailable", () => {
    expect(deltaView(item({}), true, false)).toEqual({ kind: "delta", cents: 124000 });
    expect(deltaView(item({ status: "quote", delta_gross_cents: null, delta_net_cents: null, total_gross_cents: null }), true, false)).toEqual({ kind: "quote" });
    expect(deltaView(item({ status: "unavailable" }), true, false)).toEqual({ kind: "unavailable" });
  });
  it("delta null mutta status priced → tarjouksella (ei nollaa)", () => {
    expect(deltaView(item({ delta_gross_cents: null }), true, false)).toEqual({ kind: "quote" });
  });
  it("nykyinen valinta, tuntematon ja show_prices=false", () => {
    expect(deltaView(item({}), true, true)).toEqual({ kind: "current" });
    expect(deltaView(undefined, true, false)).toEqual({ kind: "none" });
    expect(deltaView(item({}), false, false)).toEqual({ kind: "hidden" });
    expect(deltaView(item({}), false, true)).toEqual({ kind: "hidden" });
  });
});

describe("parametrit", () => {
  const p = { min: 6000, max: 10000, step: 100 };
  it("rajaa ja pyöristää askeleeseen", () => {
    expect(snapParam(p, 5000)).toBe(6000);
    expect(snapParam(p, 12000)).toBe(10000);
    expect(snapParam(p, 7040)).toBe(7000);
    expect(snapParam(p, 7060)).toBe(7100);
    expect(snapParam(p, Number.NaN)).toBe(6000);
  });
  it("askelnapit eivät ylitä rajoja", () => {
    expect(stepParam(p, 6000, -1)).toBe(6000);
    expect(stepParam(p, 10000, 1)).toBe(10000);
    expect(stepParam(p, 7000, 1)).toBe(7100);
  });
  it("kahden desimaalin askel ei kerää liukulukuvirhettä", () => {
    expect(stepParam({ min: 0, max: 1, step: 0.1 }, 0.7, 1)).toBe(0.8);
  });
});

describe("jaettu linkki", () => {
  it("lukee ?c= ja ?k=, hylkää virheellisen muodon", () => {
    expect(readShareCode("?c=aysapquwcgcq")).toBe("aysapquwcgcq");
    expect(readShareCode("?k=AYSAPQUWCGCQ")).toBe("aysapquwcgcq");
    expect(readShareCode("?c=<script>")).toBeNull();
    expect(readShareCode("?x=1")).toBeNull();
  });
  it("polku: oletusreitti vs. slug", () => {
    expect(sharePath("lappilog", true, "abc234def567")).toBe("/rakenna?c=abc234def567");
    expect(sharePath("demo hirsi", false, "abc234def567")).toBe("/rakenna/demo%20hirsi?c=abc234def567");
  });
});

describe("tarjouspyyntölomake (sopimus §5.6)", () => {
  const now = new Date(2026, 11, 13);
  const ok = { ...EMPTY_QUOTE_FORM, name: "Matti Meikäläinen", email: "matti@example.fi", consent: true };
  it("suostumus, nimi ja sähköposti ovat pakollisia", () => {
    expect(validateQuote(ok, now)).toEqual([]);
    expect(validateQuote({ ...ok, consent: false }, now)).toEqual(["consent"]);
    expect(validateQuote({ ...ok, name: " ", email: "x" }, now).sort()).toEqual(["email", "name"]);
  });
  it("toivottu kuukausi: tyhjä ok, ei menneisyydessä, enintään 5 v", () => {
    expect(monthOk("", now)).toBe(true);
    expect(monthOk("2026-12", now)).toBe(true);
    expect(monthOk("2026-11", now)).toBe(false);
    expect(monthOk("2031-12", now)).toBe(true);
    expect(monthOk("2032-01", now)).toBe(false);
    expect(monthOk("2027-13", now)).toBe(false);
    expect(validateQuote({ ...ok, month: "2020-01" }, now)).toEqual(["month"]);
  });
  it("rungossa vain täytetyt valinnaiset kentät, consent tiukka boolean", () => {
    const b = quoteBody({ ...ok, phone: " ", municipality: " Ylivieska ", month: "2027-05" }, "fi", "FI");
    expect(b).toMatchObject({ name: "Matti Meikäläinen", consent: true, language: "fi", country: "FI", desired_delivery_month: "2027-05", site_municipality: "Ylivieska" });
    expect(b.phone).toBeUndefined();
    expect(b.message).toBeUndefined();
  });
  it("kuukausivalinnat alkavat nykyisestä", () => {
    const m = monthChoices(3, now);
    expect(m).toEqual(["2026-12", "2027-01", "2027-02"]);
  });
});

describe("huomiot ja kamera", () => {
  it("näyttää vähintään warning ja error", () => {
    const v = visibleIssues([{ code: "A", severity: "info", message: "i" }, { code: "B", severity: "warning", message: "w" }, { code: "C", severity: "error", message: "e" }]);
    expect(v.map((i) => i.code)).toEqual(["B", "C"]);
  });
  it("kuvakulmat: edestä +z, takaa −z, päädyt ±x, ylhäältä ylös", () => {
    const t0: [number, number, number] = [0, 1, 0];
    expect(cameraFor("front", t0, 10)[2]).toBeGreaterThan(5);
    expect(cameraFor("back", t0, 10)[2]).toBeLessThan(-5);
    expect(cameraFor("left", t0, 10)[0]).toBeLessThan(-5);
    expect(cameraFor("right", t0, 10)[0]).toBeGreaterThan(5);
    expect(cameraFor("top", t0, 10)[1]).toBeGreaterThan(10);
  });
});

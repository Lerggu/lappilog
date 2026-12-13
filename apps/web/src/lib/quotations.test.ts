import { describe, expect, it } from "vitest";
import {
  allowedActions, checkTotals, daysLeft, exampleNotice, fmtCents, fmtEurAny, fmtPct, needsRevision, scopeFromForm, isAiAuthored, EXAMPLE_PRICE_FALLBACK,
} from "@/lib/quotations";
import type { QuotationData } from "@/types";

const data = (lines: number[], vat: number): QuotationData => {
  const net = lines.reduce((a, b) => a + b, 0);
  return {
    vat_pct: "25.50", currency: "EUR", contains_example_prices: true,
    lines: lines.map((n, i) => ({ id: `E${i + 1}`, category: "other", category_label: "Muu", description: "x", quantity: "1", unit: "kpl", net_cents: n, vat_pct: "25.50", is_example_price: true })),
    category_totals: [], totals: { net_cents: net, vat_cents: vat, gross_cents: net + vat },
  };
};

describe("tarjouslaskennan näyttö", () => {
  it("sentit muotoillaan euroiksi (fi-FI)", () => {
    expect(fmtCents(123456).replace(/\s/g, " ")).toMatch(/^1 234,56 €$/);
    expect(fmtCents(5)).toMatch(/0,05/);
    expect(fmtCents(null)).toBe("–");
  });
  it("€-merkkijono ja prosentit", () => {
    expect(fmtEurAny("1234.5")).toMatch(/1\D234,50/);
    expect(fmtEurAny(null)).toBe("–");
    expect(fmtPct("25.50").replace(/\s/g, " ")).toBe("25,5 %");
    expect(fmtPct(null)).toBe("–");
  });
  it("rivien summa täsmää loppusummaan ja netto + alv = brutto", () => {
    const d = data([10000, 2550, 1], 3200);
    const c = checkTotals(d);
    expect(c.consistent).toBe(true);
    expect(c.vatPlusNet).toBe(true);
    d.totals.net_cents += 1;
    expect(checkTotals(d).consistent).toBe(false);
  });
  it("ESIMERKKIHINTA-leima näkyy aina esimerkkihinnoilla", () => {
    expect(exampleNotice({ contains_example_prices: true, example_price_notice: null })).toBe(EXAMPLE_PRICE_FALLBACK());
    expect(exampleNotice({ contains_example_prices: true, example_price_notice: "ESIMERKKIHINTA – EI SITOVA" })).toContain("ESIMERKKIHINTA");
    expect(exampleNotice({ contains_example_prices: false, example_price_notice: "x" })).toBeNull();
  });
});

describe("tilanapit ja tilat", () => {
  it("owner: draft->review, reviewed->send+accept+reject", () => {
    expect(allowedActions("owner", "draft")).toEqual(["review"]);
    expect(allowedActions("owner", "reviewed")).toEqual(["send", "accept", "reject"]);
    expect(allowedActions("owner", "sent")).toEqual(["accept", "reject"]);
  });
  it("vain owner voi tehdä tilasiirtymät (P3); designer ja viewer eivät", () => {
    expect(allowedActions("designer", "draft")).toEqual([]);
    expect(allowedActions("designer", "reviewed")).toEqual([]);
    expect(allowedActions("viewer", "sent")).toEqual([]);
    expect(allowedActions("owner", "reviewed")).toEqual(["send", "accept", "reject"]);
  });
  it("AI-kirjoitettu kenttä tunnistetaan", () => {
    expect(isAiAuthored({ ai_authored_fields: ["notes"] }, "notes")).toBe(true);
    expect(isAiAuthored({ ai_authored_fields: ["notes"] }, "terms")).toBe(false);
    expect(isAiAuthored({}, "notes")).toBe(false);
  });
  it("viewer ei saa nappeja; stale/expired/päätetyt eivät saa", () => {
    expect(allowedActions("viewer", "reviewed")).toEqual([]);
    expect(allowedActions(null, "sent")).toEqual([]);
    for (const s of ["stale", "expired", "accepted", "rejected", "superseded"] as const) expect(allowedActions("owner", s)).toEqual([]);
  });
  it("stale ja expired vaativat revision", () => {
    expect(needsRevision("stale")).toBe(true);
    expect(needsRevision("expired")).toBe(true);
    expect(needsRevision("draft")).toBe(false);
  });
  it("scopeFromForm: tyhjä koodi = ei toimitussisältöä, rivit pilkotaan", () => {
    expect(scopeFromForm("", "a", "b")).toBeUndefined();
    expect(scopeFromForm("turnkey", "Hirsirunko\n\n Katto ", "Tontti")).toEqual({ code: "turnkey", label: "Avaimet käteen", includes: ["Hirsirunko", "Katto"], excludes: ["Tontti"] });
  });
  it("daysLeft", () => {
    const now = new Date("2026-12-12T12:00:00Z");
    expect(daysLeft("2026-12-22T12:00:00Z", now)).toBe(10);
    expect(daysLeft("2026-12-01T12:00:00Z", now)!).toBeLessThan(0);
    expect(daysLeft(null, now)).toBeNull();
  });
});

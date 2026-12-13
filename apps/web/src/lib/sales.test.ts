import { describe, expect, it } from "vitest";
import {
  SECTIONS, blockerReasons, canCreateOrder, canCreateShipment, hasMore, invitePasswordError, orderActions, requestActions, shipmentActions, surfaceFor, addressText,
} from "./salesLogic";
import { formatApiError } from "./errors";

describe("roolireititys (GET /api/org)", () => {
  it("valmistaja → henkilökunta, jälleenmyyjä → jälleenmyyjä, asiakas → portaali", () => {
    expect(surfaceFor({ kind: "manufacturer", role: "owner" })).toBe("staff");
    expect(surfaceFor({ kind: "manufacturer", role: "viewer" })).toBe("staff");
    expect(surfaceFor({ kind: "reseller", role: "owner" })).toBe("reseller");
    expect(surfaceFor({ kind: "customer", role: "customer" })).toBe("portal");
    expect(surfaceFor({ kind: "customer", role: "owner" })).toBe("portal");
    expect(surfaceFor(null)).toBeNull();
  });
  it("customer-rooli ei koskaan pääse henkilökunnan näkymään", () => {
    expect(surfaceFor({ kind: "manufacturer", role: "customer" })).toBe("portal");
    expect(surfaceFor({ kind: "reseller", role: "customer" })).toBe("portal");
  });
  it("tuotantorooli → tuotantonäkymä, ei suunnittelua", () => {
    expect(surfaceFor({ kind: "manufacturer", role: "production" })).toBe("production");
    expect(SECTIONS.production.map(([k]) => k)).toEqual(["production", "settings"]);
  });
  it("valikot rooleittain", () => {
    expect(SECTIONS.staff.map(([k]) => k)).toEqual(["design", "requests", "orders", "production", "claims", "resellers", "customers", "settings"]);
    expect(SECTIONS.reseller.map(([k]) => k)).toContain("summary");
    expect(SECTIONS.portal.map(([k]) => k)).not.toContain("design");
    expect(SECTIONS.portal.map(([k]) => k)).not.toContain("resellers");
  });
});

describe("tilanapit", () => {
  it("tilasiirrot vain valmistajan owner", () => {
    expect(orderActions("draft", "manufacturer", "owner")).toEqual(["confirm", "cancel"]);
    expect(orderActions("confirmed", "manufacturer", "owner")).toEqual(["start-work", "cancel"]);
    expect(orderActions("in_production", "manufacturer", "owner")).toEqual(["mark-delivered", "cancel"]);
    expect(orderActions("delivered", "manufacturer", "owner")).toEqual(["complete"]);
    expect(orderActions("completed", "manufacturer", "owner")).toEqual([]);
    expect(orderActions("cancelled", "manufacturer", "owner")).toEqual([]);
    expect(orderActions("draft", "manufacturer", "designer")).toEqual([]);
    expect(orderActions("draft", "reseller", "owner")).toEqual([]);
    expect(orderActions("draft", "customer", "customer")).toEqual([]);
  });
  it("tarjouspyynnön siirtymät", () => {
    expect(requestActions("new")).toEqual(["start", "close"]);
    expect(requestActions("in_progress")).toEqual(["close"]);
    expect(requestActions("quoted")).toEqual(["close"]);
    expect(requestActions("closed")).toEqual([]);
  });
  it("toimitukset", () => {
    expect(shipmentActions("planned")).toEqual(["dispatch", "cancel"]);
    expect(shipmentActions("dispatched")).toEqual(["deliver", "cancel"]);
    expect(shipmentActions("delivered")).toEqual([]);
    expect(canCreateShipment("confirmed")).toBe(true);
    expect(canCreateShipment("in_production")).toBe(true);
    expect(canCreateShipment("draft")).toBe(false);
  });
  it("tilauksen luonti vain hyväksytystä tarjouksesta, valmistajan designer+", () => {
    expect(canCreateOrder("manufacturer", "designer", "accepted")).toBe(true);
    expect(canCreateOrder("manufacturer", "designer", "sent")).toBe(false);
    expect(canCreateOrder("manufacturer", "viewer", "accepted")).toBe(false);
    expect(canCreateOrder("reseller", "owner", "accepted")).toBe(false);
  });
});

describe("PRODUCTION_BLOCKED-syyt", () => {
  it("poimii details.reasons (oliot ja merkkijonot)", () => {
    const d = { code: "PRODUCTION_BLOCKED", details: { reasons: [{ code: "SIMULATED_RISE", severity: "error", message: "Nousukorkeus on simuloitu" }, "Pontti puuttuu"] } };
    expect(blockerReasons(d)).toEqual(["[SIMULATED_RISE] Nousukorkeus on simuloitu", "Pontti puuttuu"]);
    expect(blockerReasons({})).toEqual([]);
    expect(blockerReasons(undefined)).toEqual([]);
  });
});

describe("kutsun salasana ja sivutus", () => {
  it("vähintään 10 merkkiä ja täsmäävä toisto", () => {
    expect(invitePasswordError("lyhyt", "lyhyt")).toMatch(/vähintään 10/);
    expect(invitePasswordError("pitkäsalasana1", "toinen")).toMatch(/eivät täsmää/);
    expect(invitePasswordError("pitkäsalasana1", "pitkäsalasana1")).toBeNull();
  });
  it("hasMore käyttää X-Total-Count-arvoa", () => {
    expect(hasMore(50, 120, 50)).toBe(true);
    expect(hasMore(120, 120, 50)).toBe(false);
    expect(hasMore(50, null, 50)).toBe(true);
    expect(hasMore(30, null, 50)).toBe(false);
  });
  it("osoite tekstiksi", () => {
    expect(addressText({ osoite: "Tie 1", kaupunki: "Rovaniemi" })).toBe("Tie 1, Rovaniemi");
    expect(addressText(null)).toBe("–");
  });
});

describe("vaiheen 3 virhekoodit suomeksi", () => {
  const codes: [number, string, RegExp][] = [
    [404, "INVITATION_NOT_FOUND", /Kutsua ei löydy/],
    [410, "INVITATION_EXPIRED", /vanhentunut/],
    [410, "INVITATION_USED", /jo käytetty/],
    [410, "INVITATION_REVOKED", /peruttu/],
    [409, "ACCOUNT_IN_ORGANIZATION", /kuuluu jo organisaatioon/],
    [409, "INVITATION_CANNOT_ACCEPT", /ei voi hyväksyä/],
    [409, "ACCEPT_CONFLICT", /samaan aikaan/],
    [429, "INVITE_LOCKED", /lukittu/],
    [403, "NO_AGREEMENT", /sopimusta/],
    [409, "NOT_SUPPORTED", /ei tueta/i],
    [409, "PRODUCTION_BLOCKED", /Tuotanto on estetty/],
    [409, "CONFIRM_REQUIRED", /vahvistuksen/],
  ];
  for (const [st, code, re] of codes) it(code, () => expect(formatApiError(st, code, "Palvelinvirhe")).toMatch(re));
  it("NOT_SUPPORTED liittää palvelimen viestin", () => expect(formatApiError(409, "NOT_SUPPORTED", "Vain oma projekti.")).toMatch(/Vain oma projekti/));
});

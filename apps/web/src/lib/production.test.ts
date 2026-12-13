import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import {
  RELEASE_REASON_FI, inspectionItems, inventoryTruncatedText, isJobSpecies, isTolerancesUnacknowledged, jobActions, labelPdfPages, logNumberError, stepStartErrorText, manufacturingFilesOutcome, nestedBlockers, newIdempotencyKey, productionRights, reasonsFromError,
  receiveError, releaseReasonText, scanErrorText, scanSummary, tokenFromCode,
} from "./productionLogic";
import { customerOrgIds } from "./salesLogic";
import { formatApiError } from "./errors";
import { fieldsMissingText } from "./components";
import type { ScanResult } from "@/types";

const err = (status: number, code: string, details?: unknown) => new ApiError(status, code, "x", { code, message: "x", details });

describe("vapautusportin syyt", () => {
  it("jokaiselle API:n syykoodille on suomenkielinen otsikko ja ohje", () => {
    for (const c of ["ORDER_NOT_CONFIRMED", "STALE", "PRODUCTION_BLOCKED", "VALIDATION_NOT_APPROVED", "APPROVAL_MISSING_STRUCTURAL", "APPROVAL_MISSING_MANUFACTURING", "CUSTOMER_APPROVAL_MISSING", "VALIDATION_MACHINE_CHANGED", "SPECIES_MISSING"]) {
      expect(RELEASE_REASON_FI[c]?.title.length).toBeGreaterThan(5);
      expect(RELEASE_REASON_FI[c].help.length).toBeGreaterThan(10);
    }
  });
  it("tuntematon koodi näytetään sellaisenaan, ei kaadu", () => {
    expect(releaseReasonText({ code: "UUSI", message: "viesti" })).toMatchObject({ title: "UUSI", message: "viesti" });
  });
  it("PRODUCTION_BLOCKED-syyn sisäiset estot", () => {
    const r = { code: "PRODUCTION_BLOCKED", details: { reasons: [{ code: "LOG_RULES_SIMULATED", message: "simuloitu" }, "teksti"] } };
    expect(nestedBlockers(r)).toEqual([{ code: "LOG_RULES_SIMULATED", message: "simuloitu" }, { code: "", message: "teksti" }]);
    expect(nestedBlockers({ code: "STALE" })).toEqual([]);
  });
  it("syyt poimitaan virheestä", () => {
    const e = err(409, "RELEASE_BLOCKED", { reasons: [{ code: "STALE", message: "m" }, 5] });
    expect(reasonsFromError(e).map((r) => r.code)).toEqual(["STALE"]);
    expect(reasonsFromError(new Error("x"))).toEqual([]);
  });
});

describe("valmistustiedostot", () => {
  it("501 → ei vielä toteutettu", () => {
    const o = manufacturingFilesOutcome(err(501, "NOT_IMPLEMENTED"));
    expect(o.kind).toBe("not_implemented");
    expect(o.text).toMatch(/Konekohtaista vientiä ei ole vielä toteutettu/);
  });
  it("portti kiinni → syyt mukana", () => {
    const o = manufacturingFilesOutcome(err(409, "PRODUCTION_BLOCKED", { reasons: [{ code: "ORDER_NOT_CONFIRMED" }] }));
    expect(o.kind).toBe("gate");
    expect(o.reasons).toHaveLength(1);
    expect(manufacturingFilesOutcome(err(409, "JOB_NOT_RELEASED")).text).toMatch(/ei ole vapautettu/);
  });
});

describe("roolit", () => {
  it("production: lukee ja kenttätyö, ei muokkausta", () => {
    expect(productionRights("manufacturer", "production")).toEqual({ read: true, field: true, edit: false, owner: false });
    expect(productionRights("manufacturer", "designer")).toEqual({ read: true, field: true, edit: true, owner: false });
    expect(productionRights("manufacturer", "owner").owner).toBe(true);
  });
  it("viewer, asiakas ja jälleenmyyjä eivät pääse tuotantoon", () => {
    expect(productionRights("manufacturer", "viewer").read).toBe(false);
    expect(productionRights("customer", "owner").read).toBe(false);
    expect(productionRights("reseller", "owner").read).toBe(false);
    expect(productionRights(undefined, undefined).read).toBe(false);
  });
  it("työn siirtymät vain omistajalle", () => {
    const owner = productionRights("manufacturer", "owner");
    expect(jobActions("draft", owner)).toEqual(["release", "cancel"]);
    expect(jobActions("in_progress", owner)).toContain("complete");
    expect(jobActions("completed", owner)).toEqual([]);
    expect(jobActions("draft", productionRights("manufacturer", "designer"))).toEqual([]);
    expect(jobActions("released", productionRights("manufacturer", "production"))).toEqual([]);
  });
});

describe("skannauslogiikka", () => {
  it("token poimitaan QR-osoitteesta tai sellaisenaan", () => {
    expect(tokenFromCode("http://localhost:3000/q/Ab3_xY-9kLmN")).toBe("Ab3_xY-9kLmN");
    expect(tokenFromCode("  https://x.fi/q/Ab3_xY-9kLmN/?a=1 ")).toBe("Ab3_xY-9kLmN");
    expect(tokenFromCode("Ab3_xY-9kLmN")).toBe("Ab3_xY-9kLmN");
  });
  it("virheet suomeksi", () => {
    expect(scanErrorText(err(409, "JOB_NOT_ACTIVE"))).toMatch(/ei ole vapautettu/);
    expect(scanErrorText(err(409, "INSPECTION_REQUIRED"))).toMatch(/tarkastuksen/);
    expect(scanErrorText(err(409, "PREVIOUS_STEP_MISSING", { missing_steps: ["cutting", "planing"] }))).toMatch(/Katkaisu, Höyläys/);
    expect(scanErrorText(new ApiError(404, "HTTP_404", "x"))).toMatch(/ei löydy/);
  });
  const base: ScanResult = { duplicate: false, label: { id: "l", log_id: "x", number: 3, floor_id: "f", wall_id: "w", course: 1, assembly_order: 3, profile_id: "p", length_mm: 1 }, step: "cutting", step_status: "in_progress", progress: { done: 2, total: 99 }, job: { id: "j", number: "TYO-1", status: "released" } };
  it("duplikaatti ja valmis vaihe", () => {
    expect(scanSummary(base)).toMatchObject({ tone: "ok" });
    expect(scanSummary({ ...base, duplicate: true })).toMatchObject({ tone: "dup" });
    expect(scanSummary({ ...base, duplicate: true }).text).toMatch(/Jo skannattu/);
    expect(scanSummary({ ...base, step_status: "done" })).toMatchObject({ tone: "done" });
  });
});

describe("varasto ja tarkastus", () => {
  it("vastaanoton validointi", () => {
    expect(receiveError({ id: "", length: "12200", qty: "1" })).toMatch(/tunniste/);
    expect(receiveError({ id: "raw", length: "50", qty: "1" })).toMatch(/Pituuden/);
    expect(receiveError({ id: "raw", length: "12200", qty: "0" })).toMatch(/Määrän/);
    expect(receiveError({ id: "raw", length: "12200", qty: "4" })).toBeNull();
  });
  it("idempotenssiavaimet ovat uniikkeja", () => { expect(newIdempotencyKey()).not.toBe(newIdempotencyKey()); });
  it("tarkastusrivit: tyhjät jätetään pois, pilkku hyväksytään", () => {
    expect(inspectionItems({ a: { expected: "100,5", measured: "" }, b: {}, c: { ok: true }, d: { measured: "x" } })).toEqual([{ code: "a", expected_mm: 100.5 }, { code: "c", ok: true }]);
  });
});

describe("vaiheen 3 sovitus", () => {
  it("CUSTOMER_REQUIRED-vastaanottajat", () => {
    expect(customerOrgIds({ details: { customer_org_ids: ["a", "b", 3] } })).toEqual(["a", "b"]);
    expect(customerOrgIds(undefined)).toEqual([]);
  });
  it("RATE_LIMITED ja LIMIT käyttävät palvelimen viestiä", () => {
    expect(formatApiError(429, "RATE_LIMITED", "Odota 12 s ennen seuraavaa kommenttia.")).toMatch(/Odota 12 s/);
    expect(formatApiError(409, "LIMIT", "Ketjussa voi olla enintään 200 asiakkaan kommenttia.")).toMatch(/200 asiakkaan kommenttia/);
  });
  it("fields_missing", () => {
    expect(fieldsMissingText({ fields_missing: ["price", "weight"] })).toBe("Puuttuu: price, weight");
    expect(fieldsMissingText({ fields_missing: [] })).toBeNull();
    expect(fieldsMissingText({})).toBeNull();
  });
});

describe("vaiheen 4 QA-korjaukset", () => {
  it("puulaji: any sallittu, muu ei", () => {
    expect(["pine", "spruce", "any"].every(isJobSpecies)).toBe(true);
    expect(isJobSpecies("oak")).toBe(false);
    expect(isJobSpecies("")).toBe(false);
  });
  it("TOLERANCES_UNACKNOWLEDGED tunnistetaan; muut 409 eivät", () => {
    expect(isTolerancesUnacknowledged(err(409, "TOLERANCES_UNACKNOWLEDGED"))).toBe(true);
    expect(isTolerancesUnacknowledged(err(409, "INCOMPLETE"))).toBe(false);
    expect(isTolerancesUnacknowledged(new Error("x"))).toBe(false);
    expect(formatApiError(409, "TOLERANCES_UNACKNOWLEDGED", "x")).toMatch(/toleranssit puuttuvat/);
  });
  it("virhekoodit suomeksi", () => {
    expect(formatApiError(409, "IDEMPOTENCY_MISMATCH", "x")).toMatch(/idempotenssiavain/);
    expect(formatApiError(409, "SPECIES_MISSING", "x")).toMatch(/puulaji/i);
    expect(formatApiError(409, "LIMIT", "Varastossa voi olla enintään 5000 erää.")).toMatch(/Raja saavutettu: Varastossa/);
    expect(formatApiError(503, "BUSY", "x")).toMatch(/kiireinen/);
    expect(formatApiError(409, "PREVIOUS_STEP_MISSING", "x")).toMatch(/aiempien vaiheiden/);
  });
  it("start_step PREVIOUS_STEP_MISSING listaa puuttuvat vaiheet", () => {
    expect(stepStartErrorText(err(409, "PREVIOUS_STEP_MISSING", { missing_steps: ["cutting"] }))).toMatch(/Katkaisu/);
    expect(stepStartErrorText(err(409, "INCOMPLETE"))).toBeNull();
  });
  it("labels.pdf sivutus yli 2000 tarrasta", () => {
    expect(labelPdfPages(2000)).toEqual([]);
    expect(labelPdfPages(null)).toEqual([]);
    expect(labelPdfPages(4500)).toEqual([{ offset: 0, limit: 2000, label: "1–2000" }, { offset: 2000, limit: 2000, label: "2001–4000" }, { offset: 4000, limit: 2000, label: "4001–4500" }]);
  });
  it("varaston katkaisu ja reklamaation hirsinumero", () => {
    expect(inventoryTruncatedText(50000)).toMatch(/50\s?000/);
    expect(inventoryTruncatedText(null)).toMatch(/yläraja/);
    expect(logNumberError(new ApiError(422, "VALIDATION_ERROR", "log_number ei kelpaa"))).toMatch(/Hirsinumeroa/);
    expect(logNumberError(new ApiError(422, "VALIDATION_ERROR", "description liian lyhyt"))).toBeNull();
    expect(logNumberError(err(409, "NOT_DELIVERED"))).toBeNull();
  });
  it("release_check-syyt: uudet koodit näkyvät suomeksi", () => {
    expect(releaseReasonText({ code: "SPECIES_MISSING" }).title).toMatch(/Puulaji/);
    expect(releaseReasonText({ code: "VALIDATION_MACHINE_CHANGED" }).title).toMatch(/konetta/);
  });
});

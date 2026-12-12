import { describe, expect, it } from "vitest";
import { formatApiError, validationLines } from "@/lib/errors";

describe("formatApiError", () => {
  it("STALE ohjaa lataamaan uudelleen", () => {
    expect(formatApiError(409, "STALE", "Luonnos on vanhentunut.")).toMatch(/Lataa näkymä uudelleen/);
    expect(formatApiError(409, "STALE", "Palvelinvirhe (409)")).toMatch(/^Tiedot ovat vanhentuneet/);
  });
  it("413, 429 ja 503 BUSY", () => {
    expect(formatApiError(413, "PAYLOAD_TOO_LARGE", "x")).toMatch(/liian suuri/);
    expect(formatApiError(413, "HTTP_413", "Palvelinvirhe (413)")).toMatch(/413/);
    expect(formatApiError(429, "RATE_LIMITED", "x")).toMatch(/Liian monta pyyntöä/);
    expect(formatApiError(429, "AI_QUOTA_EXCEEDED", "x")).toMatch(/kiintiö/);
    expect(formatApiError(503, "BUSY", "x")).toMatch(/kiireinen/);
    expect(formatApiError(503, "HTTP_503", "Palvelinvirhe (503)")).toMatch(/ei ole juuri nyt käytettävissä/);
  });
  it("INVALID_STATE ja EXPIRED", () => {
    expect(formatApiError(409, "INVALID_STATE", "Tila draft ei salli.")).toMatch(/nykyisessä tilassa.*Tila draft/);
    expect(formatApiError(409, "EXPIRED", "x")).toMatch(/vanhentunut.*voimassaolo/);
  });
  it("VALIDATION_ERROR liittää kenttävirheet", () => {
    const detail = { errors: [{ loc: ["body", "wing_width_mm"], msg: "liian pieni" }, { loc: ["openings", "O1"], opening_id: "O1", code: "OPENING_AT_JOINT", msg: "aukko liitoksessa" }] };
    const m = formatApiError(422, "VALIDATION_ERROR", "Virheellinen pyyntö", detail);
    expect(m).toContain("wing_width_mm: liian pieni");
    expect(m).toContain("aukko O1: aukko liitoksessa");
  });
  it("VALIDATION_ERROR ei toista jo viestissä olevaa riviä", () => {
    const detail = { errors: [{ loc: ["body", "x"], msg: "huono" }] };
    expect(formatApiError(422, "VALIDATION_ERROR", "Virheellinen pyyntö – x: huono", detail)).toBe("Virheellinen pyyntö – x: huono");
  });
  it("tuntematon virhe säilyttää palvelimen viestin", () => {
    expect(formatApiError(403, "FORBIDDEN", "Ei käyttöoikeutta.")).toBe("Ei käyttöoikeutta.");
    expect(formatApiError(409, "LOCKED_FIELD", "Lukittu.")).toBe("Lukittu.");
    expect(formatApiError(503, "MOCK_NO_SERVER", "Vaatii palvelimen")).toBe("Vaatii palvelimen");
  });
  it("validationLines rajaa määrän", () => {
    const errs = Array.from({ length: 10 }, (_, i) => ({ loc: ["a", i], msg: "m" }));
    expect(validationLines({ errors: errs }, 3)).toHaveLength(3);
    expect(validationLines(null)).toEqual([]);
  });
  it("EXAMPLE_PRICES ja LIMIT suomeksi", () => {
    expect(formatApiError(409, "EXAMPLE_PRICES", "x")).toContain("esimerkkihintoja");
    expect(formatApiError(409, "LIMIT", "x")).toContain("200 tarjousta");
  });
});

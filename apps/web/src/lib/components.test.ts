import { describe, expect, it } from "vitest";
import {
  FAMILY_PALETTE, buildComponentQuery, buildTemplateParams, clearanceZone, defaultTemplateValues, displayColor, keyDims, localSize,
  packsLabel, priceLabel, stainBlend, statusKind, validateTemplateForm, validateTemplateParam, type TemplateInfo, type TemplateParam,
} from "./components";
import { ISSUE_INFO, issueHint, issueSelection, issueTitle } from "./issues";
import { isMissingPriceLine } from "./costs";
import { addFixture, rotate90, setOpeningProduct, setOpeningTrim, setRoofMaterial, snap10 } from "./tools";
import { frameParts } from "@/components/Fixtures3D";
import { estimateRoomVolume } from "@/components/Fixtures";

describe("värien fallback", () => {
  it("hex → valmistajan väri", () => {
    expect(displayColor({ hex: "#e19846", hex_status: "from_source" })).toMatchObject({ color: "#E19846", source: "hex", approximate: false });
  });
  it("approximate-hex merkitään likimääräiseksi", () => {
    const d = displayColor({ hex: "#354733", hex_status: "approximate", color_family: "green" });
    expect(d).toMatchObject({ color: "#354733", source: "hex", approximate: true });
  });
  it("hex puuttuu → color_family-paletti, merkitty suuntaa-antavaksi", () => {
    const d = displayColor({ hex: null, color_family: "red" });
    expect(d.color).toBe(FAMILY_PALETTE.red);
    expect(d.source).toBe("family");
    expect(d.approximate).toBe(true);
  });
  it("virheellinen hex tai tuntematon perhe → ei väriä (harmaa laatta + teksti)", () => {
    expect(displayColor({ hex: "punainen" }).source).toBe("none");
    expect(displayColor({ hex: null, color_family: "magenta" })).toMatchObject({ color: null, source: "none" });
    expect(displayColor({}).color).toBeNull();
  });
  it("kuullote sävyttää puuta eikä peitä sitä: tulos eroaa sekä puusta että sävystä", () => {
    const wood = "#d6b98c", stain = "#BA8459";
    const out = stainBlend(wood, stain);
    expect(out).not.toBe(wood); expect(out.toLowerCase()).not.toBe(stain.toLowerCase());
    expect(stainBlend(wood, null)).toBe(wood);
    expect(stainBlend(wood, "ei-hex")).toBe(wood);
  });
});

describe("suodatinparametrit", () => {
  it("rakentaa kyselyn ja pudottaa tyhjät", () => {
    const q = buildComponentQuery({ category: "sauna_heaters", type: "wood", room_volume_m3: 8, manufacturer: " ", limit: 10, offset: 20 });
    const p = new URLSearchParams(q);
    expect(p.get("category")).toBe("sauna_heaters"); expect(p.get("type")).toBe("wood"); expect(p.get("room_volume_m3")).toBe("8");
    expect(p.get("limit")).toBe("10"); expect(p.get("offset")).toBe("20"); expect(p.has("manufacturer")).toBe(false);
  });
  it("rajaa limitin 1–200 ja offsetin ≥ 0; ohittaa NaN ja ei-positiiviset numerosuodattimet", () => {
    expect(new URLSearchParams(buildComponentQuery({ limit: 9999, offset: -5 })).get("limit")).toBe("200");
    expect(new URLSearchParams(buildComponentQuery({ limit: 0 })).get("limit")).toBe("1");
    expect(new URLSearchParams(buildComponentQuery({ offset: -5 })).get("offset")).toBe("0");
    const p = new URLSearchParams(buildComponentQuery({ room_volume_m3: NaN, pitch_deg: 0, width_mm: 1200 }));
    expect(p.has("room_volume_m3")).toBe(false); expect(p.has("pitch_deg")).toBe(false); expect(p.get("width_mm")).toBe("1200");
  });
  it("oletus limit 50, offset 0", () => {
    const p = new URLSearchParams(buildComponentQuery({ category: "roofing" }));
    expect(p.get("limit")).toBe("50"); expect(p.get("offset")).toBe("0");
  });
});

describe("tuotteen esitys", () => {
  it("status → luokka", () => {
    expect(statusKind("verified_from_source")).toBe("verified"); expect(statusKind("guideline")).toBe("guideline");
    expect(statusKind("unverified")).toBe("unverified"); expect(statusKind("missing")).toBe("missing"); expect(statusKind(null)).toBe("missing");
  });
  it("hinta puuttuu, ei keksitä", () => {
    expect(priceLabel({ price_eur: null, price_unit: "m2" })).toBe("hinta puuttuu");
    expect(priceLabel({ price_eur: 11.67, price_unit: "l" })).toContain("11,67");
    expect(priceLabel({ price_eur: 11.67, price_unit: "l" })).toContain("€/l");
  });
  it("keskeiset mitat: puuttuva = –", () => {
    expect(keyDims({ id: "x", library_category: "sauna_heaters", type: "wood", power_kw: 16, room_min_m3: 6, room_max_m3: 13, width_mm: 530, depth_mm: 530, height_mm: 740 })).toContain("6–13 m³");
    expect(keyDims({ id: "x", library_category: "sauna_heaters", type: "wood" })).toContain("tilavuus –");
    expect(keyDims({ id: "y", library_category: "windows", width_mm: null, height_mm: null })).toBe("–");
  });
  it("pakkausehdotus", () => {
    expect(packsLabel([{ size_l: 9, count: 1 }, { size_l: 0.9, count: 1 }])).toBe("1 × 9 l + 1 × 0,9 l");
    expect(packsLabel([])).toBe("ei pakkausehdotusta");
  });
});

describe("suojaetäisyysalue ja kalusteen kierto", () => {
  const c = { side: 200, front: 500, back: 250 };
  it("kierto 0: etu −y", () => {
    const z = clearanceZone({ x: 1000, y: 1000 }, 0, 600, 800, c)!;
    const ys = z.map((p) => p.y), xs = z.map((p) => p.x);
    expect(Math.min(...ys)).toBe(1000 - 400 - 500); expect(Math.max(...ys)).toBe(1000 + 400 + 250);
    expect(Math.min(...xs)).toBe(1000 - 300 - 200); expect(Math.max(...xs)).toBe(1000 + 300 + 200);
  });
  it("kierto 90: etu itään (+x)", () => {
    const z = clearanceZone({ x: 0, y: 0 }, 90, 600, 800, c)!;
    expect(Math.max(...z.map((p) => p.x))).toBe(400 + 500);
  });
  it("puuttuva etäisyys → ei aluetta", () => {
    expect(clearanceZone({ x: 0, y: 0 }, 0, 600, 800, { side: null, front: 500, back: 250 })).toBeNull();
  });
  it("paikalliset mitat pohjasta", () => {
    const fp = [{ x: 0, y: 0 }, { x: 800, y: 0 }, { x: 800, y: 600 }, { x: 0, y: 600 }];
    expect(localSize(fp, 0)).toEqual({ w: 800, d: 600 }); expect(localSize(fp, 90)).toEqual({ w: 600, d: 800 });
  });
  it("kierto 90° vastapäivään ja ruudukko 10 mm", () => {
    expect([0, 90, 180, 270].map(rotate90)).toEqual([90, 180, 270, 0]);
    expect(snap10(1234)).toBe(1230); expect(snap10(1235)).toBe(1240);
  });
});

describe("työkaluargumentit", () => {
  it("add_fixture jättää tyhjät pois ja pyöristää sijainnin", () => {
    expect(addFixture({ kind: "sauna_bench", x_mm: 100.4, y_mm: 200.6 }).args).toEqual({ kind: "sauna_bench", x_mm: 100, y_mm: 201 });
    expect(addFixture({ kind: "sauna_heater", x_mm: 1, y_mm: 2, product_ref: "a", room_id: "R2", rotation_deg: 90 }).args)
      .toEqual({ kind: "sauna_heater", x_mm: 1, y_mm: 2, product_ref: "a", room_id: "R2", rotation_deg: 90 });
  });
  it("set_opening_product: resize vain pyydettäessä", () => {
    expect(setOpeningProduct("O1", "p").args).toEqual({ opening_id: "O1", product_ref: "p" });
    expect(setOpeningProduct("O1", "p", true).args).toEqual({ opening_id: "O1", product_ref: "p", resize: true });
    expect(setOpeningProduct("O1", null).args).toEqual({ opening_id: "O1", product_ref: null });
  });
  it("set_opening_trim: puuttuva avain = ei muutosta, null poistaa", () => {
    expect(setOpeningTrim("O1", { exterior_ref: "t" }).args).toEqual({ opening_id: "O1", exterior_ref: "t" });
    expect(setOpeningTrim("O1", { interior_ref: null }).args).toEqual({ opening_id: "O1", interior_ref: null });
  });
  it("set_roof_material", () => {
    expect(setRoofMaterial("r", "RR33").args).toEqual({ roof_material_ref: "r", color_code: "RR33" });
    expect(setRoofMaterial(null).args).toEqual({ roof_material_ref: null });
  });
});

const tpl: TemplateInfo = {
  id: "rantasauna", name: "Pieni rantasauna", description: "", category: "sauna", defaults: {},
  params: [
    { name: "width_mm", label: "Leveys", kind: "number", default: 4400, min: 4200, max: 6500, unit: "mm" },
    { name: "roof_pitch_deg", label: "Kattokaltevuus", kind: "number", default: 30, min: 10, max: 45, unit: "deg" },
    { name: "heater_type", label: "Kiuas", kind: "choice", default: "wood", choices: ["wood", "electric"] },
  ] as TemplateParam[],
  preview: { area_m2: 13.2, rooms: [], width_mm: 4400, depth_mm: 3000, shape: "rectangle", features: [] },
};
describe("mallilomakkeen rajat", () => {
  it("oletusarvot ovat kelvollisia", () => {
    expect(validateTemplateForm(tpl.params, defaultTemplateValues(tpl))).toEqual({});
  });
  it("alle min / yli max / ei lukua", () => {
    const [w] = tpl.params;
    expect(validateTemplateParam(w, 4100)).toMatch(/vähintään 4\s?200/);
    expect(validateTemplateParam(w, "7000")).toMatch(/enintään 6\s?500/);
    expect(validateTemplateParam(w, "abc")).toMatch(/luku/);
    expect(validateTemplateParam(w, "")).toMatch(/anna arvo/);
    expect(validateTemplateParam(w, "4 400")).toMatch(/luku/);
    expect(validateTemplateParam(w, "4200")).toBeNull(); expect(validateTemplateParam(w, "6500")).toBeNull();
  });
  it("valinnoille ei numerotarkistusta", () => { expect(validateTemplateParam(tpl.params[2], "electric")).toBeNull(); });
  it("template_params sisältää vain oletuksesta poikkeavat, numerot lukuina", () => {
    const v = { ...defaultTemplateValues(tpl), width_mm: "5000", heater_type: "electric" };
    expect(buildTemplateParams(tpl.params, v)).toEqual({ width_mm: 5000, heater_type: "electric" });
    expect(buildTemplateParams(tpl.params, defaultTemplateValues(tpl))).toEqual({});
    expect(buildTemplateParams(tpl.params, { ...defaultTemplateValues(tpl), width_mm: "5000,5" }).width_mm).toBe(5000.5);
  });
});

describe("issue-tekstit", () => {
  const codes = ["HEATER_NOT_IN_SAUNA", "HEATER_ROOM_VOLUME", "HEATER_CLEARANCE", "HEATER_NO_CHIMNEY", "CHIMNEY_CLEARANCE", "CHIMNEY_HEIGHT_LOW",
    "BENCH_OUTSIDE_ROOM", "BENCH_HEATER_CLASH", "BENCH_HEATER_CLEARANCE", "ROOF_PITCH_MATERIAL", "OPENING_PRODUCT_SIZE_MISMATCH", "TRIM_OVERLAP", "FIXTURE_OVERLAP", "COMPONENT_DATA_MISSING"];
  it("jokaiselle uudelle varoituskoodille on suomenkielinen otsikko", () => {
    for (const c of codes) expect(issueTitle({ code: c }), c).toBeTruthy();
  });
  it("varoituksille on korjausvihje, tuntematon koodi → null", () => {
    expect(issueHint({ code: "HEATER_CLEARANCE" })).toMatch(/Siirrä/);
    expect(issueTitle({ code: "WALL_HEIGHT_ROUNDED" })).toBeNull();
  });
  it("kaikilla otsikoilla on sisältöä", () => {
    for (const [k, v] of Object.entries(ISSUE_INFO)) expect(v.title.length, k).toBeGreaterThan(5);
  });
  it("kohde → valinta", () => {
    expect(issueSelection("FX1")).toEqual({ kind: "fixture", id: "FX1" });
    expect(issueSelection("O2")).toEqual({ kind: "opening", id: "O2" });
    expect(issueSelection("D1")).toEqual({ kind: "opening", id: "D1" });
    expect(issueSelection("W5")).toEqual({ kind: "wall", id: "W5" });
    expect(issueSelection("R2")).toEqual({ kind: "room", id: "R2" });
    expect(issueSelection("ruukki-classic")).toBeNull(); expect(issueSelection(null)).toBeNull();
  });
});

describe("kustannus ja 3D-apurit", () => {
  it("hinta puuttuu -rivi tunnistetaan", () => {
    expect(isMissingPriceLine({ description: "Kiuas: Harvia (x) – hinta puuttuu", total_eur: 0 })).toBe(true);
    expect(isMissingPriceLine({ description: "Kuullote: Tikkurila, hinta public_retail", total_eur: 108.88 })).toBe(false);
  });
  it("huoneen tilavuusarvio", () => {
    expect(estimateRoomVolume(4.2, 2400)).toBe(15.1); expect(estimateRoomVolume(undefined, 2400)).toBeNull();
  });
  it("karmi: ikkunassa 4 listaa + lasi, ovessa ei alalistaa", () => {
    const frame = { min: { x: 0, y: 0, z: 900 }, max: { x: 1200, y: 202, z: 2100 } };
    expect(frameParts(frame, true).map((p) => p.id)).toEqual(["l", "r", "t", "b", "pane"]);
    expect(frameParts(frame, false).map((p) => p.id)).toEqual(["l", "r", "t", "pane"]);
    const pane = frameParts(frame, true).find((p) => p.id === "pane")!.box;
    expect(pane.max.y - pane.min.y).toBeLessThan(40);
    // y-suuntaisella seinällä leveys on y-akselilla
    const fy = { min: { x: 0, y: 0, z: 0 }, max: { x: 202, y: 1000, z: 2100 } };
    expect(frameParts(fy, false).find((p) => p.id === "l")!.box.max.y).toBeLessThan(100);
  });
});

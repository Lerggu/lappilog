import { describe, expect, it } from "vitest";
import { edgePosts, foundationCents, setFoundation } from "./foundation";
import {
  buildingFootprint, cameraPitch, checkPhoto, clampPlacement, DEFAULT_SCENE, fitSize, groundHeight, hitGround, LAND, LANDSCAPES, normalizeScene, padHeight, photoTone, placementLimits, placementOf,
  roofHeightAt, scatterTrees, scatterTufts, shoreZ, suggestLandscape, trimEnds, verticalFov, WATER_Y,
} from "./scene";

describe("tila ja sijoitus", () => {
  it("virheellinen tallennettu tila korvautuu oletuksilla ja rajoilla", () => {
    expect(normalizeScene(null)).toEqual(DEFAULT_SCENE);
    const s = normalizeScene({ kind: "kuu", light: 3, cam: { height: 999, focal: "x" }, place: { lake: { x: 1, z: 2, rot: 3, sun: 4 }, sea: { x: NaN, z: 0, rot: 0, sun: 0 } }, human: "yes" });
    expect(s.kind).toBe("lake"); expect(s.cam.height).toBe(60); expect(s.cam.focal).toBe(26); expect(s.human).toBe(false);
    expect(s.place).toEqual({ lake: { x: 1, z: 2, rot: 3, sun: 4 } });
  });
  it("sijoitus pysyy rajoissa, eikä rakennus mene veteen", () => {
    const r = 6, p = clampPlacement("lake", { x: 99, z: -99, rot: -10, sun: 370 }, r);
    expect(p).toEqual({ x: 20, z: -4, rot: 350, sun: 10 });
    for (const k of ["lake", "sea", "frozen"] as const) expect(placementLimits(k, r).z[0] - r).toBeGreaterThan(shoreZ(0, r) + 2);
    expect(placementOf({ ...DEFAULT_SCENE, kind: "photo" }, "photo", r).z).toBeLessThan(-r);
  });
});

describe("maasto", () => {
  it("on deterministinen ja tasainen rakennuksen kohdalla sekä veden yläpuolella", () => {
    for (const k of LANDSCAPES) {
      const at = { x: 3, z: 2 }, r = 5, pad = padHeight(k, at, r);
      expect(groundHeight(k, 7, 4, at, r)).toBe(pad);
      expect(groundHeight(k, 80, -90, at, r)).toBe(groundHeight(k, 80, -90, at, r));
      if (LAND[k].water) expect(pad).toBeGreaterThan(WATER_Y + 0.5);
    }
  });
  it("puut eivät kasva rakennuksen kohdalla eivätkä vedessä; siirto ei järjestä puita uudelleen", () => {
    const at = { x: 0, z: 0 }, r = 5, a = scatterTrees("lake", at, r);
    expect(a.length).toBeGreaterThan(300);
    expect(a.every((q) => Math.hypot(q.x, q.z) >= r + 4 && q.y >= WATER_Y + 0.35)).toBe(true);
    const far = (l: typeof a) => l.filter((q) => Math.hypot(q.x, q.z) > 80).map((q) => `${q.x}/${q.z}`);
    expect(far(scatterTrees("lake", { x: 2, z: 1 }, r))).toEqual(far(a));
    expect(scatterTufts("lake", at, r, (x, z) => Math.hypot(x, z) < 3).every((q) => Math.hypot(q.x, q.z) >= 3)).toBe(true);
  });
});

describe("kuvan kamera", () => {
  it("horisontti osuu valittuun korkeuteen", () => {
    const fov = verticalFov(26, 1.5), half = (fov * Math.PI) / 360;
    for (const h of [0.2, 0.5, 0.8]) expect(0.5 + Math.tan(cameraPitch(h, fov)) / Math.tan(half) / 2).toBeCloseTo(h, 6);
    expect(verticalFov(26, 0.5)).toBeCloseTo((2 * Math.atan(18 / 26) * 180) / Math.PI, 6); // pystykuvassa pitkä sivu on pysty
  });
  it("osoitin horisontin yläpuolella ei osu maahan", () => {
    expect(hitGround({ x: 0, y: 1.6, z: 0 }, { x: 0, y: 0.1, z: -1 }, 0)).toBeNull();
    expect(hitGround({ x: 0, y: 1.6, z: 0 }, { x: 0, y: -0.16, z: -1 }, 0)!.z).toBeCloseTo(-10);
  });
  it("tiedoston tarkistus, pienennys ja sävy", () => {
    expect(checkPhoto({ type: "image/heic", size: 1 })).toBe("type"); expect(checkPhoto({ type: "image/jpeg", size: 1e9 })).toBe("size"); expect(checkPhoto({ type: "image/png", size: 10 })).toBeNull();
    expect(fitSize(4800, 3200, 2400)).toEqual({ w: 2400, h: 1600 }); expect(fitSize(100, 50, 2400)).toEqual({ w: 100, h: 50 });
    expect(photoTone([0, 0, 0, 255]).level).toBe(1);
    const t = photoTone([200, 120, 60, 255]); expect(t.tint[0]).toBe(1); expect(t.tint[2]).toBeLessThan(t.tint[1]);
  });
});

describe("rakennus ja perustus", () => {
  it("suositus käytön mukaan ja ala seinistä", () => {
    expect(suggestLandscape({ sauna: true, areaM2: 200 })).toBe("lake"); expect(suggestLandscape({ sauna: false, areaM2: 120 })).toBe("field"); expect(suggestLandscape({ sauna: false, areaM2: 40 })).toBe("forest");
    expect(buildingFootprint([{ x: 0, y: 0 }, { x: 6000, y: 8000 }], [])).toMatchObject({ cx: 3, cy: 4, w: 6, d: 8 });
  });
  it("hirrenpää lyhenee lappeen alle, muut hirret eivät muutu", () => {
    const plane = { polygon: [{ x: 0, y: 0, z: 2000 }, { x: 5000, y: 0, z: 2000 }, { x: 5000, y: 2000, z: 3000 }, { x: 0, y: 2000, z: 3000 }] };
    expect(roofHeightAt([plane], 100, 1000)).toBeCloseTo(2500); expect(roofHeightAt([plane], 9000, 0)).toBeNull();
    const log = { origin: { x: 100, y: 10, z: 1900 }, direction: { x: 0, y: 1 }, length_mm: 1900, height_mm: 200 };
    expect(trimEnds(log, [plane])).toEqual([160, 0]); expect(trimEnds({ ...log, origin: { ...log.origin, z: 500 } }, [plane])).toEqual([0, 0]);
  });
  it("perustuksen osuus asiakashinnasta; ilman hintaa null", () => {
    const l = (category: string, total_eur: number) => ({ category, total_eur });
    expect(foundationCents({ internal_lines: [l("foundation", 2000), l("raw_material", 8000), l("overhead", 500)], customer_total_incl_vat_eur: 15000 })).toBe(300000);
    expect(foundationCents({ internal_lines: [l("raw_material", 8000)], customer_total_incl_vat_eur: 15000 })).toBeNull();
    expect(foundationCents(null)).toBeNull(); expect(foundationCents({ customer_total_incl_vat_eur: 1 })).toBeNull();
    expect(setFoundation("slab", 400).args).toEqual({ system: "slab", height_mm: 400 }); expect(setFoundation(null, 400).args).toEqual({ system: null });
  });
  it("terassin tolpat enintään 2 m välein", () => {
    expect(edgePosts([{ x: 0, y: 0 }, { x: 5000, y: 0 }, { x: 5000, y: 1500 }, { x: 0, y: 1500 }])).toHaveLength(8);
  });
});

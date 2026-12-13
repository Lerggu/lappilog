import { describe, expect, it } from "vitest";
import { compassAzimuth, compassVector, formatPoints, normDeg, parsePoints, placeBuilding, rotateAboutCenter, scaleBarMeters, setNorth, sunPosition, toLocal, toSite } from "./site";

describe("tontin muunnokset", () => {
  it("toSite/toLocal ovat käänteisiä ja 90° on tarkka", () => {
    expect(toSite({ x: 6000, y: 0 }, { x_mm: 100, y_mm: 200, rotation_deg: 90 })).toEqual({ x: 100, y: 6200 });
    for (const r of [0, 12.5, 90, 200, 359]) {
      const pl = { x_mm: 5000, y_mm: -300, rotation_deg: r };
      const q = toLocal(toSite({ x: 1234, y: -987 }, pl), pl);
      expect(q.x).toBeCloseTo(1234, 6); expect(q.y).toBeCloseTo(-987, 6);
    }
  });
  it("kierto keskipisteen ympäri pitää keskipisteen paikallaan", () => {
    const outline = [{ x: 0, y: 0 }, { x: 6000, y: 0 }, { x: 6000, y: 8000 }, { x: 0, y: 8000 }];
    const pl = { x_mm: 7000, y_mm: 10000, rotation_deg: 0 };
    const n = rotateAboutCenter(pl, outline, 90);
    expect(n.rotation_deg).toBe(90);
    const c = toSite({ x: 3000, y: 4000 }, n);
    expect(c.x).toBeCloseTo(10000, 0); expect(c.y).toBeCloseTo(14000, 0);
    expect(normDeg(-90)).toBe(270); expect(normDeg(360)).toBe(0);
  });
  it("ilmansuunnat", () => {
    expect(compassAzimuth(0, 1, 0)).toBe(0);
    expect(compassAzimuth(1, 0, 0)).toBe(90);
    expect(compassAzimuth(0, 1, 30)).toBe(330);
    const v = compassVector(90, 0);
    expect(v.x).toBe(1); expect(v.y).toBe(0);
  });
  it("pisteluettelo ja työkalukutsut", () => {
    expect(parsePoints("0;0\n20000 0\n20000;30000\n")).toEqual([{ x: 0, y: 0 }, { x: 20000, y: 0 }, { x: 20000, y: 30000 }]);
    expect(parsePoints("0;0\nx;1")).toBeNull();
    expect(formatPoints([{ x: 1.4, y: 2 }])).toBe("1;2");
    expect(placeBuilding("main", { x_mm: 1 })).toEqual({ tool: "place_building", args: { building_id: "main", x_mm: 1 } });
    expect(setNorth(-10).args.north_deg).toBe(350);
    expect(scaleBarMeters(30000)).toBe(10);
  });
});

describe("auringon suunta (NOAA + Meeus, luonnos)", () => {
  it("Helsinki kesäpäivänseisaus: keskipäivällä etelässä, korkeus ≈ 53°", () => {
    // aurinkokeskipäivä Helsingissä (24,94° E) ≈ 10:20 UTC
    const p = sunPosition(60.17, 24.94, new Date(Date.UTC(2026, 5, 21, 10, 20)));
    expect(Math.abs(p.azimuth_deg - 180)).toBeLessThan(3);
    expect(p.elevation_deg).toBeGreaterThan(52); expect(p.elevation_deg).toBeLessThan(54);
  });
  it("aamulla idässä, illalla lännessä; talvella yöllä horisontin alla; deterministinen", () => {
    const am = sunPosition(60.17, 24.94, new Date(Date.UTC(2026, 2, 20, 5, 0)));
    const pm = sunPosition(60.17, 24.94, new Date(Date.UTC(2026, 2, 20, 15, 0)));
    expect(am.azimuth_deg).toBeLessThan(180); expect(pm.azimuth_deg).toBeGreaterThan(180);
    expect(sunPosition(60.17, 24.94, new Date(Date.UTC(2026, 11, 21, 22, 0))).elevation_deg).toBeLessThan(0);
    expect(sunPosition(60, 25, new Date(Date.UTC(2026, 0, 1)))).toEqual(sunPosition(60, 25, new Date(Date.UTC(2026, 0, 1))));
  });
});

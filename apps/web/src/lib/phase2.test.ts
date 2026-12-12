import { describe, expect, it } from "vitest";
import l from "@/fixtures/l_building.json";
import golden from "@/fixtures/test_building_model.json";
import {
  allWalls, constrainAxis, footprintLabel, isRectPolygon, pickScale, planCutRoofLines, planeCutSegments, polygonCentroid, roofElevationPlanes,
  roofLineTotals, signedArea, snapPoint, terraceRect, triangulate, wallOutward,
} from "@/lib/geometry";
import { createBuildingArgs, validateNewBuilding, type NewBuildingForm } from "@/lib/tools";
import type { BuildingSpec, GeneratedModel } from "@/types";

const spec = l.spec as unknown as BuildingSpec;
const model = l.model as unknown as GeneratedModel;

const triArea = (poly: [number, number][], tri: number[]) => {
  let s = 0;
  for (let i = 0; i < tri.length; i += 3) s += Math.abs(signedArea([poly[tri[i]], poly[tri[i + 1]], poly[tri[i + 2]]]));
  return s;
};

describe("fixturet (moottori 0.2.0, skeema 1.1)", () => {
  it("L-fixturessa on katto, huoneet, terassi ja X-liitos", () => {
    expect(model.engine_version).toBe("0.2.0");
    expect(model.schema_version).toBe("1.1");
    expect((golden as unknown as GeneratedModel).engine_version).toBe("0.2.0");
    expect(spec.footprint?.shape).toBe("L");
    expect(footprintLabel(spec)).toBe("L-muoto");
    expect(model.roof?.planes.length).toBeGreaterThanOrEqual(3);
    expect(model.rooms.length).toBe(2);
    expect(model.terraces.length).toBe(1);
    expect(model.joints.some((j) => j.kind === "x_joint")).toBe(true);
    expect(model.logs.some((x) => x.machining.some((m) => m.kind === "cross_notch"))).toBe(true);
  });
  it("lappeiden pinta-alojen summa vastaa roof.area_m2", () => {
    const sum = model.roof!.planes.reduce((s, p) => s + p.area_m2, 0);
    expect(sum).toBeCloseTo(model.roof!.area_m2, 1);
  });
  it("viivasummat ryhmittyvät lajeittain", () => {
    const t = roofLineTotals(model.roof!.lines);
    expect(t.ridge).toBeGreaterThan(0);
    expect(t.valley).toBeGreaterThan(0);
    expect(t.eave).toBeGreaterThan(0);
  });
});

describe("triangulate", () => {
  it("neliö -> 2 kolmiota, ala säilyy", () => {
    const sq: [number, number][] = [[0, 0], [10, 0], [10, 10], [0, 10]];
    const t = triangulate(sq);
    expect(t.length).toBe(6);
    expect(triArea(sq, t)).toBeCloseTo(100);
  });
  it("koveran L-monikulmion ala säilyy, myös myötäpäivään annettuna", () => {
    const L: [number, number][] = [[0, 0], [10, 0], [10, 5], [4, 5], [4, 8], [0, 8]];
    expect(triArea(L, triangulate(L))).toBeCloseTo(Math.abs(signedArea(L)));
    const cw = [...L].reverse();
    expect(triArea(cw, triangulate(cw))).toBeCloseTo(Math.abs(signedArea(L)));
    expect(triangulate(L).length).toBe(12);
  });
  it("kaikki fixturen lappeet kolmioituvat tasokuvassa lappeen tasoalan mukaan", () => {
    for (const p of model.roof!.planes) {
      const poly = p.polygon.map((q) => [q.x, q.y] as [number, number]);
      expect(triArea(poly, triangulate(poly)) / 1e6).toBeCloseTo(p.plan_area_m2, 1);
    }
  });
  it("alle 3 pistettä -> tyhjä", () => { expect(triangulate([[0, 0], [1, 1]])).toEqual([]); });
});

describe("leikkaus ja julkisivu", () => {
  it("planeCutSegments leikkaa kalteviden lappeen oikein", () => {
    const poly = [{ x: 0, y: 0, z: 0 }, { x: 10, y: 0, z: 0 }, { x: 10, y: 10, z: 5 }, { x: 0, y: 10, z: 5 }];
    const s = planeCutSegments(poly, "x", 5);
    expect(s).toHaveLength(1);
    expect(s[0][0][1]).toBeCloseTo(2.5);
    expect(s[0][1][1]).toBeCloseTo(2.5);
    expect(planeCutSegments(poly, "x", 20)).toEqual([]);
  });
  it("fixturen katto leikkautuu pystytasolla ja harja on korkeimmillaan räystään yläpuolella", () => {
    const segs = model.roof!.planes.flatMap((p) => planeCutSegments(p.polygon, "x", 2500));
    expect(segs.length).toBeGreaterThan(0);
    const zmax = Math.max(...segs.flatMap((s) => [s[0][1], s[1][1]]));
    expect(zmax).toBeGreaterThan(model.roof!.eave_z_mm);
    expect(zmax).toBeLessThanOrEqual(model.roof!.ridge_z_mm + 1);
  });
  it("wallOutward osoittaa ulos vastapäivään kulkevassa rakennuksessa", () => {
    const w1 = allWalls(spec).find((w) => w.id === "W1")!; // etelä, kulkee +x
    expect(wallOutward(w1).y).toBeLessThan(0);
  });
  it("roofElevationPlanes järjestää kaukaisimman ensin", () => {
    const w1 = allWalls(spec).find((w) => w.id === "W1")!;
    const planes = roofElevationPlanes(model.roof, w1);
    expect(planes.length).toBe(model.roof!.planes.length);
    for (let i = 1; i < planes.length; i++) expect(planes[i].depth).toBeGreaterThanOrEqual(planes[i - 1].depth);
  });
  it("pickScale valitsee mittakaavan A3:lle", () => {
    expect(pickScale(10000)).toBe(50);
    expect(pickScale(4000)).toBe(20);
    expect(pickScale(1e9)).toBe(1000);
  });
  it("planCutRoofLines näyttää vain räystäät ja päädyt tason yläpuolelta", () => {
    const lines = planCutRoofLines(model.roof!.lines, 0);
    expect(lines.every((x) => x.kind === "eave" || x.kind === "verge")).toBe(true);
    expect(planCutRoofLines(model.roof!.lines, 1e6)).toEqual([]);
  });
});

describe("pohjan piirto ja terassit", () => {
  it("snapPoint kiinnittyy seinän keskilinjaan, muuten pyöristää 10 mm", () => {
    expect(snapPoint(spec, { x: 3000, y: 2870 }, 150).y).toBe(2900);
    expect(snapPoint(spec, { x: 3003, y: 2600 }, 150)).toEqual({ x: 3000, y: 2600 });
    const s = snapPoint(spec, { x: 140, y: 5003 }, 150);
    expect(s.x).toBe(101);
    expect(s.y).toBe(4899);
  });
  it("constrainAxis valitsee hallitsevan akselin", () => {
    expect(constrainAxis({ x: 0, y: 0 }, { x: 500, y: 40 })).toEqual({ x: 500, y: 0 });
    expect(constrainAxis({ x: 0, y: 0 }, { x: 30, y: -700 })).toEqual({ x: 0, y: -700 });
  });
  it("terassin suorakaide tunnistetaan ja mitat lasketaan", () => {
    const t = spec.terraces[0];
    expect(isRectPolygon(t.polygon)).toBe(true);
    expect(terraceRect(t)).toEqual({ x_mm: 2000, y_mm: -3000, width_mm: 5000, depth_mm: 3000 });
    expect(isRectPolygon(model.roof!.planes[0].polygon.slice(0, 3))).toBe(false);
  });
  it("polygonCentroid", () => {
    const c = polygonCentroid([{ x: 0, y: 0 }, { x: 4, y: 0 }, { x: 4, y: 2 }, { x: 0, y: 2 }]);
    expect(c).toEqual({ x: 2, y: 1 });
  });
});

describe("uuden rakennuksen lomake", () => {
  const base: NewBuildingForm = {
    shape: "L", width_mm: 10000, depth_mm: 8000, main_depth_mm: 5000, wing_width_mm: 4000, wing_position: "left", wing_direction: "north",
    target_wall_height_mm: 2600, roof_pitch_deg: 30, corner_type: "cross",
  };
  it("L-muoto lähettää L-parametrit, ei wing_offset_mm", () => {
    const a = createBuildingArgs({ ...base, wing_offset_mm: 1000 });
    expect(a).toMatchObject({ shape: "L", main_depth_mm: 5000, wing_width_mm: 4000, wing_position: "left", wing_direction: "north" });
    expect(a).not.toHaveProperty("wing_offset_mm");
  });
  it("T-muoto lähettää wing_offset_mm mutta ei wing_position", () => {
    const a = createBuildingArgs({ ...base, shape: "T", wing_offset_mm: 1500 });
    expect(a.wing_offset_mm).toBe(1500);
    expect(a).not.toHaveProperty("wing_position");
  });
  it("suorakaide ei lähetä muotoparametreja (API hylkäisi ne)", () => {
    const a = createBuildingArgs({ ...base, shape: "rectangle" });
    expect(Object.keys(a).sort()).toEqual(["corner_type", "depth_mm", "roof_pitch_deg", "target_wall_height_mm", "width_mm"]);
  });
  it("validateNewBuilding antaa selkeät virheet", () => {
    expect(validateNewBuilding(base)).toBeNull();
    expect(validateNewBuilding({ ...base, width_mm: 500 })).toMatch(/leveyden/);
    expect(validateNewBuilding({ ...base, main_depth_mm: undefined })).toMatch(/päärungon syvyys/);
    expect(validateNewBuilding({ ...base, main_depth_mm: 8000 })).toMatch(/pienempi/);
    expect(validateNewBuilding({ ...base, main_depth_mm: 1000 })).toMatch(/1 500/);
    expect(validateNewBuilding({ ...base, roof_pitch_deg: 70 })).toMatch(/Kattokaltevuuden/);
    expect(validateNewBuilding({ ...base, shape: "rectangle", main_depth_mm: undefined, roof_pitch_deg: 30 })).toBeNull();
  });
});

import { removeWall, removeWallMessage } from "@/lib/tools";
import { toolIssueNotice } from "@/lib/store";

describe("seinän poisto (BUG remove_wall)", () => {
  it("allow_exterior lähetetään vain vahvistettaessa", () => {
    expect(removeWall("W1", true).args).toEqual({ wall_id: "W1", remove_openings: true });
    expect(removeWall("W1", true, true).args).toEqual({ wall_id: "W1", remove_openings: true, allow_exterior: true });
  });
  it("ulkoseinälle lisävaroitus", () => {
    expect(removeWallMessage("W1", false)).not.toContain("voi poistaa katon");
    expect(removeWallMessage("W1", true)).toContain("Ulkoseinän poisto muuttaa rakennuksen muodon vapaaksi ja voi poistaa katon");
  });
  it("FOOTPRINT_CLEARED näytetään ilmoituksena", () => {
    expect(toolIssueNotice([{ code: "FOOTPRINT_CLEARED", message: "Muoto vapaa", severity: "info" }, { code: "X", message: "y" }])).toBe("Muoto vapaa");
    expect(toolIssueNotice([])).toBeNull();
  });
});

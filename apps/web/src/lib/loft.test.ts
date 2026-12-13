import { describe, expect, it } from "vitest";
import { loftSlab, loftSummary, loftZoneLayers, planFloors, polygonArea, svgPoints, terraceRoofGeometry, terraceRoofOutline } from "./loft";
import { removeLoft, setKneeWall, setLoft, setTerraceRoof } from "./tools";
import { visibleMembers, materialTotals } from "./structure";
import type { LoftResult, StructureResult, TerraceRoofResult } from "@/types";

const sq = (x0: number, y0: number, x1: number, y1: number) => [{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }];
const loft = {
  loft_id: "L1", kind: "loft", side: "end", region: sq(0, 4000, 5600, 7600), open_edges: ["-y"],
  ground_storey_top_z_mm: 2500, joist_top_z_mm: 2500, floor_z_mm: 2528, floor_z_status: "simulated",
  floor_build_up_mm: 28, roof_build_up_mm: 250, wall_top_z_mm: 2500, knee_wall_mm: 0, knee_height_above_floor_mm: 0,
  gross_area_m2: 20.16, clear_height_max_mm: 1900,
  zones: [{ min_clear_height_mm: 2200, polygons: [], area_m2: 0 }, { min_clear_height_mm: 1500, polygons: [sq(1000, 4000, 4600, 7600)], area_m2: 12.96 }],
  usable_area_m2: 12.96, full_height_area_m2: 0, railing_height_mm: 1000,
  railings: [{ id: "L1-RL1", start: { x: 0, y: 4000 }, end: { x: 2500, y: 4000 }, length_mm: 2500 }],
  access: { kind: "ladder", polygon: sq(2500, 3400, 3100, 4600), hole: sq(2500, 4000, 3100, 4600), hole_area_m2: 0.36, railing_gap_mm: 600 },
  rooms: [], status: "simulated", notes: [],
} as unknown as LoftResult;

describe("parven apufunktiot (engine loft.py tulokset sellaisenaan)", () => {
  it("kerrosvalinta vain kun malli sisältää parven", () => {
    expect(planFloors(null)).toEqual(["ground"]);
    expect(planFloors({ loft: null })).toEqual(["ground"]);
    expect(planFloors({ loft })).toEqual(["ground", "loft"]);
  });
  it("SVG-pisteet kääntävät y-akselin kuten Plan2D", () => {
    expect(svgPoints([{ x: 1, y: 2 }, { x: 3, y: -4 }])).toBe("1,-2 3,4");
  });
  it("monikulmion ala ja vyöhykkeet matalimmasta rajasta alkaen", () => {
    expect(polygonArea(sq(0, 0, 2000, 3000))).toBe(6e6);
    const z = loftZoneLayers(loft);
    expect(z.map((x) => x.min)).toEqual([1500, 2200]);
    expect(z[0].fill).not.toBe(z[1].fill);
  });
  it("yhteenveto ja laatta käyttävät mallin arvoja (ei uutta laskentaa)", () => {
    expect(loftSummary(loft)).toEqual({ gross: 20.16, usable: 12.96, full: 0, hole: 0.36 });
    const s = loftSlab(loft);
    expect(s.top_z_mm).toBe(2528);
    expect(s.thickness_mm).toBe(28);
    expect(s.hole).toHaveLength(4);
    expect(loftSlab({ ...loft, access: null, joist_top_z_mm: 2528 } as LoftResult)).toMatchObject({ hole: null, thickness_mm: 20 });
  });
});

describe("terassikatos", () => {
  const roof = {
    terrace_id: "T1", type: "shed", requested_type: "shed", pitch_deg: 14, pitch_status: "simulated", overhang_mm: 300,
    attached_side: "-y", attached_wall_ids: ["W1"],
    planes: [{ id: "TR-T1-S1", wing_id: "T1", kind: "shed", polygon: [{ x: -300, y: -3300, z: 2200 }, { x: 4300, y: -3300, z: 2200 }, { x: 4300, y: 0, z: 2950 }, { x: -300, y: 0, z: 2950 }], slope_deg: 14, plan_area_m2: 15.2, area_m2: 15.6 }],
    lines: [{ id: "TR-T1-E1", kind: "eave", wing_id: "T1", start: { x: -300, y: -3300, z: 2200 }, end: { x: 4300, y: -3300, z: 2200 }, length_mm: 4600 }],
    area_m2: 15.6, plan_area_m2: 15.2, high_z_mm: 2950, eave_z_mm: 2200, clear_height_mm: 2100, posts: 3, status: "simulated", notes: [],
  } as unknown as TerraceRoofResult;
  it("geometria kootaan kaikista katoksista ja ulkoraja lappeista", () => {
    expect(terraceRoofGeometry(null)).toEqual({ planes: [], lines: [] });
    const g = terraceRoofGeometry({ terrace_roofs: [roof, { ...roof, terrace_id: "T2" }] });
    expect(g.planes).toHaveLength(2);
    expect(g.lines).toHaveLength(2);
    expect(terraceRoofOutline(roof)).toEqual({ minX: -300, minY: -3300, maxX: 4300, maxY: 0 });
    expect(terraceRoofOutline({ ...roof, planes: [] })).toBeNull();
  });
});

describe("työkalukutsut (ops.py SetLoftArgs / SetKneeWallArgs / SetTerraceRoofArgs)", () => {
  it("set_loft lähettää vain annetut kentät", () => {
    expect(setLoft({ kind: "loft", depth_mm: null, access_kind: "ladder" })).toEqual({ tool: "set_loft", args: { kind: "loft", access_kind: "ladder" } });
    expect(setLoft()).toEqual({ tool: "set_loft", args: {} });
    expect(removeLoft()).toEqual({ tool: "remove_loft", args: {} });
  });
  it("polviseinä 0 poistaa (null)", () => {
    expect(setKneeWall(800).args).toEqual({ knee_wall_mm: 800 });
    expect(setKneeWall(0).args).toEqual({ knee_wall_mm: null });
  });
  it("lappeen jatkeelle ei lähetetä kaltevuutta; none ilman lisäkenttiä", () => {
    expect(setTerraceRoof("T1", "extension", { pitch_deg: 20, overhang_mm: 300 }).args).toEqual({ terrace_id: "T1", type: "extension", overhang_mm: 300 });
    expect(setTerraceRoof("T1", "shed", { pitch_deg: 12 }).args).toEqual({ terrace_id: "T1", type: "shed", pitch_deg: 12 });
    expect(setTerraceRoof("T1", "none", { pitch_deg: 12, overhang_mm: 100 }).args).toEqual({ terrace_id: "T1", type: "none" });
  });
});

describe("rakenneosat: parvi ja terassikatos", () => {
  const mk = (id: string, source: string) => ({ id, source, kind: "beam" });
  it("parven ja katoksen osat näkyvät aina, kattorakenne vain valinnalla", () => {
    const s = { members: [mk("R", "roof"), mk("LF-L1-J01", "loft"), mk("TR-T1-AP1", "terrace_roof")] } as unknown as StructureResult;
    expect(visibleMembers(s, false).map((m) => m.id)).toEqual(["LF-L1-J01", "TR-T1-AP1"]);
    expect(visibleMembers(s, true)).toHaveLength(3);
  });
  it("materiaaliyhteenveto ryhmittäin sisältää loft ja terrace_roof", () => {
    const s = { materials: [{ group: "loft", category: "sawn", unit: "jm", quantity: 30, count: 8, volume_m3: 0.32 }, { group: "loft", category: "misc", unit: "m2", quantity: 20, count: null, volume_m3: null }, { group: "terrace_roof", category: "glulam", unit: "jm", quantity: 9, count: 3, volume_m3: 0.18 }] } as unknown as StructureResult;
    const t = materialTotals(s);
    expect(t.loft).toEqual({ count: 8, jm: 30, m3: 0.32 });
    expect(t.terrace_roof.count).toBe(3);
    expect(t.roof.count).toBe(0);
  });
});

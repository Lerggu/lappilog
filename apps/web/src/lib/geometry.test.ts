import { describe, expect, it } from "vitest";
import {
  barSegments, courseCount, dragOffset, elevationExtent, groupLogsByCourse, groupLogsByWall, logElevationPolygon,
  openingPlanRect, projectOnWall, topCutShape, wallLength,
} from "./geometry";
import { normalizeGolden } from "./mock";
import smallModel from "@/fixtures/small_model.json";
import smallSpec from "@/fixtures/small_spec.json";
import type { BuildingSpec, GeneratedModel, Log, Opening, Wall } from "@/types";

const wall: Wall = { id: "W1", start: { x: 0, y: 0 }, end: { x: 4000, y: 0 }, kind: "exterior", profile_id: "p", locked: false };
const op: Opening = { id: "O1", wall_id: "W1", kind: "window", offset_mm: 500, width_mm: 1000, height_mm: 1200, sill_mm: 900, product_ref: null, locked: false };
const model = smallModel as unknown as GeneratedModel;
const spec = smallSpec as unknown as BuildingSpec;

describe("geometria", () => {
  it("laskee seinän pituuden ja projektion", () => {
    expect(wallLength(wall)).toBe(4000);
    expect(projectOnWall(wall, { x: 1234, y: 500 })).toBe(1234);
  });
  it("aukon pohjakuvan suorakulmio noudattaa paksuutta", () => {
    const r = openingPlanRect(wall, op, 200);
    expect(r[0]).toEqual([500, 100]);
    expect(r[2]).toEqual([1500, -100]);
  });
  it("aukon veto rajautuu seinän sisään ja pyöristyy", () => {
    expect(dragOffset(wall, op, -300, 0)).toBe(0);
    expect(dragOffset(wall, op, 9000, 0)).toBe(3000);
    expect(dragOffset(wall, op, 1234, 100, 10)).toBe(1130);
  });
  it("ryhmittelee hirret seinittäin ja kerroittain fixturesta", () => {
    const byWall = groupLogsByWall(model.logs);
    expect([...byWall.keys()].sort()).toEqual(["W1", "W2", "W3", "W4"]);
    const w1 = byWall.get("W1")!;
    expect(w1.every((l, i) => i === 0 || w1[i - 1].course <= l.course)).toBe(true);
    const byCourse = groupLogsByCourse(model.logs);
    expect(byCourse.size).toBe(courseCount(model.logs));
    expect([...byCourse.values()].reduce((s, a) => s + a.length, 0)).toBe(model.logs.length);
  });
  it("ovi jakaa alimmat W1-kerrat kahteen osaan (aukko näkyy rakoina)", () => {
    const c0 = groupLogsByWall(model.logs).get("W1")!.filter((l) => l.course === 0);
    expect(c0.length).toBe(2);
    const door = spec.floors[0].openings.find((o) => o.id === "D1")!;
    const gapStart = c0[0].start_mm + c0[0].length_mm, gapEnd = c0[1].start_mm;
    expect(gapStart).toBe(door.offset_mm);
    expect(gapEnd).toBe(door.offset_mm + door.width_mm);
  });
  it("päätykolmion viistokatkaisu antaa monikulmion, muuten laatikon", () => {
    const base = model.logs[0];
    const box = logElevationPolygon({ ...base, top_cut: null });
    expect(box[2][1] - box[0][1]).toBe(base.height_mm);
    const tcut = { slope_deg: 30, bottom_length_mm: base.length_mm, top_length_mm: base.length_mm - 300, cut_height_mm: 260, start_setback_mm: 100, end_setback_mm: 200 };
    const l: Log = { ...base, top_cut: tcut };
    expect(topCutShape(l)).toEqual({ startSetback: 100, endSetback: 200, height: 260 });
    const poly = logElevationPolygon(l);
    const x0 = base.start_mm, x1 = base.start_mm + base.length_mm, z0 = base.origin.z;
    expect(poly).toEqual([[x0, z0], [x1, z0], [x1 - 200, z0 + 260], [x0 + 100, z0 + 260]]);
    expect(topCutShape({ ...base, top_cut: { jokin: 1 } })).toBeNull();
  });
  it("julkisivun ulottuma kattaa kaikki hirret", () => {
    const logs = groupLogsByWall(model.logs).get("W1")!;
    const ex = elevationExtent(logs);
    expect(ex.minX).toBeLessThanOrEqual(Math.min(...logs.map((l) => l.start_mm)));
    expect(ex.maxZ).toBeGreaterThan(2000);
  });
  it("katkaisupalkin segmentit peittävät koko aihion", () => {
    const segs = barSegments({ stock_length_mm: 1000, offcut_mm: 300, offcut_reusable: false,
      pieces: [{ log_id: "a", length_mm: 400, offset_mm: 20 }, { log_id: "b", length_mm: 200, offset_mm: 425 }] });
    expect(segs[0]).toMatchObject({ kind: "waste", from: 0, to: 20 });
    expect(segs.at(-1)).toMatchObject({ kind: "offcut", from: 700, to: 1000 });
    expect(segs.reduce((s, x) => s + (x.to - x.from), 0)).toBe(1000);
  });
});

describe("mock-fixture", () => {
  it("normalisoi kultafixturen eri muodot", () => {
    expect(normalizeGolden(null, null)).toBeNull();
    expect(normalizeGolden(model, spec)?.model.logs.length).toBe(model.logs.length);
    expect(normalizeGolden(model, null)).toBeNull();
    expect(normalizeGolden({ spec, model, materials: { cutting_plan: { a: 1 }, costs: { b: 2 } } }, null)?.materials).not.toBeNull();
  });
});

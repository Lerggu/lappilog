import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { allowedSystems, boxFromAxis, materialTotals, memberBoxes, planLine, visibleMembers } from "./structure";
import { addBeam, addColumn, memberLockPath, setMemberLock, setRoofStructure, updateStructuralMember } from "./tools";
import { effectiveStructure, structureAvailable } from "./configurator";
import { issueSelection } from "./issues";
import type { StructuralMember, StructureResult } from "@/types";

const base = { source: "roof", wing_id: "A", section_id: null, material: null, width_mm: null, height_mm: null, render_width_mm: 48, render_height_mm: 148, up: { x: 0, y: 0, z: 1 }, length_mm: null, volume_m3: null, outline: [], bottom_chord: [], span_mm: null, pitch_deg: null, depends_on: [], status: "simulated" } as const;
const mk = (o: Partial<StructuralMember>): StructuralMember => ({ id: "X", kind: "rafter", start: { x: 0, y: 0, z: 0 }, end: { x: 1000, y: 0, z: 0 }, ...base, ...o }) as StructuralMember;
const apply = (q: [number, number, number, number], v: [number, number, number]) => new THREE.Vector3(...v).applyQuaternion(new THREE.Quaternion(...q));

describe("rakenneosien muunnos 3D-koordinaatteihin (x, z, -y)", () => {
  it("pilari: pystyakseli -> three Y, keskiö ja mitat", () => {
    const b = boxFromAxis({ x: 1000, y: 2000, z: 0 }, { x: 1000, y: 2000, z: 2500 }, { x: 0, y: 1, z: 0 }, 140, 140);
    expect(b.position).toEqual([1, 1.25, -2]);
    expect(b.size[0]).toBeCloseTo(2.5); expect(b.size[1]).toBeCloseTo(0.14); expect(b.size[2]).toBeCloseTo(0.14);
    const ax = apply(b.quaternion, [1, 0, 0]);
    expect(ax.y).toBeCloseTo(1); expect(Math.abs(ax.x)).toBeLessThan(1e-9);
  });
  it("vaakapalkki x-suunnassa: korkeus ylös, leveys y-suuntaan (three z)", () => {
    const b = boxFromAxis({ x: 0, y: 500, z: 2600 }, { x: 4000, y: 500, z: 2600 }, { x: 0, y: 0, z: 1 }, 90, 270);
    expect(b.position[0]).toBeCloseTo(2); expect(b.position[1]).toBeCloseTo(2.6); expect(b.position[2]).toBeCloseTo(-0.5);
    expect(apply(b.quaternion, [0, 1, 0]).y).toBeCloseTo(1);
    expect(Math.abs(apply(b.quaternion, [0, 0, 1]).z)).toBeCloseTo(1);
    expect(b.size).toEqual([4, 0.27, 0.09]);
  });
  it("parsi: up = lappeen normaali, akseli lappeen suuntaan", () => {
    const m = mk({ start: { x: 0, y: 0, z: 0 }, end: { x: 0, y: 3000, z: 1732 }, up: { x: 0, y: -0.5, z: 0.866 }, render_width_mm: 48, render_height_mm: 198 });
    const [b] = memberBoxes(m);
    const up = apply(b.quaternion, [0, 1, 0]);
    expect(up.y).toBeCloseTo(0.866, 2);
    expect(up.z).toBeCloseTo(0.5, 2); // spec y -0.5 -> three z +0.5
  });
  it("ristikko: yläpaarteen jaksot (yläpinta viivalla, paksuus alas) + alapaarre (paksuus ylös)", () => {
    const t = mk({ kind: "truss", start: { x: 0, y: 226, z: 2500 }, end: { x: 6000, y: 226, z: 2500 },
      outline: [{ x: -500, y: 226, z: 2200 }, { x: 3000, y: 226, z: 4200 }, { x: 6500, y: 226, z: 2200 }], bottom_chord: [{ x: 0, y: 226, z: 2500 }, { x: 6000, y: 226, z: 2500 }] });
    const boxes = memberBoxes(t);
    expect(boxes).toHaveLength(3);
    // alapaarre: keskiö 74 mm yläpuolella (paksuus ylöspäin)
    expect(boxes[2].position[1]).toBeCloseTo(2.5 + 0.074);
    // yläpaarteen vasen jakso: keskiö alle viivan keskipisteen (z-keskiö 3200 mm, siirto alas kohtisuoraan)
    expect(boxes[0].position[1]).toBeLessThan(3.2);
    expect(boxes[0].position[1]).toBeGreaterThan(3.2 - 0.075);
  });
  it("tasakattoristikko: ei alapaarretta", () => {
    expect(memberBoxes(mk({ kind: "truss", outline: [{ x: 0, y: 0, z: 2600 }, { x: 6000, y: 0, z: 2700 }], bottom_chord: [] }))).toHaveLength(1);
  });
  it("näkyvyys: käyttäjän osat aina, katon osat kytkimellä", () => {
    const s = { members: [mk({ id: "R", source: "roof" }), mk({ id: "C1", kind: "column", source: "user" })] } as unknown as StructureResult;
    expect(visibleMembers(s, false).map((m) => m.id)).toEqual(["C1"]);
    expect(visibleMembers(s, true)).toHaveLength(2);
    expect(visibleMembers(null, true)).toEqual([]);
  });
  it("pohjan katkoviiva: ristikolla alapaarre, käyttäjän osalla ei", () => {
    expect(planLine(mk({ kind: "truss", start: { x: 1, y: 2, z: 0 }, end: { x: 9, y: 2, z: 0 }, bottom_chord: [{ x: 1, y: 2, z: 0 }, { x: 9, y: 2, z: 0 }] }))).toEqual({ x1: 1, y1: 2, x2: 9, y2: 2 });
    expect(planLine(mk({ kind: "column", source: "user" }))).toBeNull();
  });
  it("määräyhteenveto ryhmittäin; puuttuva tilavuus ei ole nolla", () => {
    const s = { materials: [
      { group: "roof", category: "sawn", unit: "jm", quantity: 80, count: 20, volume_m3: 0.7 },
      { group: "roof", category: "truss", unit: "kpl", quantity: 10, count: 10, volume_m3: null },
      { group: "columns_beams", category: "glulam", unit: "jm", quantity: 5, count: 2, volume_m3: null },
    ] } as unknown as StructureResult;
    const t = materialTotals(s);
    expect(t.roof).toEqual({ count: 30, jm: 80, m3: 0.7 });
    expect(t.columns_beams).toEqual({ count: 2, jm: 5, m3: null });
  });
  it("orret eivät ole sallittuja tasakatolle", () => {
    expect(allowedSystems("flat")).not.toContain("purlins");
    expect(allowedSystems("gable")).toContain("purlins");
    expect(structureAvailable({ id: "purlins", label: "", roof_types: ["gable", "shed"] }, "flat")).toBe(false);
  });
});

describe("paneelin työkaluargumentit", () => {
  it("set_roof_structure: vain annetut kentät; null = oletus", () => {
    expect(setRoofStructure("rafters")).toEqual({ tool: "set_roof_structure", args: { system: "rafters" } });
    expect(setRoofStructure("trusses", { spacing_mm: null }).args).toEqual({ system: "trusses", spacing_mm: null });
    expect(setRoofStructure("rafters", { sheathing: "battens" }).args).not.toHaveProperty("snow_load_kn_m2");
  });
  it("add_column / add_beam / update / lukitus", () => {
    expect(addColumn(1000, 2000, "gl30c-140x140").args).toEqual({ x_mm: 1000, y_mm: 2000, section_id: "gl30c-140x140" });
    expect(addBeam({ x: 0, y: 0 }, { x: 3000, y: 0 }, "gl30c-90x270", { support_ids: ["C1"] }).args).toMatchObject({ support_ids: ["C1"] });
    expect(updateStructuralMember("C1", { height_mm: null }).args).toEqual({ member_id: "C1", height_mm: null });
    expect(setMemberLock("B2", true).args).toEqual({ target: "field", path: "beams[B2]", locked: true });
    expect(memberLockPath("C3")).toBe("columns[C3]");
  });
  it("issue-viittaukset ja konfiguraattorin oletusrakenne", () => {
    expect(issueSelection("C2")).toEqual({ kind: "member", id: "C2" });
    expect(issueSelection("RS-A-RB")).toEqual({ kind: "member", id: "RS-A-RB" });
    const roof = { material_ref: null, color_code: null, structure: null };
    expect(effectiveStructure({ roof }, { roof_structure_default: "rafters" })).toBe("rafters");
    expect(effectiveStructure({ roof: { ...roof, structure: "purlins" } }, { roof_structure_default: "rafters" })).toBe("purlins");
  });
});

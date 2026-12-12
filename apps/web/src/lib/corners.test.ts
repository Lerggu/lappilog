import { describe, expect, it } from "vitest";
import { CORNER_OPTIONS, cornerGlyph, cornerLabel } from "./corners";
import { setCornerType } from "./tools";
import { elevationExtent } from "./geometry";
import specSchema from "../../schema/BuildingSpec.json";
import goldenModel from "@/fixtures/test_building_model.json";
import cityModel from "@/fixtures/small_model_city.json";
import type { GeneratedModel } from "@/types";

const rectLogs = (m: GeneratedModel, wall: string) => m.logs.filter((l) => l.wall_id === wall && !l.top_cut);

describe("nurkkatyypit (D-007)", () => {
  it("valitsin kattaa täsmälleen skeeman CornerType-arvot", () => {
    const enumVals = (specSchema as { $defs: { CornerType: { enum: string[] } } }).$defs.CornerType.enum;
    expect(CORNER_OPTIONS.map((o) => o.id).sort()).toEqual([...enumVals].sort());
    expect(cornerLabel("city")).toBe("Citynurkka");
    expect(cornerLabel("dovetail")).toBe("Lohenpyrstönurkka");
    expect(CORNER_OPTIONS.filter((o) => o.overhang).map((o) => o.id)).toEqual(["cross"]);
  });
  it("jokaisella tyypillä on kaaviokuva", () => {
    for (const o of CORNER_OPTIONS) expect(cornerGlyph(o.id).fills.length).toBeGreaterThan(0);
    // ristinurkka ulkonee viewBoxin reunaan asti, tasanurkat eivät
    expect(cornerGlyph("cross").fills.some((f) => f.points.startsWith("0,"))).toBe(true);
    expect(cornerGlyph("city").fills.some((f) => f.points.startsWith("0,"))).toBe(false);
  });
  it("set_corner_type-kutsu", () => {
    expect(setCornerType("dovetail")).toEqual({ tool: "set_corner_type", args: { corner_type: "dovetail" } });
    expect(setCornerType("cross", 300).args).toEqual({ corner_type: "cross", corner_overhang_mm: 300 });
  });
  it("tasanurkka piirtyy ilman ulkonemaa, ristinurkka ulkonemalla (julkisivu/3D seuraa hirsigeometriaa)", () => {
    const cross = elevationExtent(rectLogs(goldenModel as unknown as GeneratedModel, "W1"));
    const city = elevationExtent(rectLogs(cityModel as unknown as GeneratedModel, "W1"));
    // Pieni rakennus (moottorin tuottama, citynurkka): W1 keskilinja 101…3899, ulkopinnat x = 0 ja 4000 → päät ulkopinnassa
    expect(city.minX).toBe(-101);
    expect(city.maxX).toBe(3899);
    // Testirakennus §17 (kultamalli, ristinurkka): W1 5798 mm, päät 101 + 250 mm keskilinjan päiden yli
    expect(cross.minX).toBe(-351);
    expect(cross.maxX).toBe(5798 + 351);
    const kinds = new Set((cityModel as unknown as GeneratedModel).joints.map((j) => j.kind));
    expect(kinds.has("corner_city")).toBe(true);
  });
});

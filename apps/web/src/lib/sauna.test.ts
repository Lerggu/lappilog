import { describe, expect, it } from "vitest";
import { addWindowPatch, benchShapeOf, benchTiersOf, exteriorWalls, removeWindowPatch, windowsOf, type CfgConfig } from "./configurator";
import { benchPartFill, placeWindow, setSaunaBench } from "./tools";

// 4300 × 2200 -mökki: löylyhuone itäpäässä (x 2100…4300).
const spec = {
  floors: [{
    walls: [
      { id: "W1", kind: "exterior", start: { x: 0, y: 0 }, end: { x: 4300, y: 0 } },
      { id: "W2", kind: "exterior", start: { x: 4300, y: 0 }, end: { x: 4300, y: 2200 } },
      { id: "W3", kind: "exterior", start: { x: 4300, y: 2200 }, end: { x: 0, y: 2200 } },
      { id: "W4", kind: "exterior", start: { x: 0, y: 2200 }, end: { x: 0, y: 0 } },
      { id: "W5", kind: "interior", start: { x: 2100, y: 0 }, end: { x: 2100, y: 2200 } },
    ],
    openings: [
      { id: "D1", wall_id: "W1", kind: "door", width_mm: 800, height_mm: 1900, sill_mm: 0 },
      { id: "O10", wall_id: "W3", kind: "window", width_mm: 900, height_mm: 900, sill_mm: 900 },
      { id: "O2", wall_id: "W1", kind: "window", width_mm: 900, height_mm: 900, sill_mm: 900 },
      { id: "OX1", wall_id: "W4", kind: "window", width_mm: 900, height_mm: 900, sill_mm: 900 },
    ],
    rooms: [
      { id: "R1", function: "living", polygon: [{ x: 0, y: 0 }, { x: 2100, y: 0 }, { x: 2100, y: 2200 }, { x: 0, y: 2200 }] },
      { id: "R2", function: "sauna", polygon: [{ x: 2100, y: 0 }, { x: 4300, y: 0 }, { x: 4300, y: 2200 }, { x: 2100, y: 2200 }] },
    ],
  }],
};

const cfg = (over: Partial<CfgConfig["windows"]> = {}, sauna?: CfgConfig["sauna"]): CfgConfig =>
  ({ windows: { product_ref: null, added: [], removed: [], ...over }, sauna } as unknown as CfgConfig);

describe("ulkoseinät ja ikkunat konfiguraattorissa", () => {
  it("ilmansuunnat, järjestys s,e,n,w ja löylyhuoneen seinät; väliseinä ei mukana", () => {
    const w = exteriorWalls(spec);
    expect(w.map((x) => `${x.id}:${x.side}:${x.sauna ? 1 : 0}`)).toEqual(["W1:s:1", "W2:e:1", "W3:n:1", "W4:w:0"]);
    expect(w[0].length_mm).toBe(4300);
    expect(exteriorWalls(null)).toEqual([]);
  });
  it("ikkunat ilman ovia, numeerinen järjestys, lisätyt merkitty", () => {
    const w = windowsOf(spec);
    expect(w.map((x) => x.id)).toEqual(["O2", "O10", "OX1"]);
    expect(w.find((x) => x.id === "OX1")?.added).toBe(true);
    expect(w.find((x) => x.id === "O2")?.added).toBe(false);
  });
  it("lisäys ja poisto: lisätty poistetaan listasta, pohjamallin ikkuna poistettujen listaan (ei duplikaatteja)", () => {
    const c = cfg({ added: [{ wall_id: "W4", bench_window: false, product_ref: null }, { wall_id: "W2", bench_window: true, product_ref: null }] });
    expect(removeWindowPatch(c, "OX1")).toEqual({ windows: { added: [{ wall_id: "W2", bench_window: true, product_ref: null }] } });
    expect(removeWindowPatch(cfg({ removed: ["O2"] }), "O10")).toEqual({ windows: { removed: ["O10", "O2"] } });
    expect(removeWindowPatch(cfg({ removed: ["O2"] }), "O2")).toEqual({ windows: { removed: ["O2"] } });
    // OX-tunnus, jota ei ole lisätyissä → käsitellään pohjamallin ikkunana (palvelin validoi)
    expect(removeWindowPatch(cfg(), "OX3")).toEqual({ windows: { removed: ["OX3"] } });
    expect(addWindowPatch(cfg(), "W2", true, "win-x")).toEqual({ windows: { added: [{ wall_id: "W2", bench_window: true, product_ref: "win-x" }] } });
  });
  it("lauteiden valinta luetaan konfiguraatiosta", () => {
    expect(benchShapeOf(cfg({}, { bench_shape: "l_shape", bench_tiers: 2 }))).toBe("l_shape");
    expect(benchTiersOf(cfg({}, { bench_shape: "l_shape", bench_tiers: 2 }))).toBe(2);
    expect(benchShapeOf(cfg())).toBeNull();
    expect(benchTiersOf(cfg())).toBeNull();
  });
});

describe("saunan työkalukutsut", () => {
  it("set_sauna_bench: vain annetut argumentit", () => {
    expect(setSaunaBench("R2", "u_shape")).toEqual({ tool: "set_sauna_bench", args: { room_id: "R2", shape: "u_shape" } });
    expect(setSaunaBench("R2", "l_shape", { tiers: 2, wall: "e", wing_side: "right" }))
      .toEqual({ tool: "set_sauna_bench", args: { room_id: "R2", shape: "l_shape", tiers: 2, wall: "e", wing_side: "right" } });
  });
  it("place_window: laudeikkuna ja tuote", () => {
    expect(placeWindow("W2")).toEqual({ tool: "place_window", args: { wall_id: "W2" } });
    expect(placeWindow("W2", { bench_window: true, product_ref: "p1" })).toEqual({ tool: "place_window", args: { wall_id: "W2", bench_window: true, product_ref: "p1" } });
  });
  it("lauteen osien värit: tasot vuorottelevat tason mukaan, siivet samalla värillä, askelma oma", () => {
    expect(benchPartFill("F3-T1", "bench_tier")).toBe(benchPartFill("F3-T1L", "bench_tier"));
    expect(benchPartFill("F3-T1R", "bench_tier")).not.toBe(benchPartFill("F3-T2", "bench_tier"));
    expect(benchPartFill("F3-S1", "bench_step")).not.toBe(benchPartFill("F3-T1", "bench_tier"));
  });
});

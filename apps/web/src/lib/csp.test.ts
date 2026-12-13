import { describe, expect, it } from "vitest";
import { AllowlistCache, buildCsp, type Fetched } from "./csp";

function make(seq: Array<Fetched | "throw">, o: ConstructorParameters<typeof AllowlistCache>[1] = {}) {
  let t = 1_000_000; const calls: string[] = []; let i = 0;
  const c = new AllowlistCache(async (slug) => { calls.push(slug); const r = seq[Math.min(i++, seq.length - 1)]; if (r === "throw") throw new Error("x"); return r; }, { ...o, now: () => t });
  return { c, calls, adv: (ms: number) => { t += ms; } };
}

describe("AllowlistCache (SEC-045)", () => {
  it("välimuistittaa hyvän arvon ja normalisoi slugin kirjainkoon", async () => {
    const { c, calls } = make([{ kind: "ok", origins: ["https://a.fi"] }]);
    expect(await c.get("Shop")).toEqual(["https://a.fi"]);
    expect(await c.get("shop")).toEqual(["https://a.fi"]);
    expect(calls).toEqual(["shop"]);
  });
  it("stale-while-error: virhe/429 käyttää viimeisintä hyvää arvoa", async () => {
    const { c, adv } = make([{ kind: "ok", origins: ["https://a.fi"] }, { kind: "error" }, "throw"]);
    await c.get("s"); adv(61_000);
    expect(await c.get("s")).toEqual(["https://a.fi"]);
    adv(61_000);
    expect(await c.get("s")).toEqual(["https://a.fi"]);
  });
  it("stale-arvo vanhenee staleMs:n jälkeen (fail closed)", async () => {
    const { c, adv } = make([{ kind: "ok", origins: ["https://a.fi"] }, { kind: "error" }], { staleMs: 120_000 });
    await c.get("s"); adv(200_000);
    expect(await c.get("s")).toEqual([]);
  });
  it("fail closed ilman hyvää arvoa; virhe välimuistitetaan lyhyesti", async () => {
    const { c, calls, adv } = make([{ kind: "error" }, { kind: "ok", origins: ["https://a.fi"] }]);
    expect(await c.get("s")).toEqual([]);
    expect(await c.get("s")).toEqual([]);
    expect(calls.length).toBe(1);
    adv(6_000);
    expect(await c.get("s")).toEqual(["https://a.fi"]);
  });
  it("negatiivinen välimuisti tuntemattomalle slugille ja se poistaa vanhan hyvän arvon", async () => {
    const { c, calls, adv } = make([{ kind: "ok", origins: ["https://a.fi"] }, { kind: "missing" }]);
    await c.get("s"); adv(61_000);
    expect(await c.get("s")).toEqual([]);
    expect(await c.get("s")).toEqual([]);
    expect(calls.length).toBe(2);
  });
  it("slug-tulva ei syrjäytä hyviä merkintöjä (LRU, erilliset kartat)", async () => {
    const { c, calls } = make([{ kind: "ok", origins: ["https://a.fi"] }, { kind: "missing" }], { maxNeg: 50 });
    await c.get("real");
    for (let i = 0; i < 400; i++) await c.get(`flood-${i}`);
    const before = calls.length;
    expect(await c.get("real")).toEqual(["https://a.fi"]);
    expect(calls.length).toBe(before);
  });
  it("LRU poistaa vähiten käytetyn hyvän merkinnän", async () => {
    const { c, calls } = make([{ kind: "ok", origins: ["https://a.fi"] }], { maxGood: 2 });
    await c.get("a"); await c.get("b"); await c.get("a"); await c.get("c");   // b syrjäytyy
    const n = calls.length;
    await c.get("a"); expect(calls.length).toBe(n);
    await c.get("b"); expect(calls.length).toBe(n + 1);
  });
  it("samanaikaiset haut yhdistetään", async () => {
    const { c, calls } = make([{ kind: "ok", origins: [] }]);
    await Promise.all([c.get("s"), c.get("s"), c.get("S")]);
    expect(calls.length).toBe(1);
  });
});

describe("buildCsp", () => {
  it("oletus frame-ancestors 'none' ja img-src vain oma + API-origin", () => {
    const csp = buildCsp({ apiOrigin: "https://api.example.fi", isDev: false });
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("img-src 'self' data: blob: https://api.example.fi");
  });
});

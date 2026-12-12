// Kehityksen apuskripti: kirjoittaa PIENEN käsin määritellyn esittelyfixturen (src/fixtures/small_*.json).
// Ei ole moottori: tarkoitus on vain antaa käyttöliittymälle skeeman mukaista dataa ilman palvelinta.
// Oikea testirakennus tulee `npm run fixtures:sync` -komennolla.
import { writeFileSync, readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = (n, o) => writeFileSync(join(root, "src/fixtures", n), JSON.stringify(o, null, 1) + "\n");
const PROFILE = "vaara-stabil-202x260";
const T = 202, H = 260, EFF = 250, COURSES = 12, OVER = 250;
const W = 4000, D = 3000, h = T / 2;
const [x0, x1, y0, y1] = [h, W - h, h, D - h];
const walls = [
  { id: "W1", start: { x: x0, y: y0 }, end: { x: x1, y: y0 } },
  { id: "W2", start: { x: x1, y: y0 }, end: { x: x1, y: y1 } },
  { id: "W3", start: { x: x1, y: y1 }, end: { x: x0, y: y1 } },
  { id: "W4", start: { x: x0, y: y1 }, end: { x: x0, y: y0 } },
].map((w) => ({ ...w, kind: "exterior", profile_id: PROFILE, locked: false }));
const openings = [
  { id: "D1", wall_id: "W1", kind: "door", offset_mm: 1400, width_mm: 1000, height_mm: 2100, sill_mm: 0, product_ref: null, locked: false },
  { id: "O1", wall_id: "W3", kind: "window", offset_mm: 1200, width_mm: 1200, height_mm: 1200, sill_mm: 900, product_ref: null, locked: false },
];
const spec = {
  schema_version: "1.0", id: "small-demo", name: "Pieni esimerkkirakennus (esittelyfixture)", manufacturer: "vaara",
  status: "draft", target_wall_height_mm: 2400, corner_type: "cross", corner_overhang_mm: OVER,
  floors: [{ id: "F0", level: 0, walls, openings, rooms: [] }],
  roof: { type: "gable", pitch_deg: 30, ridge_axis: "y", overhang_mm: 500, gable_logs: true, locked: false },
  foundation: { type: "plinth" }, terraces: [], locked_fields: [],
};
const wl = (w) => Math.hypot(w.end.x - w.start.x, w.end.y - w.start.y);
const logs = [];
let n = 1;
const pad = (v) => String(v).padStart(2, "0");
for (let c = 0; c < COURSES + 3; c++) {
  for (const [wi, w] of walls.entries()) {
    const gable = c >= COURSES;
    if (gable && wi % 2 === 1) continue; // päätykolmio vain W1/W3
    const L = wl(w);
    const dx = (w.end.x - w.start.x) / L, dy = (w.end.y - w.start.y) / L;
    const long = (c + (wi % 2)) % 2 === 0;
    let a = long ? -OVER : 0, b = long ? L + OVER : L;
    let z0 = c * EFF, z1 = z0 + EFF;
    // gable shortens each course
    const gi = c - COURSES;
    if (gable) { a += 400 * (gi + 1); b -= 400 * (gi + 1); }
    let ranges = [[a, b]];
    for (const o of openings.filter((o) => o.wall_id === w.id)) {
      if (z0 < o.sill_mm + o.height_mm && z1 > o.sill_mm) {
        const next = [];
        for (const [s, e] of ranges) {
          if (o.offset_mm >= e || o.offset_mm + o.width_mm <= s) { next.push([s, e]); continue; }
          if (o.offset_mm > s) next.push([s, o.offset_mm]);
          if (o.offset_mm + o.width_mm < e) next.push([o.offset_mm + o.width_mm, e]);
        }
        ranges = next;
      }
    }
    ranges.forEach(([s, e], si) => {
      const len = e - s;
      const id = `F0-${w.id}-C${pad(c)}-S${si + 1}`;
      const machining = [];
      if (s === a) machining.push({ id: `${id}-M1`, kind: long ? "end_cut" : "corner_notch", position_mm: 0, length_mm: null, params: {} });
      if (si > 0 || s !== a) machining.push({ id: `${id}-M0`, kind: "opening_cut", position_mm: 0, length_mm: null, params: {} });
      const log = {
        id, number: n, floor_id: "F0", wall_id: w.id, course: c, segment: si, profile_id: PROFILE,
        length_mm: len, start_mm: s, origin: { x: w.start.x + dx * s, y: w.start.y + dy * s, z: z0 },
        direction: { x: dx, y: dy }, height_mm: H,
        top_cut: gable ? { start_height_mm: H, end_height_mm: H } : null,
        volume_m3: +((len * T * H) / 1e9).toFixed(5), weight_kg: null, machining, joint_ids: [],
        assembly_order: n, qr_payload: `lappilog:small-demo:${id}`, cost_eur: null,
      };
      if (gable) {
        // viiste: kolmion harjan puoleinen reuna nousee; esimerkkiarvo
        const mid = (a + b) / 2;
        const rise = (p) => Math.max(0, (Math.tan(0.5236) * (L / 2 - Math.abs(p - L / 2)) - gi * EFF) );
        log.top_cut = { start_height_mm: Math.min(H, Math.max(40, rise(s) + 40)), end_height_mm: Math.min(H, Math.max(40, rise(e) + 40)) };
        void mid;
      }
      logs.push(log); n++;
    });
  }
}
const model = {
  schema_version: "1.0", engine_version: "fixture-0", spec_id: "small-demo", spec_hash: "fixture", library_version: "0.2",
  walls: walls.map((w) => ({ wall_id: w.id, length_mm: wl(w), courses: COURSES, top_z_mm: COURSES * EFF, effective_course_height_mm: EFF, effective_course_height_status: "simulated" })),
  logs, joints: [],
  issues: [
    { code: "EFFECTIVE_HEIGHT_SIMULATED", severity: "blocks_production", message: "Tehollinen nousukorkeus on simulaatioarvo (250 mm), ei valmistajan vahvistama.", entity_id: PROFILE },
    { code: "FIXTURE_DEMO", severity: "info", message: "Esittelyfixture: geometria ei ole moottorin tuottamaa.", entity_id: null },
  ],
  production_blocked: true,
};
// katkaisusuunnitelma: ensimmäinen sopiva (FFD)
const STOCK = 12200, KERF = 5, END = 20;
const bars = [];
for (const l of [...logs].sort((a, b) => b.length_mm - a.length_mm)) {
  let bar = bars.find((b) => b.used + l.length_mm + KERF <= STOCK - 2 * END);
  if (!bar) { bar = { id: `B${bars.length + 1}`, used: 0, pieces: [] }; bars.push(bar); }
  bar.pieces.push({ log_id: l.id, length_mm: l.length_mm, offset_mm: END + bar.used });
  bar.used += l.length_mm + KERF;
}
const rawVol = (210 * 288 * STOCK) / 1e9;
const stockBars = bars.map((b) => {
  const left = STOCK - END - b.used;
  return { id: b.id, raw_material_id: "vaara-raw-210x288", profile_id: PROFILE, stock_length_mm: STOCK, pieces: b.pieces,
    waste_mm: b.pieces.length * KERF + 2 * END, offcut_mm: left, offcut_reusable: left >= 1000 };
});
const nominal = +logs.reduce((s, l) => s + l.volume_m3, 0).toFixed(4);
const purchased = +(bars.length * rawVol).toFixed(4);
const reusable = +stockBars.filter((b) => b.offcut_reusable).reduce((s, b) => s + (b.offcut_mm * 210 * 288) / 1e9, 0).toFixed(4);
const plan = {
  params: { kerf_mm: KERF, end_allowance_mm: END, min_reusable_offcut_mm: 1000, stock_length_mm: null },
  bars: stockBars, purchased_volume_m3: purchased, nominal_volume_m3: nominal, actual_volume_m3: nominal,
  waste_volume_m3: +(purchased - nominal - reusable).toFixed(4), reusable_offcut_volume_m3: reusable,
  baseline_bars: logs.length, savings_eur: 1234.5, savings_pct: +(100 * (1 - bars.length / logs.length)).toFixed(1), issues: [],
};
const line = (category, description, quantity, unit, p) => ({ category, description, quantity, unit, unit_price_eur: p, total_eur: +(quantity * p).toFixed(2), is_example_price: true });
const lines = [
  line("raw_material", "VAARA-aihio 210 × 288 (ESIMERKKIHINTA)", purchased, "m3", 900),
  line("planing", "Höyläys", nominal, "m3", 60),
  line("windows", "Ikkunat", 1, "kpl", 450),
  line("doors", "Ovi", 1, "kpl", 800),
];
const internal = +lines.reduce((s, l) => s + l.total_eur, 0).toFixed(2);
const excl = +(internal * 1.2).toFixed(2);
const costs = { currency: "EUR", internal_lines: lines, internal_total_eur: internal, margin_pct: 20, vat_pct: 25.5,
  customer_total_excl_vat_eur: excl, customer_total_incl_vat_eur: +(excl * 1.255).toFixed(2), contains_example_prices: true };

const prof = JSON.parse(readFileSync(join(root, "../../manufacturers/vaara/profiles.json"), "utf8"));
const raw = JSON.parse(readFileSync(join(root, "../../manufacturers/vaara/raw_materials.json"), "utf8"));
const strip = (o) => { const { _meta, ...r } = o; void _meta; return r; };
const library = { manufacturer: "vaara", version: prof.library_version ?? "0.1", profiles: prof.profiles.map(strip), raw_materials: raw.raw_materials.map(strip) };
out("small_spec.json", spec); out("small_model.json", model); out("small_materials.json", { cutting_plan: plan, costs });
out("library_vaara.json", library);
console.log(`logs=${logs.length} bars=${bars.length}`);

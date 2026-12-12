/** Puhtaat geometria-apufunktiot (ei React-riippuvuuksia). Mitat mm. Käyttöliittymä ei keksi geometriaa: kaikki johdetaan speksistä ja mallista. */
import type { BuildingSpec, GeneratedModel, Library, Log, Opening, Wall } from "@/types";

export const allWalls = (spec: BuildingSpec): Wall[] => spec.floors.flatMap((f) => f.walls);
export const allOpenings = (spec: BuildingSpec): Opening[] => spec.floors.flatMap((f) => f.openings);

export function wallLength(w: Wall): number {
  return Math.hypot(w.end.x - w.start.x, w.end.y - w.start.y);
}

export function wallDir(w: Wall): { x: number; y: number } {
  const L = wallLength(w) || 1;
  return { x: (w.end.x - w.start.x) / L, y: (w.end.y - w.start.y) / L };
}

export function profileWidth(lib: Library | null, profileId: string): number {
  return lib?.profiles.find((p) => p.id === profileId)?.width_mm ?? 200;
}

/** Aukon suorakulmio pohjakuvassa (4 kulmaa) seinän paksuuden mukaan. */
export function openingPlanRect(w: Wall, o: Opening, thickness: number): [number, number][] {
  const d = wallDir(w);
  const n = { x: -d.y, y: d.x };
  const a = { x: w.start.x + d.x * o.offset_mm, y: w.start.y + d.y * o.offset_mm };
  const b = { x: a.x + d.x * o.width_mm, y: a.y + d.y * o.width_mm };
  const h = thickness / 2;
  return [
    [a.x + n.x * h, a.y + n.y * h],
    [b.x + n.x * h, b.y + n.y * h],
    [b.x - n.x * h, b.y - n.y * h],
    [a.x - n.x * h, a.y - n.y * h],
  ];
}

/** Seinän suorakulmio pohjakuvassa. */
export function wallPlanRect(w: Wall, thickness: number): [number, number][] {
  const d = wallDir(w);
  const n = { x: -d.y, y: d.x };
  const h = thickness / 2;
  return [
    [w.start.x + n.x * h, w.start.y + n.y * h],
    [w.end.x + n.x * h, w.end.y + n.y * h],
    [w.end.x - n.x * h, w.end.y - n.y * h],
    [w.start.x - n.x * h, w.start.y - n.y * h],
  ];
}

/** Projisoi pisteen seinän akselille: palauttaa etäisyyden seinän alkupisteestä (mm), rajaamattomana. */
export function projectOnWall(w: Wall, p: { x: number; y: number }): number {
  const d = wallDir(w);
  return (p.x - w.start.x) * d.x + (p.y - w.start.y) * d.y;
}

/** Aukon uusi offset vedolle: kursorin akseli-asema miinus tartuntakohta, rajattuna seinän sisään. Pyöristetään lähimpään `snap` mm. */
export function dragOffset(w: Wall, o: Opening, pointerAlong: number, grabAlong: number, snap = 10): number {
  const raw = pointerAlong - grabAlong;
  const max = Math.max(0, wallLength(w) - o.width_mm);
  const clamped = Math.min(max, Math.max(0, raw));
  return Math.round(clamped / snap) * snap;
}

export function groupLogsByWall(logs: Log[]): Map<string, Log[]> {
  const m = new Map<string, Log[]>();
  for (const l of logs) {
    const arr = m.get(l.wall_id) ?? [];
    arr.push(l);
    m.set(l.wall_id, arr);
  }
  for (const arr of m.values()) arr.sort((a, b) => a.course - b.course || a.segment - b.segment);
  return m;
}

export function groupLogsByCourse(logs: Log[]): Map<number, Log[]> {
  const m = new Map<number, Log[]>();
  for (const l of logs) {
    const arr = m.get(l.course) ?? [];
    arr.push(l);
    m.set(l.course, arr);
  }
  return m;
}

export function courseCount(logs: Log[]): number {
  return logs.reduce((mx, l) => Math.max(mx, l.course + 1), 0);
}

/** Päätyhirren viistokatkaisu (moottorin top_cut): puolisuunnikas, jonka alareuna on koko hirren pituus ja yläreuna lyhyempi
 *  alku- ja loppupäässä olevien setback-arvojen verran; korkeus cut_height_mm. Palauttaa null, jos katkaisua ei ole tai muoto on tuntematon. */
export interface TopCutShape { startSetback: number; endSetback: number; height: number }
export function topCutShape(l: Log): TopCutShape | null {
  const t = l.top_cut;
  if (!t) return null;
  const a = t.start_setback_mm, b = t.end_setback_mm, h = t.cut_height_mm;
  if (typeof a === "number" && typeof b === "number" && typeof h === "number") return { startSetback: a, endSetback: b, height: h };
  return null;
}

/** Hirren monikulmio seinän paikallisessa (akseli, korkeus) -tasossa julkisivua ja hirsikaaviota varten. */
export function logElevationPolygon(l: Log): [number, number][] {
  const x0 = l.start_mm, x1 = l.start_mm + l.length_mm, z0 = l.origin.z;
  const tc = topCutShape(l);
  if (tc) return [[x0, z0], [x1, z0], [x1 - tc.endSetback, z0 + tc.height], [x0 + tc.startSetback, z0 + tc.height]];
  return [[x0, z0], [x1, z0], [x1, z0 + l.height_mm], [x0, z0 + l.height_mm]];
}

export function polygonPoints(poly: [number, number][], tx: (x: number) => number, ty: (y: number) => number): string {
  return poly.map(([x, y]) => `${tx(x)},${ty(y)}`).join(" ");
}

export function elevationExtent(logs: Log[]): { minX: number; maxX: number; maxZ: number } {
  let minX = Infinity, maxX = -Infinity, maxZ = 0;
  for (const l of logs) {
    minX = Math.min(minX, l.start_mm);
    maxX = Math.max(maxX, l.start_mm + l.length_mm);
    const tc = topCutShape(l);
    maxZ = Math.max(maxZ, l.origin.z + (tc ? tc.height : l.height_mm));
  }
  if (!isFinite(minX)) return { minX: 0, maxX: 1, maxZ: 1 };
  return { minX, maxX, maxZ };
}

export function planBounds(spec: BuildingSpec, pad = 600): { x: number; y: number; w: number; h: number } {
  const pts = allWalls(spec).flatMap((w) => [w.start, w.end]);
  if (!pts.length) return { x: 0, y: 0, w: 1000, h: 1000 };
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const x = Math.min(...xs) - pad, y = Math.min(...ys) - pad;
  return { x, y, w: Math.max(...xs) + pad - x, h: Math.max(...ys) + pad - y };
}

/** Väri seinän tai hirsikerran mukaan (HSL-palette). */
export function logColor(l: Log, mode: "wall" | "course", wallIds: string[]): string {
  if (mode === "course") return `hsl(${28 + (l.course % 2) * 6}, ${55 - (l.course % 2) * 10}%, ${48 + (l.course % 4) * 3}%)`;
  const i = Math.max(0, wallIds.indexOf(l.wall_id));
  return `hsl(${(i * 47 + 25) % 360}, 45%, 52%)`;
}

export function fmtMm(v: number): string {
  return `${Math.round(v).toLocaleString("fi-FI")} mm`;
}
export function fmtM3(v: number | null | undefined): string {
  return v == null ? "–" : `${v.toLocaleString("fi-FI", { minimumFractionDigits: 3, maximumFractionDigits: 3 })} m³`;
}
export function fmtEur(v: number | null | undefined): string {
  return v == null ? "–" : v.toLocaleString("fi-FI", { style: "currency", currency: "EUR" });
}

export function logsToCsvRows(logs: Log[]): string[][] {
  return logs.map((l) => [String(l.number), l.id, l.wall_id, String(l.course), String(l.length_mm), l.volume_m3.toFixed(4)]);
}

export function modelWallIds(model: GeneratedModel): string[] {
  return model.walls.map((w) => w.wall_id);
}

export const DESIGN_STATUS_FI: Record<string, string> = {
  draft: "Luonnos",
  preliminary: "Alustava",
  in_review: "Tarkastus kesken",
  structural_approved: "Rakennesuunnittelijan hyväksymä",
  manufacturing_approved: "Valmistusteknisesti hyväksytty",
  customer_approved: "Asiakkaan hyväksymä",
  released_to_production: "Tuotantoon vapautettu",
};

export interface BarSegment { kind: "piece" | "waste" | "offcut"; from: number; to: number; label?: string; reusable?: boolean }

/** Jakaa aihion paloihin, hukkaan ja ylijäämään visualisointia varten. Viimeinen väli on ylijäämä (offcut_mm), muut välit hukkaa. */
export function barSegments(bar: { stock_length_mm: number; pieces: { log_id: string; length_mm: number; offset_mm: number }[]; offcut_mm: number; offcut_reusable: boolean }): BarSegment[] {
  const pcs = [...bar.pieces].sort((a, b) => a.offset_mm - b.offset_mm);
  const segs: BarSegment[] = [];
  let pos = 0;
  const offcutStart = bar.stock_length_mm - bar.offcut_mm;
  for (const p of pcs) {
    if (p.offset_mm > pos) segs.push({ kind: "waste", from: pos, to: p.offset_mm });
    segs.push({ kind: "piece", from: p.offset_mm, to: p.offset_mm + p.length_mm, label: p.log_id });
    pos = p.offset_mm + p.length_mm;
  }
  if (bar.offcut_mm > 0 && pos < offcutStart) segs.push({ kind: "waste", from: pos, to: offcutStart });
  if (bar.offcut_mm > 0) segs.push({ kind: "offcut", from: Math.max(pos, offcutStart), to: bar.stock_length_mm, reusable: bar.offcut_reusable });
  else if (pos < bar.stock_length_mm) segs.push({ kind: "waste", from: pos, to: bar.stock_length_mm });
  return segs;
}

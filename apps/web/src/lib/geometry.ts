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

// ------------------------------------------------------------------ vaihe 2: katto, huoneet, terassit, leikkaukset

export type P2 = { x: number; y: number };
export type P3 = { x: number; y: number; z: number };

/** Monikulmion etumerkillinen pinta-ala (positiivinen = vastapäivään). */
export function signedArea(poly: [number, number][]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i], [x2, y2] = poly[(i + 1) % poly.length];
    a += x1 * y2 - x2 * y1;
  }
  return a / 2;
}

/** Korvakolmiointi (ear clipping) yksinkertaiselle monikulmiolle. Palauttaa indeksikolmikot litteänä listana. */
export function triangulate(poly: [number, number][]): number[] {
  const n = poly.length;
  if (n < 3) return [];
  const idx = poly.map((_, i) => i);
  if (signedArea(poly) < 0) idx.reverse();
  const out: number[] = [];
  const cross = (a: number, b: number, c: number) =>
    (poly[b][0] - poly[a][0]) * (poly[c][1] - poly[a][1]) - (poly[b][1] - poly[a][1]) * (poly[c][0] - poly[a][0]);
  const inside = (p: number, a: number, b: number, c: number) =>
    cross(a, b, p) >= -1e-9 && cross(b, c, p) >= -1e-9 && cross(c, a, p) >= -1e-9;
  let guard = 0;
  while (idx.length > 3 && guard++ < 10000) {
    let clipped = false;
    for (let i = 0; i < idx.length; i++) {
      const a = idx[(i + idx.length - 1) % idx.length], b = idx[i], c = idx[(i + 1) % idx.length];
      if (cross(a, b, c) <= 1e-9) continue; // ei kupera
      if (idx.some((p) => p !== a && p !== b && p !== c && inside(p, a, b, c))) continue;
      out.push(a, b, c);
      idx.splice(i, 1);
      clipped = true;
      break;
    }
    if (!clipped) { out.push(idx[0], idx[1], idx[2]); idx.splice(1, 1); } // rappeutunut muoto: varakolmio
  }
  if (idx.length === 3) out.push(idx[0], idx[1], idx[2]);
  return out;
}

/** Ulkoseinän ulospäin osoittava yksikkönormaali (rakennus vastapäivään: sisätila vasemmalla). */
export function wallOutward(w: Wall): P2 {
  const d = wallDir(w);
  return { x: d.y, y: -d.x };
}

/** Projisoi 3D-pisteen seinän julkisivutasoon: [akselin suuntainen etäisyys seinän alusta, z]. */
export function projectToWall(w: Wall, p: P3): [number, number] {
  const d = wallDir(w);
  return [(p.x - w.start.x) * d.x + (p.y - w.start.y) * d.y, p.z];
}

export interface ElevRoofPlane { id: string; pts: [number, number][]; depth: number }

/** Katon lappeet seinän julkisivutasossa, kaukaisin ensin (maalarin algoritmi). depth = keskipisteen etäisyys ulospäin normaalia pitkin. */
export function roofElevationPlanes(roof: { planes: { id: string; polygon: P3[] }[] } | null | undefined, w: Wall): ElevRoofPlane[] {
  if (!roof) return [];
  const n = wallOutward(w);
  return roof.planes
    .map((pl) => {
      const depth = pl.polygon.reduce((s, p) => s + (p.x - w.start.x) * n.x + (p.y - w.start.y) * n.y, 0) / Math.max(1, pl.polygon.length);
      return { id: pl.id, pts: pl.polygon.map((p) => projectToWall(w, p)), depth };
    })
    .sort((a, b) => a.depth - b.depth);
}

/** Leikkaa 3D-monikulmion pystytasolla (axis "x": taso y = c, vaaka-akseli x; axis "y": taso x = c, vaaka-akseli y).
 *  Palauttaa janat [[a, z],[a, z]] (parillis-pariutus). */
export function planeCutSegments(poly: P3[], axis: "x" | "y", c: number): [[number, number], [number, number]][] {
  const along = (p: P3) => (axis === "x" ? p.x : p.y);
  const perp = (p: P3) => (axis === "x" ? p.y : p.x);
  const pts: [number, number][] = [];
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    const da = perp(a) - c, db = perp(b) - c;
    if ((da < 0 && db > 0) || (da > 0 && db < 0)) {
      const t = da / (da - db);
      pts.push([along(a) + (along(b) - along(a)) * t, a.z + (b.z - a.z) * t]);
    } else if (da === 0 && db !== 0) pts.push([along(a), a.z]);
    else if (da === 0 && db === 0) { pts.push([along(a), a.z]); pts.push([along(b), b.z]); }
  }
  pts.sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const uniq = pts.filter((p, i) => i === 0 || Math.abs(p[0] - pts[i - 1][0]) > 0.5 || Math.abs(p[1] - pts[i - 1][1]) > 0.5);
  const segs: [[number, number], [number, number]][] = [];
  for (let i = 0; i + 1 < uniq.length; i += 2) segs.push([uniq[i], uniq[i + 1]]);
  return segs;
}

/** Valitsee piirustuksen mittakaavan (1:N) niin, että pituus mahtuu `paperMm` mm leveään tilaan. */
export function pickScale(extentMm: number, paperMm = 380): number {
  for (const s of [10, 20, 25, 50, 75, 100, 150, 200, 250, 500, 1000]) if (extentMm / s <= paperMm) return s;
  return 1000;
}

export function polygonCentroid(poly: P2[]): P2 {
  const pts = poly.map((p) => [p.x, p.y] as [number, number]);
  const a = signedArea(pts);
  if (Math.abs(a) < 1e-6) return { x: pts.reduce((s, p) => s + p[0], 0) / (pts.length || 1), y: pts.reduce((s, p) => s + p[1], 0) / (pts.length || 1) };
  let cx = 0, cy = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[(i + 1) % pts.length];
    const f = x1 * y2 - x2 * y1;
    cx += (x1 + x2) * f; cy += (y1 + y2) * f;
  }
  return { x: cx / (6 * a), y: cy / (6 * a) };
}

/** Kiinnittää pisteen lähimpiin seinien keskilinjoihin (x- ja y-koordinaatit erikseen) `tol` mm sisällä, muuten pyöristää `grid` mm:iin. */
export function snapPoint(spec: BuildingSpec, p: P2, tol = 150, grid = 10): P2 {
  const xs = new Set<number>(), ys = new Set<number>();
  for (const w of allWalls(spec)) { xs.add(w.start.x); xs.add(w.end.x); ys.add(w.start.y); ys.add(w.end.y); }
  const near = (v: number, cands: Set<number>) => {
    let best: number | null = null;
    for (const c of cands) if (Math.abs(c - v) <= tol && (best === null || Math.abs(c - v) < Math.abs(best - v))) best = c;
    return best ?? Math.round(v / grid) * grid;
  };
  return { x: near(p.x, xs), y: near(p.y, ys) };
}

/** Pakottaa janan akselinsuuntaiseksi: toinen piste projisoidaan hallitsevalle akselille. */
export function constrainAxis(a: P2, b: P2): P2 {
  return Math.abs(b.x - a.x) >= Math.abs(b.y - a.y) ? { x: b.x, y: a.y } : { x: a.x, y: b.y };
}

/** Rakennuksen ulkoseinien rajaama laatikko (keskilinjat). */
export function exteriorBounds(spec: BuildingSpec): { minX: number; maxX: number; minY: number; maxY: number } {
  const pts = allWalls(spec).flatMap((w) => [w.start, w.end]);
  if (!pts.length) return { minX: 0, maxX: 1000, minY: 0, maxY: 1000 };
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
}

/** Pohjamuodon kuvaus suomeksi. */
export function footprintLabel(spec: BuildingSpec): string {
  const f = spec.footprint;
  if (!f || f.shape === "rectangle") return "Suorakaide";
  return `${f.shape}-muoto`;
}

export const ROOF_TYPE_FI: Record<string, string> = { gable: "Harjakatto", shed: "Pulpettikatto", flat: "Tasakatto" };
export const ROOF_LINE_FI: Record<string, string> = { ridge: "Harja", valley: "Laakso", eave: "Räystäs", verge: "Päätyräystäs" };

export function roofLineTotals(lines: { kind: string; length_mm: number }[]): Record<string, number> {
  const t: Record<string, number> = {};
  for (const l of lines) t[l.kind] = (t[l.kind] ?? 0) + l.length_mm;
  return t;
}

/** Terassin monikulmio mm; speksissä terassi on aina monikulmio. */
export function terracePolygon(t: { polygon: P2[] }): [number, number][] {
  return t.polygon.map((p) => [p.x, p.y] as [number, number]);
}

/** Terassin suorakaiteen rajat ({x_mm, y_mm, width_mm, depth_mm}) update_terrace-kutsua varten. */
export function terraceRect(t: { polygon: P2[] }): { x_mm: number; y_mm: number; width_mm: number; depth_mm: number } {
  const xs = t.polygon.map((p) => p.x), ys = t.polygon.map((p) => p.y);
  return { x_mm: Math.min(...xs), y_mm: Math.min(...ys), width_mm: Math.max(...xs) - Math.min(...xs), depth_mm: Math.max(...ys) - Math.min(...ys) };
}

/** Onko terassi suorakaide (nelikulmio, akselinsuuntainen). Muille muodoille muokataan vain korkoa. */
export function isRectPolygon(poly: P2[]): boolean {
  if (poly.length !== 4) return false;
  const r = terraceRect({ polygon: poly });
  const area = Math.abs(signedArea(poly.map((p) => [p.x, p.y] as [number, number])));
  return Math.abs(area - r.width_mm * r.depth_mm) < 1;
}

export function fmtM2(v: number | null | undefined): string {
  return v == null ? "–" : `${v.toLocaleString("fi-FI", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} m²`;
}

/** Pohjakuvan rajat: seinät, terassit ja katon ääriviivat (räystäät). */
export function planViewBounds(spec: BuildingSpec, model: GeneratedModel | null, pad = 900): { x: number; y: number; w: number; h: number } {
  const pts: P2[] = allWalls(spec).flatMap((w) => [w.start, w.end]);
  for (const t of spec.terraces) pts.push(...t.polygon);
  for (const l of model?.roof?.lines ?? []) pts.push(l.start, l.end);
  if (!pts.length) return { x: 0, y: 0, w: 1000, h: 1000 };
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const x = Math.min(...xs) - pad, y = Math.min(...ys) - pad;
  return { x, y, w: Math.max(...xs) + pad - x, h: Math.max(...ys) + pad - y };
}

/** Katonlinjat, jotka ovat vaakaleikkaustason (z) yläpuolella (katkoviivalla ääriviivana). Räystäs-/päätylinjat alkavat leikkaustason yläpuolelta. */
export function planCutRoofLines<T extends { kind: string; start: P3; end: P3 }>(lines: T[], z: number): T[] {
  return lines.filter((l) => (l.kind === "eave" || l.kind === "verge") && Math.max(l.start.z, l.end.z) >= z);
}

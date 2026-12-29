/**
 * Maisemanäkymä (docs/SCENE.md): rakennuksen sijoitus valmiiseen maisemaan tai käyttäjän omaan valokuvaan.
 * Puhtaat, deterministiset funktiot (ei three.js:ää). Yksikkö metri; maailma: x oikea, y ylös, z kohti katsojaa.
 * Näkymä on pelkkä havainnekuva: rakennuksen geometria tulee aina mallista eikä sijoitus muuta suunnitelmaa.
 */
export const LANDSCAPES = ["lake", "sea", "river", "field", "forest", "fell", "autumn", "winter", "frozen"] as const;
export type LandscapeKind = (typeof LANDSCAPES)[number];
export type SceneKind = LandscapeKind | "photo";
export const SCENE_KINDS: readonly SceneKind[] = [...LANDSCAPES, "photo"];

/** Rakennuksen keskipiste (m), kierto (astetta) ja auringon suunta (0 = katsojan takaa, 90 = oikealta). */
export interface Placement { x: number; z: number; rot: number; sun: number }
/** Kuvan kamera: horisontin korkeus kuvassa (0 = yläreuna, 1 = alareuna), kuvauskorkeus (m), kinovastaava polttoväli (mm), kirkkaus ja varjon voimakkuus. */
export interface PhotoCam { horizon: number; height: number; focal: number; brightness: number; shadow: number }
export const LIGHTS = ["day", "evening", "overcast"] as const;
export type LightKind = (typeof LIGHTS)[number];
export interface SceneState { kind: SceneKind; light: LightKind; place: Partial<Record<SceneKind, Placement>>; cam: PhotoCam; human: boolean }

export const DEFAULT_CAM: PhotoCam = { horizon: 0.45, height: 1.6, focal: 26, brightness: 1, shadow: 0.45 };
export const DEFAULT_SCENE: SceneState = { kind: "lake", light: "day", place: {}, cam: DEFAULT_CAM, human: false };
export const CAM_LIMITS: Record<keyof PhotoCam, [number, number]> = { horizon: [0.02, 0.98], height: [0.5, 60], focal: [13, 120], brightness: [0.3, 1.8], shadow: [0, 0.9] };

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;
export const wrapDeg = (d: number) => ((d % 360) + 360) % 360;

/** Sijoittelun rajat: valmiissa maisemassa pihapiiri (järvellä ei veteen), kuvassa kameran edessä. r = rakennuksen säde (m). */
export function placementLimits(kind: SceneKind, r: number): { x: [number, number]; z: [number, number] } {
  if (kind === "photo") return { x: [-80, 80], z: [-200, -(r + 1)] };
  return { x: [-20, 20], z: LAND[kind].water ? [-4, 20] : [-20, 20] };
}
export function clampPlacement(kind: SceneKind, p: Placement, r: number): Placement {
  const l = placementLimits(kind, r);
  return { x: clamp(p.x, ...l.x), z: clamp(p.z, ...l.z), rot: wrapDeg(p.rot), sun: wrapDeg(p.sun) };
}
export function placementOf(s: SceneState, kind: SceneKind, r: number): Placement {
  const def: Placement = kind === "photo" ? { x: 0, z: -(r * 2.6 + 5), rot: 30, sun: 40 } : { x: 0, z: 0, rot: 0, sun: 55 };
  return clampPlacement(kind, s.place[kind] ?? def, r);
}

const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
/** Tallennetun tilan tarkistus: tuntemattomat ja virheelliset arvot korvataan oletuksilla. */
export function normalizeScene(raw: unknown): SceneState {
  const o = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const kind = SCENE_KINDS.find((k) => k === o.kind) ?? DEFAULT_SCENE.kind;
  const place: SceneState["place"] = {};
  const rp = (o.place && typeof o.place === "object" ? o.place : {}) as Record<string, unknown>;
  for (const k of SCENE_KINDS) {
    const p = rp[k] as Partial<Placement> | undefined;
    if (p && num(p.x) && num(p.z) && num(p.rot) && num(p.sun)) place[k] = { x: p.x, z: p.z, rot: p.rot, sun: p.sun };
  }
  const rc = (o.cam && typeof o.cam === "object" ? o.cam : {}) as Record<string, unknown>;
  const cam = { ...DEFAULT_CAM };
  for (const k of Object.keys(cam) as (keyof PhotoCam)[]) { const v = rc[k]; if (num(v)) cam[k] = clamp(v, ...CAM_LIMITS[k]); }
  const light = LIGHTS.find((k) => k === o.light) ?? DEFAULT_SCENE.light;
  return { kind, light, place, cam, human: o.human === true };
}

// ---- valokuvan kamera
/** Pystysuuntainen kuvakulma (astetta) kinovastaavasta polttovälistä: 36 mm on kuvan pitkä sivu. */
export function verticalFov(focal: number, aspect: number): number {
  const tanLong = 18 / focal;
  return deg(2 * Math.atan(aspect >= 1 ? tanLong / aspect : tanLong));
}
/** Kameran kallistus (rad, ylös positiivinen), jolla horisontti osuu kuvan korkeudelle `horizon` (0 = yläreuna). */
export function cameraPitch(horizon: number, vfov: number): number {
  return -Math.atan((1 - 2 * horizon) * Math.tan(rad(vfov) / 2));
}
/** Kuvan pienennys: pitkä sivu enintään max pikseliä, kuvasuhde säilyy. */
export function fitSize(w: number, h: number, max: number): { w: number; h: number } {
  const k = Math.min(1, max / Math.max(w, h, 1));
  return { w: Math.max(1, Math.round(w * k)), h: Math.max(1, Math.round(h * k)) };
}
/** Säteen ja vaakatason y = planeY leikkaus; null jos säde ei osu tasoon kameran edessä (osoitin horisontin yläpuolella). */
export function hitGround(o: { x: number; y: number; z: number }, d: { x: number; y: number; z: number }, planeY: number): { x: number; z: number } | null {
  if (Math.abs(d.y) < 1e-5) return null;
  const k = (planeY - o.y) / d.y;
  return k > 0 && k < 1000 ? { x: o.x + d.x * k, z: o.z + d.z * k } : null;
}
export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const PHOTO_MAX_BYTES = 40 * 1024 * 1024;
export const PHOTO_MAX_SIDE = 2400;
export type PhotoError = "type" | "size" | "decode";
export function checkPhoto(f: { type: string; size: number }): PhotoError | null {
  if (!PHOTO_TYPES.includes(f.type)) return "type";
  return f.size > PHOTO_MAX_BYTES ? "size" : null;
}

// ---- rakennuksen ala
export interface Footprint { cx: number; cy: number; r: number; w: number; d: number }
/** Seinien ulkorajojen keskipiste ja säde (m, sisältää terassit ja räystäsvaran); koordinaatit mallin mm. */
export function buildingFootprint(walls: { x: number; y: number }[], extra: { x: number; y: number }[]): Footprint {
  if (!walls.length) return { cx: 0, cy: 0, r: 3, w: 0, d: 0 };
  const xs = walls.map((p) => p.x / 1000), ys = walls.map((p) => p.y / 1000);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const r = Math.max(...[...walls, ...extra].map((p) => Math.hypot(p.x / 1000 - cx, p.y / 1000 - cy))) + 0.6;
  return { cx, cy, r, w: x1 - x0, d: y1 - y0 };
}

// ---- deterministinen maasto
function hash(ix: number, iz: number): number {
  let h = Math.imul(ix, 374761393) + Math.imul(iz, 668265263);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
/** Arvokohina 0…1, jatkuva. */
export function noise2(x: number, z: number): number {
  const ix = Math.floor(x), iz = Math.floor(z), fx = x - ix, fz = z - iz;
  const ux = fx * fx * (3 - 2 * fx), uz = fz * fz * (3 - 2 * fz);
  const a = hash(ix, iz), b = hash(ix + 1, iz), c = hash(ix, iz + 1), d = hash(ix + 1, iz + 1);
  return a + (b - a) * ux + (c - a) * uz + (a - b - c + d) * ux * uz;
}
export const fbm = (x: number, z: number) => noise2(x, z) * 0.55 + noise2(x * 2.1 + 7, z * 2.1 - 3) * 0.3 + noise2(x * 4.3 - 11, z * 4.3 + 5) * 0.15;
export function smoothstep(a: number, b: number, v: number): number {
  const k = clamp((v - a) / (b - a), 0, 1);
  return k * k * (3 - 2 * k);
}
export function rng(seed: number): () => number {
  let s = seed >>> 0;
  return () => { s = (s + 0x6d2b79f5) >>> 0; let q = Math.imul(s ^ (s >>> 15), 1 | s); q = (q + Math.imul(q ^ (q >>> 7), 61 | q)) ^ q; return ((q ^ (q >>> 14)) >>> 0) / 4294967296; };
}

export type Water = "lake" | "sea" | "river" | "ice";
interface Land {
  water: Water | null; snow: boolean;
  /** Puut: lähellä, kaukana, lajijakauma (kuusi, kuusi + mänty; loput koivuja), koko ja puurajan korkeus. */
  near: number; far: number; mix: [number, number]; size: [number, number]; treeLine: number; rocks: number;
}
/** Maisemien ominaisuudet; korkeusmuodot ovat funktiossa rawHeight. */
export const LAND: Record<LandscapeKind, Land> = {
  lake: { water: "lake", snow: false, near: 70, far: 2600, mix: [0.4, 0.75], size: [0.75, 1.25], treeLine: 99, rocks: 110 },
  sea: { water: "sea", snow: false, near: 46, far: 900, mix: [0.12, 0.85], size: [0.55, 0.95], treeLine: 99, rocks: 200 },
  river: { water: "river", snow: false, near: 80, far: 2600, mix: [0.45, 0.65], size: [0.7, 1.2], treeLine: 99, rocks: 120 },
  field: { water: null, snow: false, near: 14, far: 2600, mix: [0.4, 0.6], size: [0.85, 1.3], treeLine: 99, rocks: 20 },
  forest: { water: null, snow: false, near: 260, far: 1900, mix: [0.55, 0.85], size: [0.8, 1.35], treeLine: 99, rocks: 60 },
  fell: { water: null, snow: false, near: 46, far: 90, mix: [0.1, 0.2], size: [0.22, 0.45], treeLine: 16, rocks: 260 },
  autumn: { water: null, snow: false, near: 90, far: 700, mix: [0.12, 0.3], size: [0.3, 0.7], treeLine: 20, rocks: 160 },
  winter: { water: null, snow: true, near: 90, far: 700, mix: [0.95, 1], size: [0.4, 0.95], treeLine: 30, rocks: 40 },
  frozen: { water: "ice", snow: true, near: 80, far: 2200, mix: [0.6, 0.9], size: [0.7, 1.15], treeLine: 99, rocks: 30 },
};
export const WATER_Y = -0.9;
/** Rantaviivan z kohdassa x; ranta jää aina rakennuksen säteen taakse. */
export const shoreZ = (x: number, r: number) => -(r + 11) - 5 * (noise2(x / 22 + 3, 1.5) - 0.5) - Math.abs(x) * 0.05;
const riverZ = (x: number, r: number) => -(r + 21) + 12 * (noise2(x / 45 + 8, 4.5) - 0.5);

function rawHeight(kind: LandscapeKind, x: number, z: number, r: number): number {
  const D = Math.hypot(x, z), small = (fbm(x / 14, z / 14) - 0.5) * 0.9;
  if (kind === "river") {
    const d = Math.abs(z - riverZ(x, r));
    return small + 0.1 - 2.6 * (1 - smoothstep(6, 13, d)) + smoothstep(45, 230, D) * 20 * fbm(x / 75 + 5, z / 75);
  }
  if (kind === "lake" || kind === "frozen" || kind === "sea") {
    const s = shoreZ(x, r), sea = kind === "sea";
    const land = -2.6 + 2.7 * smoothstep(s - (sea ? 4 : 7), s + 7, z) + small * (sea ? 1.1 : 0.5) * smoothstep(s, s + 10, z)
      + smoothstep(35, 160, z) * 9 * fbm(x / 60, z / 60);
    const far = sea ? smoothstep(-70, -110, z) * 34 * Math.max(0, fbm(x / 55 + 9, z / 42) - 0.52)
      : smoothstep(-165, -330, z) * (12 + 42 * fbm(x / 120 + 9, z / 170)) + smoothstep(130, 260, Math.abs(x)) * smoothstep(-20, -120, z) * 10;
    return land + far;
  }
  if (kind === "field") return small * 0.35 + smoothstep(90, 260, D) * 14 * fbm(x / 80 + 2, z / 80);
  if (kind === "forest") return small * 1.4 + smoothstep(40, 220, D) * 16 * fbm(x / 70 + 2, z / 70);
  const peaks = fbm(x / 130 + { fell: 17, autumn: 63, winter: 41 }[kind], z / 130 + 8);
  return small * 1.5 + smoothstep(55, 330, D) * (8 + 125 * Math.max(0, peaks - 0.22));
}
/** Maanpinnan korkeus. Rakennuksen kohdalla maa tasataan ja liitetään pehmeästi ympäristöön. */
export function groundHeight(kind: LandscapeKind, x: number, z: number, at: { x: number; z: number }, r: number): number {
  const h = rawHeight(kind, x, z, r);
  const w = 1 - smoothstep(r + 0.5, r + 9, Math.hypot(x - at.x, z - at.z));
  return w <= 0 ? h : h + (padHeight(kind, at, r) - h) * w;
}
export function padHeight(kind: LandscapeKind, at: { x: number; z: number }, r: number): number {
  const h = rawHeight(kind, at.x, at.z, r);
  return LAND[kind].water ? Math.max(h, WATER_Y + 0.6) : h;
}

export type TreeType = "spruce" | "pine" | "birch";
export interface Tree { x: number; z: number; y: number; s: number; rot: number; type: TreeType }
/** Puut: pihapiiri rakennuksen ympärillä ja katselusuunta (+z) jätetään avoimeksi, eikä puita kasva vedessä. */
export function scatterTrees(kind: LandscapeKind, at: { x: number; z: number }, r: number): Tree[] {
  const rnd = rng(LANDSCAPES.indexOf(kind) * 977 + 5), f = LAND[kind], out: Tree[] = [];
  for (let i = 0; i < f.near + f.far; i++) {
    // jokaisella puulla kiinteä määrä satunnaislukuja: rakennuksen siirto ei järjestä muita puita uudelleen
    const near = i < f.near, a = rnd() * Math.PI * 2, u = rnd(), type = rnd(), sz = rnd(), rot = rnd() * 6.283;
    const R = near ? r + 7 + u * 45 : (kind === "field" ? 95 : 60) + Math.sqrt(u) * 215;
    const x = Math.cos(a) * R, z = Math.sin(a) * R - (f.water && f.water !== "river" && !near ? 40 : 0);
    if (Math.hypot(x - at.x, z - at.z) < r + 4) continue;
    if (z > -2 && R < r + 42 && Math.abs(Math.atan2(x, z)) < 1.25) continue; // katselijan puoli auki
    if (f.water && near && Math.abs(x) < r + 3 && z < 0) continue; // näkymä veteen auki
    const y = groundHeight(kind, x, z, at, r);
    if ((f.water && y < WATER_Y + 0.35) || y > f.treeLine) continue;
    out.push({ x, z, y, s: f.size[0] + sz * (f.size[1] - f.size[0]), rot, type: type < f.mix[0] ? "spruce" : type < f.mix[1] ? "pine" : "birch" });
  }
  return out;
}
export interface Spot { x: number; z: number; y: number; s: number; rot: number }
export function scatterRocks(kind: LandscapeKind, at: { x: number; z: number }, r: number): Spot[] {
  const rnd = rng(LANDSCAPES.indexOf(kind) * 131 + 77), out: Spot[] = [], big = kind === "fell" || kind === "autumn" || kind === "sea";
  for (let i = 0; i < LAND[kind].rocks; i++) {
    const a = rnd() * 6.283, u = rnd(), v = rnd(), rot = rnd() * 6.283;
    let x = Math.cos(a) * (r + 2 + u * 70), z = Math.sin(a) * (r + 2 + u * 70);
    if (LAND[kind].water && i % 3 > 0) { x = (u - 0.5) * 120; z = (kind === "river" ? riverZ(x, r) + 8 : shoreZ(x, r)) + (v - 0.6) * 5; } // rantakivet
    if (Math.hypot(x - at.x, z - at.z) < r + 1.5) continue;
    out.push({ x, z, y: groundHeight(kind, x, z, at, r), s: 0.12 + v * v * (big ? 1 : 0.6), rot });
  }
  return out;
}
/** Heinätupsut ja varvut: tiheimmin pihan reunalla, jolloin rakennus liittyy maastoon; ei rakennuksen kohdalla eikä vedessä. */
export function scatterTufts(kind: LandscapeKind, at: { x: number; z: number }, r: number, keepOut: (x: number, z: number) => boolean): Spot[] {
  const rnd = rng(LANDSCAPES.indexOf(kind) * 53 + 19), out: Spot[] = [];
  for (let i = 0; i < (LAND[kind].snow ? 500 : 9000); i++) {
    const a = rnd() * 6.283, u = rnd(), s = rnd(), rot = rnd() * 3.14, R = 1.5 + (r + 30) * Math.pow(u, 0.75);
    const x = at.x + Math.cos(a) * R, z = at.z + Math.sin(a) * R;
    if (keepOut(x, z)) continue;
    const y = groundHeight(kind, x, z, at, r);
    if (LAND[kind].water && y < WATER_Y + 0.12) continue;
    out.push({ x, z, y, s: 0.5 + s * 0.8, rot });
  }
  return out;
}

/** Suositus rakennuksen käytön mukaan: sauna rantaan, iso rakennus peltoaukealle, muuten metsäpihaan. */
export function suggestLandscape(b: { sauna: boolean; areaM2: number }): LandscapeKind {
  return b.sauna ? "lake" : b.areaM2 >= 80 ? "field" : "forest";
}

/** Valokuvan sävy rakennuksen valaistukseen: keskimääräinen kirkkaus (1 = tavallinen päiväkuva) ja väri (0…1, lievennetty). */
export function photoTone(px: ArrayLike<number>): { level: number; tint: [number, number, number] } {
  let r = 0, g = 0, b = 0;
  const n = Math.floor(px.length / 4);
  for (let i = 0; i < n; i++) { r += px[i * 4]; g += px[i * 4 + 1]; b += px[i * 4 + 2]; }
  if (!n || r + g + b === 0) return { level: 1, tint: [1, 1, 1] };
  const m = (r + g + b) / 3, k = 0.4, mx = Math.max(r, g, b);
  const soft = (c: number) => 1 - k + (k * c) / mx;
  return { level: clamp(m / n / 125, 0.45, 1.25), tint: [soft(r), soft(g), soft(b)] };
}

interface P3 { x: number; y: number; z: number }
/** Lappeen korkeus (mm) pohjan pisteessä, tai null, jos lappeita ei ole pisteen kohdalla. */
export function roofHeightAt(planes: { polygon: P3[] }[], x: number, y: number): number | null {
  let best: number | null = null;
  for (const { polygon: q } of planes) {
    let inside = false;
    for (let i = 0, j = q.length - 1; i < q.length; j = i++) if (q[i].y > y !== q[j].y > y && x < ((q[j].x - q[i].x) * (y - q[i].y)) / (q[j].y - q[i].y) + q[i].x) inside = !inside;
    if (!inside || q.length < 3) continue;
    const [a, b, c] = q, det = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if (Math.abs(det) < 1) continue;
    const u = ((x - a.x) * (c.y - a.y) - (c.x - a.x) * (y - a.y)) / det, v = ((b.x - a.x) * (y - a.y) - (x - a.x) * (b.y - a.y)) / det;
    const z = a.z + u * (b.z - a.z) + v * (c.z - a.z);
    best = best === null ? z : Math.min(best, z);
  }
  return best;
}
/** Havainnekuva: nurkan yli menevä hirrenpää lyhennetään lappeen alle (enintään 500 mm), jottei se pistä katon läpi. Malli ei muutu. */
export function trimEnds(l: { origin: P3; direction: { x: number; y: number }; length_mm: number; height_mm: number }, planes: { polygon: P3[] }[]): [number, number] {
  const top = l.origin.z + l.height_mm;
  const trim = (from: number, dir: 1 | -1) => {
    for (let d = 0; d <= 500; d += 20) { const s = from + dir * d, z = roofHeightAt(planes, l.origin.x + l.direction.x * s, l.origin.y + l.direction.y * s); if (z === null || z + 20 >= top) return d; }
    return 0;
  };
  return [trim(0, 1), trim(l.length_mm, -1)];
}

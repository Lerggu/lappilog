/**
 * Tontti ja sijoittelu (schema 1.5, docs/GEOMETRY_ENGINE.md "Tontti"): puhtaat apufunktiot käyttöliittymälle.
 *
 * Koordinaatistot: rakennuksen paikallinen (seinät) → tontti: p_tontti = R(rotation_deg) · p + (x_mm, y_mm), kierto
 * vastapäivään. Site.north_deg = todellisen pohjoisen suunta myötäpäivään tontin +y-akselista.
 * Tarkistukset tekee moottori (model.site, SITE_*-issuet); tämä tiedosto vain piirtää ja muodostaa työkalukutsut.
 */
import type { BuildingSpec, GeneratedModel } from "@/types";
import type { ToolCall } from "./tools";

export interface P { x: number; y: number }
export interface Placement { x_mm: number; y_mm: number; rotation_deg: number }

const EXACT: Record<number, [number, number]> = { 0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1] };

export function cosSin(deg: number): [number, number] {
  const d = ((deg % 360) + 360) % 360;
  if (EXACT[d]) return EXACT[d];
  const r = (d * Math.PI) / 180;
  return [Math.cos(r), Math.sin(r)];
}

export function toSite(p: P, pl: Placement): P {
  const [c, s] = cosSin(pl.rotation_deg);
  return { x: c * p.x - s * p.y + pl.x_mm, y: s * p.x + c * p.y + pl.y_mm };
}

export function toLocal(p: P, pl: Placement): P {
  const [c, s] = cosSin(pl.rotation_deg);
  const dx = p.x - pl.x_mm, dy = p.y - pl.y_mm;
  return { x: c * dx + s * dy, y: -s * dx + c * dy };
}

export const normDeg = (d: number) => { const r = Math.round((((d % 360) + 360) % 360) * 1000) / 1000; return r >= 360 ? 0 : r; };

export function centroid(poly: P[]): P {
  let a = 0, cx = 0, cy = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    const k = p.x * q.y - q.x * p.y;
    a += k; cx += (p.x + q.x) * k; cy += (p.y + q.y) * k;
  }
  if (Math.abs(a) < 1e-9) return { x: poly.reduce((s, p) => s + p.x, 0) / (poly.length || 1), y: poly.reduce((s, p) => s + p.y, 0) / (poly.length || 1) };
  return { x: cx / (3 * a), y: cy / (3 * a) };
}

/** Uusi sijainti, kun rakennusta kierretään oman (paikallisen) keskipisteensä ympäri: keskipiste pysyy tontilla paikallaan. */
export function rotateAboutCenter(pl: Placement, localOutline: P[], newRotation: number): Placement {
  const c = centroid(localOutline);
  const s = toSite(c, pl);
  const r = normDeg(newRotation);
  const [cs, sn] = cosSin(r);
  return { x_mm: Math.round(s.x - (cs * c.x - sn * c.y)), y_mm: Math.round(s.y - (sn * c.x + cs * c.y)), rotation_deg: r };
}

/** Tontin suuntavektorin ilmansuunta (atsimuutti pohjoisesta myötäpäivään). */
export function compassAzimuth(dx: number, dy: number, northDeg: number): number {
  return normDeg((Math.atan2(dx, dy) * 180) / Math.PI - northDeg);
}

/** Atsimuutin yksikkövektori tontin koordinaatistossa. */
export function compassVector(azimuthDeg: number, northDeg: number): P {
  const [c, s] = cosSin(azimuthDeg + northDeg);
  return { x: s, y: c };
}

/** Päärakennuksen ääriviiva paikallisesti: moottorin tuloksesta (tontin koordinaatit) takaisin paikalliseksi. */
export function mainLocalOutline(spec: BuildingSpec, model: GeneratedModel | null): P[] {
  const b = model?.site?.buildings.find((x) => x.is_main);
  const pl = spec.site?.placement;
  if (!b || !pl) return [];
  return b.polygon.map((p) => toLocal(p, pl));
}

export function siteBounds(spec: BuildingSpec, model: GeneratedModel | null, pad = 3000): { x: number; y: number; w: number; h: number } {
  const pts: P[] = [...(spec.site?.boundary ?? []), ...(spec.site?.building_areas ?? []).flatMap((a) => a.polygon),
    ...(model?.site?.buildings ?? []).flatMap((b) => b.polygon)];
  if (!pts.length) return { x: -pad, y: -pad, w: 20000 + 2 * pad, h: 20000 + 2 * pad };
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const x0 = Math.min(...xs) - pad, x1 = Math.max(...xs) + pad, y0 = Math.min(...ys) - pad, y1 = Math.max(...ys) + pad;
  return { x: x0, y: y0, w: Math.max(x1 - x0, 4000), h: Math.max(y1 - y0, 4000) };
}

/** Mittakaavajanan pituus (m): 1, 2, 5, 10 … ≈ viidesosa näkymän leveydestä. */
export function scaleBarMeters(spanMm: number): number {
  const target = spanMm / 5000;
  for (const v of [1, 2, 5, 10, 20, 50, 100, 200, 500]) if (v >= target) return v;
  return 1000;
}

/** Tekstimuotoinen pisteluettelo "x;y" riveittäin (mm) → pisteet. Virheellinen rivi → null. */
export function parsePoints(text: string): P[] | null {
  const out: P[] = [];
  for (const raw of text.split(/\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = line.split(/[;\t ]+/).filter(Boolean).map((v) => Number(v.replace(",", ".")));
    if (m.length !== 2 || m.some((v) => !Number.isFinite(v))) return null;
    out.push({ x: Math.round(m[0]), y: Math.round(m[1]) });
  }
  return out;
}
export const formatPoints = (pts: P[]) => pts.map((p) => `${Math.round(p.x)};${Math.round(p.y)}`).join("\n");

// ------------------------------------------------------------------ työkalukutsut (docs/API.md "Tontti")

export const setSiteBoundary = (points: P[], source?: string | null): ToolCall =>
  ({ tool: "set_site_boundary", args: source ? { points, source } : { points } });
export const setNorth = (north_deg: number, lat?: number | null, lon?: number | null): ToolCall =>
  ({ tool: "set_north", args: { north_deg: normDeg(north_deg), ...(lat !== undefined ? { latitude_deg: lat } : {}), ...(lon !== undefined ? { longitude_deg: lon } : {}) } });
export const setBuildingArea = (areas: { id?: string; polygon: P[]; label?: string | null }[]): ToolCall =>
  ({ tool: "set_building_area", args: { areas } });
export const setSiteRules = (rules: Record<string, number | string | null>): ToolCall => ({ tool: "set_site_rules", args: rules });
export const placeBuilding = (building_id: string, p: Partial<Placement>): ToolCall =>
  ({ tool: "place_building", args: { building_id, ...p } });
export const addSiteBuilding = (a: { name: string; kind: string; width_mm: number; depth_mm: number; x_mm: number; y_mm: number; height_mm?: number | null; floors?: number }): ToolCall =>
  ({ tool: "add_site_building", args: Object.fromEntries(Object.entries(a).filter(([, v]) => v != null)) });
export const removeSiteBuilding = (building_id: string): ToolCall => ({ tool: "remove_site_building", args: { building_id } });

// ------------------------------------------------------------------ aurinko (valinnainen, luonnos)

/**
 * Auringon atsimuutti ja korkeuskulma (astetta). Deterministinen laskenta:
 * - deklinaatio ja ajantasaus: NOAA Global Monitoring Laboratory, "General Solar Position Calculations" (Fourier-sarjat),
 * - atsimuutti: Jean Meeus, Astronomical Algorithms (2. p.), luku 13 (tan A = sin H / (cos H sin φ − tan δ cos φ)).
 * Tarkkuus luonnostasoa (noin ±0,5°); ei ilmakehän taittumista. `utc` = UTC-hetki.
 */
export function sunPosition(latDeg: number, lonDeg: number, utc: Date): { azimuth_deg: number; elevation_deg: number } {
  const rad = Math.PI / 180;
  const y = utc.getUTCFullYear();
  const start = Date.UTC(y, 0, 1);
  const doy = Math.floor((utc.getTime() - start) / 86400000) + 1;
  const daysInYear = (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0 ? 366 : 365;
  const hour = utc.getUTCHours() + utc.getUTCMinutes() / 60 + utc.getUTCSeconds() / 3600;
  const g = ((2 * Math.PI) / daysInYear) * (doy - 1 + (hour - 12) / 24);
  const eqtime = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g));
  const decl = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g)
    - 0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g);
  const tst = hour * 60 + eqtime + 4 * lonDeg;          // todellinen aurinkoaika minuutteina
  const ha = (tst / 4 - 180) * rad;                     // tuntikulma
  const lat = latDeg * rad;
  const cosZ = Math.sin(lat) * Math.sin(decl) + Math.cos(lat) * Math.cos(decl) * Math.cos(ha);
  const zen = Math.acos(Math.max(-1, Math.min(1, cosZ)));
  const az = Math.atan2(Math.sin(ha), Math.cos(ha) * Math.sin(lat) - Math.tan(decl) * Math.cos(lat)) / rad + 180;
  return { azimuth_deg: Math.round(normDeg(az) * 10) / 10, elevation_deg: Math.round((90 - zen / rad) * 10) / 10 };
}

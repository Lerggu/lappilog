/**
 * Kantavien rakenteiden (schema 1.4) muunnokset 3D-piirtoon ja yhteenvedot (docs/GEOMETRY_ENGINE.md "Kantavat rakenteet").
 * Koordinaatit: mallin (x, y, z) mm -> three.js (x, z, -y) m. EI rakennelaskentaa: kaikki osat ovat luonnosgeometriaa (status simulated).
 */
import * as THREE from "three";
import fallback from "@/fixtures/structural_sections.json";
import type { Library, Point3, StructuralMember, StructuralSection, StructureResult } from "@/types";

const S = 0.001;
type V3 = [number, number, number];

/** Laatikko three.js-koordinaatistossa: size = [pituus akselin suunnassa, korkeus up-suunnassa, leveys]. */
export interface BoxSpec { position: V3; quaternion: [number, number, number, number]; size: V3 }

const vec = (p: Point3) => new THREE.Vector3(p.x, p.y, p.z);
const toThree = (v: THREE.Vector3) => new THREE.Vector3(v.x, v.z, -v.y);

/**
 * Laatikko akselilta start->end: korkeus `up`-suuntaan (orthogonalisoituna akseliin), leveys normalize(cross(akseli, up)) -suuntaan
 * (piirto-ohje). upShift (mm) siirtää keskiötä up-suunnassa (ristikon paarteet: yläpinta viivalla -> -h/2, alapinta -> +h/2).
 */
export function boxFromAxis(start: Point3, end: Point3, up: Point3, widthMm: number, heightMm: number, upShiftMm = 0): BoxSpec {
  const a = vec(end).sub(vec(start));
  const len = a.length();
  const ax = len > 0 ? a.clone().divideScalar(len) : new THREE.Vector3(1, 0, 0);
  let u = vec(up);
  u = u.sub(ax.clone().multiplyScalar(u.dot(ax)));
  if (u.lengthSq() < 1e-9) u = Math.abs(ax.z) < 0.9 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0).sub(ax.clone().multiplyScalar(ax.y));
  u.normalize();
  const w = new THREE.Vector3().crossVectors(ax, u).normalize();
  const mid = vec(start).add(vec(end)).multiplyScalar(0.5).add(u.clone().multiplyScalar(upShiftMm));
  const m = new THREE.Matrix4().makeBasis(toThree(ax), toThree(u), toThree(w));
  const q = new THREE.Quaternion().setFromRotationMatrix(m);
  const p = toThree(mid).multiplyScalar(S);
  return { position: [p.x, p.y, p.z], quaternion: [q.x, q.y, q.z, q.w], size: [len * S, heightMm * S, widthMm * S] };
}

/** Piirtomitat: render_* (ristikoilla aina), muuten poikkileikkaus, muuten varamitta. */
export const renderDims = (m: StructuralMember): { w: number; h: number } => ({
  w: m.render_width_mm ?? m.width_mm ?? 100,
  h: m.render_height_mm ?? m.height_mm ?? 100,
});

/** Osan laatikot: laatikko-osa yksi, ristikko yläpaarteen jaksot + alapaarre (yläpinta viivalla, paksuus alas; alapaarre alapinta viivalla, paksuus ylös). */
export function memberBoxes(m: StructuralMember): BoxSpec[] {
  const { w, h } = renderDims(m);
  if (m.kind !== "truss") return [boxFromAxis(m.start, m.end, m.up, w, h)];
  const out: BoxSpec[] = [];
  const o = m.outline ?? [];
  if (o.length >= 2) {
    const first = o[0], last = o[o.length - 1];
    const hx = last.x - first.x, hy = last.y - first.y, hl = Math.hypot(hx, hy) || 1;
    const hd = { x: hx / hl, y: hy / hl };
    for (let i = 0; i < o.length - 1; i++) {
      const dx = (o[i + 1].x - o[i].x) * hd.x + (o[i + 1].y - o[i].y) * hd.y, dz = o[i + 1].z - o[i].z;
      const l = Math.hypot(dx, dz) || 1;
      let ux = -dz / l, uz = dx / l; // kierto 90° (h, z) -tasossa
      if (uz < 0) { ux = -ux; uz = -uz; }
      out.push(boxFromAxis(o[i], o[i + 1], { x: ux * hd.x, y: ux * hd.y, z: uz }, w, h, -h / 2));
    }
  }
  const b = m.bottom_chord ?? [];
  if (b.length >= 2) out.push(boxFromAxis(b[0], b[b.length - 1], { x: 0, y: 0, z: 1 }, w, h, h / 2));
  return out;
}

export type MemberGroup = "roof" | "user" | "loft" | "terrace_roof";
/** Näytettävät osat: käyttäjän pilarit/palkit, parven välipohja ja terassikatos aina; kattorakenne vain kun showRoofStructure. */
export function visibleMembers(structure: StructureResult | null | undefined, showRoofStructure: boolean): StructuralMember[] {
  return (structure?.members ?? []).filter((m) => m.source !== "roof" || showRoofStructure);
}

const PLAN_KINDS = new Set(["truss", "rafter", "joist", "purlin", "ridge_purlin", "ridge_beam"]);
/** Katkoviiva ylhäältä: kattorakenteen osan päätepisteet pohjassa (ristikolla alapaarre; valley/verge-parret jätetään pois). */
export function planLine(m: StructuralMember): { x1: number; y1: number; x2: number; y2: number } | null {
  if (m.source !== "roof" || !PLAN_KINDS.has(m.kind)) return null;
  const a = m.kind === "truss" && m.bottom_chord?.length >= 2 ? m.bottom_chord[0] : m.start;
  const b = m.kind === "truss" && m.bottom_chord?.length >= 2 ? m.bottom_chord[m.bottom_chord.length - 1] : m.end;
  return { x1: a.x, y1: a.y, x2: b.x, y2: b.y };
}

export const isUserMember = (m: StructuralMember) => m.source === "user" && (m.kind === "column" || m.kind === "beam");
export const sectionLabel = (sec: Pick<StructuralSection, "id" | "name"> | undefined, fallback: string) => sec?.name ?? sec?.id ?? fallback;

/** Kirjaston poikkileikkaukset tiettyyn käyttöön (uses). */
export const sectionsFor = (lib: Library | null | undefined, use: string): StructuralSection[] =>
  structuralSections(lib).filter((s) => s.uses.includes(use));

/**
 * Rakennekirjaston poikkileikkaukset. API:n GET /api/library/{valmistaja} ei vielä palauta `structural`-kenttää (sopimusaukko),
 * joten puuttuessa käytetään manufacturers/structural/structural.json -kopiota (src/fixtures/structural_sections.json).
 */
export const structuralSections = (lib: Library | null | undefined): StructuralSection[] =>
  lib?.structural?.sections ?? (fallback.sections as unknown as StructuralSection[]);
export const spacingChoices = (lib: Library | null | undefined): number[] => lib?.structural?.spacing_choices_mm ?? fallback.spacing_choices_mm;

/** Kattotyypille sallitut järjestelmät (orret eivät tasakatolle: moottori hylkää, API 422). */
export function allowedSystems(roofType: string | undefined): ("trusses" | "rafters" | "purlins" | "none")[] {
  return roofType === "flat" ? ["trusses", "rafters", "none"] : ["trusses", "rafters", "purlins", "none"];
}

/** Rakenneyhteenveto ryhmittäin (roof / columns_beams / loft / terrace_roof): kpl, jm ja m³ materiaalirivien summana. null-tilavuus ei lasketa nollaksi. */
export type MaterialGroupKey = "roof" | "columns_beams" | "loft" | "terrace_roof";
export function materialTotals(structure: StructureResult | null | undefined): Record<MaterialGroupKey, { count: number; jm: number; m3: number | null }> {
  const z = () => ({ count: 0, jm: 0, m3: null as number | null });
  const r: Record<MaterialGroupKey, { count: number; jm: number; m3: number | null }> = { roof: z(), columns_beams: z(), loft: z(), terrace_roof: z() };
  for (const m of structure?.materials ?? []) {
    const g = r[m.group];
    if (m.category === "sawn" || m.category === "glulam" || m.category === "truss") g.count += m.count ?? 0;
    if (m.unit === "jm" && (m.category === "sawn" || m.category === "glulam")) g.jm += m.quantity;
    if (m.volume_m3 != null) g.m3 = (g.m3 ?? 0) + m.volume_m3;
  }
  return r;
}

export const STRUCTURE_ISSUE_CODES = ["STRUCTURE_SIZING_REQUIRED", "SNOW_LOAD_UNKNOWN", "STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER"] as const;

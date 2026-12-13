/** Upotettava suunnittelija: lomakkeen validointi, mitat ja työkaluargumentit (puhdas, testattu). Ei hintoja. */
import { allWalls, profileWidth } from "./geometry";
import { createBuildingArgs } from "./tools";
import type { BuildingSpec, Library } from "@/types";

export const EMBED_LIMITS = { width: [3000, 20000], depth: [3000, 20000], wall: [2000, 4000], pitch: [0, 60] } as const;
export const EMBED_DEFAULTS = { width_mm: 6000, depth_mm: 8000, wall_height_mm: 2600, roof_pitch_deg: 30, profile: "vaara-stabil-202x260" } as const;

export interface EmbedDesign { width_mm: number; depth_mm: number; wall_height_mm: number; roof_pitch_deg: number; profile: string }
export interface EmbedLeadForm { name: string; email: string; consent: boolean }
export type EmbedErrorKey = "width" | "depth" | "wall" | "pitch" | "name" | "email" | "consent";

export const isEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(s.trim());
const inr = (v: number, [a, b]: readonly [number, number]) => Number.isFinite(v) && v >= a && v <= b;

export function validateDesign(d: Pick<EmbedDesign, "width_mm" | "depth_mm" | "wall_height_mm" | "roof_pitch_deg">): EmbedErrorKey[] {
  const e: EmbedErrorKey[] = [];
  if (!inr(d.width_mm, EMBED_LIMITS.width)) e.push("width");
  if (!inr(d.depth_mm, EMBED_LIMITS.depth)) e.push("depth");
  if (!inr(d.wall_height_mm, EMBED_LIMITS.wall)) e.push("wall");
  if (!inr(d.roof_pitch_deg, EMBED_LIMITS.pitch)) e.push("pitch");
  return e;
}
export function validateLead(f: EmbedLeadForm): EmbedErrorKey[] {
  const e: EmbedErrorKey[] = [];
  if (f.name.trim().length < 2) e.push("name");
  if (!isEmail(f.email)) e.push("email");
  if (!f.consent) e.push("consent");
  return e;
}
export const validateEmbed = (f: EmbedDesign & EmbedLeadForm): EmbedErrorKey[] => [...validateDesign(f), ...validateLead(f)];

/** create_building-argumentit upotuksen mitoista (suorakulmio, ristinurkka vain jos API:n oletus). */
export const embedBuildingArgs = (d: EmbedDesign): Record<string, unknown> =>
  createBuildingArgs({ shape: "rectangle", width_mm: d.width_mm, depth_mm: d.depth_mm, target_wall_height_mm: d.wall_height_mm, roof_pitch_deg: d.roof_pitch_deg, corner_type: "cross", wing_direction: "south", exterior_profile_id: d.profile });

/** Ulkomitat ja kattokaltevuus tallennetusta suunnitelmasta (sama laskenta kuin sivupaneelissa). */
export function designFromSpec(spec: BuildingSpec, library: Library | null): EmbedDesign | null {
  const ext = allWalls(spec).filter((w) => w.kind === "exterior");
  if (!ext.length) return null;
  const xs = ext.flatMap((w) => [w.start.x, w.end.x]), ys = ext.flatMap((w) => [w.start.y, w.end.y]);
  const thk = profileWidth(library, ext[0].profile_id);
  return {
    width_mm: Math.round(Math.max(...xs) - Math.min(...xs) + thk), depth_mm: Math.round(Math.max(...ys) - Math.min(...ys) + thk),
    wall_height_mm: spec.target_wall_height_mm, roof_pitch_deg: spec.roof.pitch_deg, profile: ext[0].profile_id,
  };
}
/** Pohjan ala neliömetreinä ulkomitoista (mm → m²), yksi desimaali. */
export const footprintM2 = (w: number, d: number) => Math.round((w * d) / 1e5) / 10;

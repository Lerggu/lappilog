/**
 * Parven / yläkerran ja terassikatoksen apufunktiot 2D- ja 3D-näkymille (engine loft.py; docs/GEOMETRY_ENGINE.md
 * "Parvi ja 1,5-kerros", "Katettu terassi"). Kaikki geometria tulee mallista (GeneratedModel.loft / terrace_roofs):
 * tämä moduuli vain muuntaa sen piirrettäväksi, ei laske uutta geometriaa. Kaikki tulokset ovat luonnoksia (status simulated).
 */
import type { GeneratedModel, LoftResult, Point2, RoofLine, RoofPlane, TerraceRoofResult } from "@/types";

export type PlanFloor = "ground" | "loft";

/** Pohjan kerrosvalinnan vaihtoehdot: parvi vain, kun mallissa on parvi. */
export function planFloors(model: Pick<GeneratedModel, "loft"> | null | undefined): PlanFloor[] {
  return model?.loft ? ["ground", "loft"] : ["ground"];
}

/** SVG-pisteet (y käännetty, kuten Plan2D: y = -y). */
export const svgPoints = (poly: Point2[]): string => poly.map((p) => `${p.x},${-p.y}`).join(" ");

/** Monikulmion pinta-ala mm² (shoelace, itseisarvo). */
export function polygonArea(poly: Point2[]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    a += p.x * q.y - q.x * p.y;
  }
  return Math.abs(a) / 2;
}

/** Vapaan korkeuden vyöhykkeet korkeusjärjestyksessä (matalin raja ensin) piirtovärien kanssa. */
export function loftZoneLayers(loft: LoftResult): { min: number; polygons: Point2[][]; area_m2: number; fill: string }[] {
  const FILLS = ["#bae6fd", "#86efac", "#4ade80"];
  return [...loft.zones]
    .sort((a, b) => a.min_clear_height_mm - b.min_clear_height_mm)
    .map((z, i) => ({ min: z.min_clear_height_mm, polygons: z.polygons, area_m2: z.area_m2, fill: FILLS[Math.min(i, FILLS.length - 1)] }));
}

/** Parven pinta-alayhteenveto (m², mallin arvot sellaisenaan). */
export function loftSummary(loft: LoftResult): { gross: number; usable: number | null; full: number | null; hole: number } {
  return { gross: loft.gross_area_m2, usable: loft.usable_area_m2, full: loft.full_height_area_m2, hole: loft.access?.hole_area_m2 ?? 0 };
}

/** Terassikatosten lappeet ja linjat yhtenä listana 3D-piirtoon. */
export function terraceRoofGeometry(model: Pick<GeneratedModel, "terrace_roofs"> | null | undefined): { planes: RoofPlane[]; lines: RoofLine[] } {
  const roofs: TerraceRoofResult[] = model?.terrace_roofs ?? [];
  return { planes: roofs.flatMap((r) => r.planes), lines: roofs.flatMap((r) => r.lines) };
}

/** Terassikatoksen ulkoraja pohjassa (lappeiden tasokuvien yhteinen rajaava suorakaide) katkoviivaa varten. */
export function terraceRoofOutline(roof: TerraceRoofResult): { minX: number; minY: number; maxX: number; maxY: number } | null {
  const pts = roof.planes.flatMap((p) => p.polygon);
  if (!pts.length) return null;
  return {
    minX: Math.min(...pts.map((p) => p.x)), minY: Math.min(...pts.map((p) => p.y)),
    maxX: Math.max(...pts.map((p) => p.x)), maxY: Math.max(...pts.map((p) => p.y)),
  };
}

/** Parven lattialaatta 3D:hen: alue ulkorajana, kulkuaukko reikänä, yläpinta lattiakorossa, paksuus = lattiarakenne. */
export function loftSlab(loft: LoftResult): { outer: Point2[]; hole: Point2[] | null; top_z_mm: number; thickness_mm: number } {
  return {
    outer: loft.region,
    hole: loft.access?.hole ?? null,
    top_z_mm: loft.floor_z_mm,
    thickness_mm: Math.max(20, loft.floor_z_mm - loft.joist_top_z_mm),
  };
}

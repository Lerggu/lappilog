import type { FoundationResult, FoundationSystem } from "@/types";
import type { ToolCall } from "./tools";

/** Perustusvaihtoehdot (engine FoundationSystem); null = ei valittu, ei hinnassa. */
export const FOUNDATIONS: readonly FoundationSystem[] = ["slab", "strip", "crawl_space", "piers", "screw_piles"];
export const setFoundation = (system: FoundationSystem | null, height_mm?: number | null): ToolCall =>
  ({ tool: "set_foundation", args: { system, ...(system && height_mm != null ? { height_mm } : {}) } });

interface Costs { internal_lines: { category: string; total_eur: number }[]; customer_total_incl_vat_eur: number }
/** Perustusten osuus asiakashinnasta (sis. yleiskulut, kate ja ALV) sentteinä; sama suhteellinen jako kuin konfiguraattorissa. Ei perustusta → null. */
export function foundationCents(costs: Costs | object | null | undefined): number | null {
  if (!costs || !("internal_lines" in costs)) return null;
  const { internal_lines: lines, customer_total_incl_vat_eur: total } = costs as Costs;
  const sum = (f: (c: string) => boolean) => lines.filter((l) => f(l.category)).reduce((a, l) => a + l.total_eur, 0);
  const own = sum((c) => c === "foundation"), direct = sum((c) => c !== "overhead");
  return own > 0 && direct > 0 ? Math.round((total * own * 100) / direct) : null;
}

/** Terassin tukitolppien paikat (mm): kulmat ja enintään 2 m välein reunoilla. Vain havainnekuva. */
export function edgePosts(poly: { x: number; y: number }[], step = 2000): { x: number; y: number }[] {
  return poly.flatMap((a, i) => {
    const b = poly[(i + 1) % poly.length], n = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / step));
    return Array.from({ length: n }, (_, k) => ({ x: a.x + ((b.x - a.x) * k) / n, y: a.y + ((b.y - a.y) * k) / n }));
  });
}
/** Maanpinnan etäisyys alimman hirren alapinnasta (m). */
export const groundDrop = (f: Pick<FoundationResult, "height_mm"> | null | undefined) => (f ? f.height_mm / 1000 : 0);

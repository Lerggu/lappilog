"use client";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import { allOpenings, allWalls, elevationExtent, fmtMm, groupLogsByWall, logElevationPolygon, polygonPoints } from "@/lib/geometry";

export default function Elevations() {
  const { spec, model, selection, select } = useStore();
  const byWall = useMemo(() => groupLogsByWall(model?.logs ?? []), [model]);
  if (!spec || !model) return null;
  const walls = allWalls(spec).filter((w) => w.kind === "exterior");
  const openings = allOpenings(spec);
  return (
    <div className="h-full overflow-auto p-3 grid gap-4 grid-cols-1 xl:grid-cols-2 bg-white">
      {walls.map((w) => {
        const logs = byWall.get(w.id) ?? [];
        if (!logs.length) return null;
        const ex = elevationExtent(logs);
        const pad = 300;
        const vw = ex.maxX - ex.minX + 2 * pad, vh = ex.maxZ + 2 * pad;
        const ty = (z: number) => ex.maxZ + pad - z;
        const tx = (x: number) => x;
        const font = Math.max(vw, vh) / 45;
        return (
          <figure key={w.id} className="border rounded p-2">
            <figcaption className="text-sm font-medium mb-1">Seinä {w.id} – julkisivu (seinän alusta loppuun)</figcaption>
            <svg viewBox={`${ex.minX - pad} 0 ${vw} ${vh}`} className="w-full h-auto bg-slate-50">
              {logs.map((l) => (
                <polygon key={l.id} points={polygonPoints(logElevationPolygon(l), tx, ty)}
                  fill={l.course % 2 ? "#d4b483" : "#caa56f"} stroke={selection?.kind === "log" && selection.id === l.id ? "#d97706" : "#6b4f2a"}
                  strokeWidth={font * 0.08} onClick={() => select({ kind: "log", id: l.id })} className="cursor-pointer" />
              ))}
              {openings.filter((o) => o.wall_id === w.id).map((o) => (
                <g key={o.id}>
                  <rect x={o.offset_mm} y={ty(o.sill_mm + o.height_mm)} width={o.width_mm} height={o.height_mm}
                    fill={o.kind === "door" ? "#93c5fd" : "#bae6fd"} stroke="#0f3a63" strokeWidth={font * 0.15}
                    onClick={() => select({ kind: "opening", id: o.id })} className="cursor-pointer" />
                  <text x={o.offset_mm + o.width_mm / 2} y={ty(o.sill_mm + o.height_mm / 2)} fontSize={font} textAnchor="middle" fill="#0f3a63">
                    {o.id} {o.width_mm}×{o.height_mm}
                  </text>
                </g>
              ))}
              <text x={ex.minX} y={vh - 40} fontSize={font} fill="#333">Pituus {fmtMm(ex.maxX - ex.minX)} · korkeus {fmtMm(ex.maxZ)}</text>
            </svg>
          </figure>
        );
      })}
    </div>
  );
}

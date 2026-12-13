"use client";
import { t } from "@/i18n";
import { useMemo } from "react";
import { useStore } from "@/lib/store";
import {
  allOpenings, allWalls, elevationExtent, fmtMm, groupLogsByWall, logElevationPolygon, pickScale, polygonPoints,
  roofElevationPlanes, wallLength,
} from "@/lib/geometry";
import { DimH, DimV, TitleBlock } from "./drawing";

export default function Elevations() {
  const { spec, model, selection, select, projectName, version } = useStore();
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
        const roofPlanes = roofElevationPlanes(model.roof, w);
        const rMinX = Math.min(ex.minX, ...roofPlanes.flatMap((p) => p.pts.map((q) => q[0])));
        const rMaxX = Math.max(ex.maxX, ...roofPlanes.flatMap((p) => p.pts.map((q) => q[0])));
        const topZ = Math.max(ex.maxZ, ...roofPlanes.flatMap((p) => p.pts.map((q) => q[1])));
        const font = Math.max(rMaxX - rMinX, topZ) / 42;
        const padL = font * 5, padR = font * 7, padT = font * 3, padB = font * 9;
        const vw = rMaxX - rMinX + padL + padR, vh = topZ + padT + padB;
        const ty = (z: number) => topZ + padT - z;
        const tx = (x: number) => x;
        const wallOpenings = openings.filter((o) => o.wall_id === w.id);
        const scale = pickScale(Math.max(rMaxX - rMinX, 1));
        const dimY1 = ty(0) + font * 2.5, dimY2 = ty(0) + font * 5.5;
        return (
          <figure key={w.id} className="border rounded p-2" data-testid="elevation" data-wall={w.id}>
            <figcaption className="text-sm font-medium mb-1">{t("elev.caption", { id: w.id })}</figcaption>
            <svg viewBox={`${rMinX - padL} 0 ${vw} ${vh}`} className="w-full h-auto bg-slate-50">
              <line x1={rMinX - padL} y1={ty(0)} x2={rMaxX + padR} y2={ty(0)} stroke="#6b7280" strokeWidth={font * 0.12} />
              {roofPlanes.map((p) => (
                <polygon key={p.id} points={polygonPoints(p.pts, tx, ty)} fill="#b45309" fillOpacity={0.28} stroke="#78350f"
                  strokeWidth={font * 0.1} strokeDasharray={`${font * 0.8} ${font * 0.4}`} data-roof-plane={p.id} pointerEvents="none" />
              ))}
              {logs.map((l) => (
                <polygon key={l.id} points={polygonPoints(logElevationPolygon(l), tx, ty)}
                  fill={l.course % 2 ? "#d4b483" : "#caa56f"} stroke={selection?.kind === "log" && selection.id === l.id ? "#d97706" : "#6b4f2a"}
                  strokeWidth={font * 0.08} onClick={() => select({ kind: "log", id: l.id })} className="cursor-pointer" />
              ))}
              {wallOpenings.map((o) => (
                <g key={o.id}>
                  <rect x={o.offset_mm} y={ty(o.sill_mm + o.height_mm)} width={o.width_mm} height={o.height_mm}
                    fill={o.kind === "door" ? "#93c5fd" : "#bae6fd"} stroke="#0f3a63" strokeWidth={font * 0.15}
                    onClick={() => select({ kind: "opening", id: o.id })} className="cursor-pointer" />
                  <text x={o.offset_mm + o.width_mm / 2} y={ty(o.sill_mm + o.height_mm / 2)} fontSize={font} textAnchor="middle" fill="#0f3a63" pointerEvents="none">
                    {o.id} {o.width_mm}×{o.height_mm}
                  </text>
                </g>
              ))}
              {/* mittaviivat: aukkojen leveydet (rivi 1), kokonaispituus (rivi 2), korkeudet oikealla */}
              {wallOpenings.map((o) => <DimH key={`dw-${o.id}`} x1={o.offset_mm} x2={o.offset_mm + o.width_mm} y={dimY1} font={font} testId="opening-width" />)}
              <DimH x1={ex.minX} x2={ex.maxX} y={dimY2} font={font} label={t("elev.length", { wall: fmtMm(wallLength(w)), logs: fmtMm(ex.maxX - ex.minX) })} testId="overall-length" />
              <DimV x={rMaxX + font * 2} y1={ty(0)} y2={ty(ex.maxZ)} font={font} label={`${t("right.wall")} ${fmtMm(ex.maxZ)}`} testId="wall-height" />
              {topZ > ex.maxZ + 1 && <DimV x={rMaxX + font * 4.5} y1={ty(0)} y2={ty(topZ)} font={font} label={t("elev.ridge", { v: fmtMm(topZ) })} testId="total-height" />}
              {wallOpenings.map((o) => (
                <DimV key={`dh-${o.id}`} x={o.offset_mm + o.width_mm + font * 1.1} y1={ty(o.sill_mm)} y2={ty(o.sill_mm + o.height_mm)} font={font * 0.8} testId="opening-height" />
              ))}
            </svg>
            <TitleBlock project={projectName} view={t("elev.title", { id: w.id })} version={version} status={spec.status} scale={scale} />
          </figure>
        );
      })}
    </div>
  );
}

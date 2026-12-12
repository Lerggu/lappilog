"use client";
import { useRef, useState } from "react";
import { useStore } from "@/lib/store";
import {
  allOpenings, allWalls, dragOffset, fmtMm, openingPlanRect, planBounds, profileWidth, projectOnWall, wallDir,
  wallLength, wallPlanRect,
} from "@/lib/geometry";
import { moveOpening } from "@/lib/tools";

const pts = (poly: [number, number][]) => poly.map(([x, y]) => `${x},${-y}`).join(" ");

export default function Plan2D() {
  const { spec, library, selection, select, runTool, mock } = useStore();
  const svgRef = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<{ id: string; offset: number; grab: number } | null>(null);
  if (!spec) return null;
  const b = planBounds(spec, 900);
  const walls = allWalls(spec);
  const openings = allOpenings(spec);
  const font = Math.max(b.w, b.h) / 55;

  const toWorld = (e: React.PointerEvent): { x: number; y: number } => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: p.x, y: -p.y };
  };

  return (
    <div className="h-full w-full relative">
      <svg ref={svgRef} viewBox={`${b.x} ${-(b.y + b.h)} ${b.w} ${b.h}`} className="h-full w-full bg-white select-none"
        style={{ touchAction: "none" }} onPointerDown={(e) => { if (e.target === e.currentTarget) select(null); }}>
        {walls.map((w) => {
          const t = profileWidth(library, w.profile_id);
          const sel = selection?.kind === "wall" && selection.id === w.id;
          const d = wallDir(w);
          const mid = { x: (w.start.x + w.end.x) / 2, y: (w.start.y + w.end.y) / 2 };
          const off = t / 2 + font * 1.8;
          const n = { x: -d.y, y: d.x };
          const outside = w.kind === "exterior" ? 1 : -1;
          const label = { x: mid.x + n.x * off * outside, y: mid.y + n.y * off * outside };
          return (
            <g key={w.id}>
              <polygon points={pts(wallPlanRect(w, t))} fill={w.kind === "exterior" ? "#c9a977" : "#d9c7a5"}
                stroke={sel ? "#d97706" : "#5b4527"} strokeWidth={sel ? font * 0.25 : font * 0.12}
                onPointerDown={(e) => { e.stopPropagation(); select({ kind: "wall", id: w.id }); }} className="cursor-pointer" />
              <text x={label.x} y={-label.y} fontSize={font} textAnchor="middle" dominantBaseline="middle" fill="#333">
                {w.id} · {fmtMm(wallLength(w))}{w.locked ? " 🔒" : ""}
              </text>
            </g>
          );
        })}
        {openings.map((o) => {
          const w = walls.find((x) => x.id === o.wall_id);
          if (!w) return null;
          const t = profileWidth(library, w.profile_id);
          const live = drag?.id === o.id ? { ...o, offset_mm: drag.offset } : o;
          const sel = selection?.kind === "opening" && selection.id === o.id;
          const d = wallDir(w);
          const cx = w.start.x + d.x * (live.offset_mm + o.width_mm / 2);
          const cy = w.start.y + d.y * (live.offset_mm + o.width_mm / 2);
          return (
            <g key={o.id}>
              <polygon points={pts(openingPlanRect(w, live, t))} fill={o.kind === "door" ? "#2563eb" : "#38bdf8"}
                fillOpacity={0.75} stroke={sel ? "#d97706" : "#0f3a63"} strokeWidth={sel ? font * 0.25 : font * 0.12}
                className="cursor-grab" style={{ touchAction: "none" }}
                onPointerDown={(e) => {
                  e.stopPropagation();
                  select({ kind: "opening", id: o.id });
                  (e.currentTarget as Element).setPointerCapture(e.pointerId);
                  setDrag({ id: o.id, offset: o.offset_mm, grab: projectOnWall(w, toWorld(e)) - o.offset_mm });
                }}
                onPointerMove={(e) => {
                  if (!drag || drag.id !== o.id) return;
                  setDrag({ ...drag, offset: dragOffset(w, o, projectOnWall(w, toWorld(e)), drag.grab) });
                }}
                onPointerUp={async (e) => {
                  (e.currentTarget as Element).releasePointerCapture(e.pointerId);
                  const cur = drag;
                  setDrag(null);
                  if (cur && cur.id === o.id && Math.abs(cur.offset - o.offset_mm) >= 1) {
                    const c = moveOpening(o.id, cur.offset);
                    await runTool(c.tool, c.args, { lockedEntity: o });
                  }
                }} />
              <text x={cx} y={-cy} fontSize={font * 0.8} textAnchor="middle" dominantBaseline="middle" fill="#fff" pointerEvents="none">
                {o.id}{o.locked ? " 🔒" : ""}
              </text>
              {sel && (
                <text x={cx} y={-cy + font * 1.6} fontSize={font * 0.85} textAnchor="middle" fill="#92400e" pointerEvents="none">
                  {o.width_mm} mm · siirtymä {Math.round(live.offset_mm)} mm
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <div className="absolute left-2 bottom-2 text-xs bg-white/90 rounded px-2 py-1 border">
        Vedä aukkoa seinää pitkin siirtääksesi{mock ? " (vaatii palvelimen)" : ""}. Mitat mm.
      </div>
    </div>
  );
}

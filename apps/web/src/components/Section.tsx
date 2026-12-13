"use client";
import { t, t as tr } from "@/i18n";
import { useMemo, useState } from "react";
import { useStore } from "@/lib/store";
import {
  allOpenings, allWalls, exteriorBounds, fmtMm, groupLogsByWall, logElevationPolygon, openingPlanRect, pickScale, planCutRoofLines, planeCutSegments,
  profileWidth, wallDir, wallPlanRect,
} from "@/lib/geometry";
import type { Wall } from "@/types";
import { DimH, DimV, TitleBlock } from "./drawing";

type Mode = "vertical" | "horizontal";
type Axis = "x" | "y"; // x: leikkaustaso y = c, vaaka-akseli x (katsotaan pohjoiseen); y: taso x = c, vaaka-akseli y (katsotaan länteen)

const POLY = (pts: [number, number][]) => pts.map(([a, b]) => `${a},${b}`).join(" ");

export default function Section() {
  const { spec, model, library, projectName, version } = useStore();
  const [mode, setMode] = useState<Mode>("vertical");
  const [axis, setAxis] = useState<Axis>("x");
  const [posX, setPosX] = useState<number | null>(null);
  const [zCut, setZCut] = useState(1000);
  const byWall = useMemo(() => groupLogsByWall(model?.logs ?? []), [model]);
  if (!spec || !model) return null;
  const bb = exteriorBounds(spec);
  const range = axis === "x" ? [bb.minY, bb.maxY] : [bb.minX, bb.maxX];
  const mid = Math.round((range[0] + range[1]) / 2);
  const c = Math.min(range[1], Math.max(range[0], posX ?? mid));
  const maxZ = Math.max(...model.walls.map((w) => w.top_z_mm), model.roof?.ridge_z_mm ?? 0);
  const walls = allWalls(spec);
  const openings = allOpenings(spec);
  const width = (w: Wall) => profileWidth(library, w.profile_id);
  const title = mode === "vertical" ? tr("sec.title_vertical", { axis: axis === "x" ? "y" : "x", v: Math.round(c) }) : tr("sec.title_horizontal", { v: Math.round(zCut) });

  return (
    <div className="h-full overflow-auto bg-white p-3 space-y-2" data-testid="section-view">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label>{tr("tab.section")}{" "}
          <select aria-label={tr("sec.leikkauslaji")} value={mode} onChange={(e) => setMode(e.target.value as Mode)} className="border rounded px-1">
            <option value="vertical">{tr("sec.pystyleikkaus")}</option><option value="horizontal">{tr("sec.vaakaleikkaus")}</option>
          </select>
        </label>
        {mode === "vertical" ? (
          <>
            <label>{tr("sec.suunta")}{" "}
              <select aria-label={tr("sec.leikkaussuunta")} value={axis} onChange={(e) => { setAxis(e.target.value as Axis); setPosX(null); }} className="border rounded px-1">
                <option value="x">{t("sec.ns")}</option>
                <option value="y">{t("sec.ew")}</option>
              </select>
            </label>
            <label className="flex items-center gap-1">{tr("sec.asema")}
              <input type="range" aria-label={tr("sec.leikkauksen_asema")} min={range[0]} max={range[1]} step={10} value={c} onChange={(e) => setPosX(Number(e.target.value))} />
              <input type="number" aria-label={tr("sec.leikkauksen_asema_mm")} step={10} value={Math.round(c)} onChange={(e) => setPosX(Number(e.target.value))} className="w-24 border rounded px-1 text-right" /> mm
            </label>
          </>
        ) : (
          <label className="flex items-center gap-1">{tr("sec.korkeus")}
            <input type="range" aria-label={tr("sec.leikkauksen_korkeus")} min={0} max={Math.round(maxZ)} step={10} value={zCut} onChange={(e) => setZCut(Number(e.target.value))} />
            <input type="number" aria-label={tr("sec.leikkauksen_korkeus_mm")} step={10} value={zCut} onChange={(e) => setZCut(Number(e.target.value))} className="w-24 border rounded px-1 text-right" /> mm
          </label>
        )}
      </div>

      {mode === "vertical" ? (
        <VerticalSection spec={spec} model={model} axis={axis} c={c} walls={walls} openings={openings} byWall={byWall} width={width} />
      ) : (
        <HorizontalSection spec={spec} model={model} z={zCut} walls={walls} openings={openings} width={width} />
      )}
      <TitleBlock project={projectName} view={title} version={version} status={spec.status}
        scale={pickScale(Math.max(bb.maxX - bb.minX, bb.maxY - bb.minY, 1))} />
    </div>
  );
}

type SectionProps = {
  spec: NonNullable<ReturnType<typeof useStore.getState>["spec"]>;
  model: NonNullable<ReturnType<typeof useStore.getState>["model"]>;
  walls: Wall[]; openings: ReturnType<typeof allOpenings>; width: (w: Wall) => number;
};

function VerticalSection({ spec, model, axis, c, walls, openings, byWall, width }: SectionProps & { axis: Axis; c: number; byWall: ReturnType<typeof groupLogsByWall> }) {
  const bb = exteriorBounds(spec);
  const h0 = axis === "x" ? bb.minX : bb.minY, h1 = axis === "x" ? bb.maxX : bb.maxY;
  const roofSegs = (model.roof?.planes ?? []).flatMap((p) => planeCutSegments(p.polygon, axis, c));
  const roofMinH = Math.min(h0, ...roofSegs.flatMap((s) => [s[0][0], s[1][0]]));
  const roofMaxH = Math.max(h1, ...roofSegs.flatMap((s) => [s[0][0], s[1][0]]));
  const topZ = Math.max(...model.walls.map((w) => w.top_z_mm), ...roofSegs.flatMap((s) => [s[0][1], s[1][1]]));
  const font = Math.max(roofMaxH - roofMinH, topZ) / 42;
  const padL = font * 5, padR = font * 8, padT = font * 3, padB = font * 7;
  const vw = roofMaxH - roofMinH + padL + padR, vh = topZ + padT + padB;
  const ty = (z: number) => topZ + padT - z;
  // seinä: pysty leikkaustasoa vasten (leikataan poikki) vai suuntainen (leikataan pitkin / näkyy taustalla)
  const items: React.ReactNode[] = [];
  const cutLogIds = new Set<string>();
  let cutCount = 0;
  for (const w of walls) {
    const d = wallDir(w);
    const t = width(w);
    const logs = byWall.get(w.id) ?? [];
    const alongAxis = axis === "x" ? Math.abs(d.x) > 0.7 : Math.abs(d.y) > 0.7;
    const hPos = (a: number) => (axis === "x" ? w.start.x + d.x * a : w.start.y + d.y * a);
    const perpCoord = axis === "x" ? w.start.y : w.start.x; // seinän asema leikkausta vastaan kohtisuorassa suunnassa
    if (!alongAxis) {
      // poikittainen seinä: leikkaus, jos taso leikkaa seinän
      const span = axis === "x" ? [w.start.y, w.end.y] : [w.start.x, w.end.x];
      if (c < Math.min(...span) - t / 2 || c > Math.max(...span) + t / 2) continue;
      const s = Math.min(Math.max(((axis === "x" ? c - w.start.y : c - w.start.x) / (axis === "x" ? d.y : d.x)), 0), Math.hypot(w.end.x - w.start.x, w.end.y - w.start.y));
      const h = axis === "x" ? w.start.x : w.start.y;
      for (const l of logs) {
        if (s < l.start_mm - 0.5 || s > l.start_mm + l.length_mm + 0.5) continue;
        const poly = logElevationPolygon(l);
        const z0 = poly[0][1], z1 = Math.max(...poly.map((p) => p[1]));
        cutLogIds.add(l.id); cutCount++;
        items.push(<rect key={`c-${l.id}`} x={h - t / 2} y={ty(z1)} width={t} height={z1 - z0} fill="#8b5a2b" stroke="#2f1d0a" strokeWidth={font * 0.08} data-cut-log={l.id} />);
      }
    } else {
      const beyond = axis === "x" ? perpCoord > c : perpCoord < c;
      const within = Math.abs(perpCoord - c) <= t / 2;
      if (!beyond && !within) continue;
      for (const l of logs) {
        const poly = logElevationPolygon(l).map(([a, z]) => [hPos(a), ty(z)] as [number, number]);
        if (within) cutCount++;
        items.push(<polygon key={`${within ? "w" : "b"}-${l.id}`} points={POLY(poly)} fill={within ? "#8b5a2b" : "#e7d9bd"} stroke={within ? "#2f1d0a" : "#a8926a"}
          strokeWidth={font * 0.06} data-beyond={within ? undefined : l.id} data-cut-log={within ? l.id : undefined} />);
      }
      if (!within) for (const o of openings.filter((x) => x.wall_id === w.id)) {
        const h = Math.min(hPos(o.offset_mm), hPos(o.offset_mm + o.width_mm));
        items.push(<rect key={`ob-${o.id}`} x={h} y={ty(o.sill_mm + o.height_mm)} width={o.width_mm} height={o.height_mm} fill="#f8fafc" stroke="#94a3b8" strokeWidth={font * 0.06} />);
      }
    }
  }
  const wallTop = Math.max(...model.walls.map((w) => w.top_z_mm));
  const ridgeAtCut = Math.max(0, ...roofSegs.flatMap((s) => [s[0][1], s[1][1]]));
  const dimY = ty(0) + font * 3;
  return (
    <div className="flex gap-3 items-start">
      <svg viewBox={`${roofMinH - padL} 0 ${vw} ${vh}`} className="flex-1 min-w-0 h-auto bg-slate-50 border" data-testid="section-svg">
        <line x1={roofMinH - padL} y1={ty(0)} x2={roofMaxH + padR} y2={ty(0)} stroke="#6b7280" strokeWidth={font * 0.12} />
        {items}
        {roofSegs.map((s, i) => (
          <line key={`r${i}`} x1={s[0][0]} y1={ty(s[0][1])} x2={s[1][0]} y2={ty(s[1][1])} stroke="#7f1d1d" strokeWidth={font * 0.35} strokeLinecap="round" data-roof-cut="1" />
        ))}
        <DimH x1={h0} x2={h1} y={dimY} font={font} label={tr("sec.building_w", { v: fmtMm(h1 - h0) })} testId="section-width" />
        <DimV x={roofMaxH + font * 2} y1={ty(0)} y2={ty(wallTop)} font={font} label={`${t("right.wall")} ${fmtMm(wallTop)}`} testId="section-wall-height" />
        {ridgeAtCut > wallTop + 1 && <DimV x={roofMaxH + font * 4.5} y1={ty(0)} y2={ty(ridgeAtCut)} font={font} label={tr("sec.katto", { ridgeAtCut: fmtMm(ridgeAtCut) })} testId="section-roof-height" />}
      </svg>
      <MiniPlan spec={spec} walls={walls} line={axis === "x" ? { x1: bb.minX - 600, y1: c, x2: bb.maxX + 600, y2: c } : { x1: c, y1: bb.minY - 600, x2: c, y2: bb.maxY + 600 }} width={width} />
      <span className="sr-only" data-testid="section-cut-count">{cutCount}</span>
    </div>
  );
}

function MiniPlan({ spec, walls, line, width }: { spec: SectionProps["spec"]; walls: Wall[]; line: { x1: number; y1: number; x2: number; y2: number }; width: (w: Wall) => number }) {
  const bb = exteriorBounds(spec);
  const pad = 900;
  const w = bb.maxX - bb.minX + 2 * pad, h = bb.maxY - bb.minY + 2 * pad;
  return (
    <svg viewBox={`${bb.minX - pad} ${-(bb.maxY + pad)} ${w} ${h}`} className="w-40 h-auto border bg-white shrink-0" aria-label={tr("sec.leikkauslinja_pohjassa")}>
      {walls.map((wl) => <polygon key={wl.id} points={POLY(wallPlanRect(wl, width(wl)).map(([x, y]) => [x, -y] as [number, number]))} fill="#c9a977" stroke="#5b4527" strokeWidth={w / 300} />)}
      <line x1={line.x1} y1={-line.y1} x2={line.x2} y2={-line.y2} stroke="#dc2626" strokeWidth={w / 120} strokeDasharray={`${w / 30} ${w / 60}`} />
    </svg>
  );
}

function HorizontalSection({ spec, model, z, walls, openings, width }: SectionProps & { z: number }) {
  const bb = exteriorBounds(spec);
  const pad = 1200;
  const font = Math.max(bb.maxX - bb.minX, bb.maxY - bb.minY) / 50;
  const topByWall = new Map(model.walls.map((w) => [w.wall_id, w.top_z_mm]));
  const lines = planCutRoofLines(model.roof?.lines ?? [], z);
  const vx = bb.minX - pad, vy = -(bb.maxY + pad), vw = bb.maxX - bb.minX + 2 * pad, vh = bb.maxY - bb.minY + 2 * pad;
  const cutWalls = walls.filter((w) => (topByWall.get(w.id) ?? 0) >= z);
  return (
    <svg viewBox={`${vx} ${vy} ${vw} ${vh + font * 4}`} className="w-full max-h-[70vh] h-auto bg-slate-50 border" data-testid="section-svg-h">
      {cutWalls.map((w) => (
        <polygon key={w.id} points={POLY(wallPlanRect(w, width(w)).map(([x, y]) => [x, -y] as [number, number]))} fill="#8b5a2b" stroke="#2f1d0a" strokeWidth={font * 0.1} data-cut-wall={w.id} />
      ))}
      {openings.filter((o) => o.sill_mm <= z && z <= o.sill_mm + o.height_mm).map((o) => {
        const w = walls.find((x) => x.id === o.wall_id);
        if (!w || !cutWalls.includes(w)) return null;
        return <polygon key={o.id} points={POLY(openingPlanRect(w, o, width(w)).map(([x, y]) => [x, -y] as [number, number]))} fill="#f8fafc" stroke="#0f3a63" strokeWidth={font * 0.1} data-cut-opening={o.id} />;
      })}
      {lines.map((l) => <line key={l.id} x1={l.start.x} y1={-l.start.y} x2={l.end.x} y2={-l.end.y} stroke="#78350f" strokeWidth={font * 0.1} strokeDasharray={`${font} ${font * 0.5}`} />)}
      <DimH x1={bb.minX} x2={bb.maxX} y={-bb.minY + font * 4} font={font} label={tr("sec.width_centerlines", { v: fmtMm(bb.maxX - bb.minX) })} testId="hsection-width" />
      <text x={vx + font} y={vy + font * 2} fontSize={font * 1.2} fill="#334155">{t("sec.plane", { z: Math.round(z), n: cutWalls.length })}</text>
    </svg>
  );
}

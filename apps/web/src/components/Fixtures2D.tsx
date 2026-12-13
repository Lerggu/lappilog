"use client";
import { t } from "@/i18n";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { useProduct } from "@/lib/componentData";
import { clearanceZone, localSize } from "@/lib/components";
import { benchPartFill, snap10, updateFixture } from "@/lib/tools";
import type { FixtureResult } from "@/types";

const pts = (poly: { x: number; y: number }[]) => poly.map((p) => `${p.x},${-p.y}`).join(" ");
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

const shortLabel = (k: string): string | undefined => ({ sauna_heater: t("fx2d.heater"), chimney: t("fx2d.chimney"), sauna_bench: t("fx2d.bench") } as Record<string, string>)[k];

/** Kalusteen ääriviiva pohjakuvassa, suojaetäisyysalue (katkoviiva) ja raahaus (hiiri/kosketus). Kaikki mitat mm. */
export default function FixturePlan2D({ f, font, toWorld, canEdit, drawing }: {
  f: FixtureResult; font: number; toWorld: (e: React.PointerEvent) => { x: number; y: number }; canEdit: boolean; drawing: boolean;
}) {
  const { selection, select, runTool, spec } = useStore();
  const product = useProduct(f.product_ref);
  const [drag, setDrag] = useState<{ sx: number; sy: number; dx: number; dy: number } | null>(null);
  const fx = spec?.floors.flatMap((x) => x.fixtures ?? []).find((x) => x.id === f.fixture_id);
  const sel = selection?.kind === "fixture" && selection.id === f.fixture_id;
  const dx = drag?.dx ?? 0, dy = drag?.dy ?? 0;
  const move = (p: { x: number; y: number }) => ({ x: p.x + dx, y: p.y + dy });
  const foot = f.footprint.map(move);
  const c = move(f.center);

  // suojaetäisyysalue: kiuas (etu/taka/sivu), savupiippu (tasainen etäisyys palavaan)
  let zone: { x: number; y: number }[] | null = null;
  if (product && f.footprint.length >= 3) {
    const { w, d } = localSize(f.footprint, f.rotation_deg);
    if (f.kind === "sauna_heater") zone = clearanceZone(c, f.rotation_deg, w, d, { side: num(product.clearance_side_mm), front: num(product.clearance_front_mm), back: num(product.clearance_back_mm) });
    else if (f.kind === "chimney") { const cc = num(product.clearance_combustible_mm); zone = cc == null ? null : clearanceZone(c, 0, w, d, { side: cc, front: cc, back: cc }); }
  }
  const th = (f.rotation_deg * Math.PI) / 180;
  const front = { x: Math.round(Math.sin(th)), y: -Math.round(Math.cos(th)) };
  const r = f.round ? Math.max(...f.footprint.map((p) => Math.hypot(p.x - f.center.x, p.y - f.center.y))) : 0;
  const fill = f.kind === "sauna_heater" ? "#4b5563" : f.kind === "chimney" ? "#9ca3af" : "#d8a864";
  const tiers = f.parts.filter((p) => p.kind === "bench_tier" || p.kind === "bench_step");

  return (
    <g data-fixture={f.fixture_id} data-kind={f.kind} style={{ touchAction: "none" }}>
      {zone && <polygon points={pts(zone)} fill="none" stroke={sel ? "#dc2626" : "#ef4444"} strokeOpacity={0.85} strokeWidth={font * 0.14} strokeDasharray={`${font * 0.7} ${font * 0.45}`} pointerEvents="none" data-clearance={f.fixture_id} />}
      <g className={canEdit ? "cursor-grab" : "cursor-pointer"}
        onPointerDown={(e) => {
          if (drawing) return;
          e.stopPropagation();
          select({ kind: "fixture", id: f.fixture_id });
          if (!canEdit) return;
          (e.currentTarget as Element).setPointerCapture(e.pointerId);
          const w = toWorld(e);
          setDrag({ sx: w.x, sy: w.y, dx: 0, dy: 0 });
        }}
        onPointerMove={(e) => { if (!drag) return; const w = toWorld(e); setDrag({ ...drag, dx: w.x - drag.sx, dy: w.y - drag.sy }); }}
        onPointerUp={async (e) => {
          if (!drag) return;
          (e.currentTarget as Element).releasePointerCapture(e.pointerId);
          const cur = drag;
          setDrag(null);
          if (Math.hypot(cur.dx, cur.dy) >= 10) {
            const cmd = updateFixture(f.fixture_id, { x_mm: snap10(f.center.x + cur.dx), y_mm: snap10(f.center.y + cur.dy) });
            await runTool(cmd.tool, cmd.args, { lockedEntity: fx });
          }
        }}>
        {f.round
          ? <circle cx={c.x} cy={-c.y} r={r} fill={fill} fillOpacity={0.9} stroke={sel ? "#d97706" : "#111827"} strokeWidth={sel ? font * 0.25 : font * 0.12} />
          : <polygon points={pts(foot)} fill={fill} fillOpacity={0.85} stroke={sel ? "#d97706" : "#111827"} strokeWidth={sel ? font * 0.25 : font * 0.12} />}
        {f.kind === "sauna_bench" && tiers.map((p) => (
          <rect key={p.id} x={p.box.min.x + dx} y={-(p.box.max.y + dy)} width={p.box.max.x - p.box.min.x} height={p.box.max.y - p.box.min.y}
            fill={benchPartFill(p.id, p.kind)} stroke="#6b4a1f" strokeWidth={font * 0.08} pointerEvents="none" />
        ))}
        {f.kind !== "chimney" && <line x1={c.x} y1={-c.y} x2={c.x + front.x * font * 1.6} y2={-(c.y + front.y * font * 1.6)} stroke="#fbbf24" strokeWidth={font * 0.2} pointerEvents="none" markerEnd="" />}
        <text x={c.x} y={-c.y + font * 0.3} fontSize={font * 0.9} textAnchor="middle" fill="#fff" stroke="#111827" strokeWidth={font * 0.03} pointerEvents="none">{f.fixture_id}</text>
      </g>
      <text x={c.x} y={-c.y - (f.round ? r : Math.max(...f.footprint.map((p) => Math.abs(p.y - f.center.y)))) - font * 0.5} fontSize={font * 0.8} textAnchor="middle" fill="#1f2937" pointerEvents="none">
        {shortLabel(f.kind)}{f.rotation_deg ? ` ${f.rotation_deg}°` : ""}
      </text>
      {sel && drag && <text x={c.x} y={-c.y + font * 2.2} fontSize={font * 0.85} textAnchor="middle" fill="#92400e" pointerEvents="none">{Math.round(f.center.x + drag.dx)}, {Math.round(f.center.y + drag.dy)} mm</text>}
    </g>
  );
}

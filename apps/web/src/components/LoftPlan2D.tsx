"use client";
/**
 * Parven / yläkerran pohja (Plan2D:n kerrosvalinta "loft"). Piirtää mallin valmiit tulokset (engine loft.py): parven alue,
 * vapaan korkeuden vyöhykkeet (≥ 1500 / ≥ 2200 mm, simuloidut rakennepaksuudet), kulkuaukko, kaiteet ja parven huoneet.
 * Ei omaa geometrialaskentaa; kaikki luonnosta (status simulated).
 */
import { t } from "@/i18n";
import { fmtM2, polygonCentroid } from "@/lib/geometry";
import { loftZoneLayers, svgPoints } from "@/lib/loft";
import type { BuildingSpec, LoftResult, TerraceRoofResult } from "@/types";

export function LoftPlanLayer({ spec, loft, font, selectedRoom, onSelectRoom }: {
  spec: BuildingSpec; loft: LoftResult; font: number; selectedRoom: string | null; onSelectRoom: (id: string) => void;
}) {
  const layers = loftZoneLayers(loft);
  const area = new Map(loft.rooms.map((r) => [r.room_id, r.area_m2]));
  const rooms = spec.loft?.rooms ?? [];
  return (
    <g data-loft={loft.loft_id}>
      <polygon points={svgPoints(loft.region)} fill="#f5ecd9" stroke="#6b4f2a" strokeWidth={font * 0.15} data-loft-region />
      {layers.map((z) => z.polygons.map((poly, i) => (
        <polygon key={`${z.min}-${i}`} points={svgPoints(poly)} fill={z.fill} fillOpacity={0.55} stroke="none" pointerEvents="none" data-loft-zone={z.min} />
      )))}
      {rooms.map((r) => {
        const c = polygonCentroid(r.polygon);
        const sel = selectedRoom === r.id;
        return (
          <g key={r.id} data-loft-room={r.id}>
            <polygon points={svgPoints(r.polygon)} fill="none" stroke={sel ? "#d97706" : "#78350f"} strokeWidth={font * (sel ? 0.25 : 0.1)}
              strokeDasharray={`${font * 0.6} ${font * 0.3}`} className="cursor-pointer" pointerEvents="stroke" onPointerDown={(e) => { e.stopPropagation(); onSelectRoom(r.id); }} />
            <text x={c.x} y={-c.y} fontSize={font} textAnchor="middle" fill="#1f2937" fontWeight={600} pointerEvents="none">{r.name}</text>
            <text x={c.x} y={-c.y + font * 1.2} fontSize={font * 0.9} textAnchor="middle" fill="#374151" pointerEvents="none">{fmtM2(area.get(r.id))}</text>
          </g>
        );
      })}
      {loft.access && (
        <g data-loft-access={loft.access.kind}>
          <polygon points={svgPoints(loft.access.polygon)} fill="#ffffff" fillOpacity={0.85} stroke="#1d4ed8" strokeWidth={font * 0.12} strokeDasharray={`${font * 0.4} ${font * 0.25}`} pointerEvents="none" />
          {(() => {
            const c = polygonCentroid(loft.access.polygon);
            return <text x={c.x} y={-c.y} fontSize={font * 0.85} textAnchor="middle" dominantBaseline="middle" fill="#1d4ed8" pointerEvents="none">{t(loft.access.kind === "stair" ? "loft.access_stair" : "loft.access_ladder")}</text>;
          })()}
        </g>
      )}
      {loft.railings.map((r) => (
        <line key={r.id} x1={r.start.x} y1={-r.start.y} x2={r.end.x} y2={-r.end.y} stroke="#7c2d12" strokeWidth={font * 0.3} strokeLinecap="butt" pointerEvents="none" data-loft-railing={r.id} />
      ))}
    </g>
  );
}

/** Pohjakerroksen päälle: parven reuna katkoviivana (parvi on yläpuolella). */
export function LoftOutlineOnGround({ loft, font }: { loft: LoftResult; font: number }) {
  return <polygon points={svgPoints(loft.region)} fill="none" stroke="#6b4f2a" strokeWidth={font * 0.1} strokeDasharray={`${font * 1.2} ${font * 0.4} ${font * 0.2} ${font * 0.4}`} pointerEvents="none" data-loft-outline />;
}

/** Terassikatoksen lappeiden tasokuvat ja pilarit (katon ääriviiva -valinnalla). */
export function TerraceRoofPlan({ roofs, font }: { roofs: TerraceRoofResult[]; font: number }) {
  return (
    <g pointerEvents="none">
      {roofs.flatMap((r) => r.planes.map((p) => (
        <polygon key={p.id} points={svgPoints(p.polygon)} fill="none" stroke="#78350f" strokeWidth={font * 0.1} strokeDasharray={`${font * 0.9} ${font * 0.5}`} data-terrace-roof={r.terrace_id} />
      )))}
      {roofs.flatMap((r) => r.lines.filter((l) => l.kind === "ridge").map((l) => (
        <line key={l.id} x1={l.start.x} y1={-l.start.y} x2={l.end.x} y2={-l.end.y} stroke="#7f1d1d" strokeWidth={font * 0.15} strokeDasharray={`${font * 0.9} ${font * 0.5}`} />
      )))}
    </g>
  );
}

/** Parven selite: vyöhykkeiden värit ja pinta-alat (mallin arvot). */
export function LoftLegend({ loft }: { loft: LoftResult }) {
  const layers = loftZoneLayers(loft);
  return (
    <div className="bg-white/90 border rounded px-2 py-1 text-xs space-y-0.5" data-testid="loft-legend">
      <div className="font-medium">{t("loft.plan_title", { z: Math.round(loft.floor_z_mm) })}</div>
      <div>{t("loft.gross_area")}: {fmtM2(loft.gross_area_m2)}</div>
      {layers.map((z) => (
        <div key={z.min} className="flex items-center gap-1">
          <span className="inline-block h-3 w-3 border" style={{ background: z.fill }} />
          {t("loft.zone_area", { h: z.min })}: {fmtM2(z.area_m2)}
        </div>
      ))}
      <div className="text-amber-700">{t("loft.simulated_note")}</div>
    </div>
  );
}

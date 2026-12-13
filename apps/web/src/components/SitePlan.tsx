"use client";
import { t } from "@/i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { useStore } from "@/lib/store";
import { downloadExport } from "@/lib/api";
import { fmtM2, fmtMm } from "@/lib/geometry";
import {
  addSiteBuilding, centroid, formatPoints, mainLocalOutline, parsePoints, placeBuilding, removeSiteBuilding, rotateAboutCenter,
  scaleBarMeters, setBuildingArea, setNorth, setSiteBoundary, setSiteRules, siteBounds, sunPosition, type P, type Placement,
} from "@/lib/site";
import type { ToolCall } from "@/lib/tools";
import { NumField } from "./ui";
import { IssueList } from "./RightPanel";

const pts = (poly: P[]) => poly.map((p) => `${p.x},${-p.y}`).join(" ");
const RULES: { key: string; kind: "num" | "int" | "text" }[] = [
  { key: "building_rights_m2", kind: "num" }, { key: "building_rights_source", kind: "text" },
  { key: "min_boundary_distance_mm", kind: "num" }, { key: "min_building_distance_mm", kind: "num" },
  { key: "fire_distance_mm", kind: "num" }, { key: "max_floors", kind: "int" }, { key: "max_height_mm", kind: "num" },
  { key: "source", kind: "text" },
];
const KINDS = ["residential", "sauna", "garage", "storage", "other"] as const;

/** Tyhjä = null (poistaa arvon), muuten luku/teksti. */
function OptField({ label, value, kind, onCommit, disabled, testId }: { label: string; value: number | string | null | undefined; kind: "num" | "int" | "text"; onCommit: (v: number | string | null) => void; disabled?: boolean; testId?: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? (value == null ? "" : String(value));
  const commit = () => {
    if (draft === null) return;
    const s = draft.trim();
    setDraft(null);
    let v: number | string | null = s === "" ? null : s;
    if (v !== null && kind !== "text") { const n = Number(s.replace(",", ".")); if (!Number.isFinite(n)) return; v = kind === "int" ? Math.round(n) : n; }
    if (v !== (value ?? null)) onCommit(v);
  };
  return (
    <label className="flex items-center justify-between gap-2 text-xs py-0.5">
      <span>{label}</span>
      <input value={shown} disabled={disabled} onChange={(e) => setDraft(e.target.value)} onBlur={commit} data-testid={testId}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} inputMode={kind === "text" ? undefined : "decimal"}
        className={`${kind === "text" ? "w-36" : "w-24 text-right"} border rounded px-1 py-0.5 disabled:bg-slate-100`} />
    </label>
  );
}

function Box({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="border-b px-3 py-2"><h3 className="text-xs font-semibold uppercase text-slate-500 mb-1">{title}</h3>{children}</section>;
}

export default function SitePlan() {
  const { spec, model, role, mock, runTool, busy, backend, projectId } = useStore();
  const svgRef = useRef<SVGSVGElement>(null);
  const [sel, setSel] = useState<string>("main");
  const [mode, setMode] = useState<"boundary" | "area" | null>(null);
  const [draftPts, setDraftPts] = useState<P[]>([]);
  const [pointsText, setPointsText] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ id: string; from: P; d: P } | null>(null);
  const [nb, setNb] = useState({ name: "", kind: "sauna", width_mm: 4000, depth_mm: 3000, height_mm: 3500, floors: 1 });
  const [sunAt, setSunAt] = useState<{ date: string; time: string; offset: number }>(() => ({ date: "2026-06-21", time: "12:00", offset: 3 }));
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") { setMode(null); setDraftPts([]); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  const b = useMemo(() => (spec ? siteBounds(spec, model) : { x: 0, y: 0, w: 1, h: 1 }), [spec, model]);
  if (!spec) return null;
  const canEdit = role !== "viewer" && !mock;
  const site = spec.site ?? null;
  const res = model?.site ?? null;
  const font = Math.max(b.w, b.h) / 60;
  const run = (c: ToolCall) => runTool(c.tool, c.args);
  const siteIssues = (model?.issues ?? []).filter((i) => i.code.startsWith("SITE_"));

  const toWorld = (e: React.PointerEvent): P => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: Math.round(p.x / 100) * 100, y: Math.round(-p.y / 100) * 100 };
  };
  const placementOf = (id: string): Placement | null => {
    if (!site) return null;
    if (id === "main") return site.placement;
    const sb = site.buildings.find((x) => x.id === id);
    return sb ? { x_mm: sb.x_mm, y_mm: sb.y_mm, rotation_deg: sb.rotation_deg } : null;
  };
  const localOutline = (id: string): P[] => (id === "main" ? mainLocalOutline(spec, model) : site?.buildings.find((x) => x.id === id)?.outline ?? []);
  const finishDraw = async () => {
    if (draftPts.length >= 3) {
      if (mode === "boundary") await run(setSiteBoundary(draftPts));
      else if (mode === "area") await run(setBuildingArea([...(site?.building_areas ?? []).map((a) => ({ id: a.id, polygon: a.polygon, label: a.label })), { polygon: draftPts }]));
    }
    setMode(null); setDraftPts([]);
  };
  const onUp = async () => {
    if (!drag) return;
    const d = drag; setDrag(null);
    const pl = placementOf(d.id);
    if (!pl || Math.hypot(d.d.x, d.d.y) < 10) return;
    await run(placeBuilding(d.id, { x_mm: Math.round((pl.x_mm + d.d.x) / 10) * 10, y_mm: Math.round((pl.y_mm + d.d.y) / 10) * 10 }));
  };
  const selPl = placementOf(sel);
  const rotate = (r: number) => { const pl = placementOf(sel); if (pl) void run(placeBuilding(sel, rotateAboutCenter(pl, localOutline(sel), r))); };
  const sun = (() => {
    if (site?.latitude_deg == null || site?.longitude_deg == null) return null;
    const [y, mo, d] = sunAt.date.split("-").map(Number), [hh, mm] = sunAt.time.split(":").map(Number);
    if (![y, mo, d, hh, mm].every(Number.isFinite)) return null;
    return sunPosition(site.latitude_deg, site.longitude_deg, new Date(Date.UTC(y, mo - 1, d, hh - sunAt.offset, mm)));
  })();
  const north = site?.north_deg ?? 0;
  const bar = scaleBarMeters(b.w) * 1000;

  return (
    <div className="h-full w-full flex min-h-0">
      <aside className="w-80 shrink-0 overflow-y-auto border-r bg-white text-sm" data-testid="site-panel">
        <div className="m-2 rounded border border-red-300 bg-red-50 px-2 py-1 text-xs text-red-900" data-testid="site-disclaimer">
          <b>{t("site.not_compliance")}</b> {t("site.disclaimer")}
        </div>
        {res && projectId && !mock && (
          <div className="mx-2 mb-1 flex gap-1">
            {(["site-plan.svg", "site-plan.pdf"] as const).map((k) => (
              <button key={k} className="border rounded px-2 py-0.5 text-xs" data-testid={`site-export-${k}`}
                onClick={() => downloadExport(backend.exportUrl(projectId, k), `${k}`).catch(() => {})}>{t(k.endsWith("svg") ? "site.export_svg" : "site.export_pdf")}</button>
            ))}
          </div>
        )}
        {res && (
          <Box title={t("site.summary")}>
            <div className="text-xs space-y-0.5" data-testid="site-summary">
              <div>{t("site.boundary_area")}: {res.boundary_area_m2 != null ? fmtM2(res.boundary_area_m2) : "–"}</div>
              <div>{t("site.floor_area_total")}: {fmtM2(res.floor_area_total_m2)} <span className="text-amber-700">({t("site.draft_method")})</span></div>
              {res.building_rights_m2 != null && <div data-testid="site-rights-used">{t("site.rights_used", { pct: res.building_rights_used_pct ?? 0, rights: res.building_rights_m2 })}</div>}
            </div>
          </Box>
        )}
        <Box title={t("site.boundary")}>
          <p className="text-xs text-slate-500 mb-1">{t("site.points_help")}</p>
          <textarea className="w-full border rounded p-1 font-mono text-xs h-24" disabled={!canEdit} data-testid="site-points"
            value={pointsText ?? formatPoints(site?.boundary ?? [])} onChange={(e) => setPointsText(e.target.value)} />
          {pointsText !== null && parsePoints(pointsText) === null && <p className="text-xs text-red-700">{t("site.points_invalid")}</p>}
          <div className="flex flex-wrap gap-1 mt-1">
            <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" data-testid="site-save-boundary" disabled={!canEdit || busy || pointsText === null || parsePoints(pointsText) === null}
              onClick={async () => { const p = parsePoints(pointsText ?? ""); if (p && (await run(setSiteBoundary(p)))) setPointsText(null); }}>{t("site.save")}</button>
            <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" data-testid="site-draw-boundary" disabled={!canEdit} onClick={() => { setMode("boundary"); setDraftPts([]); }}>{t("site.draw_boundary")}</button>
            {!!site?.boundary.length && <button className="border rounded px-2 py-0.5 text-xs text-red-700 disabled:opacity-40" disabled={!canEdit} onClick={() => run(setSiteBoundary([]))}>{t("site.clear")}</button>}
          </div>
          <OptField label={t("site.boundary_source")} kind="text" value={site?.boundary_source} disabled={!canEdit || !site?.boundary.length}
            onCommit={(v) => site && run(setSiteBoundary(site.boundary, v as string | null))} />
        </Box>
        <Box title={t("site.north")}>
          <NumField label={t("site.north_deg")} value={north} step={1} disabled={!canEdit} testId="site-north-deg" onCommit={(v) => run(setNorth(v))} />
          <OptField label={t("site.latitude")} kind="num" value={site?.latitude_deg} disabled={!canEdit} testId="site-lat" onCommit={(v) => run(setNorth(north, v as number | null))} />
          <OptField label={t("site.longitude")} kind="num" value={site?.longitude_deg} disabled={!canEdit} testId="site-lon" onCommit={(v) => run(setNorth(north, undefined, v as number | null))} />
        </Box>
        <Box title={t("site.buildings")}>
          <ul className="text-xs mb-1">
            {(res?.buildings ?? []).map((x) => (
              <li key={x.id}><button className={`underline-offset-2 ${sel === x.id ? "font-semibold underline" : ""}`} onClick={() => setSel(x.id)} data-testid={`site-select-${x.id}`}>
                {x.is_main ? t("site.main_building") : x.name} · {fmtM2(x.footprint_area_m2)}</button></li>
            ))}
          </ul>
          {selPl && (
            <div data-testid="site-selected">
              <NumField label={t("site.x")} value={selPl.x_mm} step={100} disabled={!canEdit} testId="site-x" onCommit={(v) => run(placeBuilding(sel, { x_mm: v }))} />
              <NumField label={t("site.y")} value={selPl.y_mm} step={100} disabled={!canEdit} testId="site-y" onCommit={(v) => run(placeBuilding(sel, { y_mm: v }))} />
              <NumField label={t("site.rotation")} value={selPl.rotation_deg} step={1} disabled={!canEdit} testId="site-rot" onCommit={(v) => rotate(v)} />
              <div className="flex gap-1">
                <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" disabled={!canEdit} onClick={() => rotate(selPl.rotation_deg + 15)} data-testid="site-rot-ccw">↺ 15°</button>
                <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" disabled={!canEdit} onClick={() => rotate(selPl.rotation_deg - 15)} data-testid="site-rot-cw">↻ 15°</button>
                {sel !== "main" && <button className="border rounded px-2 py-0.5 text-xs text-red-700 disabled:opacity-40" disabled={!canEdit} onClick={() => { void run(removeSiteBuilding(sel)); setSel("main"); }}>{t("site.remove_building")}</button>}
              </div>
            </div>
          )}
          <details className="mt-2">
            <summary className="text-xs cursor-pointer">{t("site.add_building")}</summary>
            <label className="flex justify-between text-xs py-0.5">{t("site.name")}<input className="w-36 border rounded px-1" value={nb.name} onChange={(e) => setNb({ ...nb, name: e.target.value })} data-testid="site-new-name" /></label>
            <label className="flex justify-between text-xs py-0.5">{t("site.kind")}
              <select className="border rounded" value={nb.kind} onChange={(e) => setNb({ ...nb, kind: e.target.value })}>{KINDS.map((k) => <option key={k} value={k}>{t(`site.kind.${k}`)}</option>)}</select>
            </label>
            <NumField label={t("site.width")} value={nb.width_mm} step={100} onCommit={(v) => setNb({ ...nb, width_mm: v })} />
            <NumField label={t("site.depth")} value={nb.depth_mm} step={100} onCommit={(v) => setNb({ ...nb, depth_mm: v })} />
            <NumField label={t("site.height")} value={nb.height_mm} step={100} onCommit={(v) => setNb({ ...nb, height_mm: v })} />
            <NumField label={t("site.floors")} value={nb.floors} onCommit={(v) => setNb({ ...nb, floors: Math.max(1, Math.round(v)) })} />
            <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" data-testid="site-add-building" disabled={!canEdit || busy || !nb.name.trim()}
              onClick={() => { const c = site?.boundary.length ? centroid(site.boundary) : { x: 0, y: 0 }; void run(addSiteBuilding({ ...nb, name: nb.name.trim(), x_mm: Math.round(c.x / 100) * 100, y_mm: Math.round(c.y / 100) * 100 })); }}>{t("site.add")}</button>
          </details>
        </Box>
        <Box title={t("site.building_area")}>
          <p className="text-xs text-slate-500">{t("site.areas_count", { n: site?.building_areas.length ?? 0 })}</p>
          <div className="flex gap-1 mt-1">
            <button className="border rounded px-2 py-0.5 text-xs disabled:opacity-40" disabled={!canEdit} data-testid="site-draw-area" onClick={() => { setMode("area"); setDraftPts([]); }}>{t("site.draw_area")}</button>
            {!!site?.building_areas.length && <button className="border rounded px-2 py-0.5 text-xs text-red-700 disabled:opacity-40" disabled={!canEdit} onClick={() => run(setBuildingArea([]))}>{t("site.clear")}</button>}
          </div>
        </Box>
        <Box title={t("site.rules")}>
          <p className="text-xs text-slate-500 mb-1">{t("site.rules_help")}</p>
          {RULES.map((r) => (
            <OptField key={r.key} label={t(`site.rule.${r.key}`)} kind={r.kind} disabled={!canEdit} testId={`site-rule-${r.key}`}
              value={(site?.rules as unknown as Record<string, number | string | null> | undefined)?.[r.key]} onCommit={(v) => run(setSiteRules({ [r.key]: v }))} />
          ))}
          <label className="block text-xs mt-1">{t("site.rule.notes")}
            <textarea className="w-full border rounded p-1 text-xs h-16" disabled={!canEdit} defaultValue={site?.rules.notes ?? ""} key={site?.rules.notes ?? ""}
              onBlur={(e) => { const v = e.target.value.trim() || null; if (v !== (site?.rules.notes ?? null)) void run(setSiteRules({ notes: v })); }} />
          </label>
        </Box>
        <Box title={t("site.terrain")}>
          <OptField label={t("site.slope_pct")} kind="num" value={site?.terrain?.slope_pct} disabled={!canEdit} testId="site-slope"
            onCommit={(v) => run({ tool: "set_terrain", args: { slope_pct: v, slope_direction_deg: v == null ? null : site?.terrain?.slope_direction_deg ?? 180 } })} />
          <OptField label={t("site.slope_dir")} kind="num" value={site?.terrain?.slope_direction_deg} disabled={!canEdit || site?.terrain?.slope_pct == null}
            onCommit={(v) => run({ tool: "set_terrain", args: { slope_pct: site?.terrain?.slope_pct ?? null, slope_direction_deg: v } })} />
          <p className="text-xs text-slate-500">{t("site.terrain_help")}</p>
        </Box>
        <Box title={t("site.sun")}>
          {site?.latitude_deg == null || site?.longitude_deg == null ? <p className="text-xs text-slate-500">{t("site.sun_needs_location")}</p> : (
            <div className="text-xs space-y-1" data-testid="site-sun">
              <div className="flex gap-1">
                <input type="date" className="border rounded px-1" value={sunAt.date} onChange={(e) => setSunAt({ ...sunAt, date: e.target.value })} />
                <input type="time" className="border rounded px-1" value={sunAt.time} onChange={(e) => setSunAt({ ...sunAt, time: e.target.value })} />
              </div>
              <label className="flex justify-between">{t("site.utc_offset")}<input type="number" className="w-16 border rounded px-1 text-right" value={sunAt.offset} onChange={(e) => setSunAt({ ...sunAt, offset: Number(e.target.value) || 0 })} /></label>
              {sun && <div>{t("site.sun_value", { az: sun.azimuth_deg, el: sun.elevation_deg })}</div>}
              <div className="text-slate-500">{t("site.sun_source")}</div>
            </div>
          )}
        </Box>
        <Box title={`${t("site.warnings")} (${siteIssues.length})`}>
          <div data-testid="site-warnings"><IssueList issues={siteIssues} /></div>
        </Box>
      </aside>
      <div className="relative flex-1 min-w-0">
        {mode && (
          <div className="absolute left-2 top-2 z-10 rounded border bg-white/95 px-2 py-1 text-xs shadow" data-testid="site-draw-bar">
            {t(mode === "boundary" ? "site.drawing_boundary" : "site.drawing_area", { n: draftPts.length })}{" "}
            <button className="border rounded px-2 ml-1 disabled:opacity-40" disabled={draftPts.length < 3} onClick={() => void finishDraw()} data-testid="site-draw-finish">{t("site.finish")}</button>
            <button className="border rounded px-2 ml-1" onClick={() => { setMode(null); setDraftPts([]); }}>{t("site.cancel")}</button>
          </div>
        )}
        {!res && !mode && <div className="absolute left-2 top-2 z-10 rounded border bg-amber-50 px-2 py-1 text-xs" data-testid="site-empty">{t("site.empty")}</div>}
        <svg ref={svgRef} viewBox={`${b.x} ${-(b.y + b.h)} ${b.w} ${b.h}`} className="h-full w-full bg-[#f4f7f1] select-none" style={{ touchAction: "none" }} data-testid="site-svg"
          onPointerDown={(e) => { if (mode && e.button === 0) setDraftPts((d) => [...d, toWorld(e)]); }}
          onPointerMove={(e) => { if (drag) { const p = toWorld(e); setDrag({ ...drag, d: { x: p.x - drag.from.x, y: p.y - drag.from.y } }); } }}
          onPointerUp={() => void onUp()} onPointerLeave={() => setDrag(null)}>
          {site && site.boundary.length >= 3 && (
            <polygon points={pts(site.boundary)} fill="#e3efd9" stroke="#15803d" strokeWidth={font * 0.15} strokeDasharray={`${font * 0.8} ${font * 0.3} ${font * 0.15} ${font * 0.3}`} data-testid="site-boundary" />
          )}
          {site?.building_areas.map((a) => (
            <polygon key={a.id} points={pts(a.polygon)} fill="none" stroke="#2563eb" strokeWidth={font * 0.1} strokeDasharray={`${font * 0.5} ${font * 0.3}`} data-testid={`site-area-${a.id}`} />
          ))}
          {res?.buildings.map((x) => {
            const dd = drag?.id === x.id ? drag.d : { x: 0, y: 0 };
            const poly = x.polygon.map((p) => ({ x: p.x + dd.x, y: p.y + dd.y }));
            const c = centroid(poly);
            const bad = x.inside_boundary === false || x.inside_building_area === false;
            return (
              <g key={x.id} data-testid={`site-building-${x.id}`}>
                <polygon points={pts(poly)} fill={x.is_main ? "#c9a46b" : "#d6d3d1"} stroke={sel === x.id ? "#d97706" : bad ? "#b91c1c" : "#1f2937"} strokeWidth={font * (sel === x.id ? 0.25 : 0.12)}
                  className={canEdit ? "cursor-move" : "cursor-pointer"}
                  onPointerDown={(e) => { if (mode) return; e.stopPropagation(); setSel(x.id); if (canEdit) { (e.target as Element).setPointerCapture?.(e.pointerId); setDrag({ id: x.id, from: toWorld(e), d: { x: 0, y: 0 } }); } }} />
                <text x={c.x} y={-c.y} fontSize={font} textAnchor="middle" pointerEvents="none" fontWeight="bold">{x.is_main ? t("site.main_building") : x.name}</text>
              </g>
            );
          })}
          {!drag && res && [...res.buildings.map((x) => x.boundary_distance).filter((d) => d != null), ...res.distances].map((d, i) => d && !d.overlaps && d.distance_mm > 0 && (
            <g key={i} data-testid="site-distance" pointerEvents="none">
              <line x1={d.a.x} y1={-d.a.y} x2={d.b.x} y2={-d.b.y} stroke="#b45309" strokeWidth={font * 0.08} strokeDasharray={`${font * 0.3} ${font * 0.2}`} />
              <text x={(d.a.x + d.b.x) / 2} y={-(d.a.y + d.b.y) / 2 - font * 0.3} fontSize={font * 0.8} textAnchor="middle" fill="#92400e">{fmtMm(d.distance_mm)}</text>
            </g>
          ))}
          {draftPts.length > 0 && <polyline points={pts(draftPts)} fill="none" stroke={mode === "area" ? "#2563eb" : "#15803d"} strokeWidth={font * 0.15} />}
          {draftPts.map((p, i) => <circle key={i} cx={p.x} cy={-p.y} r={font * 0.25} fill="#0f172a" />)}
          <g transform={`translate(${b.x + b.w - font * 3} ${-(b.y + b.h) + font * 3.5}) rotate(${north})`} data-testid="site-north" pointerEvents="none">
            <polygon points={`0,${-font * 2} ${-font * 0.8},${font * 1.2} 0,${font * 0.6} ${font * 0.8},${font * 1.2}`} fill="#111827" />
            <text y={-font * 2.3} fontSize={font} textAnchor="middle" fontWeight="bold">N</text>
          </g>
          {sun && sun.elevation_deg > 0 && (() => {
            const cx = b.x + b.w - font * 3, cy = (b.y + b.h) - font * 9, r = font * 2.5;
            const a = ((sun.azimuth_deg + north) * Math.PI) / 180;
            return <g pointerEvents="none" data-testid="site-sun-arrow"><line x1={cx + Math.sin(a) * r} y1={-(cy + Math.cos(a) * r)} x2={cx} y2={-cy} stroke="#f59e0b" strokeWidth={font * 0.2} /><circle cx={cx + Math.sin(a) * r} cy={-(cy + Math.cos(a) * r)} r={font * 0.5} fill="#fbbf24" /></g>;
          })()}
          <g data-testid="site-scale" pointerEvents="none">
            <rect x={b.x + font} y={-b.y - font * 1.5} width={bar / 2} height={font * 0.4} fill="#111827" />
            <rect x={b.x + font + bar / 2} y={-b.y - font * 1.5} width={bar / 2} height={font * 0.4} fill="#fff" stroke="#111827" strokeWidth={font * 0.05} />
            <text x={b.x + font} y={-b.y - font * 1.8} fontSize={font * 0.8}>0</text>
            <text x={b.x + font + bar} y={-b.y - font * 1.8} fontSize={font * 0.8} textAnchor="end">{bar / 1000} m</text>
          </g>
        </svg>
      </div>
    </div>
  );
}

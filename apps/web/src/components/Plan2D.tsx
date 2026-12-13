"use client";
import { t as tr, t as tl } from "@/i18n";
import { useEffect, useRef, useState } from "react";
import { useStore } from "@/lib/store";
import {
  allOpenings, allWalls, constrainAxis, dragOffset, fmtM2, fmtMm, openingPlanRect, planViewBounds, polygonCentroid, profileWidth,
  projectOnWall, snapPoint, wallDir, wallLength, wallPlanRect,
} from "@/lib/geometry";
import FixturePlan2D from "./Fixtures2D";
import { roomCenter } from "./Fixtures";
import { addBeam, addColumn, addFixture, addInteriorWall, moveOpening, removeWall, removeWallMessage } from "@/lib/tools";
import { isUserMember, planLine, sectionsFor } from "@/lib/structure";
import { planFloors, type PlanFloor } from "@/lib/loft";
import { LoftLegend, LoftOutlineOnGround, LoftPlanLayer, TerraceRoofPlan } from "./LoftPlan2D";

const pts = (poly: [number, number][]) => poly.map(([x, y]) => `${x},${-y}`).join(" ");

export default function Plan2D() {
  const { spec, model, library, selection, select, runTool, mock, role, busy, showRoof, setShowRoof, ask, placing, setPlacing, structTool, setStructTool } = useStore();
  const [showStructPlan, setShowStructPlan] = useState(false);
  const [floorSel, setFloorSel] = useState<PlanFloor>("ground");
  const [beamFirst, setBeamFirst] = useState<{ x: number; y: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<{ id: string; offset: number; grab: number } | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [first, setFirst] = useState<{ x: number; y: number } | null>(null);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") { setFirst(null); setDrawing(false); setBeamFirst(null); useStore.getState().setPlacing(null); useStore.getState().setStructTool(null); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  if (!spec) return null;
  const canEdit = role !== "viewer" && !mock;
  const b = planViewBounds(spec, model, 900);
  const rooms = spec.floors.flatMap((f) => f.rooms);
  const roomArea = new Map((model?.rooms ?? []).map((r) => [r.room_id, r.area_m2]));
  const selWall = selection?.kind === "wall" ? allWalls(spec).find((w) => w.id === selection.id) : undefined;
  const walls = allWalls(spec);
  const openings = allOpenings(spec);
  const font = Math.max(b.w, b.h) / 55;
  const floors = planFloors(model);
  const loft = model?.loft ?? null;
  const onLoft = floorSel === "loft" && !!loft;
  const shownWalls = onLoft ? walls.filter((w) => w.kind === "exterior") : walls;

  const toWorld = (e: React.PointerEvent): { x: number; y: number } => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: p.x, y: -p.y };
  };

  const drawPoint = (e: React.PointerEvent) => {
    const raw = snapPoint(spec, toWorld(e));
    return first ? constrainAxis(first, raw) : raw;
  };
  const onDrawClick = (e: React.PointerEvent) => {
    const p = drawPoint(e);
    if (!first) { setFirst(p); setCursor(p); return; }
    if (Math.hypot(p.x - first.x, p.y - first.y) < 300) return; // liian lyhyt
    const c = addInteriorWall(first, p);
    setFirst(null); setDrawing(false); setCursor(null);
    void runTool(c.tool, c.args);
  };
  const place = async (at: { x: number; y: number }) => {
    if (!placing) return;
    const before = new Set((useStore.getState().model?.fixtures ?? []).map((f) => f.fixture_id));
    const c = addFixture({ kind: placing.kind, product_ref: placing.product_ref, room_id: placing.room_id, x_mm: Math.round(at.x / 10) * 10, y_mm: Math.round(at.y / 10) * 10 });
    setPlacing(null);
    const ok = await runTool(c.tool, c.args);
    const added = ok ? useStore.getState().model?.fixtures?.find((f) => !before.has(f.fixture_id)) : undefined;
    if (added) select({ kind: "fixture", id: added.fixture_id });
  };
  const defSection = (use: string, prefer: string) => { const l = sectionsFor(library, use); return (l.find((x) => x.id === prefer) ?? l[0])?.id ?? null; };
  const structClick = async (at: { x: number; y: number }) => {
    const p = { x: Math.round(at.x / 10) * 10, y: Math.round(at.y / 10) * 10 };
    const before = new Set([...(spec.columns ?? []), ...(spec.beams ?? [])].map((m) => m.id));
    let c;
    if (structTool === "column") {
      const sec = defSection("column", "gl30c-140x140");
      if (!sec) return;
      c = addColumn(p.x, p.y, sec);
    } else {
      if (!beamFirst) { setBeamFirst(p); setCursor(p); return; }
      const q = constrainAxis(beamFirst, p);
      if (Math.hypot(q.x - beamFirst.x, q.y - beamFirst.y) < 300) return;
      const sec = defSection("beam", "gl30c-90x270");
      if (!sec) return;
      c = addBeam(beamFirst, q, sec);
      setBeamFirst(null);
    }
    setStructTool(null);
    if (await runTool(c.tool, c.args)) {
      const s2 = useStore.getState().spec;
      const added = [...(s2?.columns ?? []), ...(s2?.beams ?? [])].find((m) => !before.has(m.id));
      if (added) select({ kind: "member", id: added.id });
    }
  };
  const askRemove = (id: string) => {
    const w = spec.floors.flatMap((f) => f.walls).find((x) => x.id === id);
    const ext = w?.kind === "exterior";
    ask({
    title: tr("right.remove_wall_q", { id }),
    message: removeWallMessage(id, ext),
    confirmLabel: tr("right.remove_wall"), danger: true,
    onConfirm: () => { const c = removeWall(id, true, ext); void runTool(c.tool, c.args, { lockedEntity: w }); },
  }); };

  return (
    <div className="h-full w-full relative">
      <svg ref={svgRef} viewBox={`${b.x} ${-(b.y + b.h)} ${b.w} ${b.h}`} className="h-full w-full bg-white select-none"
        style={{ touchAction: "none" }} onPointerDown={(e) => { if (e.target === e.currentTarget) select(null); }}>
        {!onLoft && spec.terraces.map((tr) => {
          const sel = selection?.kind === "terrace" && selection.id === tr.id;
          const c = polygonCentroid(tr.polygon);
          const area = model?.terraces.find((x) => x.terrace_id === tr.id)?.area_m2;
          return (
            <g key={tr.id} data-terrace={tr.id}>
              <polygon points={pts(tr.polygon.map((p) => [p.x, p.y] as [number, number]))} fill="#d9c3a5" fillOpacity={0.7}
                stroke={sel ? "#d97706" : "#8a6d4b"} strokeWidth={sel ? font * 0.25 : font * 0.1} className="cursor-pointer"
                onPointerDown={(e) => { if (drawing) return; e.stopPropagation(); select({ kind: "terrace", id: tr.id }); }} />
              <text x={c.x} y={-c.y} fontSize={font} textAnchor="middle" fill="#5b4527" pointerEvents="none">{tl("cat.terrace")} {tr.id}{area != null ? ` · ${fmtM2(area)}` : ""}</text>
            </g>
          );
        })}
        {!onLoft && rooms.map((r) => {
          const c = polygonCentroid(r.polygon);
          const sel = selection?.kind === "room" && selection.id === r.id;
          return (
            <g key={r.id} data-room={r.id}>
              <polygon points={pts(r.polygon.map((p) => [p.x, p.y] as [number, number]))} fill="#fef3c7" fillOpacity={0.55}
                stroke={sel ? "#d97706" : "none"} strokeWidth={font * 0.2}
                onPointerDown={(e) => { if (drawing) return; e.stopPropagation(); select({ kind: "room", id: r.id }); }} />
              <text x={c.x} y={-c.y - font * 0.2} fontSize={font * 1.1} textAnchor="middle" fill="#1f2937" fontWeight={600} pointerEvents="none">{r.name}</text>
              <text x={c.x} y={-c.y + font * 1.1} fontSize={font} textAnchor="middle" fill="#374151" pointerEvents="none">{fmtM2(roomArea.get(r.id))}</text>
            </g>
          );
        })}
        {shownWalls.map((w) => {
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
                fillOpacity={onLoft ? 0.45 : 1} pointerEvents={onLoft ? "none" : undefined}
                onPointerDown={(e) => { if (drawing) return; e.stopPropagation(); select({ kind: "wall", id: w.id }); }} className="cursor-pointer" data-wall={w.id} />
              <text x={label.x} y={-label.y} fontSize={font} textAnchor="middle" dominantBaseline="middle" fill="#333">
                {w.id} · {fmtMm(wallLength(w))}{w.locked ? " 🔒" : ""}
              </text>
            </g>
          );
        })}
        {onLoft && loft && <LoftPlanLayer spec={spec} loft={loft} font={font} selectedRoom={null} onSelectRoom={() => undefined} />}
        {!onLoft && loft && <LoftOutlineOnGround loft={loft} font={font} />}
        {!onLoft && openings.map((o) => {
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
                  if (drawing) return;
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
                  {o.width_mm} mm · {tr("plan.offset")} {Math.round(live.offset_mm)} mm
                </text>
              )}
            </g>
          );
        })}
        {showStructPlan && (model?.structure?.members ?? []).map((m) => {
          const l = planLine(m);
          return l ? <line key={m.id} x1={l.x1} y1={-l.y1} x2={l.x2} y2={-l.y2} stroke="#92400e" strokeWidth={font * 0.08} strokeDasharray={`${font * 0.5} ${font * 0.35}`} pointerEvents="none" data-struct-line={m.kind} /> : null;
        })}
        {!onLoft && (model?.structure?.members ?? []).filter(isUserMember).map((m) => {
          const on = selection?.kind === "member" && selection.id === m.id;
          const pick = (e: React.PointerEvent) => { if (drawing || structTool) return; e.stopPropagation(); select({ kind: "member", id: m.id }); };
          if (m.kind === "column") {
            const w = m.render_width_mm ?? 140, h = m.render_height_mm ?? 140;
            return (
              <g key={m.id} data-member={m.id}>
                <rect x={m.start.x - w / 2} y={-(m.start.y + h / 2)} width={w} height={h} fill="#8a6a43" stroke={on ? "#d97706" : "#3b2a14"} strokeWidth={on ? font * 0.25 : font * 0.1} className="cursor-pointer" onPointerDown={pick} />
                <text x={m.start.x + w} y={-m.start.y - h} fontSize={font * 0.8} fill="#3b2a14" pointerEvents="none">{m.id}</text>
              </g>
            );
          }
          const w = m.render_width_mm ?? 90, mx = (m.start.x + m.end.x) / 2, my = (m.start.y + m.end.y) / 2;
          return (
            <g key={m.id} data-member={m.id}>
              <line x1={m.start.x} y1={-m.start.y} x2={m.end.x} y2={-m.end.y} stroke={on ? "#d97706" : "#6b4f2c"} strokeWidth={Math.max(w, font * 0.3)} strokeLinecap="butt" className="cursor-pointer" onPointerDown={pick} />
              <text x={mx} y={-my - font * 0.6} fontSize={font * 0.8} textAnchor="middle" fill="#3b2a14" pointerEvents="none">{m.id}</text>
            </g>
          );
        })}
        {!onLoft && (model?.fixtures ?? []).map((f) => <FixturePlan2D key={f.fixture_id} f={f} font={font} toWorld={toWorld} canEdit={canEdit} drawing={drawing || !!placing} />)}
        {showRoof && model?.roof?.lines.map((l) => (
          <line key={l.id} x1={l.start.x} y1={-l.start.y} x2={l.end.x} y2={-l.end.y} pointerEvents="none"
            stroke={l.kind === "ridge" ? "#7f1d1d" : l.kind === "valley" ? "#1d4ed8" : "#78350f"}
            strokeWidth={font * (l.kind === "ridge" ? 0.18 : 0.12)} strokeDasharray={`${font * 0.9} ${font * 0.5}`} data-roof-line={l.kind} />
        ))}
        {showRoof && !onLoft && (model?.terrace_roofs?.length ?? 0) > 0 && <TerraceRoofPlan roofs={model!.terrace_roofs} font={font} />}
        {!onLoft && model?.joints.filter((j) => j.kind === "x_joint").map((j) => (
          <circle key={j.id} cx={j.position.x} cy={-j.position.y} r={font * 0.7} fill="none" stroke="#c026d3" strokeWidth={font * 0.15} pointerEvents="none" />
        ))}
        {first && cursor && <line x1={first.x} y1={-first.y} x2={cursor.x} y2={-cursor.y} stroke="#059669" strokeWidth={font * 0.3} strokeDasharray={`${font} ${font * 0.5}`} pointerEvents="none" />}
        {first && <circle cx={first.x} cy={-first.y} r={font * 0.5} fill="#059669" pointerEvents="none" />}
        {placing && canEdit && (
          <rect x={b.x} y={-(b.y + b.h)} width={b.w} height={b.h} fill="transparent" className="cursor-crosshair" data-testid="place-layer"
            onPointerMove={(e) => setCursor(toWorld(e))} onPointerDown={(e) => { e.stopPropagation(); void place(toWorld(e)); }} />
        )}
        {placing && cursor && <circle cx={cursor.x} cy={-cursor.y} r={font * 0.8} fill="none" stroke="#059669" strokeWidth={font * 0.2} pointerEvents="none" />}
        {structTool && canEdit && (
          <rect x={b.x} y={-(b.y + b.h)} width={b.w} height={b.h} fill="transparent" className="cursor-crosshair" data-testid="struct-layer"
            onPointerMove={(e) => setCursor(toWorld(e))} onPointerDown={(e) => { e.stopPropagation(); void structClick(toWorld(e)); }} />
        )}
        {beamFirst && cursor && structTool === "beam" && <line x1={beamFirst.x} y1={-beamFirst.y} x2={cursor.x} y2={-cursor.y} stroke="#6b4f2c" strokeWidth={font * 0.3} strokeDasharray={`${font} ${font * 0.5}`} pointerEvents="none" />}
        {drawing && (
          <rect x={b.x} y={-(b.y + b.h)} width={b.w} height={b.h} fill="transparent" className="cursor-crosshair" data-testid="draw-layer"
            onPointerMove={(e) => setCursor(drawPoint(e))} onPointerDown={onDrawClick} />
        )}
      </svg>
      <div className="absolute right-2 top-2 flex flex-col items-end gap-1 text-xs">
        {floors.length > 1 && (
          <div className="bg-white/90 border rounded flex overflow-hidden" role="group" aria-label={tr("loft.floor_select")} data-testid="plan-floor-select">
            {floors.map((f) => (
              <button key={f} data-testid={`plan-floor-${f}`} aria-pressed={(onLoft ? "loft" : "ground") === f}
                className={`px-2 py-1 ${(onLoft ? "loft" : "ground") === f ? "bg-emerald-700 text-white" : ""}`}
                onClick={() => { setFloorSel(f); setDrawing(false); setFirst(null); }}>
                {tr(f === "loft" ? (loft?.kind === "half_storey" ? "loft.floor_upper" : "loft.floor_loft") : "loft.floor_ground")}
              </button>
            ))}
          </div>
        )}
        {onLoft && loft && <LoftLegend loft={loft} />}
        <label className="bg-white/90 border rounded px-2 py-1 flex items-center gap-1"><input type="checkbox" checked={showRoof} onChange={(e) => setShowRoof(e.target.checked)} />{tr("plan.roof_outline")}</label>
        {(model?.structure?.members.some((m) => m.source === "roof") ?? false) && (
          <label className="bg-white/90 border rounded px-2 py-1 flex items-center gap-1"><input type="checkbox" data-testid="plan-structure-toggle" checked={showStructPlan} onChange={(e) => setShowStructPlan(e.target.checked)} />{tr("struct.plan_toggle")}</label>
        )}
        {canEdit && !onLoft && (
          <button data-testid="draw-wall" disabled={busy} onClick={() => { setDrawing((d) => !d); setFirst(null); setCursor(null); }}
            className={`border rounded px-2 py-1 disabled:opacity-40 ${drawing ? "bg-emerald-700 text-white" : "bg-white/90"}`}>
            {drawing ? tr("plan.cancel_draw") : tr("plan.draw_wall")}
          </button>
        )}
        {canEdit && selWall && (
          <button data-testid="remove-wall" disabled={busy} onClick={() => askRemove(selWall.id)} className="border border-red-300 text-red-700 bg-white/90 rounded px-2 py-1 disabled:opacity-40">
            {tr("plan.remove_wall", { id: selWall.id })}
          </button>
        )}
      </div>
      {placing && (
        <div className="absolute left-1/2 -translate-x-1/2 top-2 text-xs bg-emerald-50 border border-emerald-400 rounded px-2 py-1 flex items-center gap-2" data-testid="place-hint">
          <span>{tl("plan.napsauta_pohjakuvassa_paikka")} {placing.label}</span>
          <button className="border rounded px-1.5 py-0.5 bg-white" data-testid="place-center" onClick={() => void place(roomCenter(spec, placing.room_id))}>{tl("plan.aseta_huoneen_keskelle")}</button>
          <button className="border rounded px-1.5 py-0.5 bg-white" onClick={() => setPlacing(null)}>{tl("common.cancel")}</button>
        </div>
      )}
      {structTool && (
        <div className="absolute left-1/2 -translate-x-1/2 top-2 text-xs bg-emerald-50 border border-emerald-400 rounded px-2 py-1 flex items-center gap-2" data-testid="struct-hint">
          <span>{structTool === "column" ? tr("struct.click_column") : beamFirst ? tr("struct.click_beam2") : tr("struct.click_beam1")}</span>
          <button className="border rounded px-1.5 py-0.5 bg-white" onClick={() => { setStructTool(null); setBeamFirst(null); }}>{tl("common.cancel")}</button>
        </div>
      )}
      {drawing && (
        <div className="absolute left-1/2 -translate-x-1/2 top-2 text-xs bg-emerald-50 border border-emerald-400 rounded px-2 py-1" data-testid="draw-hint">
          {first ? tr("plan.tap_second") : tr("plan.tap_first")}
        </div>
      )}
      <div className="absolute left-2 bottom-2 text-xs bg-white/90 rounded px-2 py-1 border">
        {tr("plan.drag_hint")}{mock ? ` (${tr("plan.needs_server")})` : ""}. {tr("plan.dims_mm")}
      </div>
    </div>
  );
}

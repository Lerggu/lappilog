"use client";
import { fmtNumber, t } from "@/i18n";
import { useState, type ReactNode } from "react";
import { useStore } from "@/lib/store";
import { allOpenings, allWalls, fmtM2, fmtMm, profileWidth, wallLength } from "@/lib/geometry";
import { addOpening, removeOpening, setCornerType, setLock, setLogProfile, updateDimensions, updateOpening, type ToolCall } from "@/lib/tools";
import { CORNER_OPTIONS, cornerGlyph } from "@/lib/corners";
import { NumField } from "./ui";
import { FixtureEditor, FixturesSection, OpeningProducts } from "./Fixtures";
import { FinishSection, RoofMaterialSection } from "./FinishRoof";
import { issueHint, issueSelection, issueTitle } from "@/lib/issues";
import { CostsView, FinishQuantities, CuttingPlanView } from "./Materials";
import { MemberEditor, StructureSection } from "./StructurePanel";
import { LoftSection } from "./LoftPanel";
import { NewBuildingSection, RoofSection, RoomsSection, TerraceEditor, TerracesSection } from "./PhaseTwoPanels";
import { removeWall, removeWallMessage } from "@/lib/tools";
import type { CornerType, Issue } from "@/types";

function Section({ title, children, open = true }: { title: string; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="border-b">
      <summary className="px-3 py-2 font-medium cursor-pointer select-none bg-slate-50 hover:bg-slate-100">{title}</summary>
      <div className="p-3">{children}</div>
    </details>
  );
}

const SEV: Record<string, { cls: string; label: string }> = {
  info: { cls: "bg-sky-50 border-sky-300 text-sky-900", label: "sev.info" },
  warning: { cls: "bg-amber-50 border-amber-300 text-amber-900", label: "sev.warning" },
  error: { cls: "bg-red-50 border-red-400 text-red-900", label: "sev.error" },
  blocks_production: { cls: "bg-orange-50 border-orange-400 text-orange-900", label: "sev.blocks_production" },
};

export function IssueList({ issues }: { issues: Issue[] }) {
  const select = useStore((s) => s.select);
  if (!issues.length) return <p className="text-sm text-slate-500">{t("right.no_warnings")}</p>;
  return (
    <ul className="space-y-1" data-testid="issue-list">
      {issues.map((i, k) => {
        const title = issueTitle(i), hint = issueHint(i), target = issueSelection(i.entity_id);
        return (
          <li key={k} className={`border rounded px-2 py-1 text-xs ${SEV[i.severity].cls}`} data-issue={i.code}>
            <span className="font-semibold">{t(SEV[i.severity].label)}</span> <span className="opacity-70">{i.code}</span>
            {title && <div className="font-medium">{title}</div>}
            <div>{i.message}</div>
            {hint && <div className="opacity-80" data-testid="issue-hint">{t("right.hint")}: {hint}</div>}
            {i.entity_id && (target
              ? <button className="underline opacity-80" onClick={() => select(target)}>{i.entity_id}</button>
              : <span className="opacity-70">{i.entity_id}</span>)}
          </li>
        );
      })}
    </ul>
  );
}

function LockButton({ locked, onToggle, disabled }: { locked: boolean; onToggle: () => void; disabled?: boolean }) {
  return (
    <button onClick={onToggle} disabled={disabled} data-testid="lock-toggle"
      className="border rounded px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-40">{locked ? `🔓 ${t("right.unlock")}` : `🔒 ${t("right.lock")}`}</button>
  );
}

function AddOpening({ wallId, length }: { wallId: string; length: number }) {
  const runTool = useStore((s) => s.runTool);
  const busy = useStore((s) => s.busy);
  const [offset, setOffset] = useState(Math.max(0, Math.round(length / 2 - 600)));
  return (
    <div className="border-t pt-2 mt-2 space-y-1">
      <NumField label={t("right.new_offset")} value={offset} onCommit={setOffset} step={50} />
      <div className="flex gap-2">
        <button disabled={busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => { const c = addOpening("window", wallId, offset); void runTool(c.tool, c.args); }}>+ {t("right.window")}</button>
        <button disabled={busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => { const c = addOpening("door", wallId, offset); void runTool(c.tool, c.args); }}>+ {t("right.door")}</button>
      </div>
    </div>
  );
}

function Selected() {
  const { selection, model, spec, library, runTool, ask, role, mock, busy } = useStore();
  if (!selection || !model || !spec) return <p className="text-sm text-slate-500">{t("right.select_hint")}</p>;
  const call = (c: ToolCall, locked?: { locked: boolean }) => runTool(c.tool, c.args, { lockedEntity: locked });

  if (selection.kind === "log") {
    const l = model.logs.find((x) => x.id === selection.id);
    if (!l) return <p className="text-sm">{t("right.log_missing")}</p>;
    return (
      <div className="text-sm space-y-1">
        <div className="text-lg font-semibold">{t("right.log")} #{l.number}</div>
        <dl className="grid grid-cols-2 gap-x-2">
          <dt>{t("right.id")}</dt><dd className="text-right break-all">{l.id}</dd>
          <dt>{t("right.wall")}</dt><dd className="text-right">{l.wall_id}</dd>
          <dt>{t("right.course")}</dt><dd className="text-right">{l.course + 1}</dd>
          <dt>{t("right.profile")}</dt><dd className="text-right break-all">{l.profile_id}</dd>
          <dt>{t("right.length")}</dt><dd className="text-right">{fmtMm(l.length_mm)}</dd>
          <dt>{t("right.volume")}</dt><dd className="text-right">{l.volume_m3.toFixed(4)} m³</dd>
          <dt>{t("right.assembly")}</dt><dd className="text-right">{l.assembly_order}</dd>
          <dt>{t("right.weight")}</dt><dd className="text-right">{l.weight_kg == null ? "–" : `${l.weight_kg} kg`}</dd>
        </dl>
        <div className="font-medium mt-2">{t("right.machining")} ({l.machining?.length ?? 0})</div>
        {l.machining?.length ? (
          <ul className="text-xs list-disc pl-4">
            {l.machining.map((m) => <li key={m.id}>{m.kind} @ {m.position_mm} mm{m.length_mm ? `, ${m.length_mm} mm` : ""}</li>)}
          </ul>
        ) : <p className="text-xs text-slate-500">{t("right.no_machining")}</p>}
        <div className="font-medium mt-2">{t("right.qr")}</div>
        <code className="text-xs break-all block bg-slate-100 rounded p-1">{l.qr_payload}</code>
      </div>
    );
  }
  if (selection.kind === "fixture") return <FixtureEditor key={selection.id} id={selection.id} />;
  if (selection.kind === "member") return <MemberEditor key={selection.id} id={selection.id} />;
  if (selection.kind === "terrace") return <TerraceEditor key={selection.id} id={selection.id} />;
  if (selection.kind === "room") {
    const r = model.rooms.find((x) => x.room_id === selection.id);
    if (!r) return <p className="text-sm">{t("right.room_missing")}</p>;
    return (
      <div className="text-sm space-y-1" data-testid="room-detail">
        <div className="text-lg font-semibold">{r.name}</div>
        <div>{r.function ?? t("right.no_use")} · {r.room_id}</div>
        <div>{t("right.area")} {fmtNumber(r.area_m2, { maximumFractionDigits: 2 })} m² · {t("right.perimeter")} {fmtMm(r.perimeter_mm)}</div>
      </div>
    );
  }
  if (selection.kind === "wall") {
    const w = allWalls(spec).find((x) => x.id === selection.id);
    if (!w) return null;
    return (
      <div className="text-sm space-y-2">
        <div className="text-lg font-semibold flex items-center gap-2">{t("right.wall")} {w.id} {w.locked && <span title={t("right.locked_cap")}>🔒</span>}
          <LockButton locked={w.locked} onToggle={() => call(setLock("wall", w.id, !w.locked), w.locked ? w : undefined)} />
        </div>
        <div>{w.kind === "exterior" ? t("right.exterior") : t("right.interior")}</div>
        <label className="block">{t("right.log_profile")}
          <select className="block w-full border rounded px-1 py-1 mt-0.5" value={w.profile_id}
            onChange={(e) => call(setLogProfile(w.id, e.target.value), w)}>
            {library?.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {!library?.profiles.some((p) => p.id === w.profile_id) && <option value={w.profile_id}>{w.profile_id}</option>}
          </select>
        </label>
        <div>{t("right.thickness")} {fmtMm(profileWidth(library, w.profile_id))}</div>
        {(
          <button data-testid="remove-wall-panel" disabled={busy || mock || role === "viewer"} className="text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50 disabled:opacity-40"
            onClick={() => ask({ title: t("right.remove_wall_q", { id: w.id }), message: removeWallMessage(w.id, w.kind === "exterior"), confirmLabel: t("right.remove_wall"), danger: true,
              onConfirm: () => { const c = removeWall(w.id, true, w.kind === "exterior"); void runTool(c.tool, c.args, { lockedEntity: w }); } })}>{t("right.remove_wall")}</button>
        )}
        {w.kind === "exterior" && <AddOpening key={w.id} wallId={w.id} length={wallLength(w)} />}
      </div>
    );
  }
  const o = allOpenings(spec).find((x) => x.id === selection.id);
  if (!o) return null;
  return (
    <div className="text-sm space-y-1">
      <div className="text-lg font-semibold flex items-center gap-2">{o.kind === "door" ? t("right.door") : t("right.window")} {o.id} {o.locked && <span title={t("right.locked_cap")}>🔒</span>}
        <LockButton locked={o.locked} onToggle={() => call(setLock("opening", o.id, !o.locked), o.locked ? o : undefined)} />
      </div>
      <NumField label={t("right.offset")} value={o.offset_mm} onCommit={(v) => call(updateOpening(o.id, { offset_mm: v }), o)} />
      <NumField label={t("right.width")} value={o.width_mm} onCommit={(v) => call(updateOpening(o.id, { width_mm: v }), o)} />
      <NumField label={t("right.height")} value={o.height_mm} onCommit={(v) => call(updateOpening(o.id, { height_mm: v }), o)} />
      <NumField label={t("right.sill")} value={o.sill_mm} onCommit={(v) => call(updateOpening(o.id, { sill_mm: v }), o)} />
      <button className="mt-2 text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50"
        onClick={() => call(removeOpening(o.id), o)}>{t("right.remove_opening")}</button>
      <OpeningProducts key={o.id} o={o} />
    </div>
  );
}

function CornerIcon({ id }: { id: CornerType }) {
  const g = cornerGlyph(id);
  return (
    <svg viewBox="-2 -2 44 44" width={36} height={36} aria-hidden="true" className="shrink-0">
      {g.fills.map((f, i) => (
        <polygon key={i} points={f.points} fill={f.tone === "a" ? "#d6a868" : "#b98546"} stroke="#5b3d16" strokeWidth={0.8} />
      ))}
      {g.lines.map((l, i) => (
        <path key={`l${i}`} d={l.d} fill="none" stroke="#5b3d16" strokeWidth={0.9} strokeDasharray={l.dashed ? "2 1.5" : undefined} />
      ))}
    </svg>
  );
}

/** Nurkkatyypin valitsin (D-007). Kutsuu set_corner_type-työkalua; lukittu corner_type vaatii vahvistuksen. */
export function CornerSelector() {
  const { spec, runTool, busy, mock } = useStore();
  if (!spec) return null;
  const locked = spec.locked_fields.includes("corner_type");
  return (
    <div role="radiogroup" aria-label={t("right.corner")} data-testid="corner-selector" className="space-y-1">
      {CORNER_OPTIONS.map((o) => {
        const active = spec.corner_type === o.id;
        return (
          <button key={o.id} role="radio" aria-checked={active} disabled={busy || mock} data-corner={o.id}
            onClick={() => { if (!active) { const c = setCornerType(o.id); void runTool(c.tool, c.args, { lockedEntity: { locked } }); } }}
            className={`w-full flex items-center gap-2 text-left border rounded px-2 py-1 disabled:opacity-60 ${active ? "border-amber-600 bg-amber-50" : "hover:bg-slate-50"}`}>
            <CornerIcon id={o.id} />
            <span className="text-sm">
              <span className="font-medium">{o.label}</span>{active && <span className="text-xs text-amber-800"> · {t("settings.selected")}</span>}
              <span className="block text-xs text-slate-600">{o.description}</span>
            </span>
          </button>
        );
      })}
      <p className="text-xs text-slate-500">
        {spec.corner_type === "cross" ? `${t("right.corner_overhang", { mm: spec.corner_overhang_mm })} ` : `${t("right.corner_flat")} `}
        {t("right.corner_note")}
      </p>
    </div>
  );
}

export default function RightPanel() {
  const { spec, model, runTool, select, library, mock } = useStore();
  if (!spec || !model) return <aside className="p-3 text-sm text-slate-500">{t("common.loading")}</aside>;
  const ext = allWalls(spec).filter((w) => w.kind === "exterior");
  const xs = ext.flatMap((w) => [w.start.x, w.end.x]), ys = ext.flatMap((w) => [w.start.y, w.end.y]);
  const thk = ext.length ? profileWidth(library, ext[0].profile_id) : 0;
  const outerW = xs.length ? Math.round(Math.max(...xs) - Math.min(...xs) + thk) : 0;
  const outerD = ys.length ? Math.round(Math.max(...ys) - Math.min(...ys) + thk) : 0;
  const run = (c: ToolCall) => runTool(c.tool, c.args);
  const profileIds = Array.from(new Set(allWalls(spec).map((w) => w.profile_id)));
  const openings = allOpenings(spec);
  const shaped = !!spec.footprint && spec.footprint.shape !== "rectangle";
  return (
    <aside className="h-full overflow-auto text-slate-800">
      <Section title={t("right.selection")}><Selected /></Section>
      <Section title={t("right.dims")}>
        <NumField label={t("right.outer_width")} value={outerW} disabled={shaped} onCommit={(v) => run(updateDimensions({ width_mm: v }))} />
        <NumField label={t("right.outer_depth")} value={outerD} disabled={shaped} onCommit={(v) => run(updateDimensions({ depth_mm: v }))} />
        <NumField label={t("right.target_wall")} value={spec.target_wall_height_mm} onCommit={(v) => run(updateDimensions({ target_wall_height_mm: v }))} />
        <NumField label={t("right.roof_pitch")} value={spec.roof.pitch_deg} onCommit={(v) => runTool("set_roof_pitch", { pitch_deg: v }, { lockedEntity: spec.roof })} />
        <div className="flex items-center justify-between text-sm py-0.5">
          <span>{t("tab.roof")} {spec.roof.locked ? `🔒 ${t("right.locked")}` : `(${t("right.not_locked")})`}</span>
          <LockButton locked={spec.roof.locked} onToggle={() => run(setLock("roof", undefined, !spec.roof.locked))} />
        </div>
        {shaped && <p className="text-xs text-slate-500">{t("right.shaped_note")}</p>}
        <p className="text-xs text-slate-500 mt-1">{t("right.wall_height_result")}: {model.walls.map((w) => `${w.wall_id} ${fmtMm(w.top_z_mm)}`).join(", ")}</p>
        {mock && <p className="text-xs text-amber-700 mt-1">{t("mock.edit_short")}</p>}
      </Section>
      <Section title={t("right.log_type")}>
        {(["exterior", "interior"] as const).map((kind) => {
          const ws = allWalls(spec).filter((w) => w.kind === kind);
          if (!ws.length) return null;
          const ids = Array.from(new Set(ws.map((w) => w.profile_id)));
          return (
            <label key={kind} className="block text-sm py-0.5">{t(kind === "exterior" ? "right.log_type_ext" : "right.log_type_int")}
              <select data-testid={`log-type-${kind}`} className="block w-full border rounded px-1 py-1 mt-0.5" value={ids.length === 1 ? ids[0] : ""}
                onChange={(e) => e.target.value && run(setLogProfile(kind === "exterior" ? "all_exterior" : "all_interior", e.target.value))}>
                {ids.length > 1 && <option value="">{t("right.log_type_mixed")}</option>}
                {library?.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
          );
        })}
        <p className="text-xs text-slate-500 mt-1">{t("right.log_type_hint")}</p>
      </Section>
      <Section title={`${t("tab.roof")} (${model.roof ? t("right.planes", { n: model.roof.planes.length }) : "–"})`}><RoofSection /></Section>
      <Section title={t("struct.title")}><StructureSection /></Section>
      <Section title={t("right.roofing")}><RoofMaterialSection /></Section>
      <Section title={model.loft ? `${t("loft.section")} (${fmtM2(model.loft.gross_area_m2)})` : t("loft.section")} open={!!model.loft}><LoftSection /></Section>
      <Section title={`${t("right.rooms")} (${model.rooms.length})`}><RoomsSection /></Section>
      <Section title={`${t("right.fixtures")} (${model.fixtures?.length ?? 0})`}><FixturesSection /></Section>
      <Section title={t("right.finish")}><FinishSection /></Section>
      <Section title={`${t("right.terraces")} (${spec.terraces.length})`}><TerracesSection /></Section>
      <Section title={t("right.shape")} open={false}><NewBuildingSection /></Section>
      <Section title={t("right.corner")}><CornerSelector /></Section>
      <Section title={t("right.materials")}>
        <ul className="text-sm space-y-0.5">
          {profileIds.map((id) => {
            const p = library?.profiles.find((x) => x.id === id);
            return (
              <li key={id}>{p?.name ?? id}{p && <span className="text-xs text-slate-500"> · {p.width_mm}×{p.height_mm} · {t("right.effective_rise")} {p.effective_course_height.value ?? "–"} mm ({p.effective_course_height.status})</span>}</li>
            );
          })}
        </ul>
        <p className="text-xs text-slate-500 mt-1">{t("right.species")}: {library?.profiles[0]?.species.join(" / ") || "–"} · {t("right.library")} {library?.version ?? "–"}</p>
      </Section>
      <Section title={t("right.quantities")}><FinishQuantities /></Section>
      <Section title={`${t("right.openings")} (${openings.length})`}>
        <ul className="text-sm space-y-0.5">
          {openings.map((o) => (
            <li key={o.id}><button className="hover:underline" onClick={() => select({ kind: "opening", id: o.id })}>
              {o.locked ? "🔒 " : ""}{o.id} · {o.kind === "door" ? t("right.door_lc") : t("right.window_lc")} {o.width_mm}×{o.height_mm} · {t("right.wall_lc")} {o.wall_id}
            </button></li>
          ))}
        </ul>
      </Section>
      <Section title={t("right.costs")}><CostsView /></Section>
      <Section title={t("right.waste")}><CuttingPlanView /></Section>
      <Section title={`${t("right.warnings")} (${model.issues.length})`}><IssueList issues={model.issues} /></Section>
    </aside>
  );
}

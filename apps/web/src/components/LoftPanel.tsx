"use client";
/**
 * Oikean paneelin ohjaimet: parvi / 1,5-kerros, polviseinä ja terassikatos (engine set_loft, remove_loft, set_knee_wall,
 * set_terrace_roof). Kaikki luvut tulevat mallista; muutokset kulkevat validoitujen työkalujen kautta (ei paikallista geometriaa).
 */
import { t } from "@/i18n";
import { useStore } from "@/lib/store";
import { fmtM2, fmtMm } from "@/lib/geometry";
import { loftSummary } from "@/lib/loft";
import { removeLoft, setKneeWall, setLoft, setTerraceRoof, type LoftAccessKind, type LoftKind, type LoftSide, type TerraceRoofKind } from "@/lib/tools";
import { NumField } from "./ui";

function useEditable() {
  const { role, mock, busy } = useStore();
  return { canEdit: role !== "viewer" && !mock, busy };
}

const SIDES: LoftSide[] = ["start", "end", "full"];
const ACCESS: LoftAccessKind[] = ["ladder", "stair", "none"];
const ROOF_KINDS: TerraceRoofKind[] = ["none", "extension", "shed", "gable"];

export function LoftSection() {
  const { spec, model, runTool, ask } = useStore();
  const { canEdit, busy } = useEditable();
  if (!spec || !model) return null;
  const L = spec.loft ?? null;
  const res = model.loft ?? null;
  const lockEnt = L ? { locked: !!L.locked } : null;
  const run = (c: { tool: Parameters<typeof runTool>[0]; args: Record<string, unknown> }) => void runTool(c.tool, c.args, { lockedEntity: lockEnt });
  const dis = !canEdit || busy;
  const knee = spec.knee_wall_mm ?? 0;
  return (
    <div className="text-sm space-y-1" data-testid="loft-section">
      <NumField label={t("loft.knee_wall")} value={knee} step={100} disabled={dis} testId="knee-wall"
        onCommit={(v) => { const c = setKneeWall(v); void runTool(c.tool, c.args); }} />
      {!L ? (
        <div className="flex gap-1 flex-wrap">
          <button disabled={dis} data-testid="add-loft" className="border rounded px-2 py-1 disabled:opacity-40"
            onClick={() => run(setLoft({ kind: "loft", access_kind: "ladder" }))}>{t("loft.add_loft")}</button>
          <button disabled={dis} data-testid="add-half-storey" className="border rounded px-2 py-1 disabled:opacity-40"
            onClick={() => run(setLoft({ kind: "half_storey", access_kind: "stair" }))}>{t("loft.add_half_storey")}</button>
        </div>
      ) : (
        <>
          <label className="flex items-center justify-between gap-2">
            <span>{t("loft.kind")}</span>
            <select value={L.kind} disabled={dis} className="border rounded px-1 py-0.5" data-testid="loft-kind"
              onChange={(e) => run(setLoft({ kind: e.target.value as LoftKind }))}>
              <option value="loft">{t("loft.kind_loft")}</option>
              <option value="half_storey">{t("loft.kind_half_storey")}</option>
            </select>
          </label>
          <label className="flex items-center justify-between gap-2">
            <span>{t("loft.side")}</span>
            <select value={L.side} disabled={dis} className="border rounded px-1 py-0.5" data-testid="loft-side"
              onChange={(e) => run(setLoft({ side: e.target.value as LoftSide }))}>
              {SIDES.map((s) => <option key={s} value={s}>{t(`loft.side_${s}`)}</option>)}
            </select>
          </label>
          {L.side !== "full" && (
            <NumField label={t("loft.depth")} value={L.depth_mm ?? 0} step={100} disabled={dis} testId="loft-depth" onCommit={(v) => run(setLoft({ depth_mm: v }))} />
          )}
          <NumField label={t("loft.floor_z")} value={res?.floor_z_mm ?? L.floor_z_mm ?? 0} step={50} disabled={dis} onCommit={(v) => run(setLoft({ floor_z_mm: v }))} />
          <label className="flex items-center justify-between gap-2">
            <span>{t("loft.access")}</span>
            <select value={L.access?.kind ?? "none"} disabled={dis} className="border rounded px-1 py-0.5" data-testid="loft-access"
              onChange={(e) => run(setLoft({ access_kind: e.target.value as LoftAccessKind }))}>
              {ACCESS.map((a) => <option key={a} value={a}>{t(`loft.access_${a}`)}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={L.railing} disabled={dis} data-testid="loft-railing" onChange={(e) => run(setLoft({ railing: e.target.checked }))} />
            {t("loft.railing")}{res?.railing_height_mm ? ` (${fmtMm(res.railing_height_mm)})` : ""}
          </label>
          {res && (() => {
            const s = loftSummary(res);
            return (
              <ul className="text-xs text-slate-700 space-y-0.5" data-testid="loft-summary">
                <li>{t("loft.gross_area")}: {fmtM2(s.gross)}</li>
                <li>{t("loft.zone_area", { h: 1500 })}: {fmtM2(s.usable)}</li>
                <li>{t("loft.zone_area", { h: 2200 })}: {fmtM2(s.full)}</li>
                <li>{t("loft.max_clear")}: {res.clear_height_max_mm == null ? "–" : fmtMm(res.clear_height_max_mm)}</li>
                {(res.knee_wall_mm ?? 0) > 0 && <li>{t("loft.knee_above_floor")}: {fmtMm(res.knee_height_above_floor_mm)}</li>}
                <li className="text-amber-700">{t("loft.simulated_note")}</li>
              </ul>
            );
          })()}
          <button disabled={dis} data-testid="remove-loft" className="text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50 disabled:opacity-40"
            onClick={() => ask({ title: t("loft.remove_q"), message: t("loft.remove_msg"), confirmLabel: t("loft.remove"), danger: true,
              onConfirm: () => run(removeLoft()) })}>{t("loft.remove")}</button>
        </>
      )}
    </div>
  );
}

/** Terassikatos terassieditorissa. Lappeen jatke vain räystässivulla (moottori hylkää muuten, virhe näytetään). */
export function TerraceRoofControls({ id }: { id: string }) {
  const { spec, model, runTool } = useStore();
  const { canEdit, busy } = useEditable();
  const tr = spec?.terraces.find((x) => x.id === id);
  if (!tr) return null;
  const roof = tr.roof ?? null;
  const res = model?.terrace_roofs?.find((r) => r.terrace_id === id) ?? null;
  const dis = !canEdit || busy;
  const lockEnt = roof ? { locked: !!roof.locked } : null;
  const run = (kind: TerraceRoofKind, extra: { pitch_deg?: number | null; overhang_mm?: number | null } = {}) => {
    const c = setTerraceRoof(id, kind, extra);
    void runTool(c.tool, c.args, { lockedEntity: lockEnt });
  };
  return (
    <div className="space-y-1 border-t pt-1" data-testid="terrace-roof">
      <label className="flex items-center justify-between gap-2">
        <span>{t("troof.title")}</span>
        <select value={roof?.type ?? "none"} disabled={dis} className="border rounded px-1 py-0.5" data-testid="terrace-roof-type"
          onChange={(e) => run(e.target.value as TerraceRoofKind)}>
          {ROOF_KINDS.map((k) => <option key={k} value={k}>{t(`troof.type_${k}`)}</option>)}
        </select>
      </label>
      {roof && roof.type !== "extension" && (
        <NumField label={t("troof.pitch")} value={res?.pitch_deg ?? roof.pitch_deg ?? 0} step={1} disabled={dis} onCommit={(v) => run(roof.type, { pitch_deg: v })} />
      )}
      {roof && <NumField label={t("troof.overhang")} value={roof.overhang_mm} step={50} disabled={dis} onCommit={(v) => run(roof.type, { overhang_mm: v, pitch_deg: roof.type === "extension" ? null : roof.pitch_deg })} />}
      {res && (
        <ul className="text-xs text-slate-700 space-y-0.5" data-testid="terrace-roof-summary">
          {res.type !== res.requested_type && <li className="text-amber-700">{t("troof.fallback", { type: t(`troof.type_${res.type}`) })}</li>}
          <li>{t("troof.area")}: {fmtM2(res.area_m2)} · {t("troof.posts", { n: res.posts })}</li>
          <li>{t("troof.clearance")}: {res.clear_height_mm == null ? "–" : fmtMm(res.clear_height_mm)}</li>
          <li className="text-amber-700">{t("loft.simulated_note")}</li>
        </ul>
      )}
    </div>
  );
}

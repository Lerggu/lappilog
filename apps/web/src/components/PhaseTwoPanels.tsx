"use client";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { fmtM2, fmtMm, isRectPolygon, ROOF_LINE_FI, ROOF_TYPE_FI, roofLineTotals, terraceRect } from "@/lib/geometry";
import { removeTerrace, setRoofOverhang, setRoofType, updateTerrace, createBuildingArgs, validateNewBuilding, type NewBuildingForm } from "@/lib/tools";
import type { CornerType } from "@/types";
import { CORNER_OPTIONS } from "@/lib/corners";

export function NumField({ label, value, onCommit, disabled, step = 1, testId }: { label: string; value: number; onCommit: (v: number) => void; disabled?: boolean; step?: number; testId?: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  const v = draft ?? String(value);
  const commit = () => { const n = Number((draft ?? "").replace(",", ".")); if (draft !== null && Number.isFinite(n) && n !== value) onCommit(n); setDraft(null); };
  return (
    <label className="flex items-center justify-between gap-2 text-sm py-0.5">
      <span>{label}</span>
      <input type="number" step={step} value={v} disabled={disabled} data-testid={testId} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        className="w-24 border rounded px-1 py-0.5 text-right disabled:bg-slate-100" />
    </label>
  );
}

function useEditable() {
  const { role, mock, busy } = useStore();
  return { canEdit: role !== "viewer" && !mock, busy };
}

/** Katto: tyyppi, räystäs, pulpetin korkea puoli ja lappeiden tiedot (kaikki arvot moottorin RoofResultista). */
export function RoofSection() {
  const { spec, model, runTool } = useStore();
  const { canEdit, busy } = useEditable();
  if (!spec || !model) return null;
  const roof = model.roof;
  const lines = roof ? roofLineTotals(roof.lines) : {};
  const locked = { locked: spec.roof.locked };
  return (
    <div className="text-sm space-y-1" data-testid="roof-section">
      <label className="flex items-center justify-between gap-2">
        <span>Kattotyyppi</span>
        <select aria-label="Kattotyyppi" disabled={!canEdit || busy} value={spec.roof.type} className="border rounded px-1 py-0.5"
          onChange={(e) => { const c = setRoofType(e.target.value as "gable" | "shed" | "flat"); void runTool(c.tool, c.args, { lockedEntity: locked }); }}>
          {Object.entries(ROOF_TYPE_FI).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <NumField label="Räystäs (mm)" value={spec.roof.overhang_mm} disabled={!canEdit || busy} step={50} testId="roof-overhang"
        onCommit={(v) => { const c = setRoofOverhang(v); void runTool(c.tool, c.args, { lockedEntity: locked }); }} />
      {spec.roof.type === "shed" && (
        <label className="flex items-center justify-between gap-2">
          <span>Pulpetin korkea puoli</span>
          <select aria-label="Pulpetin korkea puoli" disabled={!canEdit || busy} value={spec.roof.shed_high_side} className="border rounded px-1 py-0.5"
            onChange={(e) => { const c = setRoofType("shed", { shed_high_side: e.target.value as "min" | "max" }); void runTool(c.tool, c.args, { lockedEntity: locked }); }}>
            <option value="max">Suurempi koordinaatti ({spec.roof.ridge_axis === "y" ? "itä" : "pohjoinen"})</option>
            <option value="min">Pienempi koordinaatti ({spec.roof.ridge_axis === "y" ? "länsi" : "etelä"})</option>
          </select>
        </label>
      )}
      {roof ? (
        <>
          <dl className="grid grid-cols-2 gap-x-2 text-xs pt-1">
            <dt>Lappeiden ala</dt><dd className="text-right" data-testid="roof-area">{fmtM2(roof.area_m2)}</dd>
            <dt>Vaakaprojektio</dt><dd className="text-right">{fmtM2(roof.plan_area_m2)}</dd>
            <dt>Räystään korkeus</dt><dd className="text-right">{fmtMm(roof.eave_z_mm)}</dd>
            <dt>Harjan korkeus</dt><dd className="text-right">{fmtMm(roof.ridge_z_mm)}</dd>
            {Object.entries(lines).map(([k, v]) => (<><dt key={`${k}-d`}>{ROOF_LINE_FI[k] ?? k}</dt><dd key={`${k}-v`} className="text-right">{fmtMm(v)}</dd></>))}
          </dl>
          <table className="w-full text-xs mt-1">
            <thead><tr className="text-left text-slate-500"><th>Lape</th><th className="text-right">Kaltevuus</th><th className="text-right">Ala</th></tr></thead>
            <tbody>
              {roof.planes.map((p) => (
                <tr key={p.id} data-testid="roof-plane-row"><td>{p.id}</td><td className="text-right">{p.slope_deg.toFixed(1)}°</td><td className="text-right">{fmtM2(p.area_m2)}</td></tr>
              ))}
            </tbody>
          </table>
          {roof.rafters.length > 0 && (
            <p className="text-xs text-slate-500">Kattotuolijako (simuloitu, ei rakennelaskentaa): {roof.rafters.map((r) => `${r.wing_id}: ${r.count} kpl k${Math.round(r.spacing_mm)}`).join(", ")}.</p>
          )}
          <p className="text-xs text-orange-800">Katon geometria on luonnosarvo ({roof.status}) – estää tuotannon, ei luonnostelua.</p>
        </>
      ) : <p className="text-xs text-slate-500">Kattotuloksia ei ole.</p>}
    </div>
  );
}

export function RoomsSection() {
  const { spec, model, select, selection } = useStore();
  if (!spec || !model) return null;
  if (!model.rooms.length) return <p className="text-xs text-slate-500">Ei huoneita. Pyydä chatissa huone tai lisää työkalulla create_room.</p>;
  const total = model.rooms.reduce((s, r) => s + r.area_m2, 0);
  return (
    <div>
      <ul className="text-sm space-y-0.5" data-testid="room-list">
        {model.rooms.map((r) => (
          <li key={r.room_id}>
            <button className={`hover:underline ${selection?.kind === "room" && selection.id === r.room_id ? "font-semibold" : ""}`} onClick={() => select({ kind: "room", id: r.room_id })}>
              {r.name}{r.function ? ` (${r.function})` : ""} · {fmtM2(r.area_m2)}
            </button>
          </li>
        ))}
      </ul>
      <p className="text-xs text-slate-500 mt-1">Yhteensä {fmtM2(total)} (sisäpinnat, kuten huoneet on annettu).</p>
    </div>
  );
}

function TerraceEditor({ id }: { id: string }) {
  const { spec, model, runTool, ask } = useStore();
  const { canEdit, busy } = useEditable();
  const t = spec?.terraces.find((x) => x.id === id);
  if (!t) return null;
  const r = terraceRect(t);
  const rect = isRectPolygon(t.polygon);
  const res = model?.terraces.find((x) => x.terrace_id === id);
  const patch = (p: Partial<typeof r> & { level_mm?: number }) => {
    const base = rect ? { ...r, ...p } : { level_mm: p.level_mm };
    const c = updateTerrace(id, base);
    void runTool(c.tool, c.args);
  };
  return (
    <div className="text-sm space-y-1" data-testid="terrace-editor">
      <div className="text-lg font-semibold">Terassi {id}</div>
      {res && <div>{fmtM2(res.area_m2)} · piiri {fmtMm(res.perimeter_mm)}</div>}
      {rect ? (
        <>
          <NumField label="x (mm)" value={r.x_mm} step={50} disabled={!canEdit || busy} onCommit={(v) => patch({ x_mm: v })} />
          <NumField label="y (mm)" value={r.y_mm} step={50} disabled={!canEdit || busy} onCommit={(v) => patch({ y_mm: v })} />
          <NumField label="Leveys (mm)" value={r.width_mm} step={50} disabled={!canEdit || busy} onCommit={(v) => patch({ width_mm: v })} testId="terrace-width" />
          <NumField label="Syvyys (mm)" value={r.depth_mm} step={50} disabled={!canEdit || busy} onCommit={(v) => patch({ depth_mm: v })} />
        </>
      ) : <p className="text-xs text-slate-500">Monikulmioterassin muoto muutetaan chatissa; tässä muokataan vain korkoa.</p>}
      <NumField label="Korko (mm)" value={t.level_mm} step={50} disabled={!canEdit || busy} onCommit={(v) => patch({ level_mm: v })} />
      {res && res.materials.length > 0 && (
        <ul className="text-xs list-disc pl-4 text-slate-600">
          {res.materials.map((m) => <li key={m.item}>{m.description}: {m.quantity} {m.unit} <span className="text-slate-400">({m.status})</span></li>)}
        </ul>
      )}
      <button disabled={!canEdit || busy} className="mt-1 text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50 disabled:opacity-40" data-testid="remove-terrace"
        onClick={() => ask({ title: `Poista terassi ${id}?`, message: "Terassi poistetaan suunnitelmasta. Muutos on kumottavissa.", confirmLabel: "Poista terassi", danger: true,
          onConfirm: () => { const c = removeTerrace(id); void runTool(c.tool, c.args); } })}>Poista terassi</button>
    </div>
  );
}
export { TerraceEditor };

export function TerracesSection() {
  const { spec, model, select, selection, runTool } = useStore();
  const { canEdit, busy } = useEditable();
  const [f, setF] = useState({ x: 0, y: -3000, w: 4000, d: 3000, level: 0 });
  if (!spec || !model) return null;
  return (
    <div className="text-sm">
      <ul className="space-y-0.5" data-testid="terrace-list">
        {spec.terraces.map((t) => {
          const res = model.terraces.find((x) => x.terrace_id === t.id);
          return (
            <li key={t.id}><button className={`hover:underline ${selection?.kind === "terrace" && selection.id === t.id ? "font-semibold" : ""}`} onClick={() => select({ kind: "terrace", id: t.id })}>
              {t.id} · {fmtM2(res?.area_m2)} · korko {fmtMm(t.level_mm)}
            </button></li>
          );
        })}
        {!spec.terraces.length && <li className="text-xs text-slate-500">Ei terasseja.</li>}
      </ul>
      {canEdit && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs underline">Lisää terassi</summary>
          <div className="mt-1">
            <NumField label="x (mm)" value={f.x} step={50} onCommit={(v) => setF({ ...f, x: v })} />
            <NumField label="y (mm)" value={f.y} step={50} onCommit={(v) => setF({ ...f, y: v })} />
            <NumField label="Leveys (mm)" value={f.w} step={50} onCommit={(v) => setF({ ...f, w: v })} />
            <NumField label="Syvyys (mm)" value={f.d} step={50} onCommit={(v) => setF({ ...f, d: v })} />
            <NumField label="Korko (mm)" value={f.level} step={50} onCommit={(v) => setF({ ...f, level: v })} />
            <button disabled={busy} className="border rounded px-2 py-1 mt-1 disabled:opacity-40"
              onClick={() => void runTool("add_terrace", { x_mm: f.x, y_mm: f.y, width_mm: f.w, depth_mm: f.d, level_mm: f.level })}>+ Terassi</button>
          </div>
        </details>
      )}
    </div>
  );
}

/** Rakennuksen muoto: create_building. Korvaa kerrokset ja terassit, joten vahvistus omalla modaalilla. */
export function NewBuildingSection() {
  const { runTool, ask } = useStore();
  const { canEdit, busy } = useEditable();
  const [f, setF] = useState<NewBuildingForm>({
    shape: "L", width_mm: 10000, depth_mm: 8000, main_depth_mm: 5000, wing_width_mm: 4000, wing_position: "left", wing_offset_mm: undefined,
    wing_direction: "north", target_wall_height_mm: 2600, roof_pitch_deg: 30, corner_type: "cross",
  });
  const [formError, setFormError] = useState<string | null>(null);
  const set = (p: Partial<NewBuildingForm>) => setF({ ...f, ...p });
  const shaped = f.shape !== "rectangle";
  const submit = () => {
    const err = validateNewBuilding(f);
    setFormError(err);
    if (err) return;
    const args = createBuildingArgs({ ...f, exterior_profile_id: undefined });
    ask({
      title: "Luo uusi rakennus?",
      message: `Nykyiset kerrokset, seinät, aukot ja terassit korvataan uudella ${f.shape === "rectangle" ? "suorakaiteen muotoisella" : `${f.shape}-muotoisella`} rakennuksella. Muutos on kumottavissa (Kumoa).`,
      confirmLabel: "Luo rakennus",
      onConfirm: async () => { await runTool("create_building", args); },
    });
  };
  const n = (label: string, key: keyof NewBuildingForm, step = 100) => (
    <NumField label={label} value={(f[key] as number | undefined) ?? 0} step={step} disabled={!canEdit || busy} onCommit={(v) => set({ [key]: v } as Partial<NewBuildingForm>)} testId={`nb-${key}`} />
  );
  return (
    <div className="text-sm space-y-1" data-testid="new-building">
      <label className="flex items-center justify-between gap-2">
        <span>Muoto</span>
        <select aria-label="Pohjamuoto" data-testid="nb-shape" disabled={!canEdit || busy} value={f.shape} onChange={(e) => set({ shape: e.target.value as NewBuildingForm["shape"] })} className="border rounded px-1 py-0.5">
          <option value="rectangle">Suorakaide</option><option value="L">L-muoto</option><option value="T">T-muoto</option><option value="U">U-muoto</option>
        </select>
      </label>
      {n("Kokonaisleveys x (mm)", "width_mm")}
      {n("Kokonaissyvyys y (mm)", "depth_mm")}
      {shaped && (
        <>
          {n("Päärungon syvyys (mm)", "main_depth_mm")}
          {n("Siiven leveys (mm)", "wing_width_mm")}
          <label className="flex items-center justify-between gap-2"><span>Siipien suunta</span>
            <select aria-label="Siipien suunta" disabled={!canEdit || busy} value={f.wing_direction} onChange={(e) => set({ wing_direction: e.target.value as NewBuildingForm["wing_direction"] })} className="border rounded px-1 py-0.5">
              <option value="north">pohjoinen (+y)</option><option value="south">etelä (−y)</option><option value="east">itä (+x)</option><option value="west">länsi (−x)</option>
            </select></label>
          {f.shape === "L" && (
            <label className="flex items-center justify-between gap-2"><span>Siiven paikka</span>
              <select aria-label="Siiven paikka" disabled={!canEdit || busy} value={f.wing_position} onChange={(e) => set({ wing_position: e.target.value as "left" | "right" })} className="border rounded px-1 py-0.5">
                <option value="left">alkupää (länsi/etelä)</option><option value="right">loppupää</option>
              </select></label>
          )}
          {f.shape === "T" && n("Siiven reunan etäisyys (mm, tyhjä = keskellä)", "wing_offset_mm", 100)}
        </>
      )}
      {n("Uuden rakennuksen seinäkorkeus (mm)", "target_wall_height_mm", 100)}
      {n("Uuden rakennuksen kaltevuus (°)", "roof_pitch_deg", 1)}
      <label className="flex items-center justify-between gap-2"><span>Nurkkatyyppi</span>
        <select aria-label="Nurkkatyyppi (uusi)" disabled={!canEdit || busy} value={f.corner_type} onChange={(e) => set({ corner_type: e.target.value as CornerType })} className="border rounded px-1 py-0.5">
          {CORNER_OPTIONS.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        </select></label>
      {formError && <p className="text-xs text-red-700" role="alert" data-testid="nb-error">{formError}</p>}
      <button data-testid="nb-submit" disabled={!canEdit || busy} onClick={submit} className="border rounded px-2 py-1 bg-emerald-700 text-white disabled:opacity-40">Luo rakennus…</button>
      <p className="text-xs text-slate-500">L/T/U-muodon mittoja ei skaalata jälkikäteen: muutos tehdään luomalla rakennus uudelleen.</p>
    </div>
  );
}


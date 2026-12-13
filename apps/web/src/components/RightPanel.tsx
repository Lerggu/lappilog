"use client";
import { useState, type ReactNode } from "react";
import { useStore } from "@/lib/store";
import { allOpenings, allWalls, fmtMm, profileWidth, wallLength } from "@/lib/geometry";
import { addOpening, removeOpening, setCornerType, setLock, setLogProfile, updateDimensions, updateOpening, type ToolCall } from "@/lib/tools";
import { CORNER_OPTIONS, cornerGlyph } from "@/lib/corners";
import { NumField } from "./ui";
import { FixtureEditor, FixturesSection, OpeningProducts } from "./Fixtures";
import { FinishSection, RoofMaterialSection } from "./FinishRoof";
import { issueHint, issueSelection, issueTitle } from "@/lib/issues";
import { CostsView, FinishQuantities, CuttingPlanView } from "./Materials";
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
  info: { cls: "bg-sky-50 border-sky-300 text-sky-900", label: "Tieto" },
  warning: { cls: "bg-amber-50 border-amber-300 text-amber-900", label: "Varoitus" },
  error: { cls: "bg-red-50 border-red-400 text-red-900", label: "Virhe" },
  blocks_production: { cls: "bg-orange-50 border-orange-400 text-orange-900", label: "Estää tuotannon" },
};

export function IssueList({ issues }: { issues: Issue[] }) {
  const select = useStore((s) => s.select);
  if (!issues.length) return <p className="text-sm text-slate-500">Ei varoituksia.</p>;
  return (
    <ul className="space-y-1" data-testid="issue-list">
      {issues.map((i, k) => {
        const title = issueTitle(i), hint = issueHint(i), target = issueSelection(i.entity_id);
        return (
          <li key={k} className={`border rounded px-2 py-1 text-xs ${SEV[i.severity].cls}`} data-issue={i.code}>
            <span className="font-semibold">{SEV[i.severity].label}</span> <span className="opacity-70">{i.code}</span>
            {title && <div className="font-medium">{title}</div>}
            <div>{i.message}</div>
            {hint && <div className="opacity-80" data-testid="issue-hint">Ohje: {hint}</div>}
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
      className="border rounded px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-40">{locked ? "🔓 Avaa lukitus" : "🔒 Lukitse"}</button>
  );
}

function AddOpening({ wallId, length }: { wallId: string; length: number }) {
  const runTool = useStore((s) => s.runTool);
  const busy = useStore((s) => s.busy);
  const [offset, setOffset] = useState(Math.max(0, Math.round(length / 2 - 600)));
  return (
    <div className="border-t pt-2 mt-2 space-y-1">
      <NumField label="Uuden aukon siirtymä (mm)" value={offset} onCommit={setOffset} step={50} />
      <div className="flex gap-2">
        <button disabled={busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => { const c = addOpening("window", wallId, offset); void runTool(c.tool, c.args); }}>+ Ikkuna</button>
        <button disabled={busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => { const c = addOpening("door", wallId, offset); void runTool(c.tool, c.args); }}>+ Ovi</button>
      </div>
    </div>
  );
}

function Selected() {
  const { selection, model, spec, library, runTool, ask, role, mock, busy } = useStore();
  if (!selection || !model || !spec) return <p className="text-sm text-slate-500">Valitse hirsi, seinä, aukko tai kaluste näkymästä.</p>;
  const call = (c: ToolCall, locked?: { locked: boolean }) => runTool(c.tool, c.args, { lockedEntity: locked });

  if (selection.kind === "log") {
    const l = model.logs.find((x) => x.id === selection.id);
    if (!l) return <p className="text-sm">Hirttä ei löydy.</p>;
    return (
      <div className="text-sm space-y-1">
        <div className="text-lg font-semibold">Hirsi #{l.number}</div>
        <dl className="grid grid-cols-2 gap-x-2">
          <dt>Tunnus</dt><dd className="text-right break-all">{l.id}</dd>
          <dt>Seinä</dt><dd className="text-right">{l.wall_id}</dd>
          <dt>Hirsikerta</dt><dd className="text-right">{l.course + 1}</dd>
          <dt>Profiili</dt><dd className="text-right break-all">{l.profile_id}</dd>
          <dt>Pituus</dt><dd className="text-right">{fmtMm(l.length_mm)}</dd>
          <dt>Tilavuus</dt><dd className="text-right">{l.volume_m3.toFixed(4)} m³</dd>
          <dt>Asennusjärjestys</dt><dd className="text-right">{l.assembly_order}</dd>
          <dt>Paino</dt><dd className="text-right">{l.weight_kg == null ? "–" : `${l.weight_kg} kg`}</dd>
        </dl>
        <div className="font-medium mt-2">Työstöt ({l.machining?.length ?? 0})</div>
        {l.machining?.length ? (
          <ul className="text-xs list-disc pl-4">
            {l.machining.map((m) => <li key={m.id}>{m.kind} @ {m.position_mm} mm{m.length_mm ? `, ${m.length_mm} mm` : ""}</li>)}
          </ul>
        ) : <p className="text-xs text-slate-500">Ei työstöjä.</p>}
        <div className="font-medium mt-2">QR-sisältö</div>
        <code className="text-xs break-all block bg-slate-100 rounded p-1">{l.qr_payload}</code>
      </div>
    );
  }
  if (selection.kind === "fixture") return <FixtureEditor key={selection.id} id={selection.id} />;
  if (selection.kind === "terrace") return <TerraceEditor key={selection.id} id={selection.id} />;
  if (selection.kind === "room") {
    const r = model.rooms.find((x) => x.room_id === selection.id);
    if (!r) return <p className="text-sm">Huonetta ei löydy.</p>;
    return (
      <div className="text-sm space-y-1" data-testid="room-detail">
        <div className="text-lg font-semibold">{r.name}</div>
        <div>{r.function ?? "ei käyttötarkoitusta"} · {r.room_id}</div>
        <div>Pinta-ala {r.area_m2.toLocaleString("fi-FI", { maximumFractionDigits: 2 })} m² · piiri {fmtMm(r.perimeter_mm)}</div>
      </div>
    );
  }
  if (selection.kind === "wall") {
    const w = allWalls(spec).find((x) => x.id === selection.id);
    if (!w) return null;
    return (
      <div className="text-sm space-y-2">
        <div className="text-lg font-semibold flex items-center gap-2">Seinä {w.id} {w.locked && <span title="Lukittu">🔒</span>}
          <LockButton locked={w.locked} onToggle={() => call(setLock("wall", w.id, !w.locked), w.locked ? w : undefined)} />
        </div>
        <div>{w.kind === "exterior" ? "Ulkoseinä" : "Väliseinä"}</div>
        <label className="block">Hirsiprofiili
          <select className="block w-full border rounded px-1 py-1 mt-0.5" value={w.profile_id}
            onChange={(e) => call(setLogProfile(w.id, e.target.value), w)}>
            {library?.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {!library?.profiles.some((p) => p.id === w.profile_id) && <option value={w.profile_id}>{w.profile_id}</option>}
          </select>
        </label>
        <div>Paksuus {fmtMm(profileWidth(library, w.profile_id))}</div>
        {(
          <button data-testid="remove-wall-panel" disabled={busy || mock || role === "viewer"} className="text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50 disabled:opacity-40"
            onClick={() => ask({ title: `Poista seinä ${w.id}?`, message: removeWallMessage(w.id, w.kind === "exterior"), confirmLabel: "Poista seinä", danger: true,
              onConfirm: () => { const c = removeWall(w.id, true, w.kind === "exterior"); void runTool(c.tool, c.args, { lockedEntity: w }); } })}>Poista seinä</button>
        )}
        {w.kind === "exterior" && <AddOpening key={w.id} wallId={w.id} length={wallLength(w)} />}
      </div>
    );
  }
  const o = allOpenings(spec).find((x) => x.id === selection.id);
  if (!o) return null;
  return (
    <div className="text-sm space-y-1">
      <div className="text-lg font-semibold flex items-center gap-2">{o.kind === "door" ? "Ovi" : "Ikkuna"} {o.id} {o.locked && <span title="Lukittu">🔒</span>}
        <LockButton locked={o.locked} onToggle={() => call(setLock("opening", o.id, !o.locked), o.locked ? o : undefined)} />
      </div>
      <NumField label="Siirtymä (mm)" value={o.offset_mm} onCommit={(v) => call(updateOpening(o.id, { offset_mm: v }), o)} />
      <NumField label="Leveys (mm)" value={o.width_mm} onCommit={(v) => call(updateOpening(o.id, { width_mm: v }), o)} />
      <NumField label="Korkeus (mm)" value={o.height_mm} onCommit={(v) => call(updateOpening(o.id, { height_mm: v }), o)} />
      <NumField label="Reunan korkeus (mm)" value={o.sill_mm} onCommit={(v) => call(updateOpening(o.id, { sill_mm: v }), o)} />
      <button className="mt-2 text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50"
        onClick={() => call(removeOpening(o.id), o)}>Poista aukko</button>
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
    <div role="radiogroup" aria-label="Nurkkatyyppi" data-testid="corner-selector" className="space-y-1">
      {CORNER_OPTIONS.map((o) => {
        const active = spec.corner_type === o.id;
        return (
          <button key={o.id} role="radio" aria-checked={active} disabled={busy || mock} data-corner={o.id}
            onClick={() => { if (!active) { const c = setCornerType(o.id); void runTool(c.tool, c.args, { lockedEntity: { locked } }); } }}
            className={`w-full flex items-center gap-2 text-left border rounded px-2 py-1 disabled:opacity-60 ${active ? "border-amber-600 bg-amber-50" : "hover:bg-slate-50"}`}>
            <CornerIcon id={o.id} />
            <span className="text-sm">
              <span className="font-medium">{o.label}</span>{active && <span className="text-xs text-amber-800"> · valittu</span>}
              <span className="block text-xs text-slate-600">{o.description}</span>
            </span>
          </button>
        );
      })}
      <p className="text-xs text-slate-500">
        {spec.corner_type === "cross" ? `Ulkonema ${spec.corner_overhang_mm} mm ulkopinnasta. ` : "Tasanurkka: hirret päättyvät seinän ulkopintaan. "}
        Salvosmitat simuloituja – Vaara ei ole vahvistanut nurkkatyyppejä (estää tuotannon, ei luonnostelua).
      </p>
    </div>
  );
}

export default function RightPanel() {
  const { spec, model, runTool, select, library, mock } = useStore();
  if (!spec || !model) return <aside className="p-3 text-sm text-slate-500">Ladataan…</aside>;
  const ext = allWalls(spec).filter((w) => w.kind === "exterior");
  const xs = ext.flatMap((w) => [w.start.x, w.end.x]), ys = ext.flatMap((w) => [w.start.y, w.end.y]);
  const t = ext.length ? profileWidth(library, ext[0].profile_id) : 0;
  const outerW = xs.length ? Math.round(Math.max(...xs) - Math.min(...xs) + t) : 0;
  const outerD = ys.length ? Math.round(Math.max(...ys) - Math.min(...ys) + t) : 0;
  const run = (c: ToolCall) => runTool(c.tool, c.args);
  const profileIds = Array.from(new Set(allWalls(spec).map((w) => w.profile_id)));
  const openings = allOpenings(spec);
  const shaped = !!spec.footprint && spec.footprint.shape !== "rectangle";
  return (
    <aside className="h-full overflow-auto text-slate-800">
      <Section title="Valinta"><Selected /></Section>
      <Section title="Mitat">
        <NumField label="Ulkomitta leveys (mm)" value={outerW} disabled={shaped} onCommit={(v) => run(updateDimensions({ width_mm: v }))} />
        <NumField label="Ulkomitta syvyys (mm)" value={outerD} disabled={shaped} onCommit={(v) => run(updateDimensions({ depth_mm: v }))} />
        <NumField label="Tavoiteseinäkorkeus (mm)" value={spec.target_wall_height_mm} onCommit={(v) => run(updateDimensions({ target_wall_height_mm: v }))} />
        <NumField label="Kattokaltevuus (°)" value={spec.roof.pitch_deg} onCommit={(v) => runTool("set_roof_pitch", { pitch_deg: v }, { lockedEntity: spec.roof })} />
        <div className="flex items-center justify-between text-sm py-0.5">
          <span>Katto {spec.roof.locked ? "🔒 lukittu" : "(ei lukittu)"}</span>
          <LockButton locked={spec.roof.locked} onToggle={() => run(setLock("roof", undefined, !spec.roof.locked))} />
        </div>
        {shaped && <p className="text-xs text-slate-500">{spec.footprint?.shape}-muodon ulkomittoja ei muuteta jälkikäteen (ei skaalausta): luo rakennus uudelleen alla olevasta lomakkeesta.</p>}
        <p className="text-xs text-slate-500 mt-1">Seinäkorkeus toteutuu: {model.walls.map((w) => `${w.wall_id} ${fmtMm(w.top_z_mm)}`).join(", ")}</p>
        {mock && <p className="text-xs text-amber-700 mt-1">Esittelytila: muutokset vaativat palvelimen.</p>}
      </Section>
      <Section title={`Katto (${model.roof ? model.roof.planes.length + " lappeet" : "–"})`}><RoofSection /></Section>
      <Section title="Katemateriaali ja väri"><RoofMaterialSection /></Section>
      <Section title={`Huoneet (${model.rooms.length})`}><RoomsSection /></Section>
      <Section title={`Kalusteet (${model.fixtures?.length ?? 0})`}><FixturesSection /></Section>
      <Section title="Pintakäsittely (kuullote)"><FinishSection /></Section>
      <Section title={`Terassit (${spec.terraces.length})`}><TerracesSection /></Section>
      <Section title="Rakennuksen muoto" open={false}><NewBuildingSection /></Section>
      <Section title="Nurkkatyyppi"><CornerSelector /></Section>
      <Section title="Materiaalit ja profiili">
        <ul className="text-sm space-y-0.5">
          {profileIds.map((id) => {
            const p = library?.profiles.find((x) => x.id === id);
            return (
              <li key={id}>{p?.name ?? id}{p && <span className="text-xs text-slate-500"> · {p.width_mm}×{p.height_mm} · tehollinen nousu {p.effective_course_height.value ?? "–"} mm ({p.effective_course_height.status})</span>}</li>
            );
          })}
        </ul>
        <p className="text-xs text-slate-500 mt-1">Laji: {library?.profiles[0]?.species.join(" / ") || "–"} · kirjasto {library?.version ?? "–"}</p>
      </Section>
      <Section title="Pinnat ja kate (määrät)"><FinishQuantities /></Section>
      <Section title={`Aukot (${openings.length})`}>
        <ul className="text-sm space-y-0.5">
          {openings.map((o) => (
            <li key={o.id}><button className="hover:underline" onClick={() => select({ kind: "opening", id: o.id })}>
              {o.locked ? "🔒 " : ""}{o.id} · {o.kind === "door" ? "ovi" : "ikkuna"} {o.width_mm}×{o.height_mm} · seinä {o.wall_id}
            </button></li>
          ))}
        </ul>
      </Section>
      <Section title="Kustannukset"><CostsView /></Section>
      <Section title="Hukka ja katkaisusuunnitelma"><CuttingPlanView /></Section>
      <Section title={`Varoitukset (${model.issues.length})`}><IssueList issues={model.issues} /></Section>
    </aside>
  );
}

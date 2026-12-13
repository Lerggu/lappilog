"use client";
import { useState } from "react";
import { fmtNumber, t } from "@/i18n";
import { useStore } from "@/lib/store";
import { fmtMm } from "@/lib/geometry";
import { issueHint, issueTitle } from "@/lib/issues";
import { allowedSystems, materialTotals, sectionsFor, spacingChoices } from "@/lib/structure";
import {
  addBeam, addColumn, removeStructuralMember, setMemberLock, setRoofStructure, updateStructuralMember, type MemberPurpose, type RoofSystem,
} from "@/lib/tools";
import type { Beam, Column, Issue, StructuralMember, StructuralSection } from "@/types";
import { NumField } from "./ui";

const STRUCT_ISSUE = /^(STRUCTURE_|SNOW_LOAD_UNKNOWN|ROOF_STRUCTURE_|STRUCTURAL_LIBRARY)/;
const PURPOSES: MemberPurpose[] = ["terrace_canopy", "open_space", "ridge_support", "other"];
const sel = "border rounded px-1 py-0.5 max-w-[11rem]";

function useEditable() {
  const { role, mock, busy } = useStore();
  return { canEdit: role !== "viewer" && !mock, busy };
}
const secName = (s: StructuralSection) => `${s.name ?? s.id}`;

/** Rakenneosiin liittyvät varoitukset; vaatimus "alustava, vaatii rakennesuunnittelijan mitoituksen" aina näkyvissä (CLAUDE.md §14). */
export function StructureIssues({ issues }: { issues: Issue[] }) {
  const list = issues.filter((i) => STRUCT_ISSUE.test(i.code) && i.severity !== "info");
  return (
    <ul className="space-y-1" data-testid="structure-issues">
      {list.map((i, k) => (
        <li key={k} data-issue={i.code} className={`border rounded px-2 py-1 text-xs ${i.severity === "blocks_production" ? "bg-orange-50 border-orange-400 text-orange-900" : "bg-amber-50 border-amber-300 text-amber-900"}`}>
          <span className="font-semibold">{issueTitle(i) ?? i.code}</span> <span className="opacity-70">{i.code}</span>
          <div>{i.message}</div>
          {issueHint(i) && <div className="opacity-80">{t("right.hint")}: {issueHint(i)}</div>}
        </li>
      ))}
    </ul>
  );
}

function SectionSelect({ label, value, options, onChange, disabled, testId, allowDefault = true }: {
  label: string; value: string | null; options: StructuralSection[]; onChange: (v: string | null) => void; disabled?: boolean; testId: string; allowDefault?: boolean;
}) {
  const has = value == null || options.some((o) => o.id === value);
  return (
    <label className="flex items-center justify-between gap-2 text-sm py-0.5">
      <span>{label}</span>
      <select data-testid={testId} className={sel} disabled={disabled} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        {allowDefault && <option value="">{t("struct.default_section")}</option>}
        {!has && value && <option value={value}>{value}</option>}
        {options.map((o) => <option key={o.id} value={o.id}>{secName(o)}</option>)}
      </select>
    </label>
  );
}

/** Suomen maan ominaislumikuorman arvojoukko (YM:n asetus 6/16, SFS-EN 1991-1-3 kansallinen liite); arvo luetaan kartasta, ohjelma ei päättele sitä. */
const FI_SNOW_VALUES = [2.0, 2.5, 2.75, 3.0, 3.5];
const FI_SNOW_SOURCE = "YM:n asetus 6/16 (lumikuormakartta), käyttäjän valinta";

/** Oikean paneelin osio "Kattorakenne": järjestelmä, k-jako, poikkileikkaukset, aluslaudoitus/aluskate, määrät ja varoitukset. */
export function StructureSection() {
  const { spec, model, library, runTool } = useStore();
  const { canEdit, busy } = useEditable();
  if (!spec || !model) return null;
  const st = spec.roof.structure ?? null;
  const system: RoofSystem = st?.system ?? "none";
  const dis = !canEdit || busy;
  const locked = { locked: spec.roof.locked };
  const run = (patch: Parameters<typeof setRoofStructure>[1]) => { const c = setRoofStructure(system, patch); void runTool(c.tool, c.args, { lockedEntity: locked }); };
  const choose = (sys: RoofSystem) => { const c = setRoofStructure(sys); void runTool(c.tool, c.args, { lockedEntity: locked }); };
  const systems = allowedSystems(spec.roof.type);
  const spacings = Array.from(new Set([...(spacingChoices(library)), ...(st?.spacing_mm != null ? [st.spacing_mm] : [])])).sort((a, b) => a - b);
  const res = model.structure ?? null;
  const tot = materialTotals(res);
  const hasParts = (res?.members.length ?? 0) > 0;
  return (
    <div className="text-sm space-y-2" data-testid="structure-section">
      <label className="flex items-center justify-between gap-2">
        <span>{t("struct.system")}</span>
        <select data-testid="structure-system" aria-label={t("struct.system")} className={sel} disabled={dis} value={system} onChange={(e) => choose(e.target.value as RoofSystem)}>
          {systems.map((s) => <option key={s} value={s}>{t(`struct.sys.${s}`)}</option>)}
        </select>
      </label>
      {spec.roof.type === "flat" && <p className="text-xs text-slate-500">{t("struct.flat_no_purlins")}</p>}
      {system !== "none" && (
        <>
          <label className="flex items-center justify-between gap-2">
            <span>{t("struct.spacing")}</span>
            <select data-testid="structure-spacing" className={sel} disabled={dis} value={st?.spacing_mm ?? ""}
              onChange={(e) => run({ spacing_mm: e.target.value ? Number(e.target.value) : null })}>
              <option value="">{t("struct.default_spacing")}</option>
              {spacings.map((s) => <option key={s} value={s}>k{s}</option>)}
            </select>
          </label>
          {system === "rafters" && <>
            <SectionSelect testId="structure-member-section" label={t("struct.rafter_section")} value={st?.member_section ?? null} options={sectionsFor(library, "rafter")} disabled={dis} onChange={(v) => run({ member_section: v })} />
            <SectionSelect testId="structure-ridge-section" label={t("struct.ridge_section")} value={st?.ridge_section ?? null} options={sectionsFor(library, "ridge_beam")} disabled={dis} onChange={(v) => run({ ridge_section: v })} />
          </>}
          {system === "purlins" && <>
            <SectionSelect testId="structure-purlin-section" label={t("struct.purlin_section")} value={st?.purlin_section ?? null} options={sectionsFor(library, "purlin")} disabled={dis} onChange={(v) => run({ purlin_section: v })} />
            <SectionSelect testId="structure-ridge-section" label={t("struct.ridge_purlin_section")} value={st?.ridge_section ?? null} options={sectionsFor(library, "purlin")} disabled={dis} onChange={(v) => run({ ridge_section: v })} />
          </>}
          {system === "trusses" && <p className="text-xs text-slate-600">{t("struct.trusses_by_manufacturer")}</p>}
          <label className="flex items-center justify-between gap-2">
            <span>{t("struct.sheathing")}</span>
            <select data-testid="structure-sheathing" className={sel} disabled={dis} value={st?.sheathing ?? "boards"} onChange={(e) => run({ sheathing: e.target.value as "boards" | "battens" | "none" })}>
              {(["boards", "battens", "none"] as const).map((v) => <option key={v} value={v}>{t(`struct.sheathing.${v}`)}</option>)}
            </select>
          </label>
          <label className="flex items-center justify-between gap-2">
            <span>{t("struct.underlay")}</span>
            <select data-testid="structure-underlay" className={sel} disabled={dis} value={st?.underlay ?? "membrane"} onChange={(e) => run({ underlay: e.target.value as "membrane" | "none" })}>
              {(["membrane", "none"] as const).map((v) => <option key={v} value={v}>{t(`struct.underlay.${v}`)}</option>)}
            </select>
          </label>
        </>
      )}
      {system !== "none" && (
        <div className="space-y-1" data-testid="structure-snow">
          <label className="flex items-center justify-between gap-2">
            <span>{t("struct.snow_ground")}</span>
            <select data-testid="structure-snow-select" className={sel} disabled={dis} value={st?.snow_load_kn_m2 ?? ""}
              onChange={(e) => run(e.target.value
                ? { snow_load_kn_m2: Number(e.target.value), snow_load_source: FI_SNOW_SOURCE, snow_load_country: "FI" }
                : { snow_load_kn_m2: null, snow_load_source: null })}>
              <option value="">{t("struct.snow_unknown")}</option>
              {FI_SNOW_VALUES.map((v) => <option key={v} value={v}>{fmtNumber(v, { minimumFractionDigits: 1, maximumFractionDigits: 2 })} kN/m²</option>)}
            </select>
          </label>
          <p className="text-xs text-slate-500">{t("struct.snow_hint")}</p>
          {res?.roof_snow_load && (
            <p className="text-xs" data-testid="structure-roof-snow">{t("struct.snow_roof", { s: fmtNumber(res.roof_snow_load.roof_kn_m2 ?? 0, { maximumFractionDigits: 2 }), mu: fmtNumber(res.roof_snow_load.mu1 ?? 0, { maximumFractionDigits: 2 }) })}</p>
          )}
        </div>
      )}
      <div className="border rounded px-2 py-1 text-xs bg-orange-50 border-orange-300 text-orange-900" data-testid="structure-disclaimer">{t("struct.disclaimer")}</div>
      {res && hasParts && (
        <div className="space-y-1" data-testid="structure-summary">
          {res.trusses.length > 0 && (
            <ul className="text-xs list-disc pl-4" data-testid="structure-trusses">
              {res.trusses.map((r) => <li key={r.wing_id}>{t("struct.truss_row", { wing: r.wing_id, count: r.count, span: fmtNumber(Math.round(r.span_mm)), spacing: fmtNumber(Math.round(r.actual_spacing_mm)) })}</li>)}
            </ul>
          )}
          <table className="w-full text-xs" data-testid="structure-materials">
            <thead><tr className="text-left text-slate-500"><th>{t("struct.col_part")}</th><th className="text-right">{t("struct.col_qty")}</th><th className="text-right">m³</th></tr></thead>
            <tbody>
              {res.materials.map((m) => (
                <tr key={m.key} className="border-t" data-group={m.group}>
                  <td className="pr-1">{m.description}</td>
                  <td className="text-right whitespace-nowrap">{m.unit === "kpl" ? `${fmtNumber(m.quantity)} ${t("struct.pcs")}` : `${fmtNumber(m.quantity, { maximumFractionDigits: 1 })} ${m.unit}`}{m.unit !== "kpl" && m.count != null ? ` · ${m.count} ${t("struct.pcs")}` : ""}</td>
                  <td className="text-right whitespace-nowrap pl-2">{m.volume_m3 == null ? "–" : fmtNumber(m.volume_m3, { maximumFractionDigits: 3 })}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-slate-700" data-testid="structure-totals">
            {t("struct.totals_roof", { count: tot.roof.count, jm: fmtNumber(tot.roof.jm, { maximumFractionDigits: 1 }), m3: tot.roof.m3 == null ? "–" : fmtNumber(tot.roof.m3, { maximumFractionDigits: 2 }) })}
            {tot.columns_beams.count > 0 && <> · {t("struct.totals_cb", { count: tot.columns_beams.count, jm: fmtNumber(tot.columns_beams.jm, { maximumFractionDigits: 1 }), m3: tot.columns_beams.m3 == null ? "–" : fmtNumber(tot.columns_beams.m3, { maximumFractionDigits: 2 }) })}</>}
          </p>
        </div>
      )}
      <StructureIssues issues={model.issues} />
      <MembersSection />
    </div>
  );
}

const firstId = (list: StructuralSection[], prefer: string) => (list.find((s) => s.id === prefer) ?? list[0])?.id ?? null;

/** Pilarit ja palkit: lisäys lomakkeella tai pohjakuvassa klikkaamalla, luettelo. */
function MembersSection() {
  const { spec, model, library, runTool, select, selection, structTool, setStructTool } = useStore();
  const { canEdit, busy } = useEditable();
  const colSecs = sectionsFor(library, "column"), beamSecs = sectionsFor(library, "beam");
  const [kind, setKind] = useState<"column" | "beam">("column");
  const [f, setF] = useState({ x: 1000, y: 1000, x2: 3000, y2: 1000 });
  if (!spec || !model) return null;
  const members = (model.structure?.members ?? []).filter((m) => m.source === "user");
  const dis = !canEdit || busy;
  const add = async () => {
    const before = new Set([...spec.columns ?? [], ...spec.beams ?? []].map((m) => m.id));
    const c = kind === "column"
      ? addColumn(f.x, f.y, firstId(colSecs, "gl30c-140x140") ?? "")
      : addBeam({ x: f.x, y: f.y }, { x: f.x2, y: f.y2 }, firstId(beamSecs, "gl30c-90x270") ?? "");
    if (await runTool(c.tool, c.args)) {
      const s = useStore.getState().spec;
      const added = [...s?.columns ?? [], ...s?.beams ?? []].find((m) => !before.has(m.id));
      if (added) select({ kind: "member", id: added.id });
    }
  };
  return (
    <div className="border-t pt-2 space-y-1" data-testid="members-section">
      <div className="font-medium">{t("struct.columns_beams")} ({members.length})</div>
      <ul className="text-xs space-y-0.5" data-testid="member-list">
        {members.map((m) => (
          <li key={m.id}><button className={`hover:underline ${selection?.kind === "member" && selection.id === m.id ? "font-semibold" : ""}`} onClick={() => select({ kind: "member", id: m.id })}>
            {m.id} · {m.kind === "column" ? t("struct.column") : t("struct.beam")} · {m.section_id ?? "–"} · {fmtMm(m.length_mm ?? 0)}
          </button></li>
        ))}
        {members.length === 0 && <li className="text-slate-500">{t("struct.no_members")}</li>}
      </ul>
      {canEdit && (
        <div className="space-y-1">
          <div className="flex gap-2 items-center">
            <select data-testid="member-kind" className={sel} value={kind} onChange={(e) => setKind(e.target.value as "column" | "beam")}>
              <option value="column">{t("struct.column")}</option><option value="beam">{t("struct.beam")}</option>
            </select>
            <button data-testid="member-click-add" disabled={dis} className={`border rounded px-2 py-0.5 text-xs disabled:opacity-40 ${structTool === kind ? "bg-emerald-700 text-white" : ""}`}
              onClick={() => setStructTool(structTool === kind ? null : kind)}>{structTool === kind ? t("struct.cancel_click") : t("struct.add_by_click")}</button>
          </div>
          <NumField label={kind === "beam" ? t("struct.start_x") : t("struct.x")} value={f.x} onCommit={(v) => setF({ ...f, x: v })} step={100} testId="member-x" />
          <NumField label={kind === "beam" ? t("struct.start_y") : t("struct.y")} value={f.y} onCommit={(v) => setF({ ...f, y: v })} step={100} testId="member-y" />
          {kind === "beam" && <>
            <NumField label={t("struct.end_x")} value={f.x2} onCommit={(v) => setF({ ...f, x2: v })} step={100} testId="member-x2" />
            <NumField label={t("struct.end_y")} value={f.y2} onCommit={(v) => setF({ ...f, y2: v })} step={100} testId="member-y2" />
          </>}
          <button data-testid="member-add" disabled={dis || !(kind === "column" ? colSecs : beamSecs).length} onClick={() => void add()}
            className="border rounded px-2 py-1 disabled:opacity-40">+ {kind === "column" ? t("struct.add_column") : t("struct.add_beam")}</button>
        </div>
      )}
    </div>
  );
}

/** Valitun rakenneosan tiedot; käyttäjän pilari/palkki muokattavissa, katon osat vain luettavia (muutos set_roof_structure-työkalulla). */
export function MemberEditor({ id }: { id: string }) {
  const { spec, model, library, runTool, select } = useStore();
  const { canEdit, busy } = useEditable();
  const m: StructuralMember | undefined = model?.structure?.members.find((x) => x.id === id);
  if (!spec || !model || !m) return <p className="text-sm">{t("struct.member_missing")}</p>;
  const col: Column | undefined = spec.columns?.find((c) => c.id === id);
  const beam: Beam | undefined = spec.beams?.find((b) => b.id === id);
  const dis = !canEdit || busy;
  const ent = col ?? beam;
  const lockedPath = `${col ? "columns" : "beams"}[${id}]`;
  const isLocked = !!ent && (ent.locked || spec.locked_fields.includes(lockedPath));
  const upd = (patch: Record<string, unknown>) => { const c = updateStructuralMember(id, patch); void runTool(c.tool, c.args, { lockedEntity: isLocked ? { locked: true } : null }); };
  const secs = sectionsFor(library, col ? "column" : "beam");
  const info = (
    <dl className="grid grid-cols-2 gap-x-2 text-xs">
      <dt>{t("right.id")}</dt><dd className="text-right break-all">{m.id}</dd>
      <dt>{t("struct.kind")}</dt><dd className="text-right">{t(`struct.kind.${m.kind}`)}</dd>
      <dt>{t("struct.section")}</dt><dd className="text-right">{m.section_id ?? t("struct.by_manufacturer")}{m.material ? ` (${m.material})` : ""}</dd>
      <dt>{t("right.length")}</dt><dd className="text-right">{m.length_mm == null ? "–" : fmtMm(m.length_mm)}</dd>
      <dt>{t("right.volume")}</dt><dd className="text-right">{m.volume_m3 == null ? "–" : `${m.volume_m3.toFixed(4)} m³`}</dd>
      {m.span_mm != null && <><dt>{t("struct.span")}</dt><dd className="text-right">{fmtMm(m.span_mm)}</dd></>}
      <dt>{t("struct.status")}</dt><dd className="text-right">{m.status}</dd>
    </dl>
  );
  return (
    <div className="text-sm space-y-1" data-testid="member-detail">
      <div className="text-lg font-semibold flex items-center gap-2">{col ? t("struct.column") : beam ? t("struct.beam") : t(`struct.kind.${m.kind}`)} {m.id} {isLocked && <span title={t("right.locked_cap")}>🔒</span>}
        {ent && canEdit && (
          <button data-testid="lock-toggle" disabled={busy} className="border rounded px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-40"
            onClick={() => { const c = setMemberLock(id, !isLocked); void runTool(c.tool, c.args, { lockedEntity: isLocked ? { locked: true } : null }); }}>{isLocked ? `🔓 ${t("right.unlock")}` : `🔒 ${t("right.lock")}`}</button>
        )}
      </div>
      {info}
      {!ent && <p className="text-xs text-slate-600" data-testid="member-roof-note">{t("struct.roof_member_note")}</p>}
      {col && (
        <div className="space-y-0.5" data-testid="column-editor">
          <NumField label={t("struct.x")} value={col.x_mm} disabled={dis} step={50} onCommit={(v) => upd({ x_mm: v })} testId="col-x" />
          <NumField label={t("struct.y")} value={col.y_mm} disabled={dis} step={50} onCommit={(v) => upd({ y_mm: v })} testId="col-y" />
          <NumField label={t("struct.base_z")} value={col.base_z_mm} disabled={dis} step={50} onCommit={(v) => upd({ base_z_mm: v })} />
          <label className="flex items-center justify-between gap-2 py-0.5"><span>{t("struct.auto_height")}</span>
            <input type="checkbox" disabled={dis} checked={col.height_mm == null} onChange={(e) => upd({ height_mm: e.target.checked ? null : Math.round(m.length_mm ?? 2500) })} /></label>
          {col.height_mm != null && <NumField label={t("right.height")} value={col.height_mm} disabled={dis} step={50} onCommit={(v) => upd({ height_mm: v })} testId="col-height" />}
          <SectionSelect testId="member-section" label={t("struct.section")} value={col.section_id} options={secs} allowDefault={false} disabled={dis} onChange={(v) => v && upd({ section_id: v })} />
          <PurposeSelect value={col.purpose ?? null} disabled={dis} onChange={(v) => upd({ purpose: v })} />
        </div>
      )}
      {beam && (
        <div className="space-y-0.5" data-testid="beam-editor">
          <NumField label={t("struct.start_x")} value={beam.start.x} disabled={dis} step={50} onCommit={(v) => upd({ start: { x: v, y: beam.start.y } })} />
          <NumField label={t("struct.start_y")} value={beam.start.y} disabled={dis} step={50} onCommit={(v) => upd({ start: { x: beam.start.x, y: v } })} />
          <NumField label={t("struct.end_x")} value={beam.end.x} disabled={dis} step={50} onCommit={(v) => upd({ end: { x: v, y: beam.end.y } })} />
          <NumField label={t("struct.end_y")} value={beam.end.y} disabled={dis} step={50} onCommit={(v) => upd({ end: { x: beam.end.x, y: v } })} />
          <label className="flex items-center justify-between gap-2 py-0.5"><span>{t("struct.auto_top")}</span>
            <input type="checkbox" disabled={dis} checked={beam.top_z_mm == null} onChange={(e) => upd({ top_z_mm: e.target.checked ? null : Math.round(m.start.z + (m.render_height_mm ?? 0) / 2) })} /></label>
          {beam.top_z_mm != null && <NumField label={t("struct.top_z")} value={beam.top_z_mm} disabled={dis} step={50} onCommit={(v) => upd({ top_z_mm: v })} />}
          <SectionSelect testId="member-section" label={t("struct.section")} value={beam.section_id} options={secs} allowDefault={false} disabled={dis} onChange={(v) => v && upd({ section_id: v })} />
          <PurposeSelect value={beam.purpose ?? null} disabled={dis} onChange={(v) => upd({ purpose: v })} />
          {(spec.columns ?? []).length > 0 && (
            <fieldset className="text-xs"><legend>{t("struct.supports")}</legend>
              {(spec.columns ?? []).map((c) => (
                <label key={c.id} className="mr-2"><input type="checkbox" disabled={dis} checked={beam.support_ids.includes(c.id)}
                  onChange={(e) => upd({ support_ids: e.target.checked ? [...beam.support_ids, c.id] : beam.support_ids.filter((x) => x !== c.id) })} /> {c.id}</label>
              ))}
            </fieldset>
          )}
        </div>
      )}
      {ent && (
        <button data-testid="member-remove" disabled={dis} className="mt-2 text-red-700 border border-red-300 rounded px-2 py-1 hover:bg-red-50 disabled:opacity-40"
          onClick={() => { const c = removeStructuralMember(id); void runTool(c.tool, c.args, { lockedEntity: isLocked ? { locked: true } : null }).then((ok) => { if (ok) select(null); }); }}>{t("struct.remove")}</button>
      )}
    </div>
  );
}

function PurposeSelect({ value, onChange, disabled }: { value: MemberPurpose | null; onChange: (v: MemberPurpose | null) => void; disabled?: boolean }) {
  return (
    <label className="flex items-center justify-between gap-2 text-sm py-0.5"><span>{t("struct.purpose")}</span>
      <select className={sel} disabled={disabled} value={value ?? ""} onChange={(e) => onChange((e.target.value || null) as MemberPurpose | null)}>
        <option value="">–</option>
        {PURPOSES.map((p) => <option key={p} value={p}>{t(`struct.purpose.${p}`)}</option>)}
      </select>
    </label>
  );
}

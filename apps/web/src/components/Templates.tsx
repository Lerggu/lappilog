"use client";
import { numLocale } from "@/i18n";
import { t as tr } from "@/i18n";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { useTemplates } from "@/lib/componentData";
import {
  CHOICE_LABEL, TEMPLATE_CATEGORY_LABEL, buildTemplateParams, defaultTemplateValues, validateTemplateForm, validateTemplateParam,
  type TemplateInfo, type TemplateParam,
} from "@/lib/components";
import ProductPicker from "./ProductPicker";

function ParamField({ p, value, onChange, error }: { p: TemplateParam; value: string | number; onChange: (v: string) => void; error?: string }) {
  const { library } = useStore();
  const id = `tp-${p.name}`;
  let input;
  if (p.kind === "choice" && Array.isArray(p.choices)) {
    input = <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)} className="w-full border rounded px-1 py-1">
      {p.choices.map((c) => <option key={c} value={c}>{CHOICE_LABEL[c] ?? c}</option>)}</select>;
  } else if (p.kind === "profile") {
    const profiles = library?.profiles ?? [];
    input = <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)} className="w-full border rounded px-1 py-1">
      {profiles.map((pr) => <option key={pr.id} value={pr.id}>{pr.name}</option>)}
      {!profiles.some((pr) => pr.id === value) && <option value={String(value)}>{String(value)}</option>}</select>;
  } else {
    input = <input id={id} type="number" inputMode="decimal" step={p.unit === "deg" ? 1 : 50} min={p.min} max={p.max} value={String(value)} onChange={(e) => onChange(e.target.value)}
      aria-invalid={!!error} data-testid={`param-${p.name}`} className={`w-full border rounded px-1 py-1 text-right ${error ? "border-red-500 bg-red-50" : ""}`} />;
  }
  return (
    <div className="text-xs">
      <label htmlFor={id} className="block text-slate-700">{p.label}{p.kind === "number" && p.min !== undefined && p.max !== undefined && <span className="text-slate-400"> ({p.min}–{p.max} {p.unit === "deg" ? "°" : p.unit})</span>}</label>
      {input}
      {error && <p className="text-red-700" data-testid={`param-error-${p.name}`}>{error}</p>}
    </div>
  );
}

function TemplateCard({ t }: { t: TemplateInfo }) {
  const { createFromTemplate, role, busy, mock } = useStore();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string | number>>(() => defaultTemplateValues(t));
  const [name, setName] = useState(t.name);
  const errors = validateTemplateForm(t.params, values);
  const bad = Object.keys(errors).length > 0 || !name.trim();
  const canCreate = role !== "viewer" && !mock;
  const pv = t.preview;
  return (
    <div className="border rounded p-2 space-y-1 bg-white" data-template={t.id}>
      <div className="flex items-start justify-between gap-2">
        <div className="font-medium text-sm">{t.name}</div>
        <span className="text-[10px] bg-slate-100 rounded px-1.5 py-0.5 shrink-0">{TEMPLATE_CATEGORY_LABEL[t.category] ?? t.category}</span>
      </div>
      <p className="text-xs text-slate-600 line-clamp-3">{t.description}</p>
      <dl className="text-xs grid grid-cols-[auto_1fr] gap-x-2">
        <dt className="text-slate-500">{tr("common.ala")}</dt><dd>{pv.area_m2.toLocaleString(numLocale())} m² <span className="text-slate-400">({pv.width_mm / 1000} × {pv.depth_mm / 1000} m{pv.shape !== "rectangle" ? `, ${tr("tpl.shape_suffix", { shape: pv.shape })}` : ""}{pv.terrace_m2 ? `, ${tr("tpl.terrace_area", { area: pv.terrace_m2 })}` : ""})</span></dd>
        <dt className="text-slate-500">{tr("right.rooms")}</dt><dd>{pv.rooms.join(", ")}</dd>
        <dt className="text-slate-500">{tr("tpl.varusteet")}</dt><dd>{pv.features.length ? pv.features.join(", ") : tr("tpl.ei_kalusteita")}</dd>
      </dl>
      <button className="text-xs border rounded px-2 py-1 hover:bg-slate-50" data-testid={`template-open-${t.id}`} onClick={() => setOpen((o) => !o)}>{open ? tr("common.close") : tr("tpl.muokkaa_ja_luo_projekti")}</button>
      {open && (
        <form className="space-y-1.5 pt-1 border-t" onSubmit={(e) => { e.preventDefault(); if (!bad) void createFromTemplate(name.trim(), t.id, buildTemplateParams(t.params, values)); }} data-testid="template-form">
          <label className="block text-xs">{tr("tpl.projektin_nimi")}
            <input value={name} onChange={(e) => setName(e.target.value)} aria-label={tr("tpl.projektin_nimi")} className="w-full border rounded px-1 py-1" />
          </label>
          {t.params.map((p) => (
            <ParamField key={p.name} p={p} value={values[p.name] ?? ""} error={errors[p.name]} onChange={(v) => setValues((x) => ({ ...x, [p.name]: v }))} />
          ))}
          <button type="submit" disabled={bad || busy || !canCreate} data-testid="template-create" className="w-full bg-emerald-700 text-white rounded py-1 text-sm disabled:opacity-40">{tr("tpl.luo_projekti_mallista")}</button>
          {!canCreate && <p className="text-xs text-amber-800">{mock ? tr("tpl.vaatii_palvelimen") : tr("tpl.katselijan_oikeuksilla_ei_voi_luoda")}</p>}
          <p className="text-[10px] text-slate-500">{tr("tpl.note")}</p>
        </form>
      )}
    </div>
  );
}

export { validateTemplateParam };

export default function TemplatesTab() {
  const { createProject, role, busy } = useStore();
  const { data, loading, error } = useTemplates();
  const [cat, setCat] = useState("");
  const [browse, setBrowse] = useState(false);
  const canCreate = role !== "viewer";
  const cats = Array.from(new Set(data?.items.map((i) => i.category) ?? []));
  const items = data?.items.filter((i) => !cat || i.category === cat) ?? [];
  return (
    <div className="p-2 text-sm space-y-2" data-testid="templates-tab">
      <div className="flex flex-wrap gap-1 items-center">
        <select aria-label={tr("tpl.mallin_kategoria")} value={cat} onChange={(e) => setCat(e.target.value)} className="border rounded px-1 py-1 text-xs">
          <option value="">{tr("tpl.kaikki_mallit")}</option>
          {cats.map((c) => <option key={c} value={c}>{TEMPLATE_CATEGORY_LABEL[c] ?? c}</option>)}
        </select>
        <button className="border rounded px-2 py-1 text-xs hover:bg-slate-50" data-testid="open-browser" onClick={() => setBrowse(true)}>{tr("tpl.tuoteselain")}</button>
      </div>
      {loading && <p className="text-xs text-slate-500">{tr("tpl.haetaan_malleja")}</p>}
      {error && <p className="text-xs text-red-700" data-testid="templates-error">{error}</p>}
      <div className="space-y-2" data-testid="template-list">
        {items.map((t) => <TemplateCard key={t.id} t={t} />)}
        {data?.unsupported.map((u) => (
          <div key={u.id} className="border rounded p-2 bg-slate-50 opacity-80" data-template-unsupported={u.id}>
            <div className="font-medium text-sm">{u.name}</div>
            <div className="text-xs text-amber-800">{tr("tpl.unsupported")}</div>
            <p className="text-xs text-slate-600">{u.reason}</p>
          </div>
        ))}
      </div>
      <div className="border-t pt-2 space-y-1">
        <p className="text-xs text-slate-500">{tr("tpl.other")}</p>
        <button disabled={!canCreate || busy} onClick={() => createProject(tr("tpl.testirakennus_17_6_8_m_name"), "test_building")} className="block w-full text-left px-2 py-1 border rounded disabled:opacity-40 hover:bg-slate-50 text-xs">{tr("tpl.testirakennus_17_6_8_m")}</button>
        <button disabled={!canCreate || busy} onClick={() => createProject(tr("tpl.empty_project"), "empty")} className="block w-full text-left px-2 py-1 border rounded disabled:opacity-40 hover:bg-slate-50 text-xs">{tr("tpl.empty_project")}</button>
      </div>
      {browse && <ProductPicker title={tr("tpl.tuoteselain")} categories={["sauna_heaters", "chimneys", "sauna_benches", "windows", "doors", "trims", "roofing"]} onClose={() => setBrowse(false)} />}
    </div>
  );
}

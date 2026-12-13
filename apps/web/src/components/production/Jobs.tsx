"use client";
import { useCallback, useEffect, useState } from "react";
import {
  assignStep, createJob, getJob, jobAction, listJobEvents, listJobs, listMachines, manufacturingFiles, stepAction,
} from "@/lib/production";
import { listOrders } from "@/lib/sales";
import {
  ACTION_NEEDS_NOTE, JOB_ACTION_FI, JOB_SPECIES_OPTIONS, JOB_STATUS_FI, SPECIES_FI, STEP_FI, STEP_STATUS_FI, TOLERANCES_ACK_TEXT, fmtMinutes, isJobSpecies,
  isTolerancesUnacknowledged, jobActions, manufacturingFilesOutcome, noteOk, pct, reasonsFromError, stepStartErrorText, type ProdRights,
} from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { JobEvent, MachineProfile, Order, ProductionJob, ReleaseReason, Step } from "@/types";
import { Badge, ErrorLine, Field, Modal, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "../sales/common";
import { ReasonList, ReleaseCheckPanel } from "./ReleaseCheck";
import { LabelsPanel, PackingPanel, QualityPanel, StockPanel } from "./JobPanels";
import { t } from "@/i18n";

const filters = (): [string, string][] => [["", t("flt.all")], ["draft", t("flt.draft")], ["released", t("flt.released")], ["in_progress", t("jobstatus.in_progress")], ["on_hold", t("flt.on_hold")], ["completed", t("flt.completed")], ["cancelled", t("flt.cancelled")]];
const TONE: Record<string, string> = { draft: "draft", released: "confirmed", in_progress: "in_production", on_hold: "expired", completed: "completed", cancelled: "cancelled" };

function StepRow({ job, s, rights, machines, reload, setErr }: { job: ProductionJob; s: Step; rights: ProdRights; machines: MachineProfile[]; reload: () => void; setErr: (m: string | null) => void }) {
  const run = (f: () => Promise<unknown>) => f().then(() => { setErr(null); reload(); }).catch((e) => setErr(stepStartErrorText(e) ?? errMsg(e)));
  const [skip, setSkip] = useState(false);
  const [note, setNote] = useState("");
  const active = job.status === "released" || job.status === "in_progress";
  return (
    <tr className="border-b align-top" data-testid="step-row" data-step={s.kind} data-status={s.status}>
      <td className="pr-2 py-1"><b>{s.seq}. {STEP_FI[s.kind]}</b></td>
      <td className="pr-2"><Badge status={s.status === "done" ? "completed" : s.status === "in_progress" ? "in_production" : s.status === "skipped" ? "closed" : "pending"} label={STEP_STATUS_FI[s.status]} />{s.skip_reason && <div className="text-xs text-slate-500">{s.skip_reason}</div>}</td>
      <td className="pr-2 w-40">
        <div className="h-1.5 bg-slate-200 rounded"><div className="h-1.5 bg-emerald-600 rounded" style={{ width: `${pct(s.progress.done, s.progress.total)}%` }} /></div>
        <span className="text-xs text-slate-600" data-testid="step-progress">{s.progress.done}/{s.progress.total}</span>
      </td>
      <td className="pr-2 text-xs whitespace-nowrap" title={t("jobs.arvio_on_luonnossaanto_ei_mitattu")}>{fmtMinutes(s.estimated_minutes)} <span className="text-[10px] text-orange-800 bg-orange-100 rounded px-1" data-testid="simulated">{t("common.simuloitu")}</span></td>
      <td className="pr-2 text-xs">
        {rights.edit && machines.length > 0 && !["done", "skipped"].includes(s.status) ? (
          <select aria-label={t("jobs.machine_for", { step: STEP_FI[s.kind] })} className="border rounded px-1 text-xs" value={s.machine_profile_id ?? ""} onChange={(e) => void run(() => assignStep(job.id, s.kind, e.target.value || null))}>
            <option value="">{t("common.ei_konetta")}</option>{machines.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>) : (s.machine_name ?? "–")}
        {s.queue_position != null && <span className="ml-1 text-slate-500">{t("jobs.jono")}{s.queue_position}</span>}
      </td>
      <td className="whitespace-nowrap space-x-1">
        {rights.field && active && s.status === "pending" && <button className={btn} data-testid={`step-start-${s.kind}`} onClick={() => void run(() => stepAction(job.id, s.kind, "start"))}>{t("jobs.aloita")}</button>}
        {rights.field && active && s.status === "in_progress" && <button className={btn} data-testid={`step-finish-${s.kind}`} onClick={() => void run(() => stepAction(job.id, s.kind, "finish"))}>{t("jobs.paata")}</button>}
        {rights.edit && active && s.status === "pending" && (s.kind === "planing" || s.kind === "machining") && !skip && <button className={btn} onClick={() => setSkip(true)}>{t("jobs.ohita_2")}</button>}
        {skip && <span className="inline-flex gap-1"><input aria-label={t("jobs.ohituksen_syy")} className="border rounded px-1 text-xs w-32" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("common.syy")} />
          <button className={btn} disabled={!noteOk(note)} onClick={() => void run(() => stepAction(job.id, s.kind, "skip", note.trim())).then(() => setSkip(false))}>{t("jobs.ohita")}</button></span>}
      </td>
    </tr>
  );
}

function ActionDialog({ job, action, onClose, onDone }: { job: ProductionJob; action: "release" | "hold" | "cancel" | "complete"; onClose: () => void; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [reasons, setReasons] = useState<ReleaseReason[]>([]);
  const needNote = ACTION_NEEDS_NOTE[action];
  const [species, setSpecies] = useState<string>(job.species ?? "");
  const [needAck, setNeedAck] = useState(false);
  const [ack, setAck] = useState(false);
  const send = () => {
    setErr(null); setReasons([]);
    if (needNote && !noteOk(note)) return setErr(t("jobs.syy_on_pakollinen_vahintaan_3"));
    const extra = { ...(action === "release" && isJobSpecies(species) ? { species } : {}), ...(action === "complete" && ack ? { acknowledge_missing_tolerances: true } : {}) };
    jobAction(job.id, action, note.trim() || undefined, extra).then(onDone).catch((e) => {
      if (action === "complete" && isTolerancesUnacknowledged(e)) { setNeedAck(true); return setErr(null); }
      setReasons(reasonsFromError(e)); setErr(errMsg(e));
    });
  };
  return (
    <Modal title={`${JOB_ACTION_FI[action]} – ${job.number}`} onClose={onClose} testId="job-action-dialog">
      {action === "release" && <p className="text-sm">{t("jobs.vapautus_on_mahdollista_vain_kun")}</p>}
      {action === "cancel" && <p className="text-sm">{t("jobs.peruutus_purkaa_varaukset_eika_ole")}</p>}
      {action === "release" && (
        <Field label={job.species ? t("common.puulaji") : t("jobs.puulaji_pakollinen_jos_tyolle_ei")}>
          <select aria-label={t("common.puulaji")} data-testid="release-species" className={inp} value={species} onChange={(e) => setSpecies(e.target.value)}>
            <option value="">{t("jobs.ei_valintaa")}</option>{JOB_SPECIES_OPTIONS().map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>)}
      {needAck && (
        <div role="alert" className="border border-amber-400 bg-amber-50 rounded p-2 text-sm space-y-1" data-testid="tolerance-ack">
          <p><b>{TOLERANCES_ACK_TEXT()}.</b> {t("jobs.tyon_voi_merkita_valmiiksi_vain")}</p>
          <label className="flex items-center gap-1"><input type="checkbox" data-testid="tolerance-ack-check" checked={ack} onChange={(e) => setAck(e.target.checked)} />{t("jobs.kuittaan_etta_toleranssit_puuttuvat")}</label>
        </div>)}
      {(needNote || action === "release") && <Field label={needNote ? t("jobs.syy_pakollinen_3_merkkia") : t("common.huomautus_valinnainen")}><textarea aria-label={t("common.huomautus")} className={inp} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>}
      {reasons.length > 0 ? <><p role="alert" className="text-sm text-red-800" data-testid="release-refused">{err}</p><ReasonList reasons={reasons} testId="release-refused-reasons" /></> : <ErrorLine msg={err} />}
      <button data-testid="job-action-confirm" disabled={needAck && !ack} className={`${action === "cancel" ? "bg-red-700" : "bg-emerald-700"} text-white rounded px-3 py-1 text-sm disabled:opacity-50`}
        onClick={send}>{needAck ? t("jobs.kuittaa_ja_merkitse_valmiiksi") : JOB_ACTION_FI[action]}</button>
    </Modal>
  );
}

function Events({ id }: { id: string }) {
  const p = usePaged<JobEvent>((o) => listJobEvents(id, o), [id]);
  return (
    <section className="space-y-1" data-testid="job-events">
      <h4 className="font-medium text-sm">{t("common.tapahtumat")}</h4>
      <ul className="text-xs space-y-0.5">{p.items.map((e) => (
        <li key={e.id}><span className="text-slate-500">{fmtDateTime(e.created_at)}</span> [{e.kind}] {e.action}{e.step ? ` (${STEP_FI[e.step as keyof typeof STEP_FI] ?? e.step})` : ""}{e.to_status ? ` → ${e.to_status}` : ""}{e.note ? ` – ${e.note}` : ""}</li>))}
        {!p.items.length && !p.loading && <li className="text-slate-500">{t("common.ei_tapahtumia")}</li>}</ul>
      <Pager p={p} />
    </section>
  );
}

function ManufacturingFiles({ job, owner }: { job: ProductionJob; owner: boolean }) {
  const [out, setOut] = useState<ReturnType<typeof manufacturingFilesOutcome> | null>(null);
  return (
    <section className="space-y-1 border rounded p-2 bg-slate-50" data-testid="mfg-files">
      <h4 className="font-medium text-sm">{t("jobs.valmistustiedostot_btlx_dxf_step_ifc")}</h4>
      <p className="text-xs text-slate-600">{t("jobs.tiedostot_muodostetaan_vasta_kun_vapautusportti")}</p>
      {owner ? <button className={btn} data-testid="mfg-files-btn" onClick={() => { setOut(null); manufacturingFiles(job.id, "btlx").then(() => setOut({ kind: "other", text: t("jobs.file_created"), reasons: [] })).catch((e) => setOut(manufacturingFilesOutcome(e))); }}>{t("jobs.muodosta_valmistustiedostot_btlx")}</button>
        : <p className="text-xs text-slate-500">{t("jobs.vain_omistaja")}</p>}
      {out && (
        <div role="alert" data-testid="mfg-files-result" data-kind={out.kind} className={`text-sm rounded border px-2 py-1 ${out.kind === "not_implemented" ? "bg-sky-50 border-sky-300" : "bg-orange-50 border-orange-400"}`}>
          {out.kind === "not_implemented" && <b>501 </b>}{out.text}
          {out.reasons.length > 0 && <div className="mt-1"><ReasonList reasons={out.reasons} testId="mfg-reasons" /></div>}
        </div>)}
    </section>
  );
}

type Tab = "overview" | "labels" | "stock" | "quality" | "packing";
const tabsList = (): [Tab, string][] => [["overview", t("jobs.tab_overview")], ["labels", t("jobs.tab_labels")], ["stock", t("jobs.tab_stock")], ["quality", t("jobs.tab_quality")], ["packing", t("jobs.tab_packing")]];

function JobDetail({ id, rights, onChanged }: { id: string; rights: ProdRights; onChanged: () => void }) {
  const [j, setJ] = useState<ProductionJob | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [act, setAct] = useState<"release" | "hold" | "cancel" | "complete" | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [machines, setMachines] = useState<MachineProfile[]>([]);
  const load = useCallback(() => getJob(id).then((x) => { setJ(x); setErr(null); }).catch((e) => setErr(errMsg(e))), [id]);
   
  useEffect(() => { void load(); listMachines(true).then(setMachines).catch(() => {}); }, [load]);
  const reload = () => { void load(); onChanged(); };
  if (!j) return <ErrorLine msg={err} />;
  const actions = jobActions(j.status, rights);
  return (
    <div className="space-y-3" data-testid="job-detail" data-status={j.status}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-lg font-semibold">{t("cat.labour")} {j.number}</h3><Badge status={TONE[j.status]} label={JOB_STATUS_FI[j.status]} testId="job-status" />
        <span className="text-xs text-slate-500">{t("jobs.job_meta", { order: j.order_number ?? "–", version: j.version, logs: j.labels_total ?? 0 })} <span data-testid="job-species">{j.species ? SPECIES_FI[j.species] : t("common.ei_valittu_2")}</span></span>
        {j.stale && <span className="text-xs bg-red-100 text-red-900 rounded px-1.5" data-testid="job-stale">{t("jobs.suunnitelma_muuttunut")}</span>}
      </div>
      {j.hold_reason && <p className="text-sm bg-amber-50 border border-amber-300 rounded px-2 py-1" data-testid="job-hold-reason">{t("jobs.pysaytetty")} {j.hold_reason}</p>}
      {j.cancel_reason && <p className="text-sm bg-red-50 border border-red-300 rounded px-2 py-1">{t("jobs.peruttu")} {j.cancel_reason}</p>}
      <ErrorLine msg={err} />
      <div className="flex gap-1 border-b text-sm flex-wrap" role="tablist">
        {tabsList().map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} data-testid={`jobtab-${k}`} onClick={() => setTab(k)} className={`px-3 py-1 ${tab === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{l}</button>)}
      </div>
      {tab === "overview" && (
        <div className="space-y-3">
          {j.release_check && <ReleaseCheckPanel check={j.release_check} />}
          {actions.length > 0 && <div className="flex gap-2 flex-wrap" data-testid="job-actions">{actions.map((a) => (
            <button key={a} data-testid={`job-${a}`} className={a === "cancel" ? `${btn} border-red-400 text-red-700` : btnPrimary} onClick={() => setAct(a)}>{JOB_ACTION_FI[a]}</button>))}</div>}
          {!rights.owner && <p className="text-xs text-slate-500">{t("jobs.vapautus_pito_peruutus_ja_valmiiksi")}</p>}
          <table className="w-full text-sm border-collapse" data-testid="steps-table">
            <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("common.vaihe")}</th><th>{t("common.tila")}</th><th>{t("jobs.edistyminen")}</th><th>{t("common.kesto")}</th><th>{t("common.kone")}</th><th /></tr></thead>
            <tbody>{(j.steps ?? []).map((s) => <StepRow key={s.id} job={j} s={s} rights={rights} machines={machines} reload={reload} setErr={setErr} />)}</tbody>
          </table>
          <p className="text-xs text-slate-500">{t("jobs.kestot_ovat_luonnossaantoja_simuloitu_eivat")}</p>
          <ManufacturingFiles job={j} owner={rights.owner} />
          <Events id={j.id} />
        </div>)}
      {tab === "labels" && <LabelsPanel job={j} />}
      {tab === "stock" && <StockPanel job={j} rights={rights} onChanged={reload} />}
      {tab === "quality" && <QualityPanel job={j} rights={rights} onChanged={reload} />}
      {tab === "packing" && <PackingPanel job={j} rights={rights} onChanged={reload} />}
      {act && <ActionDialog job={j} action={act} onClose={() => setAct(null)} onDone={() => { setAct(null); reload(); }} />}
    </div>
  );
}

function NewJob({ onCreated }: { onCreated: (j: ProductionJob) => void }) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [sel, setSel] = useState("");
  const [note, setNote] = useState("");
  const [species, setSpecies] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { listOrders(undefined, 0).then((r) => setOrders(r.items.filter((o) => o.status !== "cancelled" && o.status !== "completed"))).catch((e) => setErr(errMsg(e))); }, []);
  return (
    <div className="border rounded p-2 space-y-1 bg-slate-50" data-testid="job-new">
      <h3 className="text-sm font-medium">{t("jobs.uusi_tyo_tilauksesta")}</h3>
      <select aria-label={t("common.tilaus_2")} data-testid="job-order-select" className={inp} value={sel} onChange={(e) => setSel(e.target.value)}>
        <option value="">{t("jobs.valitse_tilaus")}</option>{orders.map((o) => <option key={o.id} value={o.id}>{o.number} · {o.status_label} · {o.customer_name ?? "–"}</option>)}
      </select>
      <select aria-label={t("jobs.tyon_puulaji")} data-testid="job-species-select" className={inp} value={species} onChange={(e) => setSpecies(e.target.value)}>
        <option value="">{t("jobs.puulaji_valitaan_vapautuksessa")}</option>{JOB_SPECIES_OPTIONS().map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <input aria-label={t("jobs.tyon_huomautus")} className={inp} placeholder={t("common.huomautus_valinnainen")} value={note} onChange={(e) => setNote(e.target.value)} />
      <ErrorLine msg={err} />
      <button className={btnPrimary} data-testid="job-create" disabled={!sel} onClick={() => createJob({ order_id: sel, ...(note.trim() ? { note: note.trim() } : {}), ...(isJobSpecies(species) ? { species } : {}) }).then((j) => { setSel(""); setNote(""); setSpecies(""); setErr(null); onCreated(j); }).catch((e) => setErr(errMsg(e)))}>{t("jobs.luo_tyo")}</button>
      <p className="text-[11px] text-slate-500">{t("jobs.luonnostyo_on_sallittu_vahvistamattomalle_tilaukselle")}</p>
    </div>
  );
}

export default function Jobs({ rights }: { rights: ProdRights }) {
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const p = usePaged<ProductionJob>((o) => listJobs(filter || undefined, o), [filter]);
  const cur = sel ?? p.items[0]?.id ?? null;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[22rem_1fr] min-h-full" data-testid="jobs-view">
      <aside className="border-r p-3 space-y-2">
        <h2 className="font-semibold text-lg">{t("jobs.tuotantotyot")}</h2>
        <div className="flex flex-wrap gap-1" role="group" aria-label={t("jobs.tyosuodatin")}>{filters().map(([k, l]) => (
          <button key={k} data-testid={`job-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)} className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>))}</div>
        {rights.edit && <NewJob onCreated={(j) => { setSel(j.id); void p.reload(); }} />}
        <ErrorLine msg={p.error} />
        <ul className="space-y-1" data-testid="job-list">{p.items.map((j) => (
          <li key={j.id}><button data-testid="job-item" onClick={() => setSel(j.id)} className={`w-full text-left border rounded px-2 py-1 text-sm ${cur === j.id ? "border-emerald-600 bg-emerald-50" : ""}`}>
            <div className="flex items-center gap-1"><b>{j.number}</b><span className="ml-auto"><Badge status={TONE[j.status]} label={JOB_STATUS_FI[j.status]} /></span></div>
            <div className="text-xs text-slate-600">{t("common.tilaus")} {j.order_number ?? "–"}{j.current_step ? ` · ${STEP_FI[j.current_step as keyof typeof STEP_FI] ?? j.current_step}` : ""}</div>
            {j.status === "on_hold" && j.hold_reason && <div className="text-xs text-amber-900" data-testid="job-item-hold">{t("jobs.pysaytetty")} {j.hold_reason}</div>}</button></li>))}
          {!p.items.length && !p.loading && <li className="text-sm text-slate-500">{t("jobs.ei_toita")}</li>}</ul>
        <Pager p={p} />
      </aside>
      <div className="p-4 min-w-0">{cur ? <JobDetail key={cur} id={cur} rights={rights} onChanged={() => void p.reload()} /> : <p className="text-slate-500">{t("jobs.valitse_tyo")}</p>}</div>
    </div>
  );
}


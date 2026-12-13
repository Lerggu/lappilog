"use client";
import { numLocale, t } from "@/i18n";
import { useCallback, useEffect, useState } from "react";
import { downloadExport } from "@/lib/api";
import {
  EXPORT_KINDS, assemblyPdfUrl, createDeviation, createInspection, createLoadPlan, createPackingPlan, dispositionDeviation, getAssembly, getChecklists,
  getCuttingPlan, getJobStock, getLoadPlan, getPackingPlan, jobExportUrl, labelsPdfUrl, linkShipments, listDeviations, listInspections, listLabels, stockAction,
} from "@/lib/production";
import {
  DEVIATION_STATUS_FI, INSPECTION_FI, SEVERITY_FI, STAMP, STEP_FI, TOLERANCE_MISSING_TEXT, fmtKg, fmtMm, inspectionItems, inventoryTruncatedText, labelPdfPages, noteOk,
  type ProdRights,
} from "@/lib/productionLogic";
import type {
  Assembly, Checklist, Deviation, Inspection, JobCuttingPlan, JobStock, Label, LoadPlan, PackingPlan, ProductionJob, StepKind,
} from "@/types";
import { Badge, ErrorLine, Field, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "../sales/common";

const fmtM3 = (n: number | null | undefined) => (n == null ? "–" : n.toLocaleString(numLocale(), { maximumFractionDigits: 3 }));
const Draft = ({ text = STAMP() }: { text?: string }) => <span data-testid="draft-stamp" className="inline-block border-2 border-red-600 text-red-700 font-bold rounded px-2 py-0.5 uppercase text-[11px]">{text}</span>;

// ---------------------------------------------------------------- tarrat
export function LabelsPanel({ job }: { job: ProductionJob }) {
  const p = usePaged<Label>((o) => listLabels(job.id, o, 50), [job.id]);
  const [err, setErr] = useState<string | null>(null);
  const pages = labelPdfPages(p.total);
  const [page, setPage] = useState(0);
  const dl = (layout: "a4" | "roll") => {
    const pg = pages[page] ?? { offset: 0, limit: 2000, label: "" };
    return downloadExport(labelsPdfUrl(job.id, layout, pg.offset, pg.limit), `tarrat-${job.number}-${layout}${pages.length ? `-${pg.label}` : ""}.pdf`).catch((e) => setErr(errMsg(e)));
  };
  return (
    <section className="space-y-2" data-testid="labels-panel">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-medium text-sm">{t("jobpanel.qr_labels_h", { n: p.total ?? p.items.length })}</h4>
        <button className={btn} data-testid="labels-pdf-a4" onClick={() => void dl("a4")}>{t("jobpanel.lataa_pdf_a4_arkki_3")}</button>
        <button className={btn} data-testid="labels-pdf-roll" onClick={() => void dl("roll")}>{t("jobpanel.lataa_pdf_tarrarulla_60_35")}</button>
        {pages.length > 0 && (
          <label className="text-xs flex items-center gap-1">{t("jobpanel.tarrat")}
            <select aria-label={t("jobpanel.pdf_sivu")} data-testid="labels-pdf-page" className="border rounded px-1" value={page} onChange={(e) => setPage(Number(e.target.value))}>
              {pages.map((x, i) => <option key={i} value={i}>{x.label}</option>)}</select></label>)}
        {job.status === "draft" && <Draft />}
      </div>
      {pages.length > 0 && <p className="text-xs bg-sky-50 border border-sky-300 rounded px-2 py-1" data-testid="labels-pdf-paged">{t("jobpanel.labels_paged", { total: p.total })}</p>}
      <p className="text-xs text-slate-600">{t("jobpanel.qr_osoittaa_skannaussivulle_q_tunniste")}</p>
      <ErrorLine msg={err ?? p.error} />
      <table className="w-full text-xs border-collapse" data-testid="labels-table">
        <thead><tr className="text-left text-slate-500 border-b"><th>{t("jobpanel.jarj")}</th><th>{t("mat.l_log")}</th><th>{t("diag.th_wall")}</th><th>{t("jobpanel.kerros")}</th><th>{t("diag.th_course")}</th><th>{t("right.length")}</th><th>{t("jobpanel.qr_osoite")}</th></tr></thead>
        <tbody>{p.items.map((l) => (
          <tr key={l.id} className="border-b" data-testid="label-row"><td>{l.assembly_order}</td><td>{l.number}</td><td>{l.wall_id}</td><td>{l.floor_id}</td><td>{l.course}</td><td>{fmtMm(l.length_mm)}</td><td className="font-mono">{l.qr_url}</td></tr>))}</tbody>
      </table>
      <Pager p={p} />
    </section>
  );
}

// ---------------------------------------------------------------- katkaisu ja varasto
export function PlanView({ plan }: { plan: JobCuttingPlan }) {
  const s = plan.summary;
  return (
    <div className="space-y-2" data-testid="cutting-plan">
      <div className="flex items-center gap-2 flex-wrap"><b className="text-sm">{t("jobpanel.katkaisusuunnitelma")}</b>{plan.draft && <Draft text={plan.stamp || undefined} />}</div>
      <dl className="grid grid-cols-[14rem_1fr] text-sm gap-y-0.5">
        <dt className="text-slate-500">{t("jobpanel.hirsia_yhteensa")}</dt><dd>{s.logs}</dd>
        <dt className="text-slate-500">{t("jobpanel.varastopatkia_kaytetty")}</dt><dd data-testid="plan-inventory-bars">{t("jobpanel.inv_used", { bars: s.inventory_bars_used, pieces: s.pieces_from_inventory })}</dd>
        <dt className="text-slate-500">{t("jobpanel.uusia_aihioita")}</dt><dd data-testid="plan-new-bars">{s.new_bars}</dd>
        <dt className="text-slate-500">{t("jobpanel.ostettava_m")}</dt><dd>{fmtM3(s.purchased_volume_m3)}</dd>
        <dt className="text-slate-500">{t("mat.reusable")}</dt><dd>{s.reusable_offcuts.length} {t("common.pcs")}</dd>
      </dl>
      {s.inventory_truncated && <p className="text-xs bg-amber-50 border border-amber-300 rounded px-2 py-1" data-testid="inventory-truncated">{inventoryTruncatedText(s.inventory_max_pieces)}</p>}
      {s.reusable_offcuts.length > 0 && (
        <details data-testid="reusable-offcuts"><summary className="text-xs cursor-pointer text-slate-600">{t("jobpanel.reusable_h", { n: s.reusable_offcuts.length })}</summary>
          <ul className="text-xs mt-1">{s.reusable_offcuts.map((o, i) => <li key={i} data-testid="offcut" data-kind={o.kind ?? "raw"}>{o.kind === "profile" ? t("jobpanel.valmis_profiili", { profile_id: o.profile_id ?? "" }) : t("jobpanel.raw_ref", { id: o.raw_material_id ?? "" })} · {fmtMm(o.length_mm)} <span className="text-slate-500">{t("jobpanel.returns_as", { kind: o.kind === "profile" ? t("jobpanel.kind_profile") : t("jobpanel.kind_raw") })}</span></li>)}</ul></details>)}
      {s.to_purchase.length > 0 && (
        <table className="text-xs border-collapse" data-testid="to-purchase"><thead><tr className="text-left text-slate-500 border-b"><th className="pr-3">{t("jobpanel.ostettava_aihio")}</th><th className="pr-3">{t("right.length")}</th><th className="pr-3">{t("jobpanel.kpl_2")}</th><th>m³</th></tr></thead>
          <tbody>{s.to_purchase.map((r, i) => <tr key={i} className="border-b"><td className="pr-3">{r.raw_material_id}</td><td className="pr-3">{fmtMm(r.length_mm)}</td><td className="pr-3">{r.quantity}</td><td>{fmtM3(r.volume_m3)}</td></tr>)}</tbody></table>)}
      <details><summary className="text-xs cursor-pointer text-slate-600">{t("jobpanel.bars_summary", { stock: plan.inventory_bars.length, fresh: plan.new_bars.length })}</summary>
        <ul className="text-xs space-y-0.5 mt-1">
          {plan.inventory_bars.map((b) => <li key={b.id} data-testid="inv-bar">{t("common.varasto")} {b.id}: {fmtMm(b.stock_length_mm)} → {t("jobpanel.bar_pieces", { n: b.pieces.length, offcut: fmtMm(b.offcut_mm) })}{b.offcut_reusable ? t("jobpanel.kaytettava") : ""}</li>)}
          {plan.new_bars.slice(0, 40).map((b) => <li key={b.id}>{t("qrstatus.new")} {b.id}: {fmtMm(b.stock_length_mm)} → {t("jobpanel.bar_pieces", { n: b.pieces.length, offcut: fmtMm(b.offcut_mm) })}{b.offcut_reusable ? t("jobpanel.kaytettava") : ""}</li>)}
        </ul></details>
    </div>
  );
}

export function StockPanel({ job, rights, onChanged }: { job: ProductionJob; rights: ProdRights; onChanged: () => void }) {
  const [useInv, setUseInv] = useState(true);
  const [plan, setPlan] = useState<JobCuttingPlan | null>(null);
  const [stock, setStock] = useState<JobStock | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const loadStock = useCallback(() => getJobStock(job.id).then(setStock).catch((e) => setErr(errMsg(e))), [job.id]);
   
  useEffect(() => { void loadStock(); }, [loadStock]);
  const calc = () => { setBusy(true); getCuttingPlan(job.id, useInv).then((p) => { setPlan(p); setErr(null); }).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false)); };
  const act = (a: "reserve" | "release-reservation" | "issue" | "return-offcuts", msg: string) =>
    stockAction(job.id, a).then(() => { setErr(null); setInfo(msg); void loadStock(); onChanged(); }).catch((e) => setErr(errMsg(e)));
  const shown = plan ?? stock?.plan ?? null;
  const reserved = stock?.reservations.some((r) => r.status === "reserved") ?? false;
  return (
    <section className="space-y-3" data-testid="stock-panel">
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm flex items-center gap-1"><input type="checkbox" data-testid="use-inventory" checked={useInv} onChange={(e) => setUseInv(e.target.checked)} />{t("jobpanel.kayta_varastopatkia_ensin")}</label>
        <button className={btn} data-testid="plan-calc" disabled={busy} onClick={calc}>{t("jobpanel.laske_katkaisusuunnitelma")}</button>
        <span className="text-xs text-slate-500">{t("jobpanel.luonnos_ei_varaa_mitaan")}</span>
      </div>
      <ErrorLine msg={err} />{info && <Notice testId="stock-info">{info}</Notice>}
      {shown ? <PlanView plan={shown} /> : <p className="text-xs text-slate-500">{t("jobpanel.laske_suunnitelma_nahdaksesi_varastopatkat_uudet")}</p>}
      <div className="border rounded p-2 space-y-1 bg-slate-50" data-testid="reservations">
        <h4 className="font-medium text-sm">{t("jobpanel.varaus_ja_otto")}</h4>
        {stock?.reservations.length ? <ul className="text-xs">{stock.reservations.map((r, i) => <li key={i}>{t("common.era")} {r.item_id.slice(0, 8)}: {r.quantity} {t("jobpanel.pcs")} {({ reserved: t("jobpanel.res_reserved"), issued: t("jobpanel.res_issued"), released: t("jobpanel.res_released") } as Record<string, string>)[r.status]}</li>)}</ul> : <p className="text-xs text-slate-500">{t("jobpanel.ei_varauksia")}</p>}
        {stock?.issued_at && <p className="text-xs">{t("jobpanel.otettu")} {new Date(stock.issued_at).toLocaleString(numLocale())}</p>}
        {stock?.offcuts_returned_at && <p className="text-xs">{t("jobpanel.ylijaama_palautettu")} {new Date(stock.offcuts_returned_at).toLocaleString(numLocale())}</p>}
        {rights.edit ? (
          <div className="flex flex-wrap gap-2">
            <button className={btn} data-testid="stock-reserve" onClick={() => void act("reserve", t("jobpanel.varastopatkat_varattu"))}>{t("jobpanel.varaa_varastosta")}</button>
            <button className={btn} disabled={!reserved} onClick={() => void act("release-reservation", t("jobpanel.msg_released"))}>{t("jobpanel.pura_varaus")}</button>
            <button className={btn} data-testid="stock-issue" onClick={() => void act("issue", t("jobpanel.msg_issued"))}>{t("jobpanel.ota_varastosta_katkaisu_aloitettu")}</button>
            <button className={btn} data-testid="stock-return" onClick={() => void act("return-offcuts", t("jobpanel.hyodynnettava_ylijaama_palautettu_varastoon_uusina"))}>{t("jobpanel.palauta_ylijaama")}</button>
          </div>) : <p className="text-xs text-slate-500">{t("jobpanel.varaus_ja_otto_vaativat_omistajan")}</p>}
        <p className="text-[11px] text-slate-500">{t("jobpanel.varaus_vaatii_vapautetun_tyon_otto")}</p>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- laatu
function InspectionResult({ r }: { r: Inspection }) {
  return (
    <div className="border rounded p-2 text-sm space-y-1" data-testid="inspection" data-status={r.status}>
      <div className="flex items-center gap-2"><b>{STEP_FI[r.step]}{r.log_number != null ? t("common.hirsi", { log_number: r.log_number }) : ""}</b><Badge status={r.status === "passed" ? "completed" : r.status === "failed" ? "cancelled" : "pending"} label={INSPECTION_FI[r.status]} testId="inspection-status" /></div>
      {r.tolerance_missing && <p className="text-xs bg-sky-50 border border-sky-300 rounded px-2 py-1" data-testid="tolerance-missing">{TOLERANCE_MISSING_TEXT()}</p>}
      <ul className="text-xs">{r.items.map((i) => <li key={i.code}>{i.label}: {i.result === "not_measured" ? t("jobpanel.ei_mitattu") : i.result === "tolerance_missing" ? t("jobpanel.toleranssi_puuttuu") : i.result === "pass" ? "OK" : t("jobpanel.poikkeaa")}{i.measured_mm != null ? ` (${[t("jobpanel.measured", { mm: i.measured_mm }), i.expected_mm != null ? t("jobpanel.target", { mm: i.expected_mm }) : null, i.deviation_mm != null ? t("jobpanel.deviation", { mm: i.deviation_mm }) : null].filter(Boolean).join(", ")})` : ""}{i.message ? ` – ${i.message}` : ""}</li>)}</ul>
    </div>
  );
}

function InspectionForm({ job, lists, onDone }: { job: ProductionJob; lists: Checklist[]; onDone: (r: Inspection) => void }) {
  const [step, setStep] = useState<StepKind>("machining");
  const [log, setLog] = useState("");
  const [vals, setVals] = useState<Record<string, { expected?: string; measured?: string; ok?: boolean }>>({});
  const [err, setErr] = useState<string | null>(null);
  const cl = lists.find((c) => c.step === step);
  const set = (code: string, p: { expected?: string; measured?: string; ok?: boolean }) => setVals((v) => ({ ...v, [code]: { ...v[code], ...p } }));
  return (
    <div className="border rounded p-2 space-y-2 bg-slate-50" data-testid="inspection-form">
      <h4 className="font-medium text-sm">{t("jobpanel.kirjaa_tarkastus")}</h4>
      <div className="grid grid-cols-2 gap-2">
        <Field label={t("common.vaihe")}><select aria-label={t("jobpanel.tarkastuksen_vaihe")} className={inp} value={step} onChange={(e) => { setStep(e.target.value as StepKind); setVals({}); }}>{lists.map((c) => <option key={c.step} value={c.step}>{c.label}</option>)}</select></Field>
        <Field label={t("jobpanel.hirsinumero_valinnainen")}><input aria-label={t("jobpanel.hirsinumero")} className={inp} value={log} onChange={(e) => setLog(e.target.value)} /></Field>
      </div>
      {cl?.items.map((i) => (
        <div key={i.code} className="grid grid-cols-[1fr_6rem_6rem] gap-2 items-center text-sm" data-testid="check-item">
          <span>{i.label}{i.type === "measure" && <span className="text-[10px] text-slate-500"> {t("jobpanel.mm")}</span>}</span>
          {i.type === "measure" ? (<>
            <input aria-label={t("jobpanel.aria_target", { label: i.label })} className={inp} placeholder={t("jobpanel.tavoite")} value={vals[i.code]?.expected ?? ""} onChange={(e) => set(i.code, { expected: e.target.value })} />
            <input aria-label={t("jobpanel.aria_measured", { label: i.label })} className={inp} placeholder={t("jobpanel.mitattu")} value={vals[i.code]?.measured ?? ""} onChange={(e) => set(i.code, { measured: e.target.value })} /></>)
            : <label className="col-span-2 flex items-center gap-1"><input type="checkbox" aria-label={`${i.label}: OK`} checked={vals[i.code]?.ok === true} onChange={(e) => set(i.code, { ok: e.target.checked })} />OK</label>}
        </div>))}
      <p className="text-xs text-slate-600">{t("jobpanel.toleranssit_puuttuvat_toistaiseksi_vaaran_vahvistus")}</p>
      <ErrorLine msg={err} />
      <button className={btnPrimary} data-testid="inspection-save" onClick={() => {
        const items = inspectionItems(vals);
        if (!items.length) return setErr(t("jobpanel.kirjaa_vahintaan_yksi_mittaus_tai"));
        setErr(null);
        createInspection(job.id, { step, ...(log.trim() ? { log_number: log.trim() } : {}), items }).then(onDone).catch((e) => setErr(errMsg(e)));
      }}>{t("jobpanel.kirjaa_tarkastus")}</button>
    </div>
  );
}

export function QualityPanel({ job, rights, onChanged }: { job: ProductionJob; rights: ProdRights; onChanged: () => void }) {
  const [lists, setLists] = useState<Checklist[]>([]);
  const [insp, setInsp] = useState<Inspection[]>([]);
  const [devs, setDevs] = useState<Deviation[]>([]);
  const [last, setLast] = useState<Inspection | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [dStep, setDStep] = useState<StepKind>("machining");
  const [dDesc, setDDesc] = useState("");
  const [dSev, setDSev] = useState<"minor" | "major" | "critical">("minor");
  const [dLog, setDLog] = useState("");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const reload = useCallback(() => {
    listInspections(job.id).then(setInsp).catch((e) => setErr(errMsg(e)));
    listDeviations(job.id).then(setDevs).catch((e) => setErr(errMsg(e)));
  }, [job.id]);
   
  useEffect(() => { getChecklists().then(setLists).catch((e) => setErr(errMsg(e))); reload(); }, [reload]);
  const disp = (d: Deviation, a: "rework" | "reject" | "resolve") => {
    const n = notes[d.id] ?? "";
    if (!noteOk(n)) return setErr(t("jobpanel.kasittelyn_perustelu_on_pakollinen_vahintaan"));
    dispositionDeviation(d.id, a, n.trim()).then(() => { setErr(null); reload(); onChanged(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <section className="space-y-3" data-testid="quality-panel">
      {job.status === "draft" && <p className="text-xs bg-sky-50 border border-sky-300 rounded px-2 py-1" data-testid="quality-draft-note">{t("jobpanel.tarkastukset_ja_poikkeamat_voi_kirjata")}</p>}
      <ErrorLine msg={err} />
      {lists.length > 0 && <InspectionForm job={job} lists={lists} onDone={(r) => { setLast(r); reload(); onChanged(); }} />}
      {last && <InspectionResult r={last} />}
      <div className="space-y-1"><h4 className="font-medium text-sm">{t("jobpanel.inspections_h", { n: insp.length })}</h4>
        {insp.slice(0, 20).map((r) => <InspectionResult key={r.id} r={r} />)}{!insp.length && <p className="text-xs text-slate-500">{t("jobpanel.ei_tarkastuksia")}</p>}</div>
      <div className="space-y-1" data-testid="deviations">
        <h4 className="font-medium text-sm">{t("jobpanel.deviations_h", { n: devs.length })}</h4>
        {devs.map((d) => (
          <div key={d.id} className="border rounded p-2 text-sm space-y-1" data-testid="deviation" data-status={d.status}>
            <div className="flex items-center gap-2"><b>{STEP_FI[d.step]}{d.log_number != null ? t("common.hirsi", { log_number: d.log_number }) : ""}</b><Badge status={d.status === "resolved" ? "completed" : d.status === "open" ? "pending" : "in_progress"} label={DEVIATION_STATUS_FI[d.status]} /><span className="text-xs">{SEVERITY_FI[d.severity]}</span></div>
            <p>{d.description}</p>
            {d.disposition_note && <p className="text-xs text-slate-600">{t("jobpanel.kasittely")} {d.disposition_note}</p>}
            {rights.edit && d.status !== "resolved" && (
              <div className="flex flex-wrap gap-1 items-center"><input aria-label={t("jobpanel.kasittelyn_perustelu")} className="border rounded px-1 text-xs flex-1 min-w-40" placeholder={t("jobpanel.perustelu_pakollinen")} value={notes[d.id] ?? ""} onChange={(e) => setNotes({ ...notes, [d.id]: e.target.value })} />
                {d.status === "open" && <><button className={btn} onClick={() => disp(d, "rework")}>{t("devstatus.rework")}</button><button className={`${btn} text-red-700 border-red-400`} onClick={() => disp(d, "reject")}>{t("jobpanel.hylkaa_hirsi")}</button></>}
                <button className={btn} onClick={() => disp(d, "resolve")}>{t("common.ratkaise")}</button></div>)}
          </div>))}
        {!devs.length && <p className="text-xs text-slate-500">{t("jobpanel.ei_poikkeamia")}</p>}
        <div className="border rounded p-2 bg-slate-50 space-y-1">
          <b className="text-xs">{t("jobpanel.kirjaa_poikkeama")}</b>
          <div className="grid grid-cols-3 gap-1">
            <select aria-label={t("jobpanel.poikkeaman_vaihe")} className={inp} value={dStep} onChange={(e) => setDStep(e.target.value as StepKind)}>{(Object.keys(STEP_FI) as StepKind[]).map((k) => <option key={k} value={k}>{STEP_FI[k]}</option>)}</select>
            <select aria-label={t("jobpanel.vakavuus")} className={inp} value={dSev} onChange={(e) => setDSev(e.target.value as "minor" | "major" | "critical")}>{(Object.keys(SEVERITY_FI) as (keyof typeof SEVERITY_FI)[]).map((k) => <option key={k} value={k}>{SEVERITY_FI[k]}</option>)}</select>
            <input aria-label={t("jobpanel.poikkeaman_hirsinumero")} className={inp} placeholder={t("jobpanel.hirsi_valinn")} value={dLog} onChange={(e) => setDLog(e.target.value)} /></div>
          <input aria-label={t("jobpanel.poikkeaman_kuvaus")} className={inp} placeholder={t("settings.market_desc")} value={dDesc} onChange={(e) => setDDesc(e.target.value)} />
          <button className={btn} data-testid="deviation-create" disabled={!noteOk(dDesc)} onClick={() => createDeviation(job.id, { step: dStep, severity: dSev, description: dDesc.trim(), ...(dLog.trim() ? { log_number: dLog.trim() } : {}) }).then(() => { setDDesc(""); setDLog(""); reload(); onChanged(); }).catch((e) => setErr(errMsg(e)))}>{t("jobpanel.kirjaa_poikkeama")}</button>
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- pakkaus, kuormat, kokoonpano, viennit
export function PackingPanel({ job, rights, onChanged }: { job: ProductionJob; rights: ProdRights; onChanged: () => void }) {
  const [pack, setPack] = useState<PackingPlan | null>(null);
  const [loads, setLoads] = useState<LoadPlan | null>(null);
  const [asm, setAsm] = useState<Assembly | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [maxLogs, setMaxLogs] = useState("20");
  const [lim, setLim] = useState({ len: "", kg: "", m3: "" });
  const [linked, setLinked] = useState(false);
  const e = (x: unknown) => setErr(errMsg(x));
   
  useEffect(() => { getPackingPlan(job.id).then(setPack).catch(() => {}); getLoadPlan(job.id).then((l) => { setLoads(l); setLinked(l.loads.some((x) => x.shipment_id)); }).catch(() => {}); }, [job.id]);
  const num = (s: string) => (s.trim() === "" ? undefined : Number(s.replace(",", ".")));
  const dl = (url: string, name: string) => downloadExport(url, name).catch(e);
  return (
    <section className="space-y-4" data-testid="packing-panel">
      <ErrorLine msg={err} />{info && <Notice testId="packing-info">{info}</Notice>}
      <div className="space-y-1" data-testid="packing">
        <div className="flex items-center gap-2 flex-wrap"><h4 className="font-medium text-sm">{t("jobpanel.pakkauslista")}</h4>{pack?.draft && <Draft text={pack.stamp ?? undefined} />}</div>
        {rights.edit && <div className="flex gap-2 items-end"><Field label={t("jobpanel.enintaan_hirtta_nippu")}><input aria-label={t("jobpanel.hirsia_per_nippu")} className={inp} value={maxLogs} onChange={(x) => setMaxLogs(x.target.value)} /></Field>
          <button className={btnPrimary} data-testid="packing-create" onClick={() => createPackingPlan(job.id, { max_logs_per_bundle: Number(maxLogs) || 20 }).then((p) => { setPack(p); setErr(null); onChanged(); }).catch(e)}>{t("jobpanel.muodosta_pakkauslista")}</button></div>}
        {pack && <>
          <p className="text-xs">{t("jobpanel.pack_summary", { bundles: pack.bundles.length, logs: pack.logs_total, volume: fmtM3(pack.volume_m3), weight: fmtKg(pack.weight_kg) })}</p>
          {pack.weight_kg == null && <p className="text-xs bg-sky-50 border border-sky-300 rounded px-2 py-1" data-testid="weight-missing">{t("jobpanel.painoa_ei_voida_laskea_koska")}</p>}
          <table className="w-full text-xs border-collapse" data-testid="bundles"><thead><tr className="text-left text-slate-500 border-b"><th>{t("jobpanel.nippu")}</th><th>{t("jobpanel.kerros")}</th><th>{t("tab.logs")}</th><th>{t("right.assembly")}</th><th>{t("jobpanel.pisin")}</th><th>m³</th><th>kg</th></tr></thead>
            <tbody>{pack.bundles.map((b) => <tr key={b.number} className="border-b" data-over={b.over_limit ? "true" : "false"}><td>{b.number}{b.over_limit && <span className="ml-1 text-[10px] bg-red-100 text-red-900 rounded px-1" data-testid="bundle-over-limit">{t("jobpanel.ylittaa_rajan")}</span>}</td><td>{b.floor_id}</td><td>{b.log_ids.length}</td><td>{b.assembly_from}–{b.assembly_to}</td><td>{fmtMm(b.max_length_mm)}</td><td>{fmtM3(b.volume_m3)}</td><td>{b.weight_kg ?? "–"}</td></tr>)}</tbody></table>
          {pack.notes.length > 0 && <ul className="text-xs list-disc pl-4 text-slate-600">{pack.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}</>}
      </div>

      <div className="space-y-1" data-testid="loads">
        <div className="flex items-center gap-2 flex-wrap"><h4 className="font-medium text-sm">{t("jobpanel.kuormasuunnitelma")}</h4>{loads?.draft && <Draft text={loads.stamp ?? undefined} />}</div>
        {rights.edit && <div className="flex gap-2 items-end flex-wrap">
          <Field label={t("common.max_pituus_mm")}><input aria-label={t("jobpanel.kuorman_max_pituus")} className={inp} value={lim.len} onChange={(x) => setLim({ ...lim, len: x.target.value })} placeholder={t("jobpanel.oletus")} /></Field>
          <Field label={t("jobpanel.max_paino_kg")}><input aria-label={t("jobpanel.kuorman_max_paino")} className={inp} value={lim.kg} onChange={(x) => setLim({ ...lim, kg: x.target.value })} placeholder={t("jobpanel.oletus")} /></Field>
          <Field label={t("jobpanel.max_tilavuus_m")}><input aria-label={t("jobpanel.kuorman_max_tilavuus")} className={inp} value={lim.m3} onChange={(x) => setLim({ ...lim, m3: x.target.value })} placeholder={t("jobpanel.oletus")} /></Field>
          <button className={btnPrimary} data-testid="loads-create" onClick={() => createLoadPlan(job.id, { max_length_mm: num(lim.len), max_weight_kg: num(lim.kg), max_volume_m3: num(lim.m3) }).then((l) => { setLoads(l); setErr(null); }).catch(e)}>{t("jobpanel.laske_kuormat")}</button></div>}
        {loads && loads.loads.length > 0 && <>
          {loads.limits_source !== "request" && loads.limits && <p className="text-xs bg-amber-50 border border-amber-300 rounded px-2 py-1" data-testid="limits-example">{t("jobpanel.limits_example", { scope: loads.limits_source === "default_example" ? t("jobpanel.limits_all") : t("jobpanel.limits_some") })} {Object.entries(loads.limits ?? {}).map(([k, v]) => `${k}=${v ?? "–"}`).join(", ")}.</p>}
          <table className="w-full text-xs border-collapse" data-testid="load-table"><thead><tr className="text-left text-slate-500 border-b"><th>{t("jobpanel.kuorma")}</th><th>{t("jobpanel.nippuja")}</th><th>{t("tab.logs")}</th><th>{t("jobpanel.pisin")}</th><th>m³</th><th>kg</th><th>{t("jobpanel.raja")}</th><th>{t("jobpanel.toimitus")}</th></tr></thead>
            <tbody>{loads.loads.map((l) => <tr key={l.id} className="border-b" data-over={l.over_limit}><td>{l.load_no}</td><td>{l.bundle_numbers.join(", ")}</td><td>{l.logs_count}</td><td>{fmtMm(l.max_length_mm)}</td><td>{fmtM3(l.volume_m3)}</td><td>{l.weight_kg ?? "–"}</td><td>{l.over_limit ? <b className="text-red-700">{t("jobpanel.ylittaa")}</b> : "ok"}</td><td>{l.shipment_id ? "luotu" : "–"}</td></tr>)}</tbody></table>
          {loads.notes.length > 0 && <ul className="text-xs list-disc pl-4 text-slate-600">{loads.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
          {rights.edit && <button className={btn} data-testid="link-shipments" disabled={linked || loads.loads.some((l) => l.over_limit)}
            onClick={() => linkShipments(job.id).then((r) => { setLinked(true); setInfo(t("jobpanel.luotu_suunniteltua_toimitusta_tila_suunniteltu", { length: r.loads.length })); setErr(null); }).catch(e)}>{t("jobpanel.luo_toimitukset_kuormista")}</button>}
          {loads.loads.some((l) => l.over_limit) && <p className="text-xs text-red-700">{t("jobpanel.rajan_ylittava_kuorma_estaa_toimitusten")}</p>}</>}
      </div>

      <div className="space-y-1" data-testid="assembly">
        <h4 className="font-medium text-sm">{t("jobpanel.kokoonpano_ohje")}</h4>
        <div className="flex gap-2 flex-wrap items-center">
          <button className={btn} data-testid="assembly-load" onClick={() => getAssembly(job.id).then((a) => { setAsm(a); setErr(null); }).catch(e)}>{t("jobpanel.nayta_asennusjarjestys")}</button>
          <button className={btn} data-testid="assembly-pdf" onClick={() => void dl(assemblyPdfUrl(job.id), `kokoonpano-${job.number}.pdf`)}>{t("jobpanel.lataa_kokoonpano_ohje_pdf")}</button>
          <Draft />
        </div>
        {asm && <div className="text-xs space-y-1 max-h-64 overflow-auto border rounded p-2" data-testid="assembly-seq">{asm.sequence.map((f) => (
          <div key={f.floor_id}><b>{t("jobpanel.kerros")} {f.floor_id}</b>{f.courses.map((c) => <div key={c.course} className="ml-2">{t("right.course")} {c.course}: {c.walls.map((w) => `${w.wall_id} (${w.logs.map((l) => l.number).join(", ")})`).join(" · ")}</div>)}</div>))}</div>}
      </div>

      <div className="space-y-1" data-testid="exports">
        <h4 className="font-medium text-sm">{t("jobpanel.luonnosviennit")}</h4>
        <p className="text-xs text-slate-600"><b className="text-red-700">{STAMP()}</b>{t("jobpanel.tiedostoissa_on_leima_eivat_ole")}</p>
        <div className="flex flex-wrap gap-2">{EXPORT_KINDS.map((k) => <button key={k} className={btn} data-testid={`export-${k}`} onClick={() => void dl(jobExportUrl(job.id, k), `${job.number}-${k}`)}>{k.toUpperCase().replace(".", " .")}</button>)}</div>
      </div>
    </section>
  );
}

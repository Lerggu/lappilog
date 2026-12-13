"use client";
import { useCallback, useEffect, useState } from "react";
import { approveValidation, createApproval, listApprovals, listMachines, listValidations, revokeApproval, runValidation } from "@/lib/production";
import { listProjectsAll } from "@/lib/sales";
import { APPROVAL_KIND_FI, CHECK_STATUS_FI, MACHINE_KIND_EXPLAIN, noteOk, type ProdRights } from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { DesignApproval, MachineProfile, ProductionValidation } from "@/types";
import { ErrorLine, Field, Notice, btn, btnPrimary, errMsg, inp } from "../sales/common";
import { t } from "@/i18n";

const CHECK_TONE: Record<string, string> = { ok: "bg-emerald-100 text-emerald-900", failed: "bg-red-100 text-red-900", unverified: "bg-amber-100 text-amber-900", manual: "bg-sky-100 text-sky-900" };

function ValidationCard({ v, rights, onChanged, setErr }: { v: ProductionValidation; rights: ProdRights; onChanged: () => void; setErr: (m: string | null) => void }) {
  const [confirm, setConfirm] = useState(false);
  const manual = v.checks.some((c) => c.status === "manual");
  const canApprove = rights.owner && v.status === "passed" && v.valid && !v.approved;
  return (
    <div className={`border rounded p-2 space-y-1 ${v.valid ? "" : "opacity-70"}`} data-testid="validation" data-status={v.status} data-valid={v.valid}>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <b>{t("appr.validointi_v")}{v.version}</b>
        <span className={`text-xs rounded px-1.5 py-0.5 ${v.status === "passed" ? "bg-emerald-100" : v.status === "failed" ? "bg-red-100" : "bg-amber-100"}`} data-testid="validation-status">{{ passed: t("appr.lapaisty"), incomplete: t("inspection.incomplete"), failed: t("check.failed") }[v.status]}</span>
        {v.approved && <span className="text-xs bg-emerald-200 rounded px-1.5" data-testid="validation-approved">{t("qstatus.accepted")} {fmtDateTime(v.approved_at)}</span>}
        {!v.valid && <span className="text-xs bg-red-100 text-red-900 rounded px-1.5" data-testid="invalidated">{t("appr.mitatoity")}{v.invalidated_at ? ` ${fmtDateTime(v.invalidated_at)}` : t("appr.suunnitelma_muuttunut")}</span>}
        <span className="text-xs text-slate-500 ml-auto">{fmtDateTime(v.created_at)}</span>
      </div>
      <ul className="text-xs space-y-0.5" data-testid="validation-checks">{v.checks.map((c, i) => (
        <li key={`${c.code}-${i}`} data-testid="check-row" data-status={c.status}><span className={`inline-block rounded px-1 mr-1 ${CHECK_TONE[c.status]}`}>{CHECK_STATUS_FI[c.status]}</span><code className="text-[10px]">{c.code}</code> {c.message}
          {c.code === "MACHINE_KIND" && c.status === "failed" && <div className="ml-1 mt-0.5 text-red-900 bg-red-50 border border-red-200 rounded px-1.5 py-0.5" data-testid="machine-kind-explain">{MACHINE_KIND_EXPLAIN()}</div>}</li>))}</ul>
      {manual && <p className="text-xs text-slate-600">{t("appr.kasin_kuitattavat_tarkistukset_esim_tormaystarkastus")}</p>}
      {canApprove && (
        <div className="flex items-center gap-2 flex-wrap">
          {manual && <label className="text-xs flex items-center gap-1"><input type="checkbox" data-testid="confirm-manual" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />{t("appr.kuittaan_kasin_tehtavat_tarkistukset_tehdyiksi")}</label>}
          <button className={btnPrimary} data-testid="validation-approve" onClick={() => approveValidation(v.id, confirm).then(() => { setErr(null); onChanged(); }).catch((e) => setErr(errMsg(e)))}>{t("appr.hyvaksy_validointi")}</button>
        </div>)}
      {rights.owner && v.status !== "passed" && v.valid && <p className="text-xs text-slate-500">{t("appr.hyvaksynta_vaatii_statuksen_lapaisty_vahvistamattomat")}</p>}
    </div>
  );
}

export default function Approvals({ rights }: { rights: ProdRights }) {
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [pid, setPid] = useState("");
  const [apps, setApps] = useState<DesignApproval[]>([]);
  const [vals, setVals] = useState<ProductionValidation[]>([]);
  const [machines, setMachines] = useState<MachineProfile[]>([]);
  const [machine, setMachine] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [kind, setKind] = useState<"structural" | "manufacturing">("structural");
  const [name, setName] = useState("");
  const [qual, setQual] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => {
    listProjectsAll().then((p) => { setProjects(p.map((x) => ({ id: x.id, name: x.name }))); if (p[0]) setPid(p[0].id); }).catch((e) => setErr(errMsg(e)));
    listMachines(true).then(setMachines).catch(() => {});
  }, []);
  const load = useCallback(() => {
    if (!pid) return;
    listApprovals(pid).then(setApps).catch((e) => setErr(errMsg(e)));
    listValidations(pid).then(setVals).catch((e) => setErr(errMsg(e)));
  }, [pid]);
   
  useEffect(() => { load(); }, [load]);
  const submit = () => {
    if (!noteOk(name)) return setErr(t("appr.hyvaksyjan_nimi_on_pakollinen"));
    if (kind === "structural" && !qual.trim()) return setErr(t("appr.rakennesuunnittelijan_hyvaksynta_vaatii_patevyyden_qualification"));
    setErr(null);
    createApproval(pid, { kind, approver_name: name.trim(), ...(qual.trim() ? { qualification: qual.trim() } : {}), ...(note.trim() ? { note: note.trim() } : {}) })
      .then(() => { setInfo(t("appr.recorded", { kind: APPROVAL_KIND_FI[kind] })); setName(""); setQual(""); setNote(""); load(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="p-4 space-y-4 max-w-4xl" data-testid="approvals-view">
      <h2 className="font-semibold text-lg">{t("appr.hyvaksynnat_ja_valmistusvalidointi")}</h2>
      <p className="text-xs text-slate-600">{t("appr.hyvaksynnat_ja_validoinnit_sidotaan_projektin")}</p>
      <Field label={t("draw.project")}><select aria-label={t("draw.project")} data-testid="approval-project" className={inp} value={pid} onChange={(e) => setPid(e.target.value)}>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
      <ErrorLine msg={err} />{info && <Notice testId="approval-info">{info}</Notice>}

      <section className="space-y-2" data-testid="approvals">
        <h3 className="font-medium">{t("appr.hyvaksynnat_14")}</h3>
        <ul className="space-y-1">{apps.map((a) => (
          <li key={a.id} className={`border rounded px-2 py-1 text-sm ${a.valid ? "" : "opacity-70 bg-slate-50"}`} data-testid="approval-row" data-kind={a.kind} data-valid={a.valid}>
            <div className="flex flex-wrap items-center gap-2"><b>{APPROVAL_KIND_FI[a.kind]}</b>
              {a.valid ? <span className="text-xs bg-emerald-100 text-emerald-900 rounded px-1.5">{t("common.voimassa")}</span> : <span className="text-xs bg-red-100 text-red-900 rounded px-1.5" data-testid="approval-invalid">{t("appr.mitatoity")}{a.invalidated_reason ? `: ${a.invalidated_reason}` : ""}</span>}
              <span className="text-xs text-slate-500">v{a.version} · {fmtDateTime(a.approved_at)}</span>
              {rights.owner && !a.invalidated_at && <button className={`${btn} ml-auto`} data-testid="approval-revoke" onClick={() => revokeApproval(a.id, t("appr.peruttu_kayttoliittymasta")).then(load).catch((e) => setErr(errMsg(e)))}>{t("appr.mitatoi")}</button>}</div>
            <div className="text-xs text-slate-600">{a.approver_name}{a.qualification ? ` · ${a.qualification}` : ""}{a.note ? ` · ${a.note}` : ""}</div>
          </li>))}
          {!apps.length && <li className="text-xs text-slate-500">{t("appr.ei_hyvaksyntoja")}</li>}</ul>
        {rights.owner ? (
          <div className="border rounded p-2 bg-slate-50 space-y-1" data-testid="approval-form">
            <b className="text-xs">{t("appr.kirjaa_hyvaksynta_vain_omistaja")}</b>
            <div className="grid grid-cols-2 gap-2">
              <Field label={t("right.species")}><select aria-label={t("appr.hyvaksynnan_laji")} className={inp} value={kind} onChange={(e) => setKind(e.target.value as "structural" | "manufacturing")}><option value="structural">{t("appr.rakennesuunnittelija")}</option><option value="manufacturing">{t("appr.valmistustekninen")}</option></select></Field>
              <Field label={t("appr.hyvaksyjan_nimi")}><input aria-label={t("appr.hyvaksyjan_nimi")} className={inp} value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label={kind === "structural" ? t("appr.patevyys_pakollinen") : t("appr.patevyys")}><input aria-label={t("appr.patevyys")} className={inp} value={qual} onChange={(e) => setQual(e.target.value)} /></Field>
              <Field label={t("common.huomautus")}><input aria-label={t("appr.hyvaksynnan_huomautus")} className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            </div>
            <button className={btnPrimary} data-testid="approval-create" onClick={submit}>{t("appr.kirjaa_hyvaksynta")}</button>
          </div>) : <p className="text-xs text-slate-500">{t("appr.hyvaksyntojen_kirjaus_vaatii_omistajan_roolin")}</p>}
      </section>

      <section className="space-y-2" data-testid="validations">
        <h3 className="font-medium">{t("appr.valmistusvalidointi")}</h3>
        {rights.edit && <div className="flex items-end gap-2"><Field label={t("appr.konekohtainen_tarkistus_valinnainen")}><select aria-label={t("appr.koneprofiili")} className={inp} value={machine} onChange={(e) => setMachine(e.target.value)}><option value="">{t("common.ei_konetta")}</option>{machines.map((m) => <option key={m.id} value={m.id}>{m.name}{m.status === "unverified" ? t("appr.vahvistamaton") : ""}</option>)}</select></Field>
          <button className={btnPrimary} data-testid="validation-run" disabled={!pid} onClick={() => runValidation(pid, machine || undefined).then(() => { setErr(null); load(); }).catch((e) => setErr(errMsg(e)))}>{t("appr.aja_validointi")}</button></div>}
        {vals.map((v) => <ValidationCard key={v.id} v={v} rights={rights} onChanged={load} setErr={setErr} />)}
        {!vals.length && <p className="text-xs text-slate-500">{t("appr.ei_validointeja")}</p>}
      </section>
    </div>
  );
}

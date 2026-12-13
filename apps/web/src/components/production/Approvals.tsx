"use client";
import { useCallback, useEffect, useState } from "react";
import { approveValidation, createApproval, listApprovals, listMachines, listValidations, revokeApproval, runValidation } from "@/lib/production";
import { listProjectsAll } from "@/lib/sales";
import { APPROVAL_KIND_FI, CHECK_STATUS_FI, MACHINE_KIND_EXPLAIN, noteOk, type ProdRights } from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { DesignApproval, MachineProfile, ProductionValidation } from "@/types";
import { ErrorLine, Field, Notice, btn, btnPrimary, errMsg, inp } from "../sales/common";

const CHECK_TONE: Record<string, string> = { ok: "bg-emerald-100 text-emerald-900", failed: "bg-red-100 text-red-900", unverified: "bg-amber-100 text-amber-900", manual: "bg-sky-100 text-sky-900" };

function ValidationCard({ v, rights, onChanged, setErr }: { v: ProductionValidation; rights: ProdRights; onChanged: () => void; setErr: (m: string | null) => void }) {
  const [confirm, setConfirm] = useState(false);
  const manual = v.checks.some((c) => c.status === "manual");
  const canApprove = rights.owner && v.status === "passed" && v.valid && !v.approved;
  return (
    <div className={`border rounded p-2 space-y-1 ${v.valid ? "" : "opacity-70"}`} data-testid="validation" data-status={v.status} data-valid={v.valid}>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <b>Validointi v{v.version}</b>
        <span className={`text-xs rounded px-1.5 py-0.5 ${v.status === "passed" ? "bg-emerald-100" : v.status === "failed" ? "bg-red-100" : "bg-amber-100"}`} data-testid="validation-status">{{ passed: "Läpäisty", incomplete: "Keskeneräinen", failed: "Epäonnistui" }[v.status]}</span>
        {v.approved && <span className="text-xs bg-emerald-200 rounded px-1.5" data-testid="validation-approved">Hyväksytty {fmtDateTime(v.approved_at)}</span>}
        {!v.valid && <span className="text-xs bg-red-100 text-red-900 rounded px-1.5" data-testid="invalidated">Mitätöity{v.invalidated_at ? ` ${fmtDateTime(v.invalidated_at)}` : " (suunnitelma muuttunut)"}</span>}
        <span className="text-xs text-slate-500 ml-auto">{fmtDateTime(v.created_at)}</span>
      </div>
      <ul className="text-xs space-y-0.5" data-testid="validation-checks">{v.checks.map((c, i) => (
        <li key={`${c.code}-${i}`} data-testid="check-row" data-status={c.status}><span className={`inline-block rounded px-1 mr-1 ${CHECK_TONE[c.status]}`}>{CHECK_STATUS_FI[c.status]}</span><code className="text-[10px]">{c.code}</code> {c.message}
          {c.code === "MACHINE_KIND" && c.status === "failed" && <div className="ml-1 mt-0.5 text-red-900 bg-red-50 border border-red-200 rounded px-1.5 py-0.5" data-testid="machine-kind-explain">{MACHINE_KIND_EXPLAIN()}</div>}</li>))}</ul>
      {manual && <p className="text-xs text-slate-600">Käsin kuitattavat tarkistukset (esim. törmäystarkastus, jota ei ole toteutettu): ihminen kuittaa ne hyväksynnässä.</p>}
      {canApprove && (
        <div className="flex items-center gap-2 flex-wrap">
          {manual && <label className="text-xs flex items-center gap-1"><input type="checkbox" data-testid="confirm-manual" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />Kuittaan käsin tehtävät tarkistukset tehdyiksi</label>}
          <button className={btnPrimary} data-testid="validation-approve" onClick={() => approveValidation(v.id, confirm).then(() => { setErr(null); onChanged(); }).catch((e) => setErr(errMsg(e)))}>Hyväksy validointi</button>
        </div>)}
      {rights.owner && v.status !== "passed" && v.valid && <p className="text-xs text-slate-500">Hyväksyntä vaatii statuksen »Läpäisty«. Vahvistamattomat tiedot (esim. toleranssit, koneen rajat) pitävät tuloksen keskeneräisenä.</p>}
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
    if (!noteOk(name)) return setErr("Hyväksyjän nimi on pakollinen.");
    if (kind === "structural" && !qual.trim()) return setErr("Rakennesuunnittelijan hyväksyntä vaatii pätevyyden (qualification).");
    setErr(null);
    createApproval(pid, { kind, approver_name: name.trim(), ...(qual.trim() ? { qualification: qual.trim() } : {}), ...(note.trim() ? { note: note.trim() } : {}) })
      .then(() => { setInfo(`${APPROVAL_KIND_FI[kind]} kirjattu nykyiselle versiolle.`); setName(""); setQual(""); setNote(""); load(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="p-4 space-y-4 max-w-4xl" data-testid="approvals-view">
      <h2 className="font-semibold text-lg">Hyväksynnät ja valmistusvalidointi</h2>
      <p className="text-xs text-slate-600">Hyväksynnät ja validoinnit sidotaan projektin versioon. Mikä tahansa suunnitelman muutos (myös kumoa/palauta) mitätöi ne, ja vapautetut työt pysäytetään. AI ei hyväksy mitään; hyväksyntä on aina ihmisen kirjaama.</p>
      <Field label="Projekti"><select aria-label="Projekti" data-testid="approval-project" className={inp} value={pid} onChange={(e) => setPid(e.target.value)}>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
      <ErrorLine msg={err} />{info && <Notice testId="approval-info">{info}</Notice>}

      <section className="space-y-2" data-testid="approvals">
        <h3 className="font-medium">Hyväksynnät (§14)</h3>
        <ul className="space-y-1">{apps.map((a) => (
          <li key={a.id} className={`border rounded px-2 py-1 text-sm ${a.valid ? "" : "opacity-70 bg-slate-50"}`} data-testid="approval-row" data-kind={a.kind} data-valid={a.valid}>
            <div className="flex flex-wrap items-center gap-2"><b>{APPROVAL_KIND_FI[a.kind]}</b>
              {a.valid ? <span className="text-xs bg-emerald-100 text-emerald-900 rounded px-1.5">Voimassa</span> : <span className="text-xs bg-red-100 text-red-900 rounded px-1.5" data-testid="approval-invalid">Mitätöity{a.invalidated_reason ? `: ${a.invalidated_reason}` : ""}</span>}
              <span className="text-xs text-slate-500">v{a.version} · {fmtDateTime(a.approved_at)}</span>
              {rights.owner && !a.invalidated_at && <button className={`${btn} ml-auto`} data-testid="approval-revoke" onClick={() => revokeApproval(a.id, "Peruttu käyttöliittymästä").then(load).catch((e) => setErr(errMsg(e)))}>Mitätöi</button>}</div>
            <div className="text-xs text-slate-600">{a.approver_name}{a.qualification ? ` · ${a.qualification}` : ""}{a.note ? ` · ${a.note}` : ""}</div>
          </li>))}
          {!apps.length && <li className="text-xs text-slate-500">Ei hyväksyntöjä.</li>}</ul>
        {rights.owner ? (
          <div className="border rounded p-2 bg-slate-50 space-y-1" data-testid="approval-form">
            <b className="text-xs">Kirjaa hyväksyntä (vain omistaja)</b>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Laji"><select aria-label="Hyväksynnän laji" className={inp} value={kind} onChange={(e) => setKind(e.target.value as "structural" | "manufacturing")}><option value="structural">Rakennesuunnittelija</option><option value="manufacturing">Valmistustekninen</option></select></Field>
              <Field label="Hyväksyjän nimi"><input aria-label="Hyväksyjän nimi" className={inp} value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label={kind === "structural" ? "Pätevyys (pakollinen)" : "Pätevyys"}><input aria-label="Pätevyys" className={inp} value={qual} onChange={(e) => setQual(e.target.value)} /></Field>
              <Field label="Huomautus"><input aria-label="Hyväksynnän huomautus" className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            </div>
            <button className={btnPrimary} data-testid="approval-create" onClick={submit}>Kirjaa hyväksyntä</button>
          </div>) : <p className="text-xs text-slate-500">Hyväksyntöjen kirjaus vaatii omistajan roolin.</p>}
      </section>

      <section className="space-y-2" data-testid="validations">
        <h3 className="font-medium">Valmistusvalidointi</h3>
        {rights.edit && <div className="flex items-end gap-2"><Field label="Konekohtainen tarkistus (valinnainen)"><select aria-label="Koneprofiili" className={inp} value={machine} onChange={(e) => setMachine(e.target.value)}><option value="">(ei konetta)</option>{machines.map((m) => <option key={m.id} value={m.id}>{m.name}{m.status === "unverified" ? " (vahvistamaton)" : ""}</option>)}</select></Field>
          <button className={btnPrimary} data-testid="validation-run" disabled={!pid} onClick={() => runValidation(pid, machine || undefined).then(() => { setErr(null); load(); }).catch((e) => setErr(errMsg(e)))}>Aja validointi</button></div>}
        {vals.map((v) => <ValidationCard key={v.id} v={v} rights={rights} onChanged={load} setErr={setErr} />)}
        {!vals.length && <p className="text-xs text-slate-500">Ei validointeja.</p>}
      </section>
    </div>
  );
}

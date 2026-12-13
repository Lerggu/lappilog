"use client";
import { useCallback, useEffect, useState } from "react";
import { createMachine, getQueues, listMachines, patchMachine } from "@/lib/production";
import { MACHINE_KIND_FI, STEP_FI, fmtMinutes, fmtMm, type ProdRights } from "@/lib/productionLogic";
import type { MachineKind, MachineProfile, Queues } from "@/types";
import { ErrorLine, Field, btn, btnPrimary, errMsg, inp } from "../sales/common";
import { t } from "@/i18n";

const Unverified = () => <span data-testid="machine-unverified" className="text-[10px] rounded px-1 py-px bg-amber-100 text-amber-900 border border-amber-300" title={t("machines.koneen_rajat_ja_kyvyt_eivat")}>{t("machines.unverified")}</span>;

export default function Machines({ rights }: { rights: ProdRights }) {
  const [machines, setMachines] = useState<MachineProfile[]>([]);
  const [queues, setQueues] = useState<Queues | null>(null);
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [f, setF] = useState({ name: "", kind: "saw" as MachineKind, len: "", w: "", h: "" });
  const load = useCallback(() => {
    listMachines().then(setMachines).catch((e) => setErr(errMsg(e)));
    getQueues(filter || undefined).then(setQueues).catch((e) => setErr(errMsg(e)));
  }, [filter]);
   
  useEffect(() => { load(); }, [load]);
  const n = (s: string) => (s.trim() === "" ? undefined : Number(s));
  const add = () => {
    if (f.name.trim().length < 2) return setErr(t("machines.koneen_nimi_on_pakollinen"));
    for (const v of [f.len, f.w, f.h]) if (v.trim() !== "" && !(Number(v) > 0)) return setErr(t("machines.rajojen_on_oltava_positiivisia_lukuja"));
    setErr(null);
    createMachine({ name: f.name.trim(), kind: f.kind, max_length_mm: n(f.len), max_width_mm: n(f.w), max_height_mm: n(f.h) }).then(() => { setF({ name: "", kind: "saw", len: "", w: "", h: "" }); load(); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="p-4 grid grid-cols-1 xl:grid-cols-2 gap-6" data-testid="machines-view">
      <section className="space-y-2">
        <h2 className="font-semibold text-lg">{t("machines.koneprofiilit")}</h2>
        <p className="text-xs text-slate-600">{t("machines.yleiset_koneprofiilit_uusi_profiili_on")}</p>
        <ErrorLine msg={err} />
        <ul className="space-y-1" data-testid="machine-list">{machines.map((m) => (
          <li key={m.id} className="border rounded px-2 py-1 text-sm" data-testid="machine-row" data-status={m.status}>
            <div className="flex items-center gap-2"><b>{m.name}</b><span className="text-xs text-slate-500">{MACHINE_KIND_FI[m.kind]}</span>{m.status === "unverified" ? <Unverified /> : <span className="text-[10px] bg-emerald-100 text-emerald-900 rounded px-1">{t("machines.vahvistettu")}</span>}
              {!m.active && <span className="text-xs text-slate-500">{t("machines.ei_kaytossa")}</span>}
              {rights.edit && <button className={`${btn} ml-auto`} onClick={() => patchMachine(m.id, { active: !m.active }).then(load).catch((e) => setErr(errMsg(e)))}>{m.active ? t("machines.poista_kaytosta") : t("machines.ota_kayttoon")}</button>}</div>
            <div className="text-xs text-slate-600">{t("machines.max_pituus_2")} {fmtMm(m.max_length_mm)} {t("machines.leveys")} {fmtMm(m.max_width_mm)} {t("common.korkeus")} {fmtMm(m.max_height_mm)}{m.verification_source ? t("machines.lahde", { verification_source: m.verification_source }) : ""}</div>
          </li>))}
          {!machines.length && <li className="text-xs text-slate-500">{t("machines.ei_koneprofiileja")}</li>}</ul>
        {rights.edit && (
          <div className="border rounded p-2 bg-slate-50 space-y-1" data-testid="machine-form">
            <b className="text-xs">{t("machines.lisaa_koneprofiili")}</b>
            <div className="grid grid-cols-2 gap-2">
              <Field label={t("embed.name")}><input aria-label={t("machines.koneen_nimi")} className={inp} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
              <Field label={t("right.species")}><select aria-label={t("machines.koneen_laji")} className={inp} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as MachineKind })}>{(Object.keys(MACHINE_KIND_FI) as MachineKind[]).map((k) => <option key={k} value={k}>{MACHINE_KIND_FI[k]}</option>)}</select></Field>
              <Field label={t("common.max_pituus_mm")}><input aria-label={t("machines.max_pituus")} className={inp} value={f.len} onChange={(e) => setF({ ...f, len: e.target.value })} /></Field>
              <Field label={t("machines.max_leveys_mm")}><input aria-label={t("machines.max_leveys")} className={inp} value={f.w} onChange={(e) => setF({ ...f, w: e.target.value })} /></Field>
              <Field label={t("machines.max_korkeus_mm")}><input aria-label={t("machines.max_korkeus")} className={inp} value={f.h} onChange={(e) => setF({ ...f, h: e.target.value })} /></Field>
            </div>
            <button className={btnPrimary} data-testid="machine-create" onClick={add}>{t("machines.lisaa_vahvistamaton")}</button>
          </div>)}
      </section>
      <section className="space-y-2" data-testid="queues">
        <h2 className="font-semibold text-lg">{t("machines.konejonot")}</h2>
        <Field label={t("common.kone")}><select aria-label={t("machines.jonon_kone")} className={inp} value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">{t("machines.kaikki_koneet")}</option>{machines.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <p className="text-xs bg-orange-50 border border-orange-300 rounded px-2 py-1" data-testid="queue-simulated">{t("machines.kestot_ovat_arvioita_simuloitu_luonnossaantoja")}{queues?.note ? ` ${queues.note}` : ""}</p>
        {queues && Object.keys(queues.estimated_minutes_by_machine).length > 0 && (
          <ul className="text-xs">{Object.entries(queues.estimated_minutes_by_machine).map(([id, m]) => <li key={id}>{machines.find((x) => x.id === id)?.name ?? id}{t("machines.total_sim", { time: fmtMinutes(m) })}</li>)}</ul>)}
        <table className="w-full text-sm border-collapse" data-testid="queue-table">
          <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("common.kone")}</th><th>#</th><th>{t("cat.labour")}</th><th>{t("common.vaihe")}</th><th>{t("common.kesto")}</th></tr></thead>
          <tbody>{(queues?.items ?? []).map((q, i) => <tr key={i} className="border-b" data-testid="queue-row"><td>{q.machine.name}{q.machine.status === "unverified" && <> <Unverified /></>}</td><td>{q.position}</td><td>{q.job_number}</td><td>{STEP_FI[q.step] ?? q.step_label}</td><td>{fmtMinutes(q.estimated_minutes)} <span className="text-[10px] text-orange-800">{t("common.simuloitu")}</span></td></tr>)}
            {!queues?.items.length && <tr><td colSpan={5} className="text-slate-500 py-2">{t("machines.jonot_ovat_tyhjia_liita_vaihe")}</td></tr>}</tbody>
        </table>
      </section>
    </div>
  );
}

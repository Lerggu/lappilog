"use client";
import { useCallback, useEffect, useState } from "react";
import { claimAction, createPortalClaim, getClaim, listClaims } from "@/lib/production";
import { CLAIM_STATUS_FI, logNumberError, noteOk } from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { Claim, ClaimStatus, Order, OrgInfo } from "@/types";
import { Badge, ErrorLine, Field, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "../sales/common";
import { t } from "@/i18n";

const TONE: Record<ClaimStatus, string> = { open: "pending", in_progress: "in_production", resolved: "completed", rejected: "cancelled" };
const filters = (): [string, string][] => [["", t("flt.all")], ["open", t("flt.open")], ["in_progress", t("claimstatus.in_progress")], ["resolved", t("flt.resolved")], ["rejected", t("flt.rejected")]];

function ClaimDetail({ id, staffEdit, onChanged }: { id: string; staffEdit: boolean; onChanged: () => void }) {
  const [c, setC] = useState<Claim | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [internal, setInternal] = useState("");
  const load = useCallback(() => getClaim(id).then(setC).catch((e) => setErr(errMsg(e))), [id]);
   
  useEffect(() => { void load(); }, [load]);
  if (!c) return <ErrorLine msg={err} />;
  const act = (a: "start" | "resolve" | "reject") => {
    if (a !== "start" && !noteOk(note)) return setErr(t("claims.paatoksen_perustelu_on_pakollinen_ja"));
    setErr(null);
    claimAction(c.id, a, { ...(a !== "start" ? { note: note.trim() } : {}), ...(internal.trim() ? { internal_notes: internal.trim() } : {}) })
      .then(() => { setNote(""); setInternal(""); void load(); onChanged(); }).catch((e) => setErr(errMsg(e)));
  };
  const closed = c.status === "resolved" || c.status === "rejected";
  return (
    <div className="space-y-2" data-testid="claim-detail" data-status={c.status}>
      <div className="flex items-center gap-2 flex-wrap"><h3 className="text-lg font-semibold">{t("claims.reklamaatio")} {c.number}</h3><Badge status={TONE[c.status]} label={CLAIM_STATUS_FI[c.status]} testId="claim-status" />
        <span className="text-xs text-slate-500">{t("common.tilaus")} {c.order_number ?? "–"}{c.log_number != null ? t("common.hirsi", { log_number: c.log_number }) : ""} · {fmtDateTime(c.created_at)}</span></div>
      <p className="text-sm whitespace-pre-line">{c.description}</p>
      {c.resolution && <p className="text-sm bg-slate-50 border rounded px-2 py-1" data-testid="claim-resolution"><b>{t("claims.paatos")}</b> {c.resolution}</p>}
      {staffEdit && c.internal_notes && <p className="text-xs bg-amber-50 border border-amber-200 rounded px-2 py-1">{t("claims.sisaiset_huomautukset_vain_valmistaja")} {c.internal_notes}</p>}
      <ul className="text-xs space-y-0.5" data-testid="claim-events">{(c.events ?? []).map((e) => <li key={e.id}>{fmtDateTime(e.created_at)}: {e.from_status ? `${CLAIM_STATUS_FI[e.from_status as ClaimStatus] ?? e.from_status} → ` : ""}{CLAIM_STATUS_FI[e.to_status as ClaimStatus] ?? e.to_status}{e.note ? ` – ${e.note}` : ""}</li>)}</ul>
      <ErrorLine msg={err} />
      {staffEdit && !closed && (
        <div className="border rounded p-2 bg-slate-50 space-y-1">
          <Field label={t("claims.perustelu_vastaus_asiakkaalle_nakyy_asiakkaalle")}><textarea aria-label={t("claims.paatoksen_perustelu")} className={inp} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <Field label={t("claims.sisainen_huomautus_ei_nay_asiakkaalle")}><input aria-label={t("claims.sisainen_huomautus")} className={inp} value={internal} onChange={(e) => setInternal(e.target.value)} /></Field>
          <div className="flex gap-2">
            {c.status === "open" && <button className={btn} data-testid="claim-start" onClick={() => act("start")}>{t("common.aloita_kasittely")}</button>}
            <button className={btnPrimary} data-testid="claim-resolve" onClick={() => act("resolve")}>{t("common.ratkaise")}</button>
            <button className={`${btn} text-red-700 border-red-400`} data-testid="claim-reject" onClick={() => act("reject")}>{t("qaction.reject")}</button>
          </div>
        </div>)}
    </div>
  );
}

/** Reklamaatiolista ja käsittely. Henkilökunta (owner/designer) käsittelee; asiakas seuraa tilaa. */
export default function Claims({ org }: { org: OrgInfo }) {
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const p = usePaged<Claim>((o) => listClaims(filter || undefined, o), [filter]);
  const staffEdit = org.kind === "manufacturer" && (org.role === "owner" || org.role === "designer");
  const cur = sel ?? p.items[0]?.id ?? null;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[22rem_1fr] min-h-full" data-testid="claims-view">
      <aside className="border-r p-3 space-y-2">
        <h2 className="font-semibold text-lg">{t("nav.portal.claims")}</h2>
        <div className="flex flex-wrap gap-1" role="group" aria-label={t("claims.reklamaatiosuodatin")}>{filters().map(([k, l]) => (
          <button key={k} data-testid={`claim-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)} className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>))}</div>
        <ErrorLine msg={p.error} />
        <ul className="space-y-1" data-testid="claim-list">{p.items.map((c) => (
          <li key={c.id}><button data-testid="claim-item" onClick={() => setSel(c.id)} className={`w-full text-left border rounded px-2 py-1 text-sm ${cur === c.id ? "border-emerald-600 bg-emerald-50" : ""}`}>
            <div className="flex items-center gap-1"><b>{c.number}</b><span className="ml-auto"><Badge status={TONE[c.status]} label={CLAIM_STATUS_FI[c.status]} /></span></div>
            <div className="text-xs text-slate-600 truncate">{t("common.tilaus")} {c.order_number ?? "–"} · {c.description}</div></button></li>))}
          {!p.items.length && !p.loading && <li className="text-sm text-slate-500">{t("claims.ei_reklamaatioita")}{org.kind === "customer" ? t("claims.reklamaation_voi_tehda_tilaukset_nakymassa") : ""}</li>}</ul>
        <Pager p={p} />
      </aside>
      <div className="p-4 min-w-0">{cur ? <ClaimDetail key={cur} id={cur} staffEdit={staffEdit} onChanged={() => void p.reload()} /> : <p className="text-slate-500">{t("claims.valitse_reklamaatio")}</p>}</div>
    </div>
  );
}

/** Asiakasportaali: reklamaation teko omalle tilaukselle (toimitetuksi tai lähetetyksi merkitty). */
export function PortalClaimForm({ order, onCreated }: { order: Pick<Order, "id" | "number">; onCreated?: (c: Claim) => void }) {
  const [desc, setDesc] = useState("");
  const [log, setLog] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<Claim | null>(null);
  return (
    <section className="border rounded p-2 space-y-1 bg-slate-50" data-testid="portal-claim-form">
      <h4 className="font-medium text-sm">{t("claims.tee_reklamaatio")}</h4>
      <p className="text-xs text-slate-600">{t("claims.reklamaation_voi_tehda_kun_tilaus")}</p>
      <Field label={t("claims.kuvaus_3_2000_merkkia")}><textarea aria-label={t("claims.reklamaation_kuvaus")} className={inp} rows={3} maxLength={2000} value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
      <Field label={t("claims.hirsinumero_valinnainen_oltava_tilauksen_hirsien")}><input aria-label={t("claims.reklamaation_hirsinumero")} className={inp} value={log} onChange={(e) => setLog(e.target.value)} /></Field>
      <ErrorLine msg={err} />
      {done && <Notice testId="claim-created">{t("claims.reklamaatio")} {done.number} {t("claims.kirjattu_tila")} {CLAIM_STATUS_FI[done.status]}.</Notice>}
      <button className={btnPrimary} data-testid="portal-claim-submit" onClick={() => {
        if (!noteOk(desc)) return setErr(t("claims.kirjoita_kuvaus_vahintaan_3_merkkia"));
        setErr(null);
        createPortalClaim(order.id, { description: desc.trim(), ...(log.trim() ? { log_number: log.trim() } : {}) }).then((c) => { setDone(c); setDesc(""); setLog(""); onCreated?.(c); }).catch((e) => setErr(logNumberError(e) ?? errMsg(e)));
      }}>{t("claims.laheta_reklamaatio")}</button>
    </section>
  );
}


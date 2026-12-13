"use client";
import { Fragment, useEffect, useState } from "react";
import {
  closeQuoteRequest, createQuoteRequest, listCustomers, listManufacturers, listPortalProjects, listProjectsAll, listQuoteRequests,
  startQuoteRequest, withdrawQuoteRequest,
} from "@/lib/sales";
import { QR_CLOSED_FI, QR_STATUS_FI, fmtDateTime, requestActions, type Surface } from "@/lib/salesLogic";
import { fmtEurAny } from "@/lib/quotations";
import type { Customer, ManufacturerRef, OrgInfo, QuoteRequest, QuoteRequestStatus } from "@/types";
import { Badge, UnverifiedMark, ErrorLine, Field, Modal, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";
import { PortalProject } from "./Portal";
import { t } from "@/i18n";

const filters = (): [string, string][] => [["", t("flt.all")], ["new", t("flt.new")], ["in_progress", t("claimstatus.in_progress")], ["quoted", t("qrstatus.quoted")], ["closed", t("flt.closed")]];

function requesterName(r: QuoteRequest["requester_organization"]): string {
  return typeof r === "string" ? r : r?.name ?? "–";
}

function CloseDialog({ r, onDone, onClose }: { r: QuoteRequest; onDone: () => void; onClose: () => void }) {
  const [reason, setReason] = useState<"declined" | "other">("declined");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <Modal title={t("qreq.sulje_tarjouspyynto", { number: r.number })} onClose={onClose} testId="close-dialog">
      <p className="text-sm">{t("qreq.pyynto_suljetaan_ilman_tarjousta_syy")}</p>
      <Field label={t("common.syy")}><select aria-label={t("qreq.sulkemisen_syy")} className={inp} value={reason} onChange={(e) => setReason(e.target.value as "declined" | "other")}>
        <option value="declined">{t("qreq.hylataan_emme_tarjoa")}</option><option value="other">{t("qrclosed.other")}</option></select></Field>
      <Field label={t("qreq.perustelu")}><textarea aria-label={t("qreq.perustelu")} className={inp} rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <ErrorLine msg={err} />
      <button data-testid="close-confirm" className="bg-red-700 text-white rounded px-3 py-1 text-sm" onClick={() => {
        closeQuoteRequest(r.id, reason, note.trim() || undefined).then(onDone).catch((e) => setErr(errMsg(e)));
      }}>{t("qreq.sulje_pyynto")}</button>
    </Modal>
  );
}

function NewRequestForm({ org, onCreated }: { org: OrgInfo; onCreated: () => void }) {
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [mans, setMans] = useState<ManufacturerRef[]>([]);
  const [custs, setCusts] = useState<Customer[]>([]);
  const [pid, setPid] = useState("");
  const [mid, setMid] = useState("");
  const [cid, setCid] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const reseller = org.kind === "reseller";
  useEffect(() => {
    (async () => {
      try {
        if (reseller) {
          const [p, m, c] = await Promise.all([listProjectsAll(), listManufacturers(), listCustomers()]);
          setProjects(p.map((x) => ({ id: x.id, name: x.name }))); setMans(m.items); setCusts(c);
          if (m.items[0]) setMid(m.items[0].id);
        } else {
          const p = await listPortalProjects(0);
          setProjects(p.items.map((x) => ({ id: x.id, name: x.name })));
        }
      } catch (e) { setErr(errMsg(e)); }
    })();
  }, [reseller]);
  const send = () => {
    setErr(null); setOk(null);
    if (!pid) return setErr(t("common.valitse_projekti"));
    if (reseller && !mid) return setErr(t("qreq.valitse_valmistaja"));
    createQuoteRequest({ project_id: pid, ...(reseller ? { manufacturer_org_id: mid } : {}), ...(cid ? { customer_id: cid } : {}), ...(msg.trim() ? { message: msg.trim() } : {}) })
      .then((r) => { setOk(t("portal.tarjouspyynto_lahetetty_valmistajalle", { number: r.number })); setMsg(""); onCreated(); })
      .catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="border rounded p-3 space-y-2 bg-slate-50 max-w-xl" data-testid="request-form">
      <h3 className="font-medium text-sm">{t("qreq.uusi_tarjouspyynto")}</h3>
      <Field label={t("draw.project")}><select aria-label={t("draw.project")} className={inp} value={pid} onChange={(e) => setPid(e.target.value)}>
        <option value="">{t("common.valitse")}</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
      {reseller && <>
        <Field label={t("kind.manufacturer")}><select aria-label={t("kind.manufacturer")} className={inp} value={mid} onChange={(e) => setMid(e.target.value)}>
          <option value="">{t("common.valitse")}</option>{mans.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <Field label={t("qreq.asiakas_valinnainen")}><select aria-label={t("role.customer")} className={inp} value={cid} onChange={(e) => setCid(e.target.value)}>
          <option value="">{t("common.ei_valittu")}</option>{custs.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <p className="text-xs text-slate-500">{t("qreq.projektin_tilannevedos_kopioidaan_valmistajalle_alkuperainen")}</p>
      </>}
      <Field label={t("common.viesti_valmistajalle")}><textarea aria-label={t("qreq.viesti")} className={inp} rows={2} value={msg} onChange={(e) => setMsg(e.target.value)} /></Field>
      <ErrorLine msg={err} />{ok && <Notice testId="request-ok">{ok}</Notice>}
      <button data-testid="request-send" className={btnPrimary} onClick={send}>{t("embed.submit")}</button>
    </div>
  );
}

export default function QuoteRequests({ org, surface, onOpenProject }: { org: OrgInfo; surface: Surface; onOpenProject: (id: string, tab?: "quotations" | "3d") => Promise<void> }) {
  const staff = org.kind === "manufacturer";
  const [filter, setFilter] = useState("");
  const [closing, setClosing] = useState<QuoteRequest | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [showNew, setShowNew] = useState(false);
  const p = usePaged<QuoteRequest>((o) => listQuoteRequests(filter || undefined, o), [filter]);
  const canWork = staff && (org.role === "owner" || org.role === "designer");
  const act = (f: () => Promise<unknown>) => f().then(() => p.reload()).catch((e) => setErr(errMsg(e)));
  return (
    <div className="p-4 space-y-3" data-testid="requests-view">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold text-lg">{staff ? t("qreq.tarjouspyyntojono") : t("nav.portal.requests")}</h2>
        <div className="flex gap-1" role="group" aria-label={t("common.tilasuodatin")}>
          {filters().map(([k, l]) => <button key={k} data-testid={`qr-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)}
            className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>)}
        </div>
        {!staff && (surface === "reseller" || surface === "portal") && <button className={`${btn} ml-auto`} data-testid="request-new" onClick={() => setShowNew((v) => !v)}>{t("qreq.uusi_pyynto")}</button>}
      </div>
      {showNew && <NewRequestForm org={org} onCreated={() => void p.reload()} />}
      <ErrorLine msg={err ?? p.error} />
      <table className="w-full text-sm border-collapse" data-testid="qr-table">
        <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("qreq.numero")}</th><th>{t("draw.project")}</th><th>{staff ? t("qreq.pyytaja") : t("kind.manufacturer")}</th><th>{t("role.customer")}</th><th>{t("common.tila")}</th><th>{t("qreq.luotu")}</th><th /></tr></thead>
        <tbody>
          {p.items.map((r) => (
            <Fragment key={r.id}>
              <tr className="border-b align-top" data-testid="qr-row" data-status={r.status}>
                <td className="pr-2 font-medium">{r.number}</td>
                <td className="pr-2">{r.project_name ?? "–"}{r.version != null && <span className="text-xs text-slate-500"> v{r.version}</span>}{r.message && <div className="text-xs text-slate-600 whitespace-pre-line">{r.message}</div>}</td>
                <td className="pr-2">{staff ? <>{requesterName(r.requester_organization)}{r.requester_email_unverified_notice && <UnverifiedMark text={r.requester_email_unverified_notice} />}{r.reseller && <div className="text-xs text-slate-500">{t("common.jalleenmyyja")} {r.reseller.name}</div>}</> : r.manufacturer?.name ?? "–"}</td>
                <td className="pr-2">{r.customer_name ?? "–"}</td>
                <td className="pr-2"><Badge status={r.status} label={QR_STATUS_FI[r.status as QuoteRequestStatus] ?? r.status_label} testId="qr-status" />
                  {r.closed_reason && <div className="text-xs text-slate-500">{QR_CLOSED_FI[r.closed_reason] ?? r.closed_reason}</div>}
                  {!staff && r.quotation && <div className="text-xs">{t("qreq.tarjous")} {r.quotation.number}: {fmtEurAny(r.quotation.total_incl_vat_eur)}{r.quotation.contains_example_prices ? t("qreq.esimerkkihinnat") : ""}</div>}</td>
                <td className="pr-2 text-xs whitespace-nowrap">{fmtDateTime(r.created_at)}</td>
                <td className="space-x-1 whitespace-nowrap">
                  {canWork && requestActions(r.status).includes("start") && <button className={btn} data-testid="qr-start" onClick={() => void act(() => startQuoteRequest(r.id))}>{t("common.aloita_kasittely")}</button>}
                  {canWork && r.status !== "closed" && <button className={btn} data-testid="qr-open-project" onClick={() => onOpenProject(r.project_id, "quotations").catch((e) => setErr(errMsg(e)))}>{t("qreq.avaa_projekti")}</button>}
                  {canWork && requestActions(r.status).includes("close") && <button className={`${btn} text-red-700 border-red-400`} data-testid="qr-close" onClick={() => setClosing(r)}>{t("qreq.sulje_hylkaa")}</button>}
                  {!staff && r.status !== "closed" && <button className={btn} data-testid="qr-withdraw" onClick={() => void act(() => withdrawQuoteRequest(r.id))}>{t("qreq.peru_pyynto")}</button>}
                  {!staff && <button className={btn} data-testid="qr-toggle" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? t("qreq.piilota") : t("qreq.avaa_projekti_ja_tarjous")}</button>}
                </td>
              </tr>
              {!staff && open === r.id && <tr key={`${r.id}-d`}><td colSpan={7} className="bg-slate-50 p-2"><PortalProject projectId={r.project_id} org={org} /></td></tr>}
            </Fragment>
          ))}
          {!p.items.length && !p.loading && <tr><td colSpan={7} className="text-slate-500 py-2">{t("qreq.ei_tarjouspyyntoja")}</td></tr>}
        </tbody>
      </table>
      <Pager p={p} />
      {closing && <CloseDialog r={closing} onClose={() => setClosing(null)} onDone={() => { setClosing(null); void p.reload(); }} />}
    </div>
  );
}

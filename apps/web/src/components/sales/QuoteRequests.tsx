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

const FILTERS: [string, string][] = [["", "Kaikki"], ["new", "Uudet"], ["in_progress", "Käsittelyssä"], ["quoted", "Tarjottu"], ["closed", "Suljetut"]];

function requesterName(r: QuoteRequest["requester_organization"]): string {
  return typeof r === "string" ? r : r?.name ?? "–";
}

function CloseDialog({ r, onDone, onClose }: { r: QuoteRequest; onDone: () => void; onClose: () => void }) {
  const [reason, setReason] = useState<"declined" | "other">("declined");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <Modal title={`Sulje tarjouspyyntö ${r.number}`} onClose={onClose} testId="close-dialog">
      <p className="text-sm">Pyyntö suljetaan ilman tarjousta. Syy kirjataan ja näkyy pyytäjälle.</p>
      <Field label="Syy"><select aria-label="Sulkemisen syy" className={inp} value={reason} onChange={(e) => setReason(e.target.value as "declined" | "other")}>
        <option value="declined">Hylätään (emme tarjoa)</option><option value="other">Muu syy</option></select></Field>
      <Field label="Perustelu"><textarea aria-label="Perustelu" className={inp} rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <ErrorLine msg={err} />
      <button data-testid="close-confirm" className="bg-red-700 text-white rounded px-3 py-1 text-sm" onClick={() => {
        closeQuoteRequest(r.id, reason, note.trim() || undefined).then(onDone).catch((e) => setErr(errMsg(e)));
      }}>Sulje pyyntö</button>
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
    if (!pid) return setErr("Valitse projekti.");
    if (reseller && !mid) return setErr("Valitse valmistaja.");
    createQuoteRequest({ project_id: pid, ...(reseller ? { manufacturer_org_id: mid } : {}), ...(cid ? { customer_id: cid } : {}), ...(msg.trim() ? { message: msg.trim() } : {}) })
      .then((r) => { setOk(`Tarjouspyyntö ${r.number} lähetetty valmistajalle.`); setMsg(""); onCreated(); })
      .catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="border rounded p-3 space-y-2 bg-slate-50 max-w-xl" data-testid="request-form">
      <h3 className="font-medium text-sm">Uusi tarjouspyyntö</h3>
      <Field label="Projekti"><select aria-label="Projekti" className={inp} value={pid} onChange={(e) => setPid(e.target.value)}>
        <option value="">(valitse)</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
      {reseller && <>
        <Field label="Valmistaja"><select aria-label="Valmistaja" className={inp} value={mid} onChange={(e) => setMid(e.target.value)}>
          <option value="">(valitse)</option>{mans.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <Field label="Asiakas (valinnainen)"><select aria-label="Asiakas" className={inp} value={cid} onChange={(e) => setCid(e.target.value)}>
          <option value="">(ei valittu)</option>{custs.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <p className="text-xs text-slate-500">Projektin tilannevedos kopioidaan valmistajalle; alkuperäinen ei avaudu valmistajalle. Edellyttää voimassa olevaa jälleenmyyntisopimusta.</p>
      </>}
      <Field label="Viesti valmistajalle"><textarea aria-label="Viesti" className={inp} rows={2} value={msg} onChange={(e) => setMsg(e.target.value)} /></Field>
      <ErrorLine msg={err} />{ok && <Notice testId="request-ok">{ok}</Notice>}
      <button data-testid="request-send" className={btnPrimary} onClick={send}>Lähetä tarjouspyyntö</button>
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
        <h2 className="font-semibold text-lg">{staff ? "Tarjouspyyntöjono" : "Tarjouspyyntöni"}</h2>
        <div className="flex gap-1" role="group" aria-label="Tilasuodatin">
          {FILTERS.map(([k, l]) => <button key={k} data-testid={`qr-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)}
            className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>)}
        </div>
        {!staff && (surface === "reseller" || surface === "portal") && <button className={`${btn} ml-auto`} data-testid="request-new" onClick={() => setShowNew((v) => !v)}>+ Uusi pyyntö</button>}
      </div>
      {showNew && <NewRequestForm org={org} onCreated={() => void p.reload()} />}
      <ErrorLine msg={err ?? p.error} />
      <table className="w-full text-sm border-collapse" data-testid="qr-table">
        <thead><tr className="text-left text-xs text-slate-500 border-b"><th>Numero</th><th>Projekti</th><th>{staff ? "Pyytäjä" : "Valmistaja"}</th><th>Asiakas</th><th>Tila</th><th>Luotu</th><th /></tr></thead>
        <tbody>
          {p.items.map((r) => (
            <Fragment key={r.id}>
              <tr className="border-b align-top" data-testid="qr-row" data-status={r.status}>
                <td className="pr-2 font-medium">{r.number}</td>
                <td className="pr-2">{r.project_name ?? "–"}{r.version != null && <span className="text-xs text-slate-500"> v{r.version}</span>}{r.message && <div className="text-xs text-slate-600 whitespace-pre-line">{r.message}</div>}</td>
                <td className="pr-2">{staff ? <>{requesterName(r.requester_organization)}{r.requester_email_unverified_notice && <UnverifiedMark text={r.requester_email_unverified_notice} />}{r.reseller && <div className="text-xs text-slate-500">jälleenmyyjä {r.reseller.name}</div>}</> : r.manufacturer?.name ?? "–"}</td>
                <td className="pr-2">{r.customer_name ?? "–"}</td>
                <td className="pr-2"><Badge status={r.status} label={QR_STATUS_FI[r.status as QuoteRequestStatus] ?? r.status_label} testId="qr-status" />
                  {r.closed_reason && <div className="text-xs text-slate-500">{QR_CLOSED_FI[r.closed_reason] ?? r.closed_reason}</div>}
                  {!staff && r.quotation && <div className="text-xs">Tarjous {r.quotation.number}: {fmtEurAny(r.quotation.total_incl_vat_eur)}{r.quotation.contains_example_prices ? " (esimerkkihinnat)" : ""}</div>}</td>
                <td className="pr-2 text-xs whitespace-nowrap">{fmtDateTime(r.created_at)}</td>
                <td className="space-x-1 whitespace-nowrap">
                  {canWork && requestActions(r.status).includes("start") && <button className={btn} data-testid="qr-start" onClick={() => void act(() => startQuoteRequest(r.id))}>Aloita käsittely</button>}
                  {canWork && r.status !== "closed" && <button className={btn} data-testid="qr-open-project" onClick={() => onOpenProject(r.project_id, "quotations").catch((e) => setErr(errMsg(e)))}>Avaa projekti</button>}
                  {canWork && requestActions(r.status).includes("close") && <button className={`${btn} text-red-700 border-red-400`} data-testid="qr-close" onClick={() => setClosing(r)}>Sulje / hylkää</button>}
                  {!staff && r.status !== "closed" && <button className={btn} data-testid="qr-withdraw" onClick={() => void act(() => withdrawQuoteRequest(r.id))}>Peru pyyntö</button>}
                  {!staff && <button className={btn} data-testid="qr-toggle" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Piilota" : "Avaa projekti ja tarjous"}</button>}
                </td>
              </tr>
              {!staff && open === r.id && <tr key={`${r.id}-d`}><td colSpan={7} className="bg-slate-50 p-2"><PortalProject projectId={r.project_id} org={org} /></td></tr>}
            </Fragment>
          ))}
          {!p.items.length && !p.loading && <tr><td colSpan={7} className="text-slate-500 py-2">Ei tarjouspyyntöjä.</td></tr>}
        </tbody>
      </table>
      <Pager p={p} />
      {closing && <CloseDialog r={closing} onClose={() => setClosing(null)} onDone={() => { setClosing(null); void p.reload(); }} />}
    </div>
  );
}

"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { realBackend } from "@/lib/api";
import { downloadPortalPdf, getPortalModel, getPortalProject, listPortalProjects, listPortalQuotations, portalPdfUrl, portalQuotationAction, createQuoteRequest, listQuoteRequests } from "@/lib/sales";
import { exampleNotice, fmtCents, fmtPct, fmtQty, STATUS_FI } from "@/lib/quotations";
import { fmtDate } from "@/lib/salesLogic";
import { useStore } from "@/lib/store";
import libraryFx from "@/fixtures/library_vaara.json";
import type { Library, OrgInfo, PortalProject as PortalProjectT, Quotation } from "@/types";
import Plan2D from "../Plan2D";
import Elevations from "../Elevations";
import Section from "../Section";
import Comments from "./Comments";
import { ErrorLine, Modal, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";

const View3D = dynamic(() => import("../View3D"), { ssr: false, loading: () => <div className="p-4 text-sm">Ladataan 3D-näkymää…</div> });

type VTab = "3d" | "plan" | "elevations" | "section";
const VTABS: [VTab, string][] = [["3d", "3D"], ["plan", "2D-pohja"], ["elevations", "Julkisivut"], ["section", "Leikkaus"]];

/** Vain luku -katselu: lataa mallin storeen (rooli viewer, ei projectId:tä → ei muokkausta). */
function ReadOnlyViewer({ projectId }: { projectId: string }) {
  const [tab, setTab] = useState<VTab>("3d");
  const [err, setErr] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [d, model] = await Promise.all([getPortalProject(projectId), getPortalModel(projectId)]);
        let library: Library;
        try { library = await realBackend.getLibrary(d.spec.manufacturer); } catch { library = libraryFx as unknown as Library; }
        if (!alive) return;
        useStore.setState({ spec: d.spec, model, library, projectId: null, projectName: d.project.name, role: "viewer", version: d.version, ready: true, selection: null, placing: null, mock: false, canUndo: false, canRedo: false });
        setReady(true);
      } catch (e) { if (alive) setErr(errMsg(e)); }
    })();
    return () => { alive = false; };
  }, [projectId]);
  return (
    <section className="border rounded bg-white" data-testid="portal-viewer">
      <div className="flex border-b text-sm">
        {VTABS.map(([k, l]) => <button key={k} data-testid={`pv-${k}`} onClick={() => setTab(k)} className={`px-3 py-1.5 ${tab === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{l}</button>)}
        <span className="ml-auto text-xs text-slate-500 px-2 self-center">Vain katselu</span>
      </div>
      <ErrorLine msg={err} />
      <div className="relative h-[26rem]">
        {ready && tab === "3d" && <div className="absolute inset-0"><View3D /></div>}
        {ready && tab === "plan" && <div className="absolute inset-0"><Plan2D /></div>}
        {ready && tab === "elevations" && <div className="absolute inset-0"><Elevations /></div>}
        {ready && tab === "section" && <div className="absolute inset-0"><Section /></div>}
        {!ready && !err && <div className="p-4 text-sm text-slate-500">Ladataan mallia…</div>}
      </div>
    </section>
  );
}

function DecisionDialog({ q, action, onClose, onDone, projectId }: { q: Quotation; action: "accept" | "reject"; onClose: () => void; onDone: () => void; projectId: string }) {
  const [note, setNote] = useState("");
  const [ack, setAck] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const example = !!q.contains_example_prices;
  const needAck = action === "accept" && example;
  return (
    <Modal title={action === "accept" ? `Hyväksy tarjous ${q.number}` : `Hylkää tarjous ${q.number}`} onClose={onClose} testId={`decision-${action}`}>
      {needAck && (
        <div className="border-2 border-red-600 rounded p-2 text-sm space-y-1" data-testid="example-ack-box">
          <b className="text-red-700">{exampleNotice(q) ?? "ESIMERKKIHINTA – EI SITOVA"}</b>
          <p>Tarjous sisältää esimerkkihintoja, jotka eivät ole sitovia. Hyväksyntä ei ole sitova tilaus. Kuittaus kirjataan auditlokiin.</p>
          <label className="flex gap-2 items-start"><input type="checkbox" data-testid="example-ack" checked={ack} onChange={(e) => setAck(e.target.checked)} />Ymmärrän, että hinnat ovat esimerkkihintoja eivätkä sitovia.</label>
        </div>
      )}
      {!needAck && action === "accept" && <p className="text-sm">Vahvista, että hyväksyt tarjouksen {fmtCents(q.data.totals.gross_cents)} (sis. ALV).</p>}
      <label className="block text-xs">Huomautus (valinnainen)<textarea aria-label="Päätöksen huomautus" className={inp} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <ErrorLine msg={err} />
      <button data-testid="decision-confirm" disabled={busy || (needAck && !ack)} className={`${action === "reject" ? "bg-red-700" : "bg-emerald-700"} text-white rounded px-3 py-1 text-sm disabled:opacity-40`}
        onClick={() => { setBusy(true); portalQuotationAction(projectId, q.id, action, { note: note.trim() || undefined, ack }).then(onDone).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false)); }}>
        {action === "accept" ? "Hyväksy tarjous" : "Hylkää tarjous"}
      </button>
    </Modal>
  );
}

function CustomerQuotation({ q, projectId, canDecide, onChanged }: { q: Quotation; projectId: string; canDecide: boolean; onChanged: () => void }) {
  const [dlg, setDlg] = useState<"accept" | "reject" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const d = q.data;
  const st = STATUS_FI[q.status] ?? { label: q.status_label, cls: "bg-slate-200" };
  const stamp = exampleNotice(q);
  return (
    <article className="border rounded p-3 space-y-2 bg-white" data-testid="portal-quotation" data-status={q.status}>
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-semibold">Tarjous #{q.number}{q.revision > 1 ? ` (rev ${q.revision})` : ""}</h4>
        <span className={`text-xs rounded px-2 py-0.5 ${st.cls}`} data-testid="portal-quotation-status">{q.status === "sent" ? "Odottaa päätöstäsi" : st.label}</span>
        <span className="text-xs text-slate-500">voimassa {fmtDate(q.valid_until ?? d.valid_until)}</span>
        {stamp && <span data-testid="example-stamp" className="ml-auto border-2 border-red-600 text-red-700 font-bold rounded px-2 py-0.5 uppercase text-xs">{stamp}</span>}
      </div>
      {d.notes && <p className="text-sm whitespace-pre-line">{d.notes}</p>}
      {d.delivery_scope && <p className="text-xs text-slate-700">Toimitussisältö: {d.delivery_scope.label}{d.delivery_scope.excludes?.length ? ` · ei sisällä: ${d.delivery_scope.excludes.join(", ")}` : ""}</p>}
      <table className="w-full text-sm border-collapse" data-testid="portal-lines">
        <thead><tr className="text-left text-xs text-slate-500 border-b"><th>Kuvaus</th><th className="text-right">Määrä</th><th className="text-right">Netto</th><th className="text-right">ALV</th></tr></thead>
        <tbody>{d.lines.map((l) => (
          <tr key={l.id} className="border-b"><td>{l.description}{l.is_example_price && <span className="ml-1 text-[10px] text-red-700 font-semibold">ESIMERKKIHINTA</span>}</td>
            <td className="text-right whitespace-nowrap">{fmtQty(l.quantity)} {l.unit}</td><td className="text-right whitespace-nowrap">{fmtCents(l.net_cents)}</td><td className="text-right">{fmtPct(l.vat_pct)}</td></tr>))}</tbody>
      </table>
      <div className="ml-auto w-64 text-sm" data-testid="portal-totals">
        <div className="flex justify-between"><span>Yhteensä ilman ALV</span><b>{fmtCents(d.totals.net_cents)}</b></div>
        <div className="flex justify-between"><span>ALV</span><span>{fmtCents(d.totals.vat_cents)}</span></div>
        <div className="flex justify-between border-t"><span>Yhteensä sis. ALV</span><b>{fmtCents(d.totals.gross_cents)}</b></div>
      </div>
      {d.terms && <p className="text-xs text-slate-600 whitespace-pre-line">Ehdot: {d.terms}</p>}
      {d.disclaimers && d.disclaimers.length > 0 && <ul className="text-xs text-slate-500 list-disc pl-4">{d.disclaimers.map((x, i) => <li key={i}>{x}</li>)}</ul>}
      <ErrorLine msg={err} />
      <div className="flex gap-2">
        {canDecide && q.status === "sent" && <>
          <button data-testid="portal-accept" className={btnPrimary} onClick={() => setDlg("accept")}>Hyväksy</button>
          <button data-testid="portal-reject" className={`${btn} border-red-400 text-red-700`} onClick={() => setDlg("reject")}>Hylkää</button></>}
        <button data-testid="portal-pdf" className={btn} onClick={() => downloadPortalPdf(portalPdfUrl(projectId, q.id), `tarjous-${q.number}.pdf`).catch((e) => setErr(errMsg(e)))}>Lataa PDF</button>
      </div>
      {dlg && <DecisionDialog q={q} action={dlg} projectId={projectId} onClose={() => setDlg(null)} onDone={() => { setDlg(null); onChanged(); }} />}
    </article>
  );
}

/** Jaetun projektin näkymä: katselu (vain asiakas), tarjoukset, kommentit, tarjouspyyntö. */
export function PortalProject({ projectId, org, withViewer = false }: { projectId: string; org: OrgInfo; withViewer?: boolean }) {
  const qs = usePaged<Quotation>((o) => listPortalQuotations(projectId, o), [projectId]);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [hasOpen, setHasOpen] = useState<boolean | null>(null);
  const canDecide = org.role === "customer" || org.role === "owner";
  useEffect(() => {
    listQuoteRequests(undefined, 0).then((r) => setHasOpen(r.items.some((x) => x.project_id === projectId && x.status !== "closed"))).catch(() => setHasOpen(null));
  }, [projectId, ok]);
  const request = () => {
    setErr(null); setOk(null);
    createQuoteRequest({ project_id: projectId, ...(msg.trim() ? { message: msg.trim() } : {}) })
      .then((r) => { setOk(`Tarjouspyyntö ${r.number} lähetetty valmistajalle.`); setMsg(""); })
      .catch((e) => setErr(errMsg(e)));
  };
  return (
    <div className="space-y-3" data-testid="portal-project">
      {withViewer && <ReadOnlyViewer projectId={projectId} />}
      <section className="space-y-2">
        <h3 className="font-medium">Tarjoukset</h3>
        <p className="text-xs text-slate-500">Näet vain valmistajan lähettämät tarjoukset asiakasversiona (ei sisäisiä kustannuksia).</p>
        <ErrorLine msg={qs.error} />
        {qs.items.map((q) => <CustomerQuotation key={q.id} q={q} projectId={projectId} canDecide={canDecide} onChanged={() => void qs.reload()} />)}
        {!qs.items.length && !qs.loading && <p className="text-sm text-slate-500" data-testid="portal-no-quotations">Ei lähetettyjä tarjouksia vielä.</p>}
        <Pager p={qs} />
      </section>
      {org.kind === "customer" && (
        <section className="border rounded p-3 bg-slate-50 space-y-2 max-w-xl" data-testid="portal-request">
          <h3 className="font-medium text-sm">Pyydä tarjous valmistajalta</h3>
          <textarea aria-label="Viesti valmistajalle" className={inp} rows={2} placeholder="Viesti valmistajalle (valinnainen)" value={msg} onChange={(e) => setMsg(e.target.value)} />
          <ErrorLine msg={err} />{ok && <Notice testId="portal-request-ok">{ok}</Notice>}
          <button data-testid="portal-request-send" disabled={hasOpen === true} className={btnPrimary} onClick={request}>Lähetä tarjouspyyntö</button>
          {hasOpen && <p className="text-xs text-slate-600">Tästä projektista on jo avoin tarjouspyyntö.</p>}
        </section>
      )}
      <Comments projectId={projectId} portal />
    </div>
  );
}

export default function Portal({ org }: { org: OrgInfo }) {
  const p = usePaged<PortalProjectT>((o) => listPortalProjects(o), []);
  const [sel, setSel] = useState<string | null>(null);
  const cur = sel ?? p.items[0]?.id ?? null;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[18rem_1fr] min-h-full" data-testid="portal-view">
      <aside className="border-r p-3 space-y-2 bg-slate-50">
        <h2 className="font-semibold">Minulle jaetut projektit</h2>
        <ErrorLine msg={p.error} />
        <ul className="space-y-1" data-testid="portal-project-list">
          {p.items.map((x) => (
            <li key={x.id}><button data-testid="portal-project-item" onClick={() => setSel(x.id)} className={`w-full text-left border rounded px-2 py-1 text-sm bg-white ${cur === x.id ? "border-emerald-600" : ""}`}>
              <b>{x.name}</b><div className="text-xs text-slate-500">{x.owner_organization ?? "–"} · v{x.current_version} · tarjouksia {x.quotations_count}</div></button></li>
          ))}
          {!p.items.length && !p.loading && <li className="text-sm text-slate-500">Sinulle ei ole vielä jaettu projekteja.</li>}
        </ul>
        <Pager p={p} />
      </aside>
      <div className="p-4 min-w-0">{cur ? <PortalProject key={cur} projectId={cur} org={org} withViewer={org.kind === "customer"} /> : <p className="text-slate-500">Valitse projekti.</p>}</div>
    </div>
  );
}

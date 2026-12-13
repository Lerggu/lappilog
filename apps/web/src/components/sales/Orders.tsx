"use client";
import { useCallback, useEffect, useState } from "react";
import { ApiError, downloadExport, realBackend } from "@/lib/api";
import {
  approvePurchaseOrder, createPurchaseDraft, createShipment, getOrder, listOrders, listProjectPurchaseOrders, markPurchaseOrderSent, orderAction, shipmentAction,
} from "@/lib/sales";
import {
  ORDER_ACTION_FI, ORDER_STATUS_FI, SENT_MARK_NOTICE, SHIPMENT_ACTION_FI, SHIPMENT_STATUS_FI, addressText, blockerLine, blockerReasons, canCreateShipment,
  fmtDate, fmtDateTime, orderActions, shipmentActions, type OrderAction,
} from "@/lib/salesLogic";
import { fmtCents } from "@/lib/quotations";
import type { Order, OrderStatus, OrgInfo, PurchaseOrder, Shipment } from "@/types";
import { PortalClaimForm } from "../production/Claims";
import { Badge, UnverifiedMark, ErrorLine, Field, Modal, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";

const FILTERS: [string, string][] = [["", "Kaikki"], ["draft", "Luonnokset"], ["confirmed", "Vahvistetut"], ["in_production", "Tuotannossa"], ["delivered", "Toimitetut"], ["completed", "Valmiit"], ["cancelled", "Perutut"]];

/** PRODUCTION_BLOCKED-selite: syyt (details.reasons) ja miksi tuotanto on estetty. */
export function ProductionBlockedPanel({ reasons }: { reasons: string[] }) {
  return (
    <div className="border-2 border-orange-500 bg-orange-50 rounded p-3 space-y-1 text-sm" role="alert" data-testid="production-blocked">
      <b className="text-orange-900">Tuotantoa ei voi vapauttaa</b>
      <p>Tilausta ei voi vahvistaa eikä viedä tuotantoon, koska suunnitelman tekniset tiedot ovat simuloituja, vahvistamattomia tai puuttuvia. Tuotanto vapautuu vasta, kun valmistajan tiedot (esim. nousukorkeudet, liitokset, toleranssit) on vahvistettu ja mallin validointi on hyväksytty. Luonnostilaus on sallittu aina.</p>
      {reasons.length > 0 && <ul className="list-disc pl-5 text-xs" data-testid="blocked-reasons">{reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
    </div>
  );
}

function ActionDialog({ order, action, onClose, onDone, onBlocked }: { order: Order; action: OrderAction; onClose: () => void; onDone: () => void; onBlocked: (r: string[]) => void }) {
  const [note, setNote] = useState("");
  const [ack, setAck] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reasons, setReasons] = useState<string[]>([]);
  const needNote = action === "cancel";
  const needAck = action === "confirm" && order.contains_example_prices;
  const submit = () => {
    setErr(null); setReasons([]);
    if (needNote && note.trim().length < 3) return setErr("Peruutuksen syy on pakollinen (vähintään 3 merkkiä).");
    orderAction(order.id, action, { ...(note.trim() ? { note: note.trim() } : {}), ...(needAck && ack ? { acknowledge_example_prices: true } : {}) })
      .then(onDone)
      .catch((e) => {
        if (e instanceof ApiError && e.code === "PRODUCTION_BLOCKED") { const r = blockerReasons(e.detail); setReasons(r); onBlocked(r); }
        setErr(e instanceof ApiError ? e.message : errMsg(e));
      });
  };
  return (
    <Modal title={ORDER_ACTION_FI[action]} onClose={onClose} testId="order-action-dialog">
      <p className="text-sm">Tilaus {order.number}, {fmtCents(order.gross_cents)} sis. ALV. Siirtymä kirjataan auditlokiin eikä vie mitään koneille tai ulkoisiin järjestelmiin.</p>
      {needAck && <label className="flex gap-2 items-start text-sm border-2 border-red-500 rounded p-2"><input type="checkbox" data-testid="order-ack" checked={ack} onChange={(e) => setAck(e.target.checked)} />Tilaus perustuu esimerkkihintoihin (ei sitova). Kuittaan tämän.</label>}
      <Field label={needNote ? "Syy (pakollinen)" : "Huomautus (valinnainen)"}><textarea aria-label="Huomautus" className={inp} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      {reasons.length > 0 || (err && err.startsWith("Tuotanto on estetty")) ? <ProductionBlockedPanel reasons={reasons} /> : <ErrorLine msg={err} />}
      <button data-testid="order-action-confirm" className={`${action === "cancel" ? "bg-red-700" : "bg-emerald-700"} text-white rounded px-3 py-1 text-sm`} onClick={submit}>{ORDER_ACTION_FI[action]}</button>
    </Modal>
  );
}

function ShipmentsPanel({ order, canEdit, reload }: { order: Order; canEdit: boolean; reload: () => void }) {
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const run = (f: () => Promise<unknown>) => f().then(() => reload()).catch((e) => setErr(errMsg(e)));
  const ships: Shipment[] = order.shipments ?? [];
  return (
    <section className="space-y-1" data-testid="shipments">
      <h4 className="font-medium text-sm">Toimitukset</h4>
      <ErrorLine msg={err} />
      {ships.map((s) => (
        <div key={s.id} className="border rounded px-2 py-1 text-sm" data-testid="shipment" data-status={s.status}>
          <div className="flex items-center gap-2"><Badge status={s.status} label={SHIPMENT_STATUS_FI[s.status] ?? s.status_label} />
            <span className="text-xs">arvioitu {fmtDate(s.planned_date)} · lähetetty {fmtDate(s.dispatched_at)} · toimitettu {fmtDate(s.delivered_at)}</span>
            {canEdit && <span className="ml-auto space-x-1">{shipmentActions(s.status).map((a) => (
              <button key={a} className={btn} data-testid={`shipment-${a}`} onClick={() => void run(() => shipmentAction(order.id, s.id, a))}>{SHIPMENT_ACTION_FI[a]}</button>))}</span>}</div>
          {s.tracking_note && <div className="text-xs text-slate-600">{s.tracking_note}</div>}
          {s.events.length > 0 && <ul className="text-xs text-slate-500">{s.events.map((e) => <li key={e.id}>{fmtDateTime(e.created_at)}: {e.to_status}{e.note ? ` – ${e.note}` : ""}</li>)}</ul>}
        </div>))}
      {!ships.length && <p className="text-xs text-slate-500">Ei toimituksia.</p>}
      {canEdit && canCreateShipment(order.status) && (
        <div className="flex gap-2 items-end"><Field label="Arvioitu päivä"><input aria-label="Toimituksen päivä" type="date" className={inp} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          <Field label="Huomautus (näkyy asiakkaalle)"><input aria-label="Toimituksen huomautus" className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <button data-testid="shipment-create" className={btnPrimary} onClick={() => void run(() => createShipment(order.id, { ...(date ? { planned_date: date } : {}), ...(note.trim() ? { tracking_note: note.trim() } : {}) }))}>Luo toimitus</button></div>)}
      {canEdit && !canCreateShipment(order.status) && <p className="text-xs text-slate-500">Toimituksen voi luoda vasta kun tilaus on vahvistettu.</p>}
    </section>
  );
}

function PurchasePanel({ order, owner, designer, reload }: { order: Order; owner: boolean; designer: boolean; reload: () => void }) {
  const [po, setPo] = useState<PurchaseOrder | null>(null);
  const [addr, setAddr] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const poId = order.purchase_order_id;
  const loadPo = useCallback(() => {
    if (!poId) return setPo(null);
    listProjectPurchaseOrders(order.project_id).then((l) => setPo(l.find((x) => x.id === poId) ?? null)).catch((e) => setErr(errMsg(e)));
  }, [poId, order.project_id]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- tilausluonnoksen tila haetaan tilauksen vaihtuessa
  useEffect(() => { loadPo(); }, [loadPo]);
  const run = (f: () => Promise<unknown>, msg?: string) => f().then(() => { setErr(null); if (msg) setInfo(msg); loadPo(); reload(); }).catch((e) => setErr(errMsg(e)));
  return (
    <section className="space-y-1 border rounded p-2 bg-slate-50" data-testid="purchase-panel">
      <h4 className="font-medium text-sm">Hankintaluonnos (Vaara)</h4>
      <p className="text-xs text-slate-600">{SENT_MARK_NOTICE()}</p>
      <ErrorLine msg={err} />{info && <Notice testId="po-info">{info}</Notice>}
      {!poId && designer && (
        <div className="flex gap-2 items-end"><Field label="Toimitusosoite (valinnainen)"><input aria-label="Hankinnan toimitusosoite" className={inp} value={addr} onChange={(e) => setAddr(e.target.value)} /></Field>
          <button className={btnPrimary} data-testid="po-create" onClick={() => void run(() => createPurchaseDraft(order.id, addr.trim() ? { delivery_address: addr.trim() } : {}), "Hankintaluonnos luotu. Mitään ei ole lähetetty.")}>Luo hankintaluonnos</button></div>)}
      {!poId && !designer && <p className="text-xs text-slate-500">Ei hankintaluonnosta.</p>}
      {poId && po && (
        <div className="space-y-1 text-sm" data-testid="po-row" data-status={po.status}>
          <div>Luonnos #{po.number} · tila: <b data-testid="po-status">{{ draft: "Luonnos", stale: "Vanhentunut", approved: "Hyväksytty", sent: "Merkitty lähetetyksi" }[po.status]}</b>{po.sent_at ? ` (${fmtDateTime(po.sent_at)})` : ""}</div>
          <div className="flex gap-2 flex-wrap">
            {owner && po.status === "draft" && <button className={btn} data-testid="po-approve" onClick={() => void run(() => approvePurchaseOrder(po.id))}>Hyväksy luonnos (sisäinen)</button>}
            {owner && po.status === "approved" && <button className={btn} data-testid="po-mark-sent" onClick={() => void run(() => markPurchaseOrderSent(po.id), "Merkitty lähetetyksi. Huom: mitään ei lähetetty – kyseessä on pelkkä tilamerkintä.")}>Merkitse lähetetyksi (ei lähetä mitään)</button>}
            <button className={btn} onClick={() => downloadExport(realBackend.exportUrl(order.project_id, "purchase-order-draft.pdf"), `hankintaluonnos-${po.number}.pdf`).catch((e) => setErr(errMsg(e)))}>Lataa PDF</button>
          </div>
        </div>)}
    </section>
  );
}

function OrderDetail({ id, org, onChanged }: { id: string; org: OrgInfo; onChanged: () => void }) {
  const [o, setO] = useState<Order | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [act, setAct] = useState<OrderAction | null>(null);
  const [blocked, setBlocked] = useState<string[] | null>(null);
  const load = useCallback(() => getOrder(id).then((x) => { setO(x); setErr(null); }).catch((e) => setErr(errMsg(e))), [id]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- haku tilauksen valinnassa
  useEffect(() => { setBlocked(null); void load(); }, [load]);
  const reload = () => { void load(); onChanged(); };
  if (!o) return <ErrorLine msg={err} />;
  const staff = org.kind === "manufacturer";
  const owner = staff && org.role === "owner";
  const designer = staff && (org.role === "owner" || org.role === "designer");
  const actions = orderActions(o.status, org.kind, org.role);
  const blockers = o.production_blockers ?? [];
  return (
    <div className="space-y-3" data-testid="order-detail" data-status={o.status}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-lg font-semibold">Tilaus {o.number}</h3><Badge status={o.status} label={ORDER_STATUS_FI[o.status] ?? o.status_label} testId="order-status" />
        <span className="text-xs text-slate-500">tarjous {o.quotation_number ?? "–"} · malliversio v{o.version}</span>
      </div>
      {o.contains_example_prices && <div className="border-2 border-red-600 text-red-700 font-bold rounded px-2 py-1 text-sm uppercase" data-testid="order-example-stamp">{o.example_price_notice ?? "ESIMERKKIHINTA – EI SITOVA"}</div>}
      <dl className="grid grid-cols-[9rem_1fr] text-sm gap-y-0.5">
        <dt className="text-slate-500">Asiakas</dt><dd>{o.customer_name ?? "–"}{o.customer_email_unverified_notice && <UnverifiedMark text={o.customer_email_unverified_notice} />}</dd>
        <dt className="text-slate-500">Toimitusosoite</dt><dd>{addressText(o.delivery_address)}</dd>
        <dt className="text-slate-500">Veroton</dt><dd data-testid="order-net">{fmtCents(o.net_cents)}</dd>
        <dt className="text-slate-500">ALV</dt><dd>{fmtCents(o.vat_cents)}</dd>
        <dt className="text-slate-500">Yhteensä sis. ALV</dt><dd><b data-testid="order-gross">{fmtCents(o.gross_cents)}</b></dd>
        {o.commission_cents != null && <><dt className="text-slate-500">Provisio</dt><dd data-testid="order-commission">{fmtCents(o.commission_cents)} ({Number(o.commission_pct ?? 0)} %)</dd></>}
        {o.reseller && <><dt className="text-slate-500">Jälleenmyyjä</dt><dd>{o.reseller.name}</dd></>}
        {(o.customer_notes ?? o.notes) && <><dt className="text-slate-500">Huomiot asiakkaalle</dt><dd className="whitespace-pre-line" data-testid="order-customer-notes">{o.customer_notes ?? o.notes}</dd></>}
        {staff && o.internal_notes && <><dt className="text-slate-500">Sisäiset huomiot</dt><dd className="whitespace-pre-line bg-amber-50 border border-amber-200 rounded px-1" data-testid="order-internal-notes">{o.internal_notes} <span className="text-[10px] text-amber-800">(vain valmistaja)</span></dd></>}
        {o.cancel_reason && <><dt className="text-slate-500">Peruutuksen syy</dt><dd>{o.cancel_reason}</dd></>}
        <dt className="text-slate-500">Luotu / vahvistettu</dt><dd>{fmtDateTime(o.created_at)} / {fmtDateTime(o.confirmed_at)}</dd>
      </dl>
      <p className="text-xs text-slate-500">Tilaus sisältää vain asiakashinnan; kustannuksia ja katteita ei tallenneta tilaukselle.</p>
      {staff && !blocked && o.status === "draft" && (o.production_blocked || blockers.length > 0) && <ProductionBlockedPanel reasons={blockers.map(blockerLine)} />}
      {blocked && <ProductionBlockedPanel reasons={blocked} />}
      <ErrorLine msg={err} />
      {actions.length > 0 && <div className="flex gap-2 flex-wrap" data-testid="order-actions">{actions.map((a) => (
        <button key={a} data-testid={`order-${a}`} className={a === "cancel" ? `${btn} border-red-400 text-red-700` : btnPrimary} onClick={() => setAct(a)}>{ORDER_ACTION_FI[a]}</button>))}</div>}
      {staff && !owner && <p className="text-xs text-slate-500">Tilasiirrot vaativat omistajan roolin.</p>}
      <ShipmentsPanel order={o} canEdit={designer} reload={reload} />
      {org.kind === "customer" && (o.status === "delivered" || o.status === "completed" || (o.shipments ?? []).some((s) => s.status === "dispatched" || s.status === "delivered")) && <PortalClaimForm order={o} />}
      {staff && <PurchasePanel order={o} owner={owner} designer={designer} reload={reload} />}
      <section className="space-y-1">
        <h4 className="font-medium text-sm">Tapahtumahistoria</h4>
        <ul className="text-xs space-y-0.5" data-testid="order-events">{(o.events ?? []).map((e) => (
          <li key={e.id}>{fmtDateTime(e.created_at)}: {e.from_status ? `${ORDER_STATUS_FI[e.from_status as OrderStatus] ?? e.from_status} → ` : ""}{ORDER_STATUS_FI[e.to_status as OrderStatus] ?? e.to_status ?? e.kind}{e.note ? ` – ${e.note}` : ""}</li>))}
          {!(o.events ?? []).length && <li className="text-slate-500">Ei tapahtumia.</li>}</ul>
      </section>
      {act && <ActionDialog order={o} action={act} onClose={() => setAct(null)} onBlocked={(r) => setBlocked(r)} onDone={() => { setAct(null); reload(); }} />}
    </div>
  );
}

export default function Orders({ org }: { org: OrgInfo; onOpenProject?: (id: string) => Promise<void> }) {
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const p = usePaged<Order>((o) => listOrders(filter || undefined, o), [filter]);
  const cur = sel ?? p.items[0]?.id ?? null;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[22rem_1fr] min-h-full" data-testid="orders-view">
      <aside className="border-r p-3 space-y-2">
        <h2 className="font-semibold text-lg">Tilaukset</h2>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Tilasuodatin">{FILTERS.map(([k, l]) => (
          <button key={k} data-testid={`order-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)} className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>))}</div>
        <ErrorLine msg={p.error} />
        <ul className="space-y-1" data-testid="order-list">{p.items.map((o) => (
          <li key={o.id}><button data-testid="order-item" onClick={() => setSel(o.id)} className={`w-full text-left border rounded px-2 py-1 text-sm ${cur === o.id ? "border-emerald-600 bg-emerald-50" : ""}`}>
            <div className="flex items-center gap-1"><b>{o.number}</b><span className="ml-auto"><Badge status={o.status} label={ORDER_STATUS_FI[o.status] ?? o.status_label} /></span></div>
            <div className="text-xs text-slate-600">{o.customer_name ?? "–"} · {fmtCents(o.gross_cents)}{o.commission_cents != null ? ` · provisio ${fmtCents(o.commission_cents)}` : ""}</div></button></li>))}
          {!p.items.length && !p.loading && <li className="text-sm text-slate-500">Ei tilauksia.{org.kind === "manufacturer" ? " Tilaus luodaan hyväksytystä tarjouksesta Tarjoukset-välilehdellä." : ""}</li>}</ul>
        <Pager p={p} />
      </aside>
      <div className="p-4 min-w-0">{cur ? <OrderDetail key={cur} id={cur} org={org} onChanged={() => void p.reload()} /> : <p className="text-slate-500">Valitse tilaus.</p>}</div>
    </div>
  );
}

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
import { t } from "@/i18n";

const filters = (): [string, string][] => [["", t("flt.all")], ["draft", t("flt.draft")], ["confirmed", t("flt.confirmed")], ["in_production", t("orderstatus.in_production")], ["delivered", t("flt.delivered")], ["completed", t("flt.completed")], ["cancelled", t("flt.cancelled")]];

/** PRODUCTION_BLOCKED-selite: syyt (details.reasons) ja miksi tuotanto on estetty. */
export function ProductionBlockedPanel({ reasons }: { reasons: string[] }) {
  return (
    <div className="border-2 border-orange-500 bg-orange-50 rounded p-3 space-y-1 text-sm" role="alert" data-testid="production-blocked">
      <b className="text-orange-900">{t("orders.tuotantoa_ei_voi_vapauttaa")}</b>
      <p>{t("orders.tilausta_ei_voi_vahvistaa_eika")}</p>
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
    if (needNote && note.trim().length < 3) return setErr(t("orders.peruutuksen_syy_on_pakollinen_vahintaan"));
    orderAction(order.id, action, { ...(note.trim() ? { note: note.trim() } : {}), ...(needAck && ack ? { acknowledge_example_prices: true } : {}) })
      .then(onDone)
      .catch((e) => {
        if (e instanceof ApiError && e.code === "PRODUCTION_BLOCKED") { const r = blockerReasons(e.detail); setReasons(r); onBlocked(r); }
        setErr(e instanceof ApiError ? e.message : errMsg(e));
      });
  };
  return (
    <Modal title={ORDER_ACTION_FI[action]} onClose={onClose} testId="order-action-dialog">
      <p className="text-sm">{t("orders.transition_note", { number: order.number, amount: fmtCents(order.gross_cents) })}</p>
      {needAck && <label className="flex gap-2 items-start text-sm border-2 border-red-500 rounded p-2"><input type="checkbox" data-testid="order-ack" checked={ack} onChange={(e) => setAck(e.target.checked)} />{t("orders.tilaus_perustuu_esimerkkihintoihin_ei_sitova")}</label>}
      <Field label={needNote ? t("inv.syy_pakollinen") : t("common.huomautus_valinnainen")}><textarea aria-label={t("common.huomautus")} className={inp} rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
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
      <h4 className="font-medium text-sm">{t("orders.toimitukset")}</h4>
      <ErrorLine msg={err} />
      {ships.map((s) => (
        <div key={s.id} className="border rounded px-2 py-1 text-sm" data-testid="shipment" data-status={s.status}>
          <div className="flex items-center gap-2"><Badge status={s.status} label={SHIPMENT_STATUS_FI[s.status] ?? s.status_label} />
            <span className="text-xs">{t("orders.arvioitu")} {fmtDate(s.planned_date)} {t("orders.lahetetty")} {fmtDate(s.dispatched_at)} {t("orders.toimitettu")} {fmtDate(s.delivered_at)}</span>
            {canEdit && <span className="ml-auto space-x-1">{shipmentActions(s.status).map((a) => (
              <button key={a} className={btn} data-testid={`shipment-${a}`} onClick={() => void run(() => shipmentAction(order.id, s.id, a))}>{SHIPMENT_ACTION_FI[a]}</button>))}</span>}</div>
          {s.tracking_note && <div className="text-xs text-slate-600">{s.tracking_note}</div>}
          {s.events.length > 0 && <ul className="text-xs text-slate-500">{s.events.map((e) => <li key={e.id}>{fmtDateTime(e.created_at)}: {e.to_status}{e.note ? ` – ${e.note}` : ""}</li>)}</ul>}
        </div>))}
      {!ships.length && <p className="text-xs text-slate-500">{t("orders.ei_toimituksia")}</p>}
      {canEdit && canCreateShipment(order.status) && (
        <div className="flex gap-2 items-end"><Field label={t("orders.arvioitu_paiva")}><input aria-label={t("orders.toimituksen_paiva")} type="date" className={inp} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          <Field label={t("orders.huomautus_nakyy_asiakkaalle")}><input aria-label={t("orders.toimituksen_huomautus")} className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <button data-testid="shipment-create" className={btnPrimary} onClick={() => void run(() => createShipment(order.id, { ...(date ? { planned_date: date } : {}), ...(note.trim() ? { tracking_note: note.trim() } : {}) }))}>{t("orders.luo_toimitus")}</button></div>)}
      {canEdit && !canCreateShipment(order.status) && <p className="text-xs text-slate-500">{t("orders.toimituksen_voi_luoda_vasta_kun")}</p>}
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
      <h4 className="font-medium text-sm">{t("orders.hankintaluonnos_vaara")}</h4>
      <p className="text-xs text-slate-600">{SENT_MARK_NOTICE()}</p>
      <ErrorLine msg={err} />{info && <Notice testId="po-info">{info}</Notice>}
      {!poId && designer && (
        <div className="flex gap-2 items-end"><Field label={t("orders.toimitusosoite_valinnainen")}><input aria-label={t("orders.hankinnan_toimitusosoite")} className={inp} value={addr} onChange={(e) => setAddr(e.target.value)} /></Field>
          <button className={btnPrimary} data-testid="po-create" onClick={() => void run(() => createPurchaseDraft(order.id, addr.trim() ? { delivery_address: addr.trim() } : {}), t("orders.hankintaluonnos_luotu_mitaan_ei_ole"))}>{t("orders.luo_hankintaluonnos")}</button></div>)}
      {!poId && !designer && <p className="text-xs text-slate-500">{t("orders.ei_hankintaluonnosta")}</p>}
      {poId && po && (
        <div className="space-y-1 text-sm" data-testid="po-row" data-status={po.status}>
          <div>{t("orders.luonnos")}{po.number} {t("orders.tila")} <b data-testid="po-status">{{ draft: t("qstatus.draft"), stale: t("qstatus.expired"), approved: t("qstatus.accepted"), sent: t("orders.merkitty_lahetetyksi") }[po.status]}</b>{po.sent_at ? ` (${fmtDateTime(po.sent_at)})` : ""}</div>
          <div className="flex gap-2 flex-wrap">
            {owner && po.status === "draft" && <button className={btn} data-testid="po-approve" onClick={() => void run(() => approvePurchaseOrder(po.id))}>{t("orders.hyvaksy_luonnos_sisainen")}</button>}
            {owner && po.status === "approved" && <button className={btn} data-testid="po-mark-sent" onClick={() => void run(() => markPurchaseOrderSent(po.id), t("orders.merkitty_lahetetyksi_huom_mitaan_ei"))}>{t("orders.merkitse_lahetetyksi_ei_laheta_mitaan")}</button>}
            <button className={btn} onClick={() => downloadExport(realBackend.exportUrl(order.project_id, "purchase-order-draft.pdf"), `hankintaluonnos-${po.number}.pdf`).catch((e) => setErr(errMsg(e)))}>{t("common.lataa_pdf")}</button>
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
        <h3 className="text-lg font-semibold">{t("common.tilaus_2")} {o.number}</h3><Badge status={o.status} label={ORDER_STATUS_FI[o.status] ?? o.status_label} testId="order-status" />
        <span className="text-xs text-slate-500">{t("orders.quote_model_ver", { quote: o.quotation_number ?? "–", version: o.version })}</span>
      </div>
      {o.contains_example_prices && <div className="border-2 border-red-600 text-red-700 font-bold rounded px-2 py-1 text-sm uppercase" data-testid="order-example-stamp">{o.example_price_notice ?? t("quote.example_fallback")}</div>}
      <dl className="grid grid-cols-[9rem_1fr] text-sm gap-y-0.5">
        <dt className="text-slate-500">{t("role.customer")}</dt><dd>{o.customer_name ?? "–"}{o.customer_email_unverified_notice && <UnverifiedMark text={o.customer_email_unverified_notice} />}</dd>
        <dt className="text-slate-500">{t("common.toimitusosoite")}</dt><dd>{addressText(o.delivery_address)}</dd>
        <dt className="text-slate-500">{t("orders.veroton")}</dt><dd data-testid="order-net">{fmtCents(o.net_cents)}</dd>
        <dt className="text-slate-500">{t("common.alv")}</dt><dd>{fmtCents(o.vat_cents)}</dd>
        <dt className="text-slate-500">{t("common.yhteensa_sis_alv")}</dt><dd><b data-testid="order-gross">{fmtCents(o.gross_cents)}</b></dd>
        {o.commission_cents != null && <><dt className="text-slate-500">{t("common.provisio")}</dt><dd data-testid="order-commission">{fmtCents(o.commission_cents)} ({Number(o.commission_pct ?? 0)} %)</dd></>}
        {o.reseller && <><dt className="text-slate-500">{t("kind.reseller")}</dt><dd>{o.reseller.name}</dd></>}
        {(o.customer_notes ?? o.notes) && <><dt className="text-slate-500">{t("common.huomiot_asiakkaalle")}</dt><dd className="whitespace-pre-line" data-testid="order-customer-notes">{o.customer_notes ?? o.notes}</dd></>}
        {staff && o.internal_notes && <><dt className="text-slate-500">{t("orders.sisaiset_huomiot")}</dt><dd className="whitespace-pre-line bg-amber-50 border border-amber-200 rounded px-1" data-testid="order-internal-notes">{o.internal_notes} <span className="text-[10px] text-amber-800">{t("orders.vain_valmistaja")}</span></dd></>}
        {o.cancel_reason && <><dt className="text-slate-500">{t("orders.peruutuksen_syy")}</dt><dd>{o.cancel_reason}</dd></>}
        <dt className="text-slate-500">{t("orders.luotu_vahvistettu")}</dt><dd>{fmtDateTime(o.created_at)} / {fmtDateTime(o.confirmed_at)}</dd>
      </dl>
      <p className="text-xs text-slate-500">{t("orders.tilaus_sisaltaa_vain_asiakashinnan_kustannuksia")}</p>
      {staff && !blocked && o.status === "draft" && (o.production_blocked || blockers.length > 0) && <ProductionBlockedPanel reasons={blockers.map(blockerLine)} />}
      {blocked && <ProductionBlockedPanel reasons={blocked} />}
      <ErrorLine msg={err} />
      {actions.length > 0 && <div className="flex gap-2 flex-wrap" data-testid="order-actions">{actions.map((a) => (
        <button key={a} data-testid={`order-${a}`} className={a === "cancel" ? `${btn} border-red-400 text-red-700` : btnPrimary} onClick={() => setAct(a)}>{ORDER_ACTION_FI[a]}</button>))}</div>}
      {staff && !owner && <p className="text-xs text-slate-500">{t("orders.tilasiirrot_vaativat_omistajan_roolin")}</p>}
      <ShipmentsPanel order={o} canEdit={designer} reload={reload} />
      {org.kind === "customer" && (o.status === "delivered" || o.status === "completed" || (o.shipments ?? []).some((s) => s.status === "dispatched" || s.status === "delivered")) && <PortalClaimForm order={o} />}
      {staff && <PurchasePanel order={o} owner={owner} designer={designer} reload={reload} />}
      <section className="space-y-1">
        <h4 className="font-medium text-sm">{t("orders.tapahtumahistoria")}</h4>
        <ul className="text-xs space-y-0.5" data-testid="order-events">{(o.events ?? []).map((e) => (
          <li key={e.id}>{fmtDateTime(e.created_at)}: {e.from_status ? `${ORDER_STATUS_FI[e.from_status as OrderStatus] ?? e.from_status} → ` : ""}{ORDER_STATUS_FI[e.to_status as OrderStatus] ?? e.to_status ?? e.kind}{e.note ? ` – ${e.note}` : ""}</li>))}
          {!(o.events ?? []).length && <li className="text-slate-500">{t("common.ei_tapahtumia")}</li>}</ul>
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
        <h2 className="font-semibold text-lg">{t("nav.portal.orders")}</h2>
        <div className="flex flex-wrap gap-1" role="group" aria-label={t("common.tilasuodatin")}>{filters().map(([k, l]) => (
          <button key={k} data-testid={`order-filter-${k || "all"}`} aria-pressed={filter === k} onClick={() => setFilter(k)} className={`text-xs rounded px-2 py-0.5 border ${filter === k ? "bg-slate-800 text-white" : ""}`}>{l}</button>))}</div>
        <ErrorLine msg={p.error} />
        <ul className="space-y-1" data-testid="order-list">{p.items.map((o) => (
          <li key={o.id}><button data-testid="order-item" onClick={() => setSel(o.id)} className={`w-full text-left border rounded px-2 py-1 text-sm ${cur === o.id ? "border-emerald-600 bg-emerald-50" : ""}`}>
            <div className="flex items-center gap-1"><b>{o.number}</b><span className="ml-auto"><Badge status={o.status} label={ORDER_STATUS_FI[o.status] ?? o.status_label} /></span></div>
            <div className="text-xs text-slate-600">{o.customer_name ?? "–"} · {fmtCents(o.gross_cents)}{o.commission_cents != null ? ` · ${t("orders.commission_amt", { amount: fmtCents(o.commission_cents) })}` : ""}</div></button></li>))}
          {!p.items.length && !p.loading && <li className="text-sm text-slate-500">{t("orders.ei_tilauksia")}{org.kind === "manufacturer" ? t("orders.tilaus_luodaan_hyvaksytysta_tarjouksesta_tarjoukset") : ""}</li>}</ul>
        <Pager p={p} />
      </aside>
      <div className="p-4 min-w-0">{cur ? <OrderDetail key={cur} id={cur} org={org} onChanged={() => void p.reload()} /> : <p className="text-slate-500">{t("orders.valitse_tilaus")}</p>}</div>
    </div>
  );
}

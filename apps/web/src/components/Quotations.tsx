"use client";
import { numLocale, t } from "@/i18n";
import { useCallback, useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { ApiError, downloadExport } from "@/lib/api";
import {
  ACTION_FI, AI_TEXT_WARNING, CATEGORY_OPTIONS, SCOPE_OPTIONS, STATUS_FI, allowedActions, canEditDraft, checkTotals, daysLeft, exampleNotice, fmtCents,
  fmtEurAny, fmtPct, fmtQty, isAiAuthored, needsRevision, scopeFromForm,
} from "@/lib/quotations";
import { createOrder, listShares } from "@/lib/sales";
import { customerOrgIds } from "@/lib/salesLogic";
import type { Share } from "@/types";
import { Modal, Notice } from "./sales/common";
import type { ManualLineInput, Quotation, QuotationAction, QuotationCreateBody, QuotationVariant } from "@/types";

function ExampleStamp({ q }: { q: Pick<Quotation, "contains_example_prices" | "example_price_notice"> }) {
  const n = exampleNotice(q);
  if (!n) return null;
  return (
    <div data-testid="example-stamp" className="border-2 border-red-600 text-red-700 font-bold text-center rounded px-3 py-1 -rotate-1 uppercase tracking-wide">
      {n}
    </div>
  );
}

const PAGE_SIZE = 50;
const MAX_PAGE = 200;

function AiWarn({ show }: { show: boolean }) {
  return show ? <span className="ml-2 text-[11px] text-orange-800 bg-orange-100 border border-orange-300 rounded px-1" data-testid="ai-authored-warning">{AI_TEXT_WARNING()}</span> : null;
}

const emptyLine = (): ManualLineInput => ({ category: "other", description: "", quantity: 1, unit: "kpl", unit_cost_eur: 0 });

function CreateForm({ onCreate, onCancel, busy, shares }: { onCreate: (b: QuotationCreateBody) => void; onCancel: () => void; busy: boolean; shares: Share[] }) {
  const [customer, setCustomer] = useState("");
  const [recipient, setRecipient] = useState("");
  const [notes, setNotes] = useState("");
  const [terms, setTerms] = useState("");
  const [validDays, setValidDays] = useState("30");
  const [margin, setMargin] = useState("");
  const [vat, setVat] = useState("");
  const [scope, setScope] = useState("");
  const [inc, setInc] = useState("");
  const [exc, setExc] = useState("");
  const [lines, setLines] = useState<ManualLineInput[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const submit = () => {
    const vd = Number(validDays);
    if (!Number.isInteger(vd) || vd < 1 || vd > 365) return setErr(t("quotes.voimassaolon_on_oltava_1_365"));
    for (const [name, v] of [[t("common.kate"), margin], [t("common.alv"), vat]] as const) {
      if (v !== "" && (!Number.isFinite(Number(v.replace(",", "."))) || Number(v.replace(",", ".")) < 0 || Number(v.replace(",", ".")) > 100)) return setErr(t("quotes.pct_range", { name }));
    }
    for (const l of lines) if (!l.description.trim()) return setErr(t("quotes.jokaisella_kasinrivilla_on_oltava_kuvaus"));
    setErr(null);
    const body: QuotationCreateBody = { valid_days: vd };
    if (customer.trim()) body.customer_name = customer.trim();
    if (recipient) body.customer_org_id = recipient;
    if (notes.trim()) body.notes = notes.trim();
    if (terms.trim()) body.terms = terms.trim();
    if (margin !== "") body.margin_pct = margin.replace(",", ".");
    if (vat !== "") body.vat_pct = vat.replace(",", ".");
    const sc = scopeFromForm(scope, inc, exc);
    if (sc) body.delivery_scope = sc;
    if (lines.length) body.manual_lines = lines.map((l) => ({ ...l, quantity: String(l.quantity).replace(",", "."), unit_cost_eur: String(l.unit_cost_eur).replace(",", "."), margin_pct: l.margin_pct === "" ? null : l.margin_pct }));
    onCreate(body);
  };
  const upd = (i: number, p: Partial<ManualLineInput>) => setLines(lines.map((l, k) => (k === i ? { ...l, ...p } : l)));
  const inp = "border rounded px-1 py-0.5 text-sm w-full";
  return (
    <div className="border rounded p-3 space-y-2 bg-slate-50" data-testid="quotation-form">
      <h3 className="font-medium">{t("quotes.uusi_tarjous_nykyisesta_versiosta")}</h3>
      <div className="grid grid-cols-2 gap-2">
        <label className="text-xs">{t("role.customer")}<input aria-label={t("common.asiakkaan_nimi")} className={inp} value={customer} onChange={(e) => setCustomer(e.target.value)} /></label>
        {shares.length > 0 && (
          <label className="text-xs col-span-2">{t("quotes.vastaanottaja_asiakasorganisaatio")}{shares.length > 1 ? t("quotes.projekti_on_jaettu_usealle_valinta") : ""}
            <select aria-label={t("quotes.tarjouksen_vastaanottaja")} data-testid="quotation-recipient" className={inp} value={recipient} onChange={(e) => setRecipient(e.target.value)}>
              <option value="">{shares.length > 1 ? t("quotes.valitaan_lahetyksessa") : t("quotes.projektin_ainoa_jako")}</option>
              {shares.map((sh) => <option key={sh.id} value={sh.customer_org_id}>{sh.customer_organization ?? sh.customer_org_id}{sh.customer_email_unverified_notice ? ` – ${sh.customer_email_unverified_notice}` : ""}</option>)}
            </select></label>)}
        <label className="text-xs">{t("quotes.voimassaolo_paivaa")}<input aria-label={t("common.voimassaolo_paivina")} className={inp} value={validDays} onChange={(e) => setValidDays(e.target.value)} /></label>
        <label className="text-xs">{t("quotes.yleinen_kate_tyhja_hinnaston_oletus")}<input aria-label={t("quotes.kate_prosenttia")} className={inp} value={margin} onChange={(e) => setMargin(e.target.value)} /></label>
        <label className="text-xs">{t("quotes.alv_tyhja_hinnaston_oletus")}<input aria-label={t("quotes.alv_prosenttia")} className={inp} value={vat} onChange={(e) => setVat(e.target.value)} /></label>
        <label className="text-xs col-span-2">{t("quotes.toimitussisalto")}
          <select aria-label={t("quotes.toimitussisalto")} className={inp} value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="">{t("common.ei_valittu")}</option>
            {SCOPE_OPTIONS.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
          </select>
        </label>
        {scope && (<>
          <label className="text-xs">{t("quotes.sisaltaa_yksi_per_rivi")}<textarea className={inp} rows={3} value={inc} onChange={(e) => setInc(e.target.value)} /></label>
          <label className="text-xs">{t("quotes.ei_sisalla_yksi_per_rivi")}<textarea className={inp} rows={3} value={exc} onChange={(e) => setExc(e.target.value)} /></label>
        </>)}
        <label className="text-xs col-span-2">{t("common.huomiot_asiakkaalle")}<textarea className={inp} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
        <label className="text-xs col-span-2">{t("quotes.ehdot")}<textarea className={inp} rows={2} value={terms} onChange={(e) => setTerms(e.target.value)} /></label>
      </div>
      <div className="text-xs font-medium">{t("quotes.kasirivit")}</div>
      {lines.map((l, i) => (
        <div key={i} className="grid grid-cols-[7rem_1fr_4rem_3.5rem_5rem_4rem_1.5rem] gap-1 items-center" data-testid="manual-line">
          <select aria-label={t("quotes.kategoria")} className={inp} value={l.category} onChange={(e) => upd(i, { category: e.target.value })}>{CATEGORY_OPTIONS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>
          <input aria-label={t("settings.market_desc")} className={inp} placeholder={t("settings.market_desc")} value={l.description} onChange={(e) => upd(i, { description: e.target.value })} />
          <input aria-label={t("common.maara")} className={inp} value={l.quantity} onChange={(e) => upd(i, { quantity: e.target.value })} />
          <input aria-label={t("quotes.yksikko")} className={inp} value={l.unit} onChange={(e) => upd(i, { unit: e.target.value })} />
          <input aria-label={t("quotes.yksikkohinta")} className={inp} value={l.unit_cost_eur} onChange={(e) => upd(i, { unit_cost_eur: e.target.value })} />
          <input aria-label={t("quotes.kate_3")} className={inp} placeholder={t("quotes.kate_2")} value={l.margin_pct ?? ""} onChange={(e) => upd(i, { margin_pct: e.target.value })} />
          <button aria-label={t("quotes.poista_rivi")} onClick={() => setLines(lines.filter((_, k) => k !== i))}>✕</button>
        </div>
      ))}
      <button className="text-xs underline" onClick={() => setLines([...lines, emptyLine()])}>{t("quotes.lisaa_kasirivi")}</button>
      <p className="text-xs text-slate-500">{t("quotes.kasirivin_hinta_on_yksikkokustannus_sille")}</p>
      {err && <p className="text-xs text-red-700" role="alert">{err}</p>}
      <div className="flex gap-2">
        <button data-testid="quotation-create" disabled={busy} onClick={submit} className="bg-emerald-700 text-white rounded px-3 py-1 disabled:opacity-40">{t("quotes.luo_tarjous")}</button>
        <button onClick={onCancel} className="border rounded px-3 py-1">{t("common.cancel")}</button>
      </div>
    </div>
  );
}

function OrderDialog({ q, projectId, onClose, onCreated }: { q: Quotation; projectId: string; onClose: () => void; onCreated: (n: string) => void }) {
  const [addr, setAddr] = useState("");
  const [cust, setCust] = useState(q.data.customer_name ?? "");
  const [notes, setNotes] = useState("");
  const [internalNotes, setInternalNotes] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const inp = "border rounded px-1 py-0.5 text-sm w-full";
  return (
    <Modal title={t("quotes.luo_tilaus_tarjouksesta", { number: q.number })} onClose={onClose} testId="order-create-dialog">
      <p className="text-sm">{t("quotes.tilausluonnos_luodaan_hyvaksytysta_tarjouksesta_asiakashinnoin")}</p>
      <label className="block text-xs">{t("role.customer")}<input aria-label={t("quotes.tilauksen_asiakas")} className={inp} value={cust} onChange={(e) => setCust(e.target.value)} /></label>
      <label className="block text-xs">{t("common.toimitusosoite")}<input aria-label={t("quotes.tilauksen_toimitusosoite")} className={inp} value={addr} onChange={(e) => setAddr(e.target.value)} /></label>
      <label className="block text-xs">{t("quotes.huomiot_asiakkaalle_nakyy_asiakkaalle")}<textarea aria-label={t("quotes.tilauksen_huomiot")} className={inp} rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      <label className="block text-xs">{t("quotes.sisaiset_huomiot_vain_valmistaja")}<textarea aria-label={t("quotes.tilauksen_sisaiset_huomiot")} className={inp} rows={2} value={internalNotes} onChange={(e) => setInternalNotes(e.target.value)} /></label>
      {err && <p role="alert" className="text-sm text-red-800">{err}</p>}
      <button data-testid="order-create-confirm" className="bg-emerald-700 text-white rounded px-3 py-1 text-sm" onClick={() => {
        createOrder(projectId, q.id, { ...(addr.trim() ? { delivery_address: { osoite: addr.trim() } } : {}), ...(cust.trim() ? { customer_name: cust.trim() } : {}), ...(notes.trim() ? { customer_notes: notes.trim() } : {}), ...(internalNotes.trim() ? { internal_notes: internalNotes.trim() } : {}) })
          .then((o) => onCreated(o.number)).catch((e) => setErr(e instanceof ApiError ? e.message : t("quotes.tilauksen_luonti_epaonnistui")));
      }}>{t("quotes.luo_tilaus")}</button>
    </Modal>
  );
}

export default function Quotations() {
  const { backend, projectId, role, version, mock, reportError, ask, spec } = useStore();
  const [list, setList] = useState<Quotation[]>([]);
  const [sel, setSel] = useState<Quotation | null>(null);
  const [variant, setVariant] = useState<QuotationVariant>("internal");
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [selId, setSelId] = useState<string | null>(null);
  const [orderFor, setOrderFor] = useState<Quotation | null>(null);
  const [orderNote, setOrderNote] = useState<string | null>(null);
  const [pageLimit, setPageLimit] = useState(PAGE_SIZE);
  const [shares, setShares] = useState<Share[]>([]);
  const [recipientFor, setRecipientFor] = useState<{ q: Quotation; ids: string[] } | null>(null);
  const [recipientPick, setRecipientPick] = useState("");
  const [total, setTotal] = useState<number | null>(null);
  const effVariant: QuotationVariant = role === "viewer" ? "customer" : variant;
  const canCreate = role !== "viewer" && !mock;

  // eslint-disable-next-line react-hooks/set-state-in-effect -- jaot haetaan projektin vaihtuessa (vastaanottajan valinta)
  useEffect(() => { if (projectId && !mock && role !== "viewer") listShares(projectId).then(setShares).catch(() => setShares([])); else setShares([]); }, [projectId, mock, role]);

  const load = useCallback(async (keep?: string) => {
    if (!projectId) return;
    try {
      const page = await backend.listQuotations(projectId, effVariant, { limit: pageLimit, offset: 0 });
      const l = page.items;
      setList(l);
      setTotal(page.total);
      const id = [keep, selId].find((x) => x && l.some((q) => q.id === x)) ?? l[0]?.id;
      if (id && l.some((x) => x.id === id)) { const q = await backend.getQuotation(projectId, id, effVariant); setSelId(q.id); setSel(q); }
      else { setSelId(null); setSel(null); }
    } catch (e) { reportError(e); }
  }, [backend, projectId, effVariant, reportError, selId, pageLimit]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- haku asettaa tilan vasta awaitin jälkeen
  useEffect(() => { void load(); /* päivittyy projektin, rooliversion ja mallin version muuttuessa (stale-tila) */ }, [load, version]);

  const guard = async (f: () => Promise<Quotation | void>) => {
    setBusy(true);
    try { const r = await f(); if (r) { setSelId(r.id); setSel(r); await load(r.id); } } catch (e) { reportError(e); await load(); } finally { setBusy(false); }
  };
  const pick = (id: string) => guard(async () => { const q = await backend.getQuotation(projectId!, id, effVariant); setSelId(q.id); setSel(q); });
  const create = (b: QuotationCreateBody) => guard(async () => { const q = await backend.createQuotation(projectId!, b); setCreating(false); return q; });
  const act = (q: Quotation, a: QuotationAction, ack = false, customerOrgId?: string) => guard(async () => {
    try {
      return await backend.quotationAction(projectId!, q.id, a, { ...(a === "accept" && ack ? { acknowledgeExamplePrices: true } : {}), ...(customerOrgId ? { customerOrgId } : {}) });
    } catch (e) {
      if (a === "send" && e instanceof ApiError && e.code === "CUSTOMER_REQUIRED") { setRecipientPick(""); setRecipientFor({ q, ids: customerOrgIds(e.detail) }); return; }
      if (a === "accept" && !ack && e instanceof ApiError && e.code === "EXAMPLE_PRICES") { askExample(q); return; }
      throw e;
    }
  });
  const askExample = (q: Quotation) => ask({
    title: t("quotes.hyvaksytaanko_esimerkkihintainen_tarjous"),
    message: t("quotes.tarjous_sisaltaa_esimerkkihintoja_ei_sitova"),
    confirmLabel: t("quotes.hyvaksy_silti"), danger: true, onConfirm: () => void act(q, "accept", true),
  });
  const onAction = (q: Quotation, a: QuotationAction) => {
    if (a === "accept" && q.contains_example_prices) return askExample(q);
    ask({
      title: `${ACTION_FI[a]}?`,
      message: a === "send" ? t("quotes.tarjous_merkitaan_lahetetyksi_mitaan_ei") : t("quotes.tarjous_tilasiirtyma_kirjataan_auditlokiin", { number: q.number, toLowerCase: ACTION_FI[a].toLowerCase() }),
      confirmLabel: ACTION_FI[a], danger: a === "reject", onConfirm: () => void act(q, a),
    });
  };
  const pdf = (q: Quotation, v: QuotationVariant) => guard(async () => { await downloadExport(backend.quotationPdfUrl(projectId!, q.id, v), `tarjous-${q.number}-${v}.pdf`); });
  const revise = (q: Quotation) => guard(async () => {
    const d = q.data;
    const body: QuotationCreateBody = { supersedes_id: q.id };
    if (d.customer_name) body.customer_name = d.customer_name;
    if (d.notes) body.notes = d.notes;
    if (d.terms) body.terms = d.terms;
    if (d.delivery_scope) body.delivery_scope = d.delivery_scope;
    return backend.createQuotation(projectId!, body);
  });
  const setMargin = (q: Quotation, lineId: string, pct: string | null) => guard(async () => backend.patchQuotation(projectId!, q.id, { line_margins: { [lineId]: pct } }));
  const patchGeneral = (q: Quotation, p: { margin_pct?: string; vat_pct?: string }) => guard(async () => backend.patchQuotation(projectId!, q.id, p));

  if (!projectId) return null;
  const internal = sel?.variant === "internal";
  return (
    <div className="h-full overflow-auto grid grid-cols-1 xl:grid-cols-[18rem_1fr] bg-white" data-testid="quotations-view">
      <div className="border-r p-2 space-y-2">
        <div className="flex items-center gap-2">
          <h2 className="font-semibold">{t("tab.quotations")}</h2>
          {canCreate && <button data-testid="quotation-new" className="ml-auto border rounded px-2 py-0.5 text-sm" onClick={() => setCreating(true)}>{t("quotes.uusi")}</button>}
        </div>
        {role !== "viewer" && (
          <label className="text-xs flex items-center gap-1"><input type="checkbox" checked={variant === "customer"} onChange={(e) => setVariant(e.target.checked ? "customer" : "internal")} />{t("quotes.asiakasnakyma_ei_kustannuksia")}</label>
        )}
        {mock && <p className="text-xs text-amber-700">{t("quotes.esittelytilassa_tarjouksia_ei_voi_luoda")}</p>}
        <ul className="space-y-1" data-testid="quotation-list">
          {list.map((q) => {
            const st = STATUS_FI[q.status] ?? { label: q.status_label, cls: "bg-slate-200" };
            return (
              <li key={q.id}>
                <button onClick={() => void pick(q.id)} className={`w-full text-left border rounded px-2 py-1 text-sm hover:bg-slate-50 ${sel?.id === q.id ? "border-emerald-600 bg-emerald-50" : ""}`} data-testid="quotation-item">
                  <div className="flex items-center gap-1"><b>#{q.number}</b>{q.revision > 1 && <span className="text-xs text-slate-500">{t("quotes.rev", { n: q.revision })}</span>}
                    <span className={`ml-auto text-xs rounded px-1 ${st.cls}`}>{st.label}</span></div>
                  <div className="text-xs text-slate-600">v{q.version} · {t("quotes.incl_vat_amount", { amount: fmtEurAny(q.total_incl_vat_eur) })}</div>
                  {q.contains_example_prices && <div className="text-[10px] text-red-700 font-semibold">{t("common.esimerkkihinta")}</div>}
                </button>
              </li>
            );
          })}
          {!list.length && <li className="text-xs text-slate-500">{t("quotes.ei_tarjouksia")}</li>}
        </ul>
        {(total != null ? list.length < total : list.length >= pageLimit) && pageLimit < MAX_PAGE && (
          <button data-testid="quotation-load-more" className="text-xs underline" disabled={busy} onClick={() => setPageLimit((n) => Math.min(MAX_PAGE, n + PAGE_SIZE))}>
            {t("common.load_more")}{total != null ? ` (${list.length}/${total})` : ""}
          </button>
        )}
      </div>
      <div className="p-3 space-y-3 min-w-0">
        {orderNote && <Notice testId="order-created">{orderNote}</Notice>}
        {recipientFor && (
          <Modal title={t("quotes.valitse_tarjouksen_vastaanottaja")} onClose={() => setRecipientFor(null)} testId="recipient-dialog">
            <p className="text-sm">{t("quotes.projekti_on_jaettu_usealle_asiakasorganisaatiolle")}</p>
            <select aria-label={t("quotes.vastaanottaja")} data-testid="recipient-select" className="border rounded px-1 py-0.5 text-sm w-full" value={recipientPick} onChange={(e) => setRecipientPick(e.target.value)}>
              <option value="">{t("common.valitse")}</option>
              {recipientFor.ids.map((id) => { const sh = shares.find((x) => x.customer_org_id === id); return <option key={id} value={id}>{sh?.customer_organization ?? id}{sh?.customer_email_unverified_notice ? ` – ${sh.customer_email_unverified_notice}` : ""}</option>; })}
            </select>
            <button data-testid="recipient-confirm" disabled={!recipientPick} className="bg-emerald-700 text-white rounded px-3 py-1 text-sm disabled:opacity-40"
              onClick={() => { const r = recipientFor; setRecipientFor(null); void act(r.q, "send", false, recipientPick); }}>{t("quotes.laheta_valitulle")}</button>
          </Modal>)}
        {orderFor && <OrderDialog q={orderFor} projectId={projectId} onClose={() => setOrderFor(null)} onCreated={(n) => { setOrderFor(null); setOrderNote(t("quotes.tilausluonnos_luotu_vahvista_se_tilaukset", { n })); }} />}
        {creating && <CreateForm shares={shares} busy={busy} onCreate={(b) => void create(b)} onCancel={() => setCreating(false)} />}
        {!creating && !sel && <p className="text-sm text-slate-500">{t("quotes.valitse_tarjous_listasta")}{canCreate ? t("quotes.tai_luo_uusi") : ""}.</p>}
        {sel && (() => {
          const d = sel.data;
          const st = STATUS_FI[sel.status] ?? { label: sel.status_label, cls: "bg-slate-200" };
          const acts = allowedActions(role, sel.status);
          const editable = internal && canEditDraft(role, sel.status);
          const chk = checkTotals(d);
          const left = daysLeft(sel.valid_until ?? d.valid_until);
          return (
            <div className="space-y-3" data-testid="quotation-detail" data-status={sel.status}>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-lg font-semibold">{t("common.tarjous")}{sel.number}{sel.revision > 1 ? ` (${t("quotes.rev", { n: sel.revision })})` : ""}</h3>
                <span className={`text-xs rounded px-2 py-0.5 ${st.cls}`} data-testid="quotation-status">{st.label}</span>
                <span className="text-xs text-slate-500">{t("quotes.perustuu_projektin_versioon_v")}{sel.version}{spec ? t("quotes.suunnitelman_tila", { status: d.design_status ?? spec.status }) : ""}</span>
                <div className="ml-auto"><ExampleStamp q={sel} /></div>
              </div>
              {needsRevision(sel.status) && (
                <div className="border border-orange-400 bg-orange-50 text-orange-900 rounded px-3 py-2 text-sm" data-testid="stale-banner">
                  {sel.status === "stale"
                    ? t("quotes.malli_on_muuttunut_taman_tarjouksen")
                    : t("quotes.tarjouksen_voimassaolo_on_paattynyt_tarjousta")}
                  {canCreate && <button className="ml-3 underline" onClick={() => void revise(sel)} data-testid="quotation-revise">{t("quotes.luo_uusi_revisio_nykyisesta_versiosta")}</button>}
                </div>
              )}
              <dl className="grid grid-cols-[8rem_1fr] text-sm gap-y-0.5">
                <dt className="text-slate-500">{t("role.customer")}</dt><dd>{d.customer_name || "–"}{internal && <AiWarn show={isAiAuthored(d, "customer_name")} />}</dd>
                {d.notes && <><dt className="text-slate-500">{t("quotes.huomiot")}</dt><dd className="whitespace-pre-line">{d.notes}{internal && <AiWarn show={isAiAuthored(d, "notes")} />}</dd></>}
                {d.terms && <><dt className="text-slate-500">{t("quotes.ehdot")}</dt><dd className="whitespace-pre-line">{d.terms}{internal && <AiWarn show={isAiAuthored(d, "terms")} />}</dd></>}
                <dt className="text-slate-500">{t("common.voimassa")}</dt><dd>{sel.valid_until ? new Date(sel.valid_until).toLocaleDateString(numLocale()) : "–"}{left != null && sel.status !== "expired" && left >= 0 ? t("quotes.pv_jaljella", { left }) : ""}</dd>
                <dt className="text-slate-500">{t("quotes.toimitussisalto")}</dt>
                <dd>{d.delivery_scope ? <>{d.delivery_scope.label}{d.delivery_scope.includes?.length ? <span className="block text-xs text-slate-600">{t("quotes.sisaltaa")} {d.delivery_scope.includes.join(", ")}</span> : null}{d.delivery_scope.excludes?.length ? <span className="block text-xs text-slate-600">{t("quotes.ei_sisalla")} {d.delivery_scope.excludes.join(", ")}</span> : null}</> : <span className="text-orange-700">{t("quotes.ei_maaritelty")}</span>}</dd>
              </dl>
              {internal && d.warnings && d.warnings.length > 0 && (
                <ul className="text-xs text-orange-800 list-disc pl-4" data-testid="quotation-warnings">{d.warnings.map((w) => <li key={w}>{w === "AI_AUTHORED_TEXT" ? AI_TEXT_WARNING() : w}</li>)}</ul>
              )}
              <table className="w-full text-sm border-collapse" data-testid="quotation-lines">
                <thead><tr className="text-left text-xs text-slate-500 border-b">
                  <th>{t("quotes.rivi")}</th><th>{t("settings.market_desc")}</th><th className="text-right">{t("common.maara")}</th>{internal && <th className="text-right">{t("quotes.kustannus")}</th>}{internal && <th className="text-right">{t("common.kate")}</th>}<th className="text-right">{t("common.netto")}</th><th className="text-right">{t("common.alv")}</th>
                </tr></thead>
                <tbody>
                  {d.lines.map((l) => (
                    <tr key={l.id} className="border-b align-top" data-testid="quotation-line">
                      <td className="pr-2 text-xs text-slate-500">{l.id}<br />{l.category_label}</td>
                      <td className="pr-2">{l.description}{l.is_example_price && <span className="ml-1 text-[10px] text-red-700 font-semibold">{t("common.esimerkkihinta")}</span>}</td>
                      <td className="text-right whitespace-nowrap">{fmtQty(l.quantity)} {l.unit}</td>
                      {internal && <td className="text-right whitespace-nowrap">{fmtCents(l.cost_cents)}</td>}
                      {internal && (
                        <td className="text-right whitespace-nowrap">
                          {editable ? (
                            <span className="inline-flex items-center gap-1">
                              <input aria-label={t("quotes.margin_for", { id: l.id })} data-testid="line-margin" defaultValue={l.margin_pct == null ? "" : String(Number(l.margin_pct))} key={`${l.id}-${l.margin_pct}`} disabled={busy}
                                className="w-14 border rounded px-1 text-right" onBlur={(e) => { const v = e.target.value.trim().replace(",", "."); const cur = l.margin_pct == null ? "" : String(Number(l.margin_pct)); if (v !== cur && (v === "" || Number.isFinite(Number(v)))) void setMargin(sel, l.id, v === "" ? null : v); }}
                                onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />%
                              {l.margin_overridden && <span className="text-[10px] text-amber-700" title={t("quotes.rivikohtainen_kate")}>●</span>}
                            </span>
                          ) : <>{fmtPct(l.margin_pct)}{l.margin_overridden ? " ●" : ""}</>}
                        </td>
                      )}
                      <td className="text-right whitespace-nowrap">{fmtCents(l.net_cents)}</td>
                      <td className="text-right whitespace-nowrap">{fmtPct(l.vat_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="ml-auto w-72 text-sm space-y-0.5" data-testid="quotation-totals">
                <div className="flex justify-between"><span>{t("common.yhteensa_ilman_alv")}</span><b>{fmtCents(d.totals.net_cents)}</b></div>
                <div className="flex justify-between"><span>{t("common.alv")}</span><span>{fmtCents(d.totals.vat_cents)}</span></div>
                <div className="flex justify-between border-t pt-0.5"><span>{t("common.yhteensa_sis_alv")}</span><b data-testid="quotation-gross">{fmtCents(d.totals.gross_cents)}</b></div>
                {internal && d.totals.cost_cents != null && <div className="flex justify-between text-slate-600"><span>{t("mat.internal_cost")}</span><span>{fmtCents(d.totals.cost_cents)}</span></div>}
                {internal && d.totals.margin_cents != null && <div className="flex justify-between text-slate-600"><span>{t("common.kate")}</span><span>{fmtCents(d.totals.margin_cents)}</span></div>}
                {!chk.consistent && <p className="text-xs text-red-700">{t("quotes.lines_sum_mismatch", { sum: fmtCents(chk.linesNet) })}</p>}
              </div>
              {editable && (
                <div className="flex items-center gap-3 text-sm border rounded p-2 bg-slate-50">
                  <span className="text-xs text-slate-500">{t("quotes.luonnos_muokkaa_yleista_katetta_alv")}</span>
                  <label className="text-xs">{t("quotes.kate")} <input aria-label={t("quotes.yleinen_kate")} defaultValue={d.general_margin_pct == null ? "" : String(Number(d.general_margin_pct))} key={`gm-${d.general_margin_pct}`} className="w-14 border rounded px-1 text-right"
                    onBlur={(e) => { const v = e.target.value.trim().replace(",", "."); if (v !== "" && Number.isFinite(Number(v)) && Number(v) !== Number(d.general_margin_pct)) void patchGeneral(sel, { margin_pct: v }); }} /></label>
                  <label className="text-xs">{t("quotes.alv")} <input aria-label={t("common.alv")} defaultValue={String(Number(d.vat_pct))} key={`vat-${d.vat_pct}`} className="w-14 border rounded px-1 text-right"
                    onBlur={(e) => { const v = e.target.value.trim().replace(",", "."); if (v !== "" && Number.isFinite(Number(v)) && Number(v) !== Number(d.vat_pct)) void patchGeneral(sel, { vat_pct: v }); }} /></label>
                </div>
              )}
              {d.disclaimers && d.disclaimers.length > 0 && <ul className="text-xs text-slate-500 list-disc pl-4">{d.disclaimers.map((x, i) => <li key={i}>{x}</li>)}</ul>}
              {d.production_blocked && <p className="text-xs text-orange-800">{t("quotes.tuotanto_estetty_puuttuvia_valmistajatietoja_tarjous")}</p>}
              <div className="flex flex-wrap gap-2" data-testid="quotation-actions">
                {acts.map((a) => (
                  <button key={a} data-testid={`quotation-${a}`} disabled={busy || needsRevision(sel.status)}
                    className={`rounded px-3 py-1 text-sm disabled:opacity-40 ${a === "reject" ? "border border-red-400 text-red-700" : "bg-emerald-700 text-white"}`}
                    onClick={() => onAction(sel, a)}>{ACTION_FI[a]}</button>
                ))}
                <button data-testid="quotation-pdf-customer" disabled={busy} className="border rounded px-3 py-1 text-sm" onClick={() => void pdf(sel, "customer")}>{t("quotes.pdf_asiakas")}</button>
                {internal && sel.status === "accepted" && (role === "owner" || role === "designer") && !mock && (
                  <button data-testid="order-create" className="rounded px-3 py-1 text-sm bg-emerald-700 text-white" onClick={() => setOrderFor(sel)}>{t("quotes.luo_tilaus")}</button>
                )}
                {role !== "viewer" && <button data-testid="quotation-pdf-internal" disabled={busy} className="border rounded px-3 py-1 text-sm" onClick={() => void pdf(sel, "internal")}>{t("quotes.pdf_sisainen")}</button>}
              </div>
            </div>
          );
        })()}
      </div>
    </div>
  );
}

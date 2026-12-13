"use client";
import { useEffect, useState } from "react";
import { listResellers, patchReseller, resellerSummary, salesReport } from "@/lib/sales";
import { fmtDateTime } from "@/lib/salesLogic";
import { fmtCents } from "@/lib/quotations";
import type { OrgInfo, ResellerAgreement, ResellerSummary, SalesReport } from "@/types";
import { ErrorLine, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";

const iso = (d: Date) => d.toISOString().slice(0, 10);
const monthStart = () => { const d = new Date(); return iso(new Date(d.getFullYear(), d.getMonth(), 1)); };

function Row({ a, owner, onSaved }: { a: ResellerAgreement; owner: boolean; onSaved: () => void }) {
  const [pct, setPct] = useState(String(Number(a.commission_pct)));
  const [err, setErr] = useState<string | null>(null);
  const save = (b: { commission_pct?: number; active?: boolean }) => patchReseller(a.id, b).then(() => { setErr(null); onSaved(); }).catch((e) => setErr(errMsg(e)));
  return (
    <tr className="border-b align-top" data-testid="reseller-row" data-active={a.active}>
      <td className="pr-2">{a.reseller.name}</td>
      <td className="pr-2">{owner ? <span className="inline-flex gap-1"><input aria-label={`Provisio ${a.reseller.name}`} data-testid="reseller-pct" className="w-16 border rounded px-1 text-right" value={pct} onChange={(e) => setPct(e.target.value)} />%
        <button className={btn} data-testid="reseller-save" onClick={() => { const n = Number(pct.replace(",", ".")); if (!Number.isFinite(n) || n < 0 || n > 100) return setErr("Provisioprosentin on oltava 0–100."); void save({ commission_pct: n }); }}>Tallenna</button></span> : `${Number(a.commission_pct)} %`}</td>
      <td className="pr-2">{a.active ? "Aktiivinen" : "Epäaktiivinen (0 %)"}</td>
      <td className="pr-2 text-xs">{fmtDateTime(a.created_at)}</td>
      <td>{owner && <button className={btn} data-testid="reseller-toggle" onClick={() => void save({ active: !a.active })}>{a.active ? "Passivoi" : "Aktivoi"}</button>}<ErrorLine msg={err} /></td>
    </tr>
  );
}

/** Valmistajan jälleenmyyjänäkymä: sopimukset ja myyntiraportti aikaväliltä. */
export default function Resellers({ org }: { org: OrgInfo }) {
  const owner = org.role === "owner";
  const p = usePaged<ResellerAgreement>((o) => listResellers(o), []);
  const [from, setFrom] = useState(monthStart());
  const [to, setTo] = useState(iso(new Date()));
  const [rep, setRep] = useState<SalesReport | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = () => {
    if (from && to && from > to) return setErr("Alkupäivä on loppupäivän jälkeen.");
    setErr(null);
    salesReport(from || undefined, to || undefined).then(setRep).catch((e) => setErr(errMsg(e)));
  };
  useEffect(() => { salesReport(monthStart(), iso(new Date())).then(setRep).catch((e) => setErr(errMsg(e))); }, []);
  return (
    <div className="p-4 space-y-5" data-testid="resellers-view">
      <section className="space-y-2">
        <h2 className="font-semibold text-lg">Jälleenmyyjät</h2>
        <p className="text-xs text-slate-600">Provisio = sopimusprosentti × tilauksen veroton hinta (pyöristys ylöspäin puolikkaasta). Prosentin muutos koskee vain uusia tilauksia. Uuden jälleenmyyjän kutsut: Asiakkaat ja kutsut.</p>
        <ErrorLine msg={p.error} />
        <table className="w-full text-sm border-collapse"><thead><tr className="text-left text-xs text-slate-500 border-b"><th>Jälleenmyyjä</th><th>Provisio</th><th>Tila</th><th>Sopimus luotu</th><th /></tr></thead>
          <tbody>{p.items.map((a) => <Row key={a.id} a={a} owner={owner} onSaved={() => void p.reload()} />)}
            {!p.items.length && !p.loading && <tr><td colSpan={5} className="text-slate-500 py-2">Ei jälleenmyyjäsopimuksia.</td></tr>}</tbody></table>
        <Pager p={p} />
      </section>
      <section className="space-y-2" data-testid="sales-report">
        <h3 className="font-semibold">Myyntiraportti</h3>
        <div className="flex gap-2 items-end flex-wrap">
          <label className="text-xs">Alkaen<input aria-label="Raportti alkaen" type="date" className={inp} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="text-xs">Päättyen<input aria-label="Raportti päättyen" type="date" className={inp} value={to} onChange={(e) => setTo(e.target.value)} /></label>
          <button className={btnPrimary} data-testid="report-run" onClick={run}>Hae raportti</button>
        </div>
        <ErrorLine msg={err} />
        {rep && (
          <table className="w-full text-sm border-collapse" data-testid="report-table">
            <thead><tr className="text-left text-xs text-slate-500 border-b"><th>Myyjä</th><th className="text-right">Tilauksia</th><th className="text-right">Veroton myynti</th><th className="text-right">Provisio</th></tr></thead>
            <tbody>
              {rep.resellers.map((r) => <tr key={r.reseller_org_id} className="border-b"><td>{r.reseller} ({Number(r.commission_pct)} %{r.active ? "" : ", epäaktiivinen"})</td><td className="text-right">{r.orders}</td><td className="text-right">{fmtCents(r.net_cents)}</td><td className="text-right">{fmtCents(r.commission_cents)}</td></tr>)}
              <tr className="border-b"><td>Suoramyynti</td><td className="text-right">{rep.direct.orders}</td><td className="text-right">{fmtCents(rep.direct.net_cents)}</td><td className="text-right">–</td></tr>
              <tr className="font-medium"><td>Yhteensä</td><td className="text-right">{rep.totals.orders ?? "–"}</td><td className="text-right">{fmtCents(rep.totals.net_cents)}</td><td className="text-right">{fmtCents(rep.totals.commission_cents)}</td></tr>
            </tbody>
          </table>)}
        <p className="text-xs text-slate-500">Vahvistetut tilaukset (vahvistettu … valmis) vahvistuspäivän mukaan.</p>
      </section>
    </div>
  );
}

/** Jälleenmyyjän oma provisio-yhteenveto. */
export function ResellerSummaryView() {
  const [from, setFrom] = useState(monthStart());
  const [to, setTo] = useState(iso(new Date()));
  const [s, setS] = useState<ResellerSummary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = () => { setErr(null); resellerSummary(from || undefined, to || undefined).then(setS).catch((e) => setErr(errMsg(e))); };
  useEffect(() => { resellerSummary(monthStart(), iso(new Date())).then(setS).catch((e) => setErr(errMsg(e))); }, []);
  return (
    <div className="p-4 space-y-3 max-w-xl" data-testid="reseller-summary">
      <h2 className="font-semibold text-lg">Provisio-yhteenveto</h2>
      <div className="flex gap-2 items-end">
        <label className="text-xs">Alkaen<input aria-label="Yhteenveto alkaen" type="date" className={inp} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="text-xs">Päättyen<input aria-label="Yhteenveto päättyen" type="date" className={inp} value={to} onChange={(e) => setTo(e.target.value)} /></label>
        <button className={btnPrimary} onClick={run} data-testid="summary-run">Hae</button>
      </div>
      <ErrorLine msg={err} />
      {s && <dl className="grid grid-cols-2 text-sm gap-y-1 border rounded p-3" data-testid="summary-box">
        <dt>Vahvistettuja tilauksia</dt><dd className="text-right" data-testid="summary-orders">{s.orders}</dd>
        <dt>Veroton myynti</dt><dd className="text-right">{fmtCents(s.net_cents)}</dd>
        <dt>Provisio</dt><dd className="text-right font-semibold" data-testid="summary-commission">{fmtCents(s.commission_cents)}</dd></dl>}
      <p className="text-xs text-slate-500">Provisio lasketaan vahvistetuista tilauksista; prosentti jäädytetään tilaukselle luontihetkellä.</p>
    </div>
  );
}

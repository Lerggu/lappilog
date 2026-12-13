"use client";
import { useEffect, useState } from "react";
import { listResellers, patchReseller, resellerSummary, salesReport } from "@/lib/sales";
import { fmtDateTime } from "@/lib/salesLogic";
import { fmtCents } from "@/lib/quotations";
import type { OrgInfo, ResellerAgreement, ResellerSummary, SalesReport } from "@/types";
import { ErrorLine, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "./common";
import { t } from "@/i18n";

const iso = (d: Date) => d.toISOString().slice(0, 10);
const monthStart = () => { const d = new Date(); return iso(new Date(d.getFullYear(), d.getMonth(), 1)); };

function Row({ a, owner, onSaved }: { a: ResellerAgreement; owner: boolean; onSaved: () => void }) {
  const [pct, setPct] = useState(String(Number(a.commission_pct)));
  const [err, setErr] = useState<string | null>(null);
  const save = (b: { commission_pct?: number; active?: boolean }) => patchReseller(a.id, b).then(() => { setErr(null); onSaved(); }).catch((e) => setErr(errMsg(e)));
  return (
    <tr className="border-b align-top" data-testid="reseller-row" data-active={a.active}>
      <td className="pr-2">{a.reseller.name}</td>
      <td className="pr-2">{owner ? <span className="inline-flex gap-1"><input aria-label={t("resell.aria_commission", { name: a.reseller.name })} data-testid="reseller-pct" className="w-16 border rounded px-1 text-right" value={pct} onChange={(e) => setPct(e.target.value)} />%
        <button className={btn} data-testid="reseller-save" onClick={() => { const n = Number(pct.replace(",", ".")); if (!Number.isFinite(n) || n < 0 || n > 100) return setErr(t("resell.pct_range")); void save({ commission_pct: n }); }}>{t("common.save")}</button></span> : `${Number(a.commission_pct)} %`}</td>
      <td className="pr-2">{a.active ? t("resell.aktiivinen") : t("resell.epaaktiivinen_0")}</td>
      <td className="pr-2 text-xs">{fmtDateTime(a.created_at)}</td>
      <td>{owner && <button className={btn} data-testid="reseller-toggle" onClick={() => void save({ active: !a.active })}>{a.active ? t("resell.passivoi") : t("resell.aktivoi")}</button>}<ErrorLine msg={err} /></td>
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
    if (from && to && from > to) return setErr(t("resell.alkupaiva_on_loppupaivan_jalkeen"));
    setErr(null);
    salesReport(from || undefined, to || undefined).then(setRep).catch((e) => setErr(errMsg(e)));
  };
  useEffect(() => { salesReport(monthStart(), iso(new Date())).then(setRep).catch((e) => setErr(errMsg(e))); }, []);
  return (
    <div className="p-4 space-y-5" data-testid="resellers-view">
      <section className="space-y-2">
        <h2 className="font-semibold text-lg">{t("nav.staff.resellers")}</h2>
        <p className="text-xs text-slate-600">{t("resell.provisio_sopimusprosentti_tilauksen_veroton_hinta")}</p>
        <ErrorLine msg={p.error} />
        <table className="w-full text-sm border-collapse"><thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("kind.reseller")}</th><th>{t("common.provisio")}</th><th>{t("common.tila")}</th><th>{t("resell.sopimus_luotu")}</th><th /></tr></thead>
          <tbody>{p.items.map((a) => <Row key={a.id} a={a} owner={owner} onSaved={() => void p.reload()} />)}
            {!p.items.length && !p.loading && <tr><td colSpan={5} className="text-slate-500 py-2">{t("resell.ei_jalleenmyyjasopimuksia")}</td></tr>}</tbody></table>
        <Pager p={p} />
      </section>
      <section className="space-y-2" data-testid="sales-report">
        <h3 className="font-semibold">{t("resell.myyntiraportti")}</h3>
        <div className="flex gap-2 items-end flex-wrap">
          <label className="text-xs">{t("resell.alkaen")}<input aria-label={t("resell.raportti_alkaen")} type="date" className={inp} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="text-xs">{t("resell.paattyen")}<input aria-label={t("resell.raportti_paattyen")} type="date" className={inp} value={to} onChange={(e) => setTo(e.target.value)} /></label>
          <button className={btnPrimary} data-testid="report-run" onClick={run}>{t("resell.hae_raportti")}</button>
        </div>
        <ErrorLine msg={err} />
        {rep && (
          <table className="w-full text-sm border-collapse" data-testid="report-table">
            <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("resell.myyja")}</th><th className="text-right">{t("resell.tilauksia")}</th><th className="text-right">{t("resell.veroton_myynti")}</th><th className="text-right">{t("common.provisio")}</th></tr></thead>
            <tbody>
              {rep.resellers.map((r) => <tr key={r.reseller_org_id} className="border-b"><td>{r.reseller} ({Number(r.commission_pct)} %{r.active ? "" : t("resell.epaaktiivinen")})</td><td className="text-right">{r.orders}</td><td className="text-right">{fmtCents(r.net_cents)}</td><td className="text-right">{fmtCents(r.commission_cents)}</td></tr>)}
              <tr className="border-b"><td>{t("resell.suoramyynti")}</td><td className="text-right">{rep.direct.orders}</td><td className="text-right">{fmtCents(rep.direct.net_cents)}</td><td className="text-right">–</td></tr>
              <tr className="font-medium"><td>{t("common.yhteensa")}</td><td className="text-right">{rep.totals.orders ?? "–"}</td><td className="text-right">{fmtCents(rep.totals.net_cents)}</td><td className="text-right">{fmtCents(rep.totals.commission_cents)}</td></tr>
            </tbody>
          </table>)}
        <p className="text-xs text-slate-500">{t("resell.vahvistetut_tilaukset_vahvistettu_valmis_vahvistuspaivan")}</p>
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
      <h2 className="font-semibold text-lg">{t("resell.provisio_yhteenveto")}</h2>
      <div className="flex gap-2 items-end">
        <label className="text-xs">{t("resell.alkaen")}<input aria-label={t("resell.yhteenveto_alkaen")} type="date" className={inp} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="text-xs">{t("resell.paattyen")}<input aria-label={t("resell.yhteenveto_paattyen")} type="date" className={inp} value={to} onChange={(e) => setTo(e.target.value)} /></label>
        <button className={btnPrimary} onClick={run} data-testid="summary-run">{t("resell.hae")}</button>
      </div>
      <ErrorLine msg={err} />
      {s && <dl className="grid grid-cols-2 text-sm gap-y-1 border rounded p-3" data-testid="summary-box">
        <dt>{t("resell.vahvistettuja_tilauksia")}</dt><dd className="text-right" data-testid="summary-orders">{s.orders}</dd>
        <dt>{t("resell.veroton_myynti")}</dt><dd className="text-right">{fmtCents(s.net_cents)}</dd>
        <dt>{t("common.provisio")}</dt><dd className="text-right font-semibold" data-testid="summary-commission">{fmtCents(s.commission_cents)}</dd></dl>}
      <p className="text-xs text-slate-500">{t("resell.provisio_lasketaan_vahvistetuista_tilauksista_prosentti")}</p>
    </div>
  );
}

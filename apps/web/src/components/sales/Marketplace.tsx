"use client";
import { useEffect, useState } from "react";
import { LOCALES, LOCALE_NAME, languageName, regionName, t, type Locale } from "@/i18n";
import { absoluteUrl, listMarketplace, manufacturerRef } from "@/lib/phase5";
import { createQuoteRequest, listPortalProjects } from "@/lib/sales";
import { filterManufacturers, COUNTRY_OPTIONS } from "@/lib/marketplace";
import type { OrgInfo, PortalProject } from "@/types";
import type { MarketplaceManufacturer } from "@/types/phase5";
import { ErrorLine, Modal, Notice, btn, btnPrimary, errMsg, inp } from "./common";

function RequestDialog({ m, onClose, onSent }: { m: MarketplaceManufacturer; onClose: () => void; onSent: () => void }) {
  const [projects, setProjects] = useState<PortalProject[] | null>(null);
  const [pid, setPid] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { listPortalProjects(0).then((r) => { setProjects(r.items); if (r.items[0]) setPid(r.items[0].id); }).catch((e) => setErr(errMsg(e))); }, []);
  return (
    <Modal title={t("market.request_to", { name: m.name })} onClose={onClose} testId="market-request">
      {projects && !projects.length && <p className="text-sm text-slate-600">{t("market.no_projects")}</p>}
      {projects && projects.length > 0 && (
        <label className="block text-xs">{t("market.project")}
          <select aria-label={t("market.project")} className={inp} value={pid} onChange={(e) => setPid(e.target.value)}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
      )}
      <label className="block text-xs">{t("market.message")}
        <textarea aria-label={t("market.message")} className={inp} rows={3} value={msg} onChange={(e) => setMsg(e.target.value)} /></label>
      <ErrorLine msg={err} />
      <button data-testid="market-send" disabled={busy || !pid} className={btnPrimary}
        onClick={() => { setBusy(true); setErr(null); createQuoteRequest({ project_id: pid, manufacturer_org_id: manufacturerRef(m)?.id, message: msg.trim() || undefined }).then(onSent).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false)); }}>
        {t("market.send")}</button>
    </Modal>
  );
}

/** Valmistajahakemisto: suodatus maan ja kielen mukaan; valinta vie tarjouspyyntöön. */
export default function Marketplace({ org, onOpenRequests }: { org: OrgInfo; onOpenRequests: () => void }) {
  const [country, setCountryF] = useState("");
  const [language, setLanguage] = useState<"" | Locale>("");
  const [items, setItems] = useState<MarketplaceManufacturer[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [pick, setPick] = useState<MarketplaceManufacturer | null>(null);
  const [sent, setSent] = useState(false);
  const canRequest = org.kind === "customer" || org.kind === "reseller";
  useEffect(() => {
    let alive = true;
    listMarketplace({ country: country || undefined, language: language || undefined })
      .then((r) => { if (alive) { setItems(r.items); setErr(null); } })
      .catch((e) => { if (alive) { setErr(errMsg(e)); setItems([]); } });
    return () => { alive = false; };
  }, [country, language]);
  // Suodatus myös asiakaspuolella (varmuus, jos palvelin ei rajaa): sama puhdas funktio kuin testeissä.
  const shown = items ? filterManufacturers(items, { country, language }) : null;
  return (
    <div className="p-4 space-y-3 max-w-4xl" data-testid="marketplace">
      <h1 className="text-lg font-semibold">{t("market.title")}</h1>
      <p className="text-xs text-slate-600">{t("market.intro")}</p>
      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-xs">{t("market.ships_to")}
          <select data-testid="market-country" className={`${inp} block`} value={country} onChange={(e) => setCountryF(e.target.value)}>
            <option value="">{t("market.all")}</option>
            {COUNTRY_OPTIONS.map((c) => <option key={c} value={c}>{regionName(c)}</option>)}
          </select></label>
        <label className="text-xs">{t("market.language")}
          <select data-testid="market-language" className={`${inp} block`} value={language} onChange={(e) => setLanguage(e.target.value as "" | Locale)}>
            <option value="">{t("market.all")}</option>
            {LOCALES.map((l) => <option key={l} value={l}>{LOCALE_NAME[l]}</option>)}
          </select></label>
        <button className={btn} onClick={() => { setCountryF(""); setLanguage(""); }}>{t("market.clear")}</button>
      </div>
      <ErrorLine msg={err} />
      {sent && <Notice testId="market-sent">{t("market.sent")} <button className="underline" onClick={onOpenRequests}>{t("market.open_requests")}</button></Notice>}
      {!shown && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
      {shown && !shown.length && !err && <p className="text-sm text-slate-500" data-testid="market-empty">{t("market.none")}</p>}
      <ul className="grid sm:grid-cols-2 gap-2" data-testid="market-list">
        {shown?.map((m) => {
          const logo = absoluteUrl(m.logo_url);
          return (
            <li key={m.id ?? m.slug ?? m.name} className="border rounded bg-white p-3 space-y-1" data-testid="market-item" data-manufacturer={m.slug ?? m.id ?? ""}>
              <div className="flex items-center gap-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {logo && <img src={logo} alt="" className="h-8 w-auto" />}
                <b>{m.name}</b>
              </div>
              <div className="text-xs text-slate-600">
                {m.country ? regionName(m.country) : t("market.country_unknown")}
                {m.ships_to_countries.length > 0 && ` · ${t("market.ships_to")}: ${m.ships_to_countries.map((c) => regionName(c)).join(", ")}`}
                {m.languages.length > 0 && ` · ${m.languages.map((l) => languageName(l)).join(", ")}`}
              </div>
              {m.description && <p className="text-xs">{m.description}</p>}
              {m.website && <a className="text-xs underline" href={m.website} target="_blank" rel="noopener noreferrer">{m.website}</a>}
              {canRequest && manufacturerRef(m) && (m.accepts_quote_requests
                ? <button data-testid="market-choose" className={btnPrimary} onClick={() => { setSent(false); setPick(m); }}>{t("market.choose")}</button>
                : <span className="text-xs text-slate-500">{t("market.not_accepting")}</span>)}
            </li>
          );
        })}
      </ul>
      {pick && <RequestDialog m={pick} onClose={() => setPick(null)} onSent={() => { setPick(null); setSent(true); }} />}
    </div>
  );
}

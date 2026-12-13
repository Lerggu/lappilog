"use client";
import { useState } from "react";
import { t } from "@/i18n";
import { fmtEur, fmtExact, groupView, priceView, trOr, type CfgDisclaimer, type CfgPrice } from "@/lib/configurator";

export function disclaimerText(d: CfgDisclaimer): string { return trOr(`cfg.disc.${d.code}`, d.text); }

/** Erittely ryhmittäin (käytetään hintapalkissa ja tulosteessa). Hintaton ryhmä → "tarjouksella", ei 0 €; ryhmä "none" piilotetaan. */
export function Breakdown({ price, showPrices, fallbackDisclaimers }: { price: CfgPrice | null; showPrices: boolean; fallbackDisclaimers: CfgDisclaimer[] }) {
  const pv = priceView(price, showPrices);
  const disc = price?.disclaimers?.length ? price.disclaimers : fallbackDisclaimers;
  const cur = price?.currency ?? "EUR";
  return (
    <div className="space-y-2 text-sm" data-testid="breakdown">
      {pv.kind === "ok" && price && (
        <table className="w-full text-left">
          <thead><tr className="text-xs text-slate-500"><th className="font-normal">{t("cfg.breakdown")}</th><th className="text-right font-normal">{t("cfg.col_net")}</th><th className="text-right font-normal">{t("cfg.col_gross")}</th></tr></thead>
          <tbody>
            {(price.groups ?? []).map((g) => {
              const v = groupView(g);
              if (v.kind === "none") return null;
              return (
                <tr key={g.id} data-testid={`group-${g.id}`} className="border-t border-slate-200">
                  <td className="py-1">{trOr(`cfg.group.${g.id}`, g.label)}{v.kind === "amount" && v.partial && <span className="text-slate-500"> *</span>}</td>
                  {v.kind === "quote" ? <td className="py-1 text-right text-slate-600" colSpan={2}>{t("cfg.quote")}</td> : <>
                    <td className="py-1 text-right tabular-nums">{fmtExact(v.net, cur)}</td><td className="py-1 text-right tabular-nums">{fmtExact(v.gross, cur)}</td></>}
                </tr>
              );
            })}
            <tr className="border-t-2 border-slate-400 font-semibold" data-testid="breakdown-total">
              <td className="py-1">{t("cfg.price_total")}</td><td className="py-1 text-right tabular-nums">{fmtExact(pv.net, cur)}</td><td className="py-1 text-right tabular-nums">{fmtExact(pv.gross, cur)}</td>
            </tr>
            <tr className="text-xs text-slate-600"><td>{t("cfg.price_vat", { pct: pv.vatPct.replace(/\.?0+$/, "").replace(".", ",") })}</td><td /><td className="text-right tabular-nums">{fmtExact(pv.vat, cur)}</td></tr>
          </tbody>
        </table>
      )}
      {pv.kind === "ok" && (price?.quote_only_items?.length ?? 0) > 0 && (
        <p className="text-xs text-slate-700" data-testid="quote-only">{t("cfg.not_included", { items: (price?.quote_only_items ?? []).map((i) => i.label).join("; ") })}</p>
      )}
      {pv.kind === "hidden" && <p className="text-slate-700">{t("cfg.prices_hidden_note")}</p>}
      {pv.kind === "quote" && <p className="text-slate-700">{t("cfg.quote_price")}</p>}
      <ul className="list-disc pl-4 text-xs text-slate-600 space-y-0.5" data-testid="disclaimers">{disc.map((d) => <li key={d.code}>{disclaimerText(d)}</li>)}</ul>
    </div>
  );
}

/** Aina näkyvä hintapalkki: alv 0 %, ALV, yhteensä (sis. alv), avattava erittely, esimerkkihinta-merkki, vastuuvapaus. */
export default function PriceBar({ price, showPrices, busy, disclaimers }: { price: CfgPrice | null; showPrices: boolean; busy: boolean; disclaimers: CfgDisclaimer[] }) {
  const [open, setOpen] = useState(false);
  const pv = priceView(price, showPrices);
  const pct = pv.kind === "ok" ? pv.vatPct.replace(/\.?0+$/, "").replace(".", ",") : "";
  return (
    <div className="relative border-t-2 border-slate-300 bg-white shadow-[0_-4px_12px_rgba(0,0,0,0.08)]" data-testid="price-bar" role="region" aria-label={t("cfg.price_total")}>
      {open && (
        <div id="cfg-breakdown" className="absolute bottom-full left-0 right-0 max-h-[60dvh] overflow-y-auto border-t border-slate-300 bg-white p-3 shadow-[0_-8px_16px_rgba(0,0,0,0.12)] lg:left-auto lg:w-[34rem]" data-testid="breakdown-panel">
          <Breakdown price={price} showPrices={showPrices} fallbackDisclaimers={disclaimers} />
        </div>
      )}
      <div className="mx-auto flex max-w-screen-2xl items-center gap-3 px-3 py-2">
        <div className="min-w-0 flex-1">
          {pv.kind === "ok" ? (
            <>
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="text-xl font-bold tabular-nums sm:text-2xl" data-testid="price-gross" data-cents={pv.gross} aria-live="polite">{fmtEur(pv.gross, pv.currency)}</span>
                <span className="text-xs text-slate-600">{t("cfg.price_total")}</span>
                {pv.example && <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-900" data-testid="price-example">{t("cfg.example_price")}</span>}
                {busy && <span className="text-[11px] text-slate-500" role="status">{t("cfg.updating")}</span>}
              </div>
              <div className="text-[11px] text-slate-600 tabular-nums" data-testid="price-vat-line">
                <span data-testid="price-net">{t("cfg.price_net")}: {fmtEur(pv.net, pv.currency)}</span> · <span data-testid="price-vat">{t("cfg.price_vat", { pct })}: {fmtEur(pv.vat, pv.currency)}</span>
                {pv.provisionalVat && <> · {t("cfg.vat_provisional")}</>}{pv.partial && <> · {t("cfg.partial_note")}</>}
              </div>
            </>
          ) : (
            <div className="text-lg font-bold" data-testid="price-quote">{t("cfg.quote_price")}</div>
          )}
          <p className="hidden text-[11px] text-slate-500 sm:block" data-testid="price-disclaimer">{t("cfg.disclaimer_short")}</p>
        </div>
        <button type="button" data-testid="breakdown-toggle" aria-expanded={open} aria-controls="cfg-breakdown" onClick={() => setOpen((o) => !o)}
          className="shrink-0 rounded-full border border-slate-400 px-3 py-1.5 text-sm font-medium hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]">
          {open ? t("cfg.breakdown_hide") : t("cfg.breakdown")} {open ? "▾" : "▴"}
        </button>
      </div>
    </div>
  );
}

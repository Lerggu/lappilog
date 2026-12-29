"use client";
import { useState, type ReactNode } from "react";
import { fmtDateIso, fmtNumber, getLocale, intlTag, t } from "@/i18n";
import { cornerLabel } from "@/lib/corners";
import {
  EMPTY_QUOTE_FORM, effectiveStructure, fmtEur, monthChoices, numParam, outerAreaM2, priceView, quoteBody, trOr, validateQuote, visibleIssues,
  type CfgConfig, type CfgOptions, type CfgPrice, type CfgIssue, type CfgQuoteBody, type CfgStructural, type CfgTemplate, type QuoteErrorKey, type QuoteForm,
} from "@/lib/configurator";
import { Breakdown } from "./PriceBar";

interface Base { options: CfgOptions; config: CfgConfig; tpl: CfgTemplate | undefined; price: CfgPrice | null; showPrices: boolean; structural?: CfgStructural | null }

export function summaryRows(b: Base): { id: string; label: string; value: string; step: string }[] {
  const { options: o, config: c, tpl } = b;
  const w = numParam(c, "width_mm", 0), d = numParam(c, "depth_mm", 0);
  const prof = o.profiles.find((p) => p.id === c.params.profile_id);
  const roofType = String(c.params.roof_type ?? "");
  const mat = o.roof.materials.find((m) => m.id === c.roof.material_ref);
  const col = mat?.colors.find((x) => x.code === c.roof.color_code);
  const structId = effectiveStructure(c, tpl);
  const struct = o.roof.structures?.find((x) => x.id === structId);
  const win = o.windows.find((p) => p.id === c.windows.product_ref);
  const door = o.doors.find((p) => p.id === c.doors.product_ref);
  const fe = o.finishes.exterior.find((f) => f.id === c.finish.exterior_ref);
  const fi = o.finishes.interior.find((f) => f.id === c.finish.interior_ref);
  const terrace = numParam(c, "terrace_depth_mm", 0);
  const heater = c.params.heater_type != null ? String(c.params.heater_type) : null;
  const lvl = o.delivery_levels.find((l) => l.id === c.delivery_level);
  const none = t("cfg.none_option");
  const extras = [terrace > 0 ? t("cfg.sum.terrace", { mm: fmtNumber(terrace) }) : null, heater ? trOr(`cfg.choice.${heater}`, heater) : null].filter(Boolean).join(", ");
  const rows: { id: string; label: string; value: string; step: string }[] = [
    { id: "model", label: t("cfg.sum.model"), value: tpl ? trOr(`cfg.tpl.${tpl.id}`, tpl.name) : c.template_id, step: "template" },
  ];
  if (w > 0 && d > 0) rows.push({ id: "size", label: t("cfg.sum.size"), value: `${t("cfg.outer_dims", { w: fmtNumber(w), d: fmtNumber(d) })} · ${t("cfg.m2", { area: fmtNumber(outerAreaM2(w, d), { maximumFractionDigits: 1 }) })}`, step: "size" });
  if (o.foundation) rows.push({ id: "foundation", label: t("found.title"), value: c.foundation?.system ? t(`found.${c.foundation.system}`) : t("found.none"), step: "foundation" });
  rows.push(
    { id: "log", label: t("cfg.sum.log"), value: prof?.name ?? String(c.params.profile_id ?? none), step: "profile" },
    ...(tpl?.has_log_corners !== false && o.corner_types ? [{ id: "corner", label: t("cfg.sum.corner"), value: cornerLabel(c.corner_type ?? o.corner_types.default), step: "profile" }] : []),
    { id: "roof", label: t("cfg.sum.roof"), value: [trOr(`cfg.choice.${roofType}`, roofType), t("cfg.pitch_note", { deg: fmtNumber(numParam(c, "roof_pitch_deg", 0)) }), mat?.label ?? t("cfg.no_roof_cover"), col ? `${col.name} (${col.code})` : null].filter(Boolean).join(" · "), step: "roof" },
    ...(struct ? [{ id: "structure", label: t("cfg.sum.structure"), value: trOr(`cfg.structure.${struct.id}`, struct.label), step: "roof" }] : []),
    ...(o.site ? [{ id: "sizing", label: t("cfg.sum.sizing"), value: b.structural ? t(b.structural.status === "ok" ? "cfg.sum.sizing_ok" : b.structural.status === "partial" ? "cfg.sum.sizing_partial" : "cfg.sum.sizing_exceeds", { snow: fmtNumber(b.structural.loads.snow_ground_kn_m2) }) : t("cfg.sum.sizing_missing"), step: "site" }] : []),
    { id: "windows", label: t("cfg.sum.windows"), value: win?.label ?? t("cfg.standard_option"), step: "windows_doors" },
    { id: "doors", label: t("cfg.sum.doors"), value: door?.label ?? t("cfg.standard_option"), step: "windows_doors" },
    { id: "finish", label: t("cfg.sum.finish"), value: `${t("cfg.finish_exterior")}: ${fe ? `${fe.color_name} (${fe.color_code})` : none}; ${t("cfg.finish_interior")}: ${fi ? `${fi.color_name} (${fi.color_code})` : none}`, step: "surface_treatment" },
  );
  if (extras) rows.push({ id: "extras", label: t("cfg.sum.extras"), value: extras, step: "extras" });
  rows.push({ id: "delivery", label: t("cfg.sum.delivery"), value: lvl ? trOr(`cfg.level.${lvl.id}`, lvl.label) : c.delivery_level, step: "delivery" });
  return rows;
}

function PriceLine({ price, showPrices }: { price: CfgPrice | null; showPrices: boolean }) {
  const pv = priceView(price, showPrices);
  return (
    <span data-testid="summary-price">
      {pv.kind === "ok" ? <>{fmtEur(pv.gross, pv.currency)} ({t("cfg.price_total")}){pv.example ? ` · ${t("cfg.example_price")}` : ""}</> : pv.kind === "quote" ? t("cfg.quote_price") : t("cfg.prices_hidden_note")}
    </span>
  );
}

/** 01 Luonnoksesi: valintojen yhteenveto + hinta. */
export function DesignSummary({ b, onEdit, issues }: { b: Base; onEdit?: (step: string) => void; issues: CfgIssue[] }) {
  const rows = summaryRows(b);
  const warn = visibleIssues(issues);
  return (
    <div className="space-y-2" data-testid="design-summary">
      <dl className="divide-y divide-slate-200 text-sm">
        {rows.map((r) => (
          <div key={r.id} className="flex items-start justify-between gap-2 py-1.5" data-testid={`sum-${r.id}`}>
            <dt className="w-28 shrink-0 text-slate-600">{r.label}</dt>
            <dd className="min-w-0 flex-1 break-words font-medium">{r.value}</dd>
            {onEdit && <button type="button" className="shrink-0 text-xs underline print:hidden" aria-label={`${t("cfg.sum.edit")}: ${r.label}`} onClick={() => onEdit(r.step)}>{t("cfg.sum.edit")}</button>}
          </div>
        ))}
        <div className="flex items-start justify-between gap-2 py-1.5"><dt className="w-28 shrink-0 text-slate-600">{t("cfg.sum.price")}</dt><dd className="min-w-0 flex-1 font-semibold"><PriceLine price={b.price} showPrices={b.showPrices} /></dd></div>
      </dl>
      {warn.length > 0 && (
        <div className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900" data-testid="cfg-issues">
          <b>{t("cfg.issues")}</b>
          <ul className="list-disc pl-4">{warn.slice(0, 6).map((i, k) => <li key={`${i.code}-${k}`}>{i.message}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

const inp = "w-full rounded border border-slate-400 px-2 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]";
const Numbered = ({ n, title, children, id }: { n: string; title: string; children: ReactNode; id: string }) => (
  <section className="space-y-2 border-t border-slate-200 pt-3" aria-labelledby={id}>
    <h3 id={id} className="flex items-baseline gap-2 text-base font-semibold"><span className="tabular-nums text-slate-400">{n}</span>{title}</h3>
    {children}
  </section>
);

/** Yhteenveto-vaihe: 01 Luonnoksesi, 02 rakennuspaikka ja toimituskuukausi, 03 yhteystiedot, 04 suostumus ja lähetys (Vieskan Elementin tapaan). */
export default function SummaryStep({ b, issues, locked, reference, busy, brandName, onEdit, onShare, onPrint, onSubmit, onContinue }: {
  b: Base; issues: CfgIssue[]; locked: boolean; reference: string | null; busy: boolean; brandName: string;
  onEdit: (step: string) => void; onShare: () => void; onPrint: () => void; onSubmit: (body: CfgQuoteBody) => Promise<boolean>; onContinue: () => void;
}) {
  const [f, setF] = useState<QuoteForm>({ ...EMPTY_QUOTE_FORM });
  const [errs, setErrs] = useState<QuoteErrorKey[]>([]);
  const [sending, setSending] = useState(false);
  const bad = (k: QuoteErrorKey) => errs.includes(k);
  const set = <K extends keyof QuoteForm>(k: K, v: QuoteForm[K]) => setF((x) => ({ ...x, [k]: v }));
  const months = monthChoices(36);
  const monthLabel = (ym: string) => { const [y, m] = ym.split("-").map(Number); return new Intl.DateTimeFormat(intlTag(), { month: "long", year: "numeric" }).format(new Date(y, m - 1, 1)); };
  const submit = async () => {
    const e = validateQuote(f);
    setErrs(e);
    if (e.length) return;
    setSending(true);
    await onSubmit(quoteBody(f, getLocale()));
    setSending(false);
  };
  const cls = (k: QuoteErrorKey) => `${inp} ${bad(k) ? "border-red-600" : ""}`;
  return (
    <div className="space-y-4" data-testid="step-summary">
      <Numbered n="01" title={t("cfg.s01")} id="cfg-s01">
        <DesignSummary b={b} issues={issues} onEdit={onEdit} />
        <div className="flex flex-wrap gap-2 print:hidden">
          <button type="button" data-testid="cfg-share-2" onClick={onShare} className="rounded-full border border-slate-400 px-3 py-1.5 text-sm hover:bg-slate-100">{t("cfg.share")}</button>
          <button type="button" data-testid="cfg-print" onClick={onPrint} className="rounded-full border border-slate-400 px-3 py-1.5 text-sm hover:bg-slate-100">{t("cfg.print")}</button>
        </div>
      </Numbered>
      {locked ? (
        <div className="space-y-2 rounded-lg border border-emerald-400 bg-emerald-50 p-3" role="status" data-testid="cfg-sent">
          {reference ? <><h3 className="font-semibold">{t("cfg.sent_title")}</h3><p className="text-sm">{t("cfg.sent_body")}</p><p className="text-sm">{t("cfg.reference")}: <b data-testid="cfg-reference">{reference}</b></p></> : <p className="text-sm">{t("cfg.locked")}</p>}
          <button type="button" data-testid="cfg-continue" onClick={onContinue} className="rounded-full border border-slate-500 bg-white px-3 py-1.5 text-sm">{t("cfg.continue_edit")}</button>
        </div>
      ) : (
        <form noValidate className="space-y-4" onSubmit={(e) => { e.preventDefault(); void submit(); }} data-testid="cfg-quote-form">
          <Numbered n="02" title={t("cfg.s02")} id="cfg-s02">
            <label className="block text-xs text-slate-700">{t("cfg.site_municipality")}<input data-testid="cfg-municipality" className={cls("municipality")} value={f.municipality} maxLength={120} onChange={(e) => set("municipality", e.target.value)} autoComplete="address-level2" /></label>
            <label className="block text-xs text-slate-700">{t("cfg.desired_month")}
              <select data-testid="cfg-month" className={cls("month")} value={f.month} onChange={(e) => set("month", e.target.value)}>
                <option value="">{t("cfg.any_month")}</option>
                {months.map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
              </select></label>
          </Numbered>
          <Numbered n="03" title={t("cfg.s03")} id="cfg-s03">
            <label className="block text-xs text-slate-700">{t("cfg.name")}<input data-testid="cfg-name" className={cls("name")} value={f.name} onChange={(e) => set("name", e.target.value)} autoComplete="name" aria-invalid={bad("name")} /></label>
            <label className="block text-xs text-slate-700">{t("cfg.email")}<input data-testid="cfg-email" type="email" className={cls("email")} value={f.email} onChange={(e) => set("email", e.target.value)} autoComplete="email" aria-invalid={bad("email")} /></label>
            <label className="block text-xs text-slate-700">{t("cfg.phone")}<input data-testid="cfg-phone" type="tel" className={inp} value={f.phone} onChange={(e) => set("phone", e.target.value)} autoComplete="tel" /></label>
            <label className="block text-xs text-slate-700">{t("cfg.message")}<textarea data-testid="cfg-message" className={cls("message")} rows={3} maxLength={2000} value={f.message} onChange={(e) => set("message", e.target.value)} /></label>
          </Numbered>
          <Numbered n="04" title={t("cfg.s04")} id="cfg-s04">
            <label className={`flex items-start gap-2 text-xs ${bad("consent") ? "text-red-700" : ""}`}>
              <input data-testid="cfg-consent" type="checkbox" className="mt-0.5 h-4 w-4" checked={f.consent} onChange={(e) => set("consent", e.target.checked)} aria-invalid={bad("consent")} />
              <span>{t("cfg.consent")}</span></label>
            <p className="text-[11px] text-slate-500">{t("cfg.privacy")}</p>
            {errs.length > 0 && <p role="alert" data-testid="cfg-form-error" className="text-xs text-red-700">{t("cfg.err_form")}</p>}
            <button type="submit" data-testid="cfg-submit" disabled={busy || sending} className="w-full rounded-full bg-[var(--brand-primary,#047857)] px-4 py-2.5 text-sm font-semibold text-[var(--brand-on-primary,#fff)] disabled:opacity-50">{sending ? t("cfg.submitting") : t("cfg.submit")}</button>
            <p className="text-[11px] text-slate-500">{brandName}</p>
          </Numbered>
        </form>
      )}
    </div>
  );
}

/** Tulostettava yhteenveto (print-CSS: näkyy vain tulostettaessa). */
export function PrintSheet({ b, issues, brandName, hash }: { b: Base; issues: CfgIssue[]; brandName: string; hash: string }) {
  return (
    <div className="hidden print:block p-6 text-black" data-testid="print-sheet">
      <h1 className="text-2xl font-bold">{brandName}</h1>
      <h2 className="text-lg">{t("cfg.print_title")}</h2>
      <p className="text-sm">{t("cfg.sum.date")}: {fmtDateIso(new Date())} · {hash.slice(0, 8)}</p>
      <div className="my-4"><DesignSummary b={b} issues={issues} /></div>
      <Breakdown price={b.price} showPrices={b.showPrices} fallbackDisclaimers={b.options.disclaimers} />
      <p className="mt-4 text-xs">{t("cfg.print_note")}</p>
    </div>
  );
}

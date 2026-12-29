"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { getCountry, t } from "@/i18n";
import { LanguageSwitcher } from "@/i18n/react";
import { deltaStepFor, trOr, visibleIssues } from "@/lib/configurator";
import { BrandLoader, BrandLogo, useBrand } from "../Brand";
import type { FoundationUi } from "../FoundationControls";
import PriceBar from "./PriceBar";
import StepContent, { type StepCtx } from "./Steps";
import SummaryStep, { PrintSheet } from "./Summary";
import { StructuralCard } from "./Structural";
import Viewer from "./Viewer";
import { useConfigurator } from "./useConfigurator";

const SUMMARY = "summary";

/** Kuluttajakonfiguraattori /rakenna ja /rakenna/[slug]: vaiheittainen valinta, 3D-esikatselu ja aina näkyvä hintapalkki (docs/CONFIGURATOR.md). */
export default function ConfiguratorApp() {
  const params = useParams<{ slug?: string }>();
  const pathname = usePathname();
  useSearchParams(); // jaettu linkki luetaan alustuksessa (?c=)
  const slugParam = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const viaDefault = !slugParam && (pathname === "/rakenna" || pathname === "/rakenna/");
  const cfg = useConfigurator(slugParam, viaDefault);
  return cfg.slug ? <BrandLoader slug={cfg.slug}><Inner cfg={cfg} /></BrandLoader> : <Inner cfg={cfg} />;
}

function Inner({ cfg }: { cfg: ReturnType<typeof useConfigurator> }) {
  const brand = useBrand();
  const [stepId, setStepId] = useState("template");
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState<boolean | null>(null);
  const { options, st, config, phase } = cfg;
  const brandName = brand?.name ?? t("app.title");

  useEffect(() => { document.title = `${t("cfg.page_title")} – ${brandName}`; }, [brandName]);

  const tpl = options?.templates.find((x) => x.id === config?.template_id);
  const steps = useMemo(() => {
    if (!options || !tpl) return [];
    const has = (id: string) => id === "site" ? options.site != null && options.site.snow_loads.length > 1 : id === "sauna" ? tpl.has_sauna === true : (id !== "layout" && id !== "extras" || tpl.params.some((p) => p.step_id === id));
    return [...options.steps.filter((s) => has(s.id)).map((s) => ({ id: s.id, label: trOr(`cfg.step.${s.id}`, s.label) })), { id: SUMMARY, label: t("cfg.step.summary") }];
  }, [options, tpl]);
  const active = steps.some((s) => s.id === stepId) ? stepId : steps[0]?.id ?? "template";
  const idx = steps.findIndex((s) => s.id === active);

  const deltaStep = options ? deltaStepFor(active, options.delta_steps) : null;
  const { loadDeltas } = cfg;
  const hash = st?.config_hash;
  useEffect(() => {
    if (deltaStep && cfg.showPrices && hash && cfg.pending === 0 && !st?.locked) loadDeltas(deltaStep);
  }, [deltaStep, cfg.showPrices, hash, cfg.pending, st?.locked, loadDeltas]);

  if (phase.k === "loading") return <main className="grid min-h-dvh place-items-center text-slate-600" data-testid="cfg-loading"><p role="status">{t("cfg.loading")}</p></main>;
  if (phase.k === "fatal" || !options || !st || !config) {
    return <main className="grid min-h-dvh place-items-center p-4"><p role="alert" data-testid="cfg-fatal" className="max-w-md rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{phase.k === "fatal" ? phase.msg : t("cfg.session_error")}</p></main>;
  }

  const locked = st.locked;
  const currency = options.currency;
  const ctx: StepCtx = {
    options, config, tpl, spec: st.spec, structural: st.structural, deltas: deltaStep ? cfg.deltas[deltaStep]?.data ?? null : null, showPrices: cfg.showPrices, currency, draft: cfg.draft,
    setParam: cfg.setParam, patch: cfg.patch, pending: cfg.pending > 0,
  };
  const fg = st.price.groups?.find((g) => g.id === "foundation");
  const foundation: FoundationUi = {
    result: st.model.foundation ?? null, cents: !cfg.showPrices ? null : cfg.pending > 0 ? undefined : fg?.gross_cents ?? null, disabled: locked || cfg.pending > 0,
    onChange: (system, height_mm) => cfg.patch({ foundation: { system, ...(height_mm != null ? { height_mm } : {}) } }),
  };
  const base = { options, config, tpl, price: st.price, showPrices: cfg.showPrices, structural: st.structural };
  const doShare = async () => {
    const url = await cfg.share();
    if (!url) return;
    setShareUrl(url);
    try { await navigator.clipboard.writeText(url); setCopied(true); } catch { setCopied(false); }
  };
  const btn = "rounded-full border border-slate-400 bg-white px-3 py-1 text-xs hover:bg-slate-100 disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]";
  const issues = st.issues;
  return (
    <>
      <div className="flex h-dvh flex-col bg-slate-50 text-slate-900 print:hidden" data-testid="cfg-root" data-slug={cfg.slug ?? ""} data-prices={cfg.showPrices ? "1" : "0"}>
        <header className="brand-nav flex shrink-0 items-center gap-2 px-3 py-1.5">
          <BrandLogo className="h-6" />
          <h1 className="min-w-0 truncate text-sm font-semibold" data-testid="cfg-brand">{brandName}</h1>
          <span className="hidden truncate text-sm opacity-80 sm:inline">{t("cfg.page_title")}</span>
          <div className="ml-auto flex items-center gap-1.5">
            <button type="button" className={`${btn} text-slate-900`} data-testid="cfg-undo" disabled={!st.can_undo || locked} onClick={cfg.undo} title={t("cfg.undo")}><span aria-hidden>↶ </span>{t("cfg.undo")}</button>
            <button type="button" className={`${btn} text-slate-900`} data-testid="cfg-redo" disabled={!st.can_redo || locked} onClick={cfg.redo} title={t("cfg.redo")}><span aria-hidden>↷ </span>{t("cfg.redo")}</button>
            <button type="button" className={`${btn} hidden text-slate-900 sm:inline`} data-testid="cfg-share" onClick={() => void doShare()}>{t("cfg.share")}</button>
            <LanguageSwitcher />
          </div>
        </header>
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <div className="h-[36dvh] shrink-0 max-lg:has-[[data-testid=scene-view]]:h-[62dvh] border-b lg:h-auto lg:flex-1 lg:border-b-0 lg:border-r" data-testid="cfg-viewer-wrap"><Viewer st={st} slug={cfg.slug ?? ""} foundation={foundation} /></div>
          <aside className="flex min-h-0 flex-1 flex-col bg-white lg:w-[27rem] lg:flex-none" aria-label={t("cfg.stepper")}>
            <nav className="shrink-0 overflow-x-auto border-b" aria-label={t("cfg.stepper")}>
              <ol className="flex min-w-max gap-1 px-2 py-1.5">
                {steps.map((s, i) => (
                  <li key={s.id}>
                    <button type="button" data-testid={`step-tab-${s.id}`} aria-current={s.id === active ? "step" : undefined} onClick={() => setStepId(s.id)}
                      className={`whitespace-nowrap rounded-full px-2.5 py-1 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)] ${s.id === active ? "bg-[var(--brand-primary,#047857)] font-semibold text-[var(--brand-on-primary,#fff)]" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>
                      <span className="tabular-nums opacity-70">{String(i + 1).padStart(2, "0")}</span> {s.label}
                    </button>
                  </li>
                ))}
              </ol>
            </nav>
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3" data-testid="cfg-panel">
              {(cfg.error || cfg.notice || (copied != null && shareUrl)) && (
                <div className="space-y-1.5">
                  {cfg.error && <p role="alert" data-testid="cfg-error" className="rounded border border-red-300 bg-red-50 px-2 py-1 text-xs text-red-800">{cfg.error}</p>}
                  {cfg.notice && <p role="status" className="rounded border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-900">{cfg.notice}</p>}
                  {shareUrl && copied != null && (
                    <div role="status" className="rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-xs text-emerald-900" data-testid="cfg-share-note">
                      {copied ? t("cfg.share_done") : t("cfg.share_manual")}
                      <input readOnly aria-label={t("cfg.share")} data-testid="cfg-share-url" className="mt-1 w-full rounded border bg-white px-1 py-0.5 font-mono text-[11px]" value={shareUrl} onFocus={(e) => e.currentTarget.select()} />
                    </div>
                  )}
                </div>
              )}
              {locked && active !== SUMMARY && <p role="status" className="rounded border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-900" data-testid="cfg-locked">{t("cfg.locked")}</p>}
              <h2 className="text-lg font-semibold" data-testid="cfg-step-title"><span className="tabular-nums text-slate-400">{String(idx + 1).padStart(2, "0")}</span> {steps[idx]?.label}</h2>
              <fieldset disabled={locked && active !== SUMMARY} className="min-w-0 space-y-3 border-0 p-0">
                {active === SUMMARY ? (
                  <SummaryStep b={base} issues={issues} locked={locked} reference={cfg.sentRef} busy={cfg.pending > 0} brandName={brandName}
                    onEdit={setStepId} onShare={() => void doShare()} onPrint={() => window.print()} onSubmit={(body) => cfg.submitQuote({ ...body, ...(getCountry() ? { country: getCountry()! } : {}) })} onContinue={() => void cfg.continueEditing()} />
                ) : <StepContent c={ctx} stepId={active} />}
              </fieldset>
              {active !== "site" && <StructuralCard s={st.structural} tpl={tpl} compact pending={cfg.pending > 0} onApply={locked ? undefined : cfg.patch} />}
              {active !== SUMMARY && visibleIssues(issues).length > 0 && (
                <details className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900" data-testid="cfg-issues-step">
                  <summary className="cursor-pointer font-medium">{t("cfg.issues")} ({visibleIssues(issues).length})</summary>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5">{visibleIssues(issues).slice(0, 6).map((i, k) => <li key={`${i.code}-${k}`}>{i.message}</li>)}</ul>
                </details>
              )}
              <div className="flex justify-between gap-2 pt-2">
                <button type="button" className={btn} data-testid="step-prev" disabled={idx <= 0} onClick={() => setStepId(steps[idx - 1].id)}>{t("cfg.prev")}</button>
                {idx < steps.length - 1 && <button type="button" className="rounded-full border border-slate-900 bg-slate-900 px-3 py-1 text-xs text-white hover:bg-slate-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]" data-testid="step-next" onClick={() => setStepId(steps[idx + 1].id)}>{idx === steps.length - 2 ? t("cfg.to_summary") : t("cfg.next")}</button>}
              </div>
            </div>
          </aside>
        </div>
        <PriceBar price={st.price} showPrices={cfg.showPrices} busy={cfg.pending > 0} disclaimers={options.disclaimers} />
      </div>
      <PrintSheet b={base} issues={issues} brandName={brandName} hash={st.config_hash} />
    </>
  );
}

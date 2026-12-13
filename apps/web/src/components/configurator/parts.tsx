"use client";
import type { ReactNode } from "react";
import { fmtNumber, t } from "@/i18n";
import { fmtEur, snapParam, stepParam, type CfgParamDef, type DeltaView } from "@/lib/configurator";

/** Hintavaikutus vaihtoehdon vieressä ("+1 240 €", "Tarjouksella", "Valittu"). Ei koskaan 0 € puuttuvalle hinnalle. */
export function DeltaBadge({ v, currency = "EUR" }: { v: DeltaView; currency?: string }) {
  if (v.kind === "hidden" || v.kind === "none") return null;
  if (v.kind === "current") return <span data-testid="delta" data-kind="current" className="text-[11px] font-medium text-emerald-800">{t("cfg.selected")}</span>;
  if (v.kind === "unavailable") return <span data-testid="delta" data-kind="unavailable" className="text-[11px] text-slate-400">{t("cfg.unavailable")}</span>;
  if (v.kind === "quote") return <span data-testid="delta" data-kind="quote" className="text-[11px] text-slate-600">{t("cfg.quote")}</span>;
  const txt = fmtEur(v.cents, currency, true) ?? "";
  return <span data-testid="delta" data-kind="delta" className={`text-xs font-semibold tabular-nums ${v.cents < 0 ? "text-emerald-700" : "text-slate-900"}`}>{txt}</span>;
}

/** Kuvakortti (IKEA-tyyli): valittava painike, jossa otsikko, lisätieto ja hintavaikutus. */
export function OptionCard({ id, title, sub, selected, disabled, delta, currency, swatch, onSelect, children, testId }: {
  id: string; title: string; sub?: string; selected: boolean; disabled?: boolean; delta: DeltaView; currency?: string; swatch?: string | null;
  onSelect: () => void; children?: ReactNode; testId?: string;
}) {
  return (
    <button type="button" aria-pressed={selected} disabled={disabled || delta.kind === "unavailable"} onClick={onSelect} data-option-id={id} data-testid={testId ?? `opt-${id}`}
      className={`text-left rounded-lg border p-2.5 flex flex-col gap-1 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)] ${selected ? "border-2 border-[var(--brand-primary,#047857)] bg-emerald-50/60" : "border-slate-300 bg-white hover:border-slate-500"} disabled:opacity-50`}>
      <span className="flex items-start gap-2">
        {swatch && <span aria-hidden className="mt-0.5 h-5 w-5 shrink-0 rounded-full border border-black/20" style={{ background: swatch }} />}
        <span className="min-w-0 flex-1"><span className="block text-sm font-medium leading-tight">{title}</span>{sub && <span className="block text-xs text-slate-600 leading-snug">{sub}</span>}</span>
      </span>
      {children}
      <span className="mt-auto pt-0.5"><DeltaBadge v={delta} currency={currency} /></span>
    </button>
  );
}

/** Mitta: −/+ -napit, liukusäädin ja arvo (vain mallin sallituissa rajoissa; API palauttaa rajat). */
export function ParamSlider({ def, label, value, onChange, unit = "mm" }: { def: CfgParamDef; label: string; value: number; onChange: (v: number) => void; unit?: string }) {
  const u = def.unit === "deg" ? "°" : ` ${unit}`;
  const shown = `${fmtNumber(value, { maximumFractionDigits: 1 })}${u}`;
  const min = def.min ?? 0, max = def.max ?? value;
  const btn = "h-9 w-9 shrink-0 rounded-full border border-slate-400 text-lg leading-none bg-white hover:bg-slate-100 disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]";
  return (
    <div className="space-y-1" data-testid={`param-${def.name}`}>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={`p-${def.name}`} className="text-sm font-medium">{label}</label>
        <output htmlFor={`p-${def.name}`} className="text-sm font-semibold tabular-nums" data-testid={`param-${def.name}-value`}>{shown}</output>
      </div>
      <div className="flex items-center gap-2">
        <button type="button" className={btn} disabled={value <= min} aria-label={t("cfg.decrease", { name: label })} data-testid={`param-${def.name}-dec`} onClick={() => onChange(stepParam(def, value, -1))}>−</button>
        <input id={`p-${def.name}`} type="range" className="flex-1 accent-[var(--brand-primary,#047857)] h-6" min={min} max={max} step={def.step ?? 1} value={value}
          aria-valuetext={shown} data-testid={`param-${def.name}-range`} onChange={(e) => onChange(snapParam(def, Number(e.target.value)))} />
        <button type="button" className={btn} disabled={value >= max} aria-label={t("cfg.increase", { name: label })} data-testid={`param-${def.name}-inc`} onClick={() => onChange(stepParam(def, value, 1))}>+</button>
      </div>
      <div className="flex justify-between text-[11px] text-slate-500 tabular-nums"><span>{fmtNumber(min)}{u}</span><span>{fmtNumber(max)}{u}</span></div>
    </div>
  );
}

export function SectionTitle({ children, hint }: { children: ReactNode; hint?: string }) {
  return <div className="space-y-0.5"><h3 className="text-sm font-semibold">{children}</h3>{hint && <p className="text-xs text-slate-600">{hint}</p>}</div>;
}

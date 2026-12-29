"use client";
import { useState } from "react";
import { fmtNumber, t } from "@/i18n";
import { fmtEur } from "@/lib/configurator";
import { FOUNDATIONS, foundationCents, setFoundation } from "@/lib/foundation";
import { useStore } from "@/lib/store";
import type { FoundationResult, FoundationSystem } from "@/types";

export interface FoundationUi {
  result: FoundationResult | null;
  /** Perustusten asiakashinta sis. ALV sentteinä; null = hintaa ei näytetä, undefined = lasketaan. */
  cents: number | null | undefined;
  disabled: boolean;
  onChange: (system: FoundationSystem | null, height_mm?: number) => void;
}

/** Korkeussäädin: arvo lähtee vasta, kun liuku päästetään irti (jokainen muutos on uusi versio). */
export function HeightSlider({ value, disabled, onCommit }: { value: number; disabled: boolean; onCommit: (v: number) => void }) {
  const [drag, setDrag] = useState<number | null>(null);
  const commit = () => { if (drag != null && drag !== value) onCommit(drag); setDrag(null); };
  return (
    <label className="block text-xs">
      <span className="flex justify-between"><span>{t("found.height")}</span><b className="tabular-nums">{fmtNumber(drag ?? value)} mm</b></span>
      <input type="range" className="w-full accent-[var(--brand-primary,#047857)]" data-testid="foundation-height" min={100} max={1500} step={50} value={drag ?? value} disabled={disabled}
        onChange={(e) => setDrag(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
    </label>
  );
}

/** Perustuksen valinta, korkeus ja hinta-arvio; käytössä maisemanäkymässä ja suunnittelijan oikeassa paneelissa. */
export default function FoundationControls({ ui }: { ui: FoundationUi }) {
  const f = ui.result;
  return (
    <div className="space-y-1.5" data-testid="foundation-controls">
      <select aria-label={t("found.title")} data-testid="foundation-select" className="w-full rounded border bg-white px-1.5 py-1 text-sm" value={f?.system ?? ""} disabled={ui.disabled}
        onChange={(e) => ui.onChange((e.target.value || null) as FoundationSystem | null)}>
        <option value="">{t("found.none")}</option>
        {FOUNDATIONS.map((x) => <option key={x} value={x}>{t(`found.${x}`)}</option>)}
      </select>
      {f && (
        <>
          <HeightSlider value={f.height_mm} disabled={ui.disabled} onCommit={(v) => ui.onChange(f.system, v)} />
          {ui.cents !== null && (
            <p className="text-sm" data-testid="foundation-price">{t("found.price")}{" "}
              <b className="tabular-nums">{ui.cents === undefined ? "…" : fmtEur(ui.cents)}</b> <span className="text-xs text-slate-600">{t("found.price_basis")}</span></p>
          )}
          <p className="text-[11px] leading-snug text-slate-600">{t(f.includes_floor ? "found.floor_incl" : "found.floor_excl")}{f.piers.length > 0 && ` ${t("found.pier_count", { n: f.piers.length })}`} {t("found.draft")}</p>
        </>
      )}
    </div>
  );
}

/** Suunnittelijan (projekti) perustustila: muutos set_foundation-työkalulla, hinta materiaalilaskennasta. */
export function useProjectFoundation(): FoundationUi {
  const { model, materials, materialsLoading, runTool, role, mock, busy } = useStore();
  return {
    result: model?.foundation ?? null,
    cents: materialsLoading ? undefined : foundationCents(materials?.costs),
    disabled: mock || busy || role === "viewer",
    onChange: (s, h) => { const c = setFoundation(s, h); void runTool(c.tool, c.args); },
  };
}
export function FoundationSection() { return <FoundationControls ui={useProjectFoundation()} />; }

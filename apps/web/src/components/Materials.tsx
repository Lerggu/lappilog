"use client";
import { useStore } from "@/lib/store";
import { barSegments, fmtEur, fmtM3 } from "@/lib/geometry";

const COLORS = { piece: "#c9a977", waste: "#ef4444", offcutYes: "#22c55e", offcutNo: "#9ca3af" };

export function CuttingPlanView() {
  const { materials, select } = useStore();
  const plan = materials?.cutting_plan;
  if (!plan) return <p className="text-sm text-slate-500">Materiaalitietoja ei ole saatavilla.</p>;
  return (
    <div className="space-y-2 text-sm">
      <dl className="grid grid-cols-2 gap-x-2 gap-y-0.5">
        <dt>Ostettava (aihio)</dt><dd className="text-right">{fmtM3(plan.purchased_volume_m3)}</dd>
        <dt>Nimellinen (valmis)</dt><dd className="text-right">{fmtM3(plan.nominal_volume_m3)}</dd>
        <dt>Todellinen</dt><dd className="text-right">{fmtM3(plan.actual_volume_m3)}</dd>
        <dt>Hukka</dt><dd className="text-right">{fmtM3(plan.waste_volume_m3)}</dd>
        <dt>Hyödynnettävä ylijäämä</dt><dd className="text-right">{fmtM3(plan.reusable_offcut_volume_m3)}</dd>
        <dt>Aihioita / vertailu</dt><dd className="text-right">{plan.bars.length} / {plan.baseline_bars}</dd>
        <dt>Säästö</dt>
        <dd className="text-right">{fmtEur(plan.savings_eur)}{plan.savings_pct != null ? ` (${plan.savings_pct.toLocaleString("fi-FI")} %)` : ""}</dd>
      </dl>
      <div className="flex flex-wrap gap-2 text-xs">
        <Legend c={COLORS.piece} t="Hirsi" /><Legend c={COLORS.waste} t="Hukka (terä, päätyvara)" />
        <Legend c={COLORS.offcutYes} t="Ylijäämä (käyttökelpoinen)" /><Legend c={COLORS.offcutNo} t="Ylijäämä (ei käyttöön)" />
      </div>
      <div className="space-y-1 max-h-72 overflow-auto pr-1">
        {plan.bars.map((bar) => (
          <div key={bar.id}>
            <div className="text-[10px] text-slate-500">{bar.id} · {bar.profile_id} · {bar.stock_length_mm} mm</div>
            <svg viewBox={`0 0 ${bar.stock_length_mm} 120`} preserveAspectRatio="none" className="w-full h-4 block">
              {barSegments(bar).map((s, i) => (
                <rect key={i} x={s.from} y={0} width={Math.max(1, s.to - s.from)} height={120}
                  fill={s.kind === "piece" ? COLORS.piece : s.kind === "waste" ? COLORS.waste : s.reusable ? COLORS.offcutYes : COLORS.offcutNo}
                  stroke="#fff" strokeWidth={8} className={s.kind === "piece" ? "cursor-pointer" : ""}
                  onClick={() => s.label && select({ kind: "log", id: s.label })}>
                  <title>{s.label ?? (s.kind === "waste" ? "Hukka" : "Ylijäämä")} {Math.round(s.to - s.from)} mm</title>
                </rect>
              ))}
            </svg>
          </div>
        ))}
      </div>
    </div>
  );
}
const Legend = ({ c, t }: { c: string; t: string }) => (
  <span className="inline-flex items-center gap-1"><span className="inline-block w-3 h-3 rounded-sm" style={{ background: c }} />{t}</span>
);

export function CostsView() {
  const costs = useStore((s) => s.materials?.costs);
  if (!costs) return <p className="text-sm text-slate-500">Kustannustietoja ei ole saatavilla.</p>;
  return (
    <div className="text-sm space-y-2">
      {costs.contains_example_prices && (
        <div className="text-xs bg-amber-100 text-amber-900 border border-amber-300 rounded px-2 py-1">
          Sisältää ESIMERKKIHINTOJA – ei todellisia hintoja.
        </div>
      )}
      <table className="w-full text-xs">
        <tbody>
          {costs.internal_lines.map((l, i) => (
            <tr key={i} className="border-b">
              <td className="py-0.5 pr-1">{l.description}{l.is_example_price && <span className="ml-1 text-[9px] bg-amber-200 text-amber-900 rounded px-1">ESIMERKKIHINTA</span>}</td>
              <td className="text-right whitespace-nowrap">{l.quantity.toLocaleString("fi-FI", { maximumFractionDigits: 3 })} {l.unit}</td>
              <td className="text-right pl-1 whitespace-nowrap">{fmtEur(l.total_eur)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="grid grid-cols-2 gap-x-2">
        <dt>Sisäinen kustannus</dt><dd className="text-right">{fmtEur(costs.internal_total_eur)}</dd>
        <dt>Kate</dt><dd className="text-right">{costs.margin_pct} %</dd>
        <dt>Asiakashinta (ALV 0 %)</dt><dd className="text-right">{fmtEur(costs.customer_total_excl_vat_eur)}</dd>
        <dt className="font-medium">Asiakashinta (ALV {costs.vat_pct} %)</dt><dd className="text-right font-medium">{fmtEur(costs.customer_total_incl_vat_eur)}</dd>
      </dl>
    </div>
  );
}

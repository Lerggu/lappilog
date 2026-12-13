"use client";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { downloadExport } from "@/lib/api";
import { barSegments, fmtEur, fmtM3 } from "@/lib/geometry";
import { packsLabel } from "@/lib/components";
import { isMissingPriceLine } from "@/lib/costs";

const COLORS = { piece: "#c9a977", waste: "#ef4444", offcutYes: "#22c55e", offcutNo: "#9ca3af" };

function Loading() {
  return <p className="text-sm text-slate-500" data-testid="materials-loading">Lasketaan materiaaleja…</p>;
}

function CsvButton({ kind, label, filename }: { kind: "cutting.csv" | "logs.csv"; label: string; filename: string }) {
  const { backend, projectId } = useStore();
  const [err, setErr] = useState<string | null>(null);
  if (backend.mock || !projectId) return null;
  return (
    <span>
      <button className="text-xs px-2 py-0.5 border rounded hover:bg-slate-100" data-testid={`export-${kind}`}
        onClick={() => downloadExport(backend.exportUrl(projectId, kind), filename).catch((e) => setErr(e.message))}>{label}</button>
      {err && <span className="text-xs text-red-600 ml-1">{err}</span>}
    </span>
  );
}

export function CuttingPlanView() {
  const { materials, select, materialsLoading } = useStore();
  const plan = materials?.cutting_plan;
  if (!plan) return materialsLoading ? <Loading /> : <p className="text-sm text-slate-500">Materiaalitietoja ei ole saatavilla.</p>;
  const bal = materials?.material_balance;
  return (
    <div className={`space-y-2 text-sm ${materialsLoading ? "opacity-60" : ""}`} data-testid="cutting-plan">
      {materialsLoading && <Loading />}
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
      {bal && (
        <details className="text-xs">
          <summary className="cursor-pointer">Materiaalitase</summary>
          <dl className="grid grid-cols-2 gap-x-2">
            {([["Hirret (raaka)", bal.pieces_raw_m3], ["Terä ja päätyvara", bal.kerf_and_allowances_m3], ["Käyttökelpoinen ylijäämä", bal.reusable_offcuts_m3],
              ["Ei käyttöön", bal.non_reusable_offcuts_m3], ["Höyläyshukka", bal.planing_loss_m3], ["Ostettu yhteensä", bal.purchased_m3]] as [string, number | undefined][])
              .map(([k, v]) => <><dt key={k}>{k}</dt><dd key={k + "v"} className="text-right">{fmtM3(v)}</dd></>)}
          </dl>
        </details>
      )}
      <div className="flex gap-2"><CsvButton kind="cutting.csv" label="Katkaisusuunnitelma CSV" filename="katkaisusuunnitelma.csv" /><CsvButton kind="logs.csv" label="Hirsilista CSV" filename="hirsilista.csv" /></div>
      <div className="flex flex-wrap gap-2 text-xs">
        <Legend c={COLORS.piece} t="Hirsi" /><Legend c={COLORS.waste} t="Hukka (terä, päätyvara)" />
        <Legend c={COLORS.offcutYes} t="Ylijäämä (käyttökelpoinen)" /><Legend c={COLORS.offcutNo} t="Ylijäämä (ei käyttöön)" />
      </div>
      <div className="space-y-1 max-h-72 overflow-auto pr-1" data-testid="bars">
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

const missingCount = (lines: { description: string; total_eur: number }[]) => lines.filter(isMissingPriceLine).length;

export function CostsView() {
  const materials = useStore((s) => s.materials);
  const loading = useStore((s) => s.materialsLoading);
  const costs = materials?.costs;
  const internal = costs && "internal_lines" in costs && Array.isArray(costs.internal_lines) ? costs : null;
  if (!costs) {
    if (loading) return <Loading />;
    return <p className="text-sm text-slate-500">{materials?.cost_error ? `Kustannuksia ei voitu laskea: ${materials.cost_error}` : "Kustannustietoja ei ole saatavilla."}</p>;
  }
  return (
    <div className={`text-sm space-y-2 ${loading ? "opacity-60" : ""}`} data-testid="costs">
      {loading && <Loading />}
      {(costs.contains_example_prices || materials?.pricing?.is_example) && (
        <div className="text-xs bg-amber-100 text-amber-900 border border-amber-300 rounded px-2 py-1">
          {(materials?.pricing?.warning ?? "Sisältää ESIMERKKIHINTOJA – ei todellisia hintoja").replace(/\.$/, "")}. Rivit on merkitty tunnisteella ESIMERKKIHINTA.
        </div>
      )}
      {internal && (<table className="w-full text-xs">
        <tbody>
          {internal.internal_lines.map((l, i) => (
            <tr key={i} className="border-b">
              <td className="py-0.5 pr-1">{isMissingPriceLine(l) ? l.description.replace(/\s*–\s*hinta puuttuu/, "") : l.description}{isMissingPriceLine(l) && <span className="ml-1 text-[9px] bg-slate-200 text-slate-800 rounded px-1" data-testid="price-missing">hinta puuttuu</span>}{l.is_example_price && <span className="ml-1 text-[9px] bg-amber-200 text-amber-900 rounded px-1">ESIMERKKIHINTA</span>}</td>
              <td className="text-right whitespace-nowrap">{l.quantity.toLocaleString("fi-FI", { maximumFractionDigits: 3 })} {l.unit}</td>
              <td className="text-right pl-1 whitespace-nowrap">{fmtEur(l.total_eur)}</td>
            </tr>
          ))}
        </tbody>
      </table>)}
      {internal && missingCount(internal.internal_lines) > 0 && (
        <p className="text-xs text-amber-900" data-testid="missing-price-note">
          Hinta puuttuu {missingCount(internal.internal_lines)} rivillä: summassa ne ovat 0 €, joten kokonaishinta on alaraja. Hintaa ei keksitä.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-x-2">
        {internal && <><dt>Sisäinen kustannus</dt><dd className="text-right">{fmtEur(internal.internal_total_eur)}</dd>
        <dt>Kate</dt><dd className="text-right">{internal.margin_pct} %</dd></>}
        <dt>Asiakashinta (ALV 0 %)</dt><dd className="text-right">{fmtEur(costs.customer_total_excl_vat_eur)}</dd>
        <dt className="font-medium">Asiakashinta (ALV {costs.vat_pct} %)</dt><dd className="text-right font-medium">{fmtEur(costs.customer_total_incl_vat_eur)}</dd>
      </dl>
    </div>
  );
}

/** Pintakäsittelyn ja katteen määrät (GeneratedModel.finish): kuullotteen litrat, pakkausehdotus, katteen m². */
export function FinishQuantities() {
  const finish = useStore((s) => s.model?.finish);
  if (!finish || (!finish.surfaces.length && !finish.roofing)) return <p className="text-xs text-slate-500">Ei valittua pintakäsittelyä tai katetta.</p>;
  return (
    <div className="text-xs space-y-1" data-testid="finish-quantities">
      {finish.surfaces.map((s) => (
        <div key={s.side} className="border-b pb-1">
          <b>{s.side === "exterior" ? "Ulkokuullote" : "Sisäkuullote"}</b> {s.color_code} {s.color_name}
          <div>{s.area_m2.toLocaleString("fi-FI")} m² × {s.coats} kerrosta → {s.liters == null ? "litramäärä puuttuu" : `${s.liters.toLocaleString("fi-FI")} l`}</div>
          <div>Pakkaus: {packsLabel(s.packs)}</div>
        </div>
      ))}
      {finish.roofing && (
        <div><b>Kate</b> {finish.roofing.product_ref}{finish.roofing.color_code ? ` ${finish.roofing.color_code}` : ""}
          <div>{finish.roofing.area_m2 == null ? "ala puuttuu" : `${finish.roofing.area_m2.toLocaleString("fi-FI")} m² (hukka ${finish.roofing.waste_pct} %)`}</div></div>
      )}
      <p className="text-[10px] text-slate-500">Määrät ovat luonnosarvoja (kerrokset, hukka); tarkista tuotteen ohjeesta.</p>
    </div>
  );
}

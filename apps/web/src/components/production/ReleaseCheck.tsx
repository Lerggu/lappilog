"use client";
import type { ReleaseCheck, ReleaseReason } from "@/types";
import { nestedBlockers, releaseReasonText } from "@/lib/productionLogic";

/** Vapautusportin syyt selkeästi suomeksi. Porttia ei voi ohittaa (ei ohituskenttää API:ssa). */
export function ReasonList({ reasons, testId = "release-reasons" }: { reasons: ReleaseReason[]; testId?: string }) {
  return (
    <ul className="space-y-1.5" data-testid={testId}>
      {reasons.map((r, i) => {
        const t = releaseReasonText(r);
        const nested = nestedBlockers(r);
        return (
          <li key={`${r.code}-${i}`} className="border border-orange-300 bg-orange-50 rounded px-2 py-1 text-sm" data-testid="release-reason" data-code={r.code}>
            <div><b className="text-orange-900">{t.title}</b> <code className="text-[10px] text-slate-500">{t.code}</code></div>
            {t.help && <div className="text-xs text-slate-700">{t.help}</div>}
            {t.message && <div className="text-xs text-slate-500">{t.message}</div>}
            {nested.length > 0 && (
              <details className="text-xs mt-0.5"><summary className="cursor-pointer text-slate-600">Estosyyt ({nested.length})</summary>
                <ul className="list-disc pl-5">{nested.map((n, k) => <li key={k}>{n.code && <code className="text-[10px]">{n.code} </code>}{n.message}</li>)}</ul></details>)}
          </li>
        );
      })}
    </ul>
  );
}

export function ReleaseCheckPanel({ check }: { check: ReleaseCheck }) {
  if (check.ready) return <p className="text-sm text-emerald-900 bg-emerald-50 border border-emerald-300 rounded px-2 py-1" data-testid="release-ready">Vapautusportti on auki: kaikki ehdot täyttyvät. Vapautuksen tekee omistaja.</p>;
  return (
    <section className="space-y-1" data-testid="release-check" data-ready="false">
      <h4 className="font-medium text-sm text-orange-900">Vapautusportti kiinni ({check.reasons.length} syytä)</h4>
      <p className="text-xs text-slate-600">Työtä ei voi vapauttaa eikä valmistustiedostoja muodostaa, ennen kuin kaikki alla olevat ehdot täyttyvät. Porttia ei voi ohittaa.</p>
      <ReasonList reasons={check.reasons} />
    </section>
  );
}

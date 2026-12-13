"use client";
import { useEffect, useState } from "react";
import { scan } from "@/lib/production";
import { STEP_FI, pct, scanErrorText, scanSummary, tokenFromCode } from "@/lib/productionLogic";
import type { ScanResult, StepKind } from "@/types";
import { btnPrimary } from "../sales/common";
import { t } from "@/i18n";

const STEPS = Object.keys(STEP_FI) as StepKind[];
const LAST = "lappilog.scan.step";

/** Vaiheenvalinta + skannaus (POST /api/production/scan). Idempotentti: sama skannaus uudelleen → duplikaattitieto. */
export function ScanBox({ code, big = false }: { code: string; big?: boolean }) {
  const [step, setStep] = useState<StepKind>("cutting");
  const [res, setRes] = useState<ScanResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- viimeksi valittu vaihe muistetaan laitteella
  useEffect(() => { const s = window.localStorage.getItem(LAST); if (s && STEPS.includes(s as StepKind)) setStep(s as StepKind); }, []);
  const submit = () => {
    const token = tokenFromCode(code);
    if (!token) return setErr(t("scan.anna_tarran_tunniste_tai_qr"));
    setBusy(true); setErr(null); setRes(null);
    window.localStorage.setItem(LAST, step);
    scan(token, step).then(setRes).catch((e) => setErr(scanErrorText(e))).finally(() => setBusy(false));
  };
  const sum = res ? scanSummary(res) : null;
  return (
    <div className="space-y-3" data-testid="scan-box">
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2" role="radiogroup" aria-label={t("common.vaihe")}>
        {STEPS.map((k) => (
          <button key={k} role="radio" aria-checked={step === k} data-testid={`scan-step-${k}`} onClick={() => setStep(k)}
            className={`rounded border px-3 ${big ? "py-4 text-lg" : "py-1.5 text-sm"} ${step === k ? "bg-slate-800 text-white border-slate-800" : "bg-white"}`}>{STEP_FI[k]}</button>))}
      </div>
      <button data-testid="scan-submit" disabled={busy} onClick={submit} className={`${btnPrimary} w-full ${big ? "py-4 text-lg" : ""}`}>{t("scan.kirjaa_vaihe")} {STEP_FI[step]}</button>
      {err && <p role="alert" data-testid="scan-error" className="text-sm text-red-800 bg-red-50 border border-red-300 rounded px-3 py-2">{err}</p>}
      {res && sum && (
        <div role="status" data-testid="scan-result" data-duplicate={res.duplicate} className={`rounded border px-3 py-2 space-y-1 ${sum.tone === "dup" ? "bg-amber-50 border-amber-300" : "bg-emerald-50 border-emerald-300"}`}>
          <div className="font-medium">{sum.text}</div>
          <div className="text-sm">{t("mat.l_log")} {String(res.label.number)} {t("scan.seina")} {String(res.label.wall_id)} {t("scan.kerta")} {String(res.label.course)} {t("scan.tyo")} {res.job.number}</div>
          <div className="h-2 bg-white rounded border"><div className="h-full bg-emerald-600 rounded" style={{ width: `${pct(res.progress.done, res.progress.total)}%` }} /></div>
        </div>)}
    </div>
  );
}

/** Käsin syötettävä skannaus (kun kameraa ei ole): liitä QR-osoite tai tunniste. */
export function ManualScan() {
  const [code, setCode] = useState("");
  return (
    <div className="p-4 max-w-xl space-y-3" data-testid="manual-scan">
      <h2 className="font-semibold text-lg">{t("scan.skannaus")}</h2>
      <p className="text-xs text-slate-600">{t("scan.skannaa_tarran_qr_puhelimen_kameralla")}</p>
      <input aria-label={t("scan.qr_osoite_tai_tunniste")} data-testid="scan-code" className="border rounded px-2 py-1.5 w-full font-mono text-sm" value={code} onChange={(e) => setCode(e.target.value)} placeholder={t("scan.http_q_abc123_tai_abc123")} />
      <ScanBox code={code} />
    </div>
  );
}

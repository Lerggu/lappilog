"use client";
import { t } from "@/i18n";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api";
import { PAGE, type Paged } from "@/lib/sales";
import { hasMore } from "@/lib/salesLogic";

export const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof Error ? e.message : t("err.unknown"));

/** Sivutettu lista X-Total-Count-otsikolla: ensimmäinen sivu + "Lataa lisää". */
export function usePaged<T>(fetcher: (offset: number) => Promise<Paged<T>>, deps: unknown[]) {
  const [items, setItems] = useState<T[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const f = useRef(fetcher);
  useEffect(() => { f.current = fetcher; });
  const reload = useCallback(async () => {
    setLoading(true);
    try { const r = await f.current(0); setItems(r.items); setTotal(r.total); setError(null); }
    catch (e) { setError(errMsg(e)); } finally { setLoading(false); }
  }, []);
  const more = useCallback(async (loaded: number) => {
    setLoading(true);
    try { const r = await f.current(loaded); setItems((x) => [...x, ...r.items]); setTotal(r.total); } catch (e) { setError(errMsg(e)); } finally { setLoading(false); }
  }, []);
  // eslint-disable-next-line react-hooks/exhaustive-deps, react-hooks/set-state-in-effect -- haku käynnistyy suodattimen muuttuessa
  useEffect(() => { void reload(); }, deps);
  return { items, total, loading, error, reload, more: () => more(items.length), hasMore: hasMore(items.length, total, PAGE) };
}

export function Pager({ p }: { p: { items: unknown[]; total: number | null; hasMore: boolean; loading: boolean; more: () => void } }) {
  return (
    <div className="flex items-center gap-2 text-xs text-slate-600 py-1" data-testid="pager">
      <span data-testid="pager-count">{p.items.length}{p.total != null ? ` / ${p.total}` : ""} {t("common.pcs")}</span>
      {p.hasMore && <button className="underline" disabled={p.loading} onClick={p.more} data-testid="load-more">{t("common.load_more")}</button>}
    </div>
  );
}

export function ErrorLine({ msg }: { msg: string | null }) {
  return msg ? <p role="alert" data-testid="sales-error" className="text-sm text-red-800 bg-red-50 border border-red-300 rounded px-2 py-1 whitespace-pre-line">{msg}</p> : null;
}
export function Notice({ children, testId }: { children: ReactNode; testId?: string }) {
  return <p data-testid={testId} className="text-sm text-emerald-900 bg-emerald-50 border border-emerald-300 rounded px-2 py-1">{children}</p>;
}

export function Modal({ title, children, onClose, testId }: { title: string; children: ReactNode; onClose: () => void; testId?: string }) {
  return (
    <div className="fixed inset-0 bg-black/40 grid place-items-center z-50 p-3" role="dialog" aria-modal="true" aria-label={title} data-testid={testId}>
      <div className="bg-white rounded p-4 w-full max-w-md space-y-3 max-h-[90vh] overflow-auto">
        <h2 className="font-semibold">{title}</h2>
        {children}
        <div className="flex justify-end"><button className="text-xs underline" onClick={onClose}>{t("common.close")}</button></div>
      </div>
    </div>
  );
}

const TONES: Record<string, string> = {
  new: "bg-sky-100 text-sky-900", in_progress: "bg-amber-100 text-amber-900", quoted: "bg-indigo-100 text-indigo-900", closed: "bg-slate-200 text-slate-800",
  draft: "bg-slate-200 text-slate-800", confirmed: "bg-emerald-100 text-emerald-900", in_production: "bg-amber-100 text-amber-900",
  delivered: "bg-indigo-100 text-indigo-900", completed: "bg-emerald-200 text-emerald-950", cancelled: "bg-red-100 text-red-900",
  planned: "bg-slate-200 text-slate-800", dispatched: "bg-amber-100 text-amber-900", pending: "bg-sky-100 text-sky-900", accepted: "bg-emerald-100 text-emerald-900",
  expired: "bg-orange-100 text-orange-900", revoked: "bg-red-100 text-red-900",
};
export const Badge = ({ status, label, testId }: { status: string; label: string; testId?: string }) =>
  <span data-testid={testId} data-status={status} className={`text-xs rounded px-1.5 py-0.5 ${TONES[status] ?? "bg-slate-200"}`}>{label}</span>;

/** SEC-035: kutsulla luodun tilin sähköpostia ei ole varmennettu. */
export const UnverifiedMark = ({ text = t("invite.unverified") }: { text?: string }) =>
  <span data-testid="email-unverified" className="ml-1 text-[10px] rounded px-1 py-px bg-orange-100 text-orange-900 border border-orange-300 whitespace-nowrap">{text}</span>;

export const inp = "border rounded px-1.5 py-0.5 text-sm w-full";
export const btn = "border rounded px-2 py-0.5 text-sm disabled:opacity-40";
export const btnPrimary = "bg-emerald-700 text-white rounded px-3 py-1 text-sm disabled:opacity-40";
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block text-xs text-slate-600">{label}{children}</label>;
}

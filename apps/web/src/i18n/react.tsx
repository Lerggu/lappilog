"use client";
import { Fragment, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { LOCALES, LOCALE_NAME, detectLocale, getLocale, isDraftTranslation, setLocale, subscribeLocale, t, type Locale, type Params, DEFAULT_LOCALE } from "./index";

export function useLocale(): Locale {
  return useSyncExternalStore(subscribeLocale, getLocale, () => DEFAULT_LOCALE);
}
/** Palauttaa t-funktion, joka päivittyy kielen vaihtuessa. */
export function useT() {
  useLocale();
  return (key: string, p?: Params) => t(key, p);
}

/**
 * Alustaa kielen selaimessa (hydraation jälkeen) ja uudelleenmuodostaa lapset kielen vaihtuessa (key=kieli),
 * jolloin myös ei-hookilla luetut sanastot (tmap, errors, issues) päivittyvät. Palvelin- ja ensimmäinen asiakasrender = fi.
 */
export function LocaleProvider({ children }: { children: ReactNode }) {
  const locale = useLocale();
  useEffect(() => { setLocale(detectLocale(), false); }, []);
  return <Fragment key={locale}>{children}</Fragment>;
}

export function LanguageSwitcher({ className = "" }: { className?: string }) {
  const locale = useLocale();
  const tt = useT();
  return (
    <label className={`inline-flex items-center gap-1 text-xs ${className}`}>
      <span className="sr-only">{tt("lang.label")}</span>
      <select data-testid="lang-select" aria-label={tt("lang.label")} value={locale} onChange={(e) => setLocale(e.target.value as Locale)}
        className="border rounded px-1 py-0.5 text-slate-900 bg-white">
        {LOCALES.map((l) => <option key={l} value={l}>{LOCALE_NAME[l]}{isDraftTranslation(l) ? ` (${tt("lang.draft")})` : ""}</option>)}
      </select>
    </label>
  );
}

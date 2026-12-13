/**
 * Kevyt i18n-kerros (ei ulkoista riippuvuutta).
 * - Kielet: fi (lähdekieli, oletus), sv, en, de. Sanastot: src/messages/<kieli>.json ({ _meta, messages }, litteä pistenotaatio).
 * - Fallback: valittu kieli → en → fi → avain itse.
 * - Kieli on käyttäjäasetus (localStorage + cookie), ei URL-segmentti; ei-React-koodi (virheviestit, issue-tekstit) käyttää t()-funktiota.
 * - Intl: numerot, päivämäärät ja valuutat kielen (ja halutessa maan) mukaan. Mitat pysyvät millimetreinä (ei yksikkömuunnosta).
 */
import fi from "../messages/fi.json";
import en from "../messages/en.json";
import sv from "../messages/sv.json";
import de from "../messages/de.json";

export const LOCALES = ["fi", "sv", "en", "de"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "fi";
export const LOCALE_NAME: Record<Locale, string> = { fi: "Suomi", sv: "Svenska", en: "English", de: "Deutsch" };

export interface Dict { _meta: { locale: string; status: string; source?: string }; messages: Record<string, string> }
export const DICTS: Record<Locale, Dict> = { fi, sv, en, de } as Record<Locale, Dict>;

/** Luonnoskäännökset (ei ihmisen tarkastamia): näytetään asetuksissa merkinnällä. */
export const isDraftTranslation = (l: Locale) => DICTS[l]._meta.status === "draft_translation";

export const isLocale = (v: unknown): v is Locale => typeof v === "string" && (LOCALES as readonly string[]).includes(v);

/** Selaimen kieli → tuettu kieli (esim. "sv-FI" → sv); muuten oletus. */
export function matchLocale(candidates: readonly string[] | undefined | null): Locale {
  for (const c of candidates ?? []) {
    const base = c.toLowerCase().split(/[-_]/)[0];
    if (isLocale(base)) return base;
  }
  return DEFAULT_LOCALE;
}

/** Hakee viestin fallback-ketjulla. Palauttaa null vain, jos avainta ei ole yhdessäkään sanastossa. */
export function lookup(key: string, locale: Locale): string | null {
  for (const l of [locale, "en", "fi"] as Locale[]) {
    const v = DICTS[l].messages[key];
    if (typeof v === "string") return v;
  }
  return null;
}

export type Params = Record<string, string | number | null | undefined>;
export function interpolate(s: string, p?: Params): string {
  if (!p) return s;
  return s.replace(/\{(\w+)\}/g, (m, k: string) => (k in p && p[k] != null ? String(p[k]) : m));
}
export function translate(locale: Locale, key: string, p?: Params): string {
  return interpolate(lookup(key, locale) ?? key, p);
}

// ---- nykyinen kieli (moduulitila + tilaajat; React käyttää useSyncExternalStorea)
const LS_KEY = "lappilog.locale";
const COOKIE = "lappilog_locale";
let current: Locale = DEFAULT_LOCALE;
let country: string | null = null;
const subs = new Set<() => void>();
export const getLocale = () => current;
export const getCountry = () => country;
export function subscribeLocale(f: () => void) { subs.add(f); return () => { subs.delete(f); }; }

export function setLocale(l: Locale, persist = true) {
  if (l === current) return;
  current = l;
  if (typeof document !== "undefined") document.documentElement.lang = l;
  if (persist && typeof window !== "undefined") {
    try { window.localStorage.setItem(LS_KEY, l); } catch { /* yksityinen tila */ }
    document.cookie = `${COOKIE}=${l}; path=/; max-age=31536000; samesite=lax`;
  }
  subs.forEach((f) => f());
}
/** Maa vaikuttaa vain muotoiluun (esim. en + FI → en-FI), ei kieleen. */
export function setCountry(c: string | null) {
  const v = c && /^[A-Za-z]{2}$/.test(c) ? c.toUpperCase() : null;
  if (v === country) return;
  country = v;
  subs.forEach((f) => f());
}
/** Alustus selaimessa: tallennettu valinta → selaimen kieli → fi. */
export function detectLocale(): Locale {
  if (typeof window === "undefined") return DEFAULT_LOCALE;
  // ?lang=xx (esim. upotuksen iframe-osoite) ohittaa tallennetun valinnan, mutta ei tallennu.
  try { const q = new URLSearchParams(window.location.search).get("lang"); if (isLocale(q)) return q; } catch { /* ohita */ }
  try { const s = window.localStorage.getItem(LS_KEY); if (isLocale(s)) return s; } catch { /* ohita */ }
  return matchLocale(window.navigator.languages?.length ? window.navigator.languages : [window.navigator.language]);
}

export const t = (key: string, p?: Params) => translate(current, key, p);

/** Lazy-sanasto: `tmap("role")["owner"]` → t("role.owner"). Säilyttää vanhat `X_FI[koodi]`-käyttötavat; tuntematon koodi → undefined. */
export function tmap<K extends string = string>(prefix: string): Record<K, string> {
  // Avainjärjestys = suomen sanaston järjestys (säilyttää vanhojen vakioiden luettelojärjestyksen, esim. Object.keys(STEP_FI)).
  const own = () => { const p = `${prefix}.`; return Object.keys(DICTS.fi.messages).filter((k) => k.startsWith(p) && !k.slice(p.length).includes(".")).map((k) => k.slice(p.length)); };
  return new Proxy({} as Record<K, string>, {
    get(_o, prop) {
      if (typeof prop !== "string") return undefined;
      const v = lookup(`${prefix}.${prop}`, current);
      return v == null ? undefined : v;
    },
    has(_o, prop) { return typeof prop === "string" && lookup(`${prefix}.${prop}`, current) != null; },
    ownKeys() { return own(); },
    getOwnPropertyDescriptor(_o, prop) {
      if (typeof prop !== "string" || lookup(`${prefix}.${prop}`, current) == null) return undefined;
      return { enumerable: true, configurable: true, writable: false, value: lookup(`${prefix}.${prop}`, current) };
    },
  });
}

// ---- Intl-muotoilu
const REGION: Record<Locale, string> = { fi: "FI", sv: "SE", en: "GB", de: "DE" };
/** BCP 47 -tunniste: kieli + (asetettu maa tai kielen oletusalue). */
export function intlTag(locale: Locale = current, c: string | null = country): string {
  return `${locale}-${c ?? REGION[locale]}`;
}
export const numLocale = () => intlTag();

export function fmtNumber(n: number | null | undefined, opts?: Intl.NumberFormatOptions, locale: Locale = current, c: string | null = country): string {
  if (n == null || !Number.isFinite(n)) return "–";
  return new Intl.NumberFormat(intlTag(locale, c), opts).format(n);
}
/** Raha: `amount` päävaluuttayksikössä (esim. €) tai `minor` senteissä; valuutta ISO 4217. Mitään ei muunneta valuutasta toiseen. */
export function fmtMoney(amount: number | null | undefined, currency = "EUR", locale: Locale = current, c: string | null = country): string {
  if (amount == null || !Number.isFinite(amount)) return "–";
  try { return new Intl.NumberFormat(intlTag(locale, c), { style: "currency", currency }).format(amount); }
  catch { return `${fmtNumber(amount, { maximumFractionDigits: 2 }, locale, c)} ${currency}`; }
}
export function fmtMoneyMinor(minor: number | null | undefined, currency = "EUR", locale: Locale = current, c: string | null = country): string {
  return minor == null ? "–" : fmtMoney(minor / 100, currency, locale, c);
}
export function fmtDateIso(iso: string | Date | null | undefined, withTime = false, locale: Locale = current, c: string | null = country): string {
  if (!iso) return "–";
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return "–";
  return new Intl.DateTimeFormat(intlTag(locale, c), withTime ? { dateStyle: "short", timeStyle: "short" } : { dateStyle: "short" }).format(d);
}

export function regionName(code: string | null | undefined, locale: Locale = current): string {
  if (!code) return "–";
  try { return new Intl.DisplayNames([locale], { type: "region" }).of(code.toUpperCase()) ?? code; } catch { return code; }
}
export function languageName(code: string | null | undefined, locale: Locale = current): string {
  if (!code) return "–";
  try { return new Intl.DisplayNames([locale], { type: "language" }).of(code) ?? code; } catch { return code; }
}

/** Puheentunnistuksen kielitunniste (Web Speech API): fi-FI, sv-SE, en-GB, de-DE. */
export const speechLang = () => intlTag(current, null);

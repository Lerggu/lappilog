"use client";
import { useEffect, useState, type ReactNode } from "react";
import { LOCALES, LOCALE_NAME, isDraftTranslation, languageName, regionName, t } from "@/i18n";
import { LanguageSwitcher, useLocale } from "@/i18n/react";
import { DEFAULT_PRIMARY, DEFAULT_SECONDARY, isHexColor, isValidDomain, normalizeHex, parseOrigins, sanitizeBrand } from "@/lib/brand";
import { COUNTRY_OPTIONS } from "@/lib/marketplace";
import {
  absoluteUrl, deleteOrgLogo, getMarketplaceProfile, getOrgBranding, getOrgEmbed, getOrgLocale, listCountries, patchMarketplaceProfile,
  patchOrgBranding, patchOrgEmbed, patchOrgLocale, uploadOrgLogo,
} from "@/lib/phase5";
import { getOrgConfigurator, patchOrgConfigurator, type CfgOrgSettings } from "@/lib/configurator";
import type { OrgInfo } from "@/types";
import type { BrandAdmin, BrandPatch, CountryProfile, EmbedSettings, MarketplaceProfile, OrgLocale } from "@/types/phase5";
import { applyBrand } from "../Brand";
import { ErrorLine, Notice, btnPrimary, errMsg, inp } from "./common";

const MAX_LOGO_BYTES = 256 * 1024;
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,62}$/;
const CURRENCIES = ["EUR", "SEK", "NOK"] as const;

function Card({ title, hint, testId, children }: { title: string; hint?: string; testId?: string; children: ReactNode }) {
  return (
    <section className="border rounded bg-white p-3 space-y-2" data-testid={testId}>
      <h2 className="font-semibold">{title}</h2>
      {hint && <p className="text-xs text-slate-600">{hint}</p>}
      {children}
    </section>
  );
}

function ColorField({ label, value, onChange, fallback, testId }: { label: string; value: string; onChange: (v: string) => void; fallback: string; testId: string }) {
  const valid = value === "" || isHexColor(value);
  return (
    <label className="block text-xs text-slate-600">{label}
      <span className="flex gap-1 items-center mt-0.5">
        <input type="color" aria-label={`${label} (${t("settings.picker")})`} value={isHexColor(value) ? normalizeHex(value) : fallback} onChange={(e) => onChange(e.target.value)} className="h-7 w-9 p-0 border rounded" />
        <input data-testid={testId} className={`${inp} font-mono ${valid ? "" : "border-red-500"}`} value={value} placeholder="#rrggbb" onChange={(e) => onChange(e.target.value)} aria-invalid={!valid} />
      </span>
      {!valid && <span className="text-red-700" data-testid={`${testId}-error`}>{t("settings.color_invalid")}</span>}
    </label>
  );
}

/** Maa, kieli ja näyttövaluutta (GET/PATCH /api/org/locale). Raha tallennetaan aina EUR:na; näyttövaluutta on vain esitystapa. */
function LocaleCard({ org, isOwner }: { org: OrgInfo; isOwner: boolean }) {
  const [loc, setLoc] = useState<OrgLocale | null>(null);
  const [countries, setCountries] = useState<CountryProfile[]>([]);
  const [f, setF] = useState<{ language: string; country: string; display_currency: string }>({ language: org.language ?? "fi", country: org.country ?? "", display_currency: org.display_currency ?? "" });
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  useEffect(() => {
    getOrgLocale().then((l) => { setLoc(l); setF({ language: l.language, country: l.country ?? "", display_currency: l.display_currency ?? "" }); }).catch((e) => setErr(errMsg(e)));
    listCountries().then(setCountries).catch(() => { /* lista valinnainen */ });
  }, []);
  const sel = countries.find((c) => c.code === f.country);
  const save = () => {
    setErr(null); setOk(false);
    patchOrgLocale({ language: f.language as OrgLocale["language"], ...(f.country ? { country: f.country } : {}), display_currency: f.display_currency || null })
      .then((l) => { setLoc(l); setOk(true); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <Card title={t("settings.country")} testId="settings-country">
      <dl className="grid grid-cols-[11rem_1fr] gap-y-0.5 text-sm">
        <dt className="text-slate-500">{t("settings.org_country")}</dt><dd data-testid="org-country">{loc?.country ?? org.country ? `${regionName(loc?.country ?? org.country)} (${loc?.country ?? org.country})` : t("settings.not_set")}</dd>
        <dt className="text-slate-500">{t("settings.org_currency")}</dt><dd data-testid="org-currency">{loc?.effective_display_currency ?? org.display_currency ?? t("settings.not_set")}</dd>
        <dt className="text-slate-500">{t("settings.org_language")}</dt><dd>{loc?.language ? languageName(loc.language) : t("settings.not_set")}</dd>
        {sel?.vat?.standard_pct && <><dt className="text-slate-500">{t("settings.vat")}</dt><dd data-testid="org-vat">{sel.vat.standard_pct} % · {t("settings.provisional")}</dd></>}
      </dl>
      <p className="text-xs text-slate-500">{t("settings.currency_note")}</p>
      {isOwner && (
        <div className="grid sm:grid-cols-3 gap-2">
          <label className="block text-xs text-slate-600">{t("settings.org_language")}
            <select data-testid="loc-language" className={inp} value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>{LOCALES.map((l) => <option key={l} value={l}>{LOCALE_NAME[l]}</option>)}</select></label>
          <label className="block text-xs text-slate-600">{t("settings.org_country")}
            <select data-testid="loc-country" className={inp} value={f.country} onChange={(e) => setF({ ...f, country: e.target.value })}>
              <option value="">{t("settings.not_set")}</option>
              {(countries.length ? countries.map((c) => c.code) : [...COUNTRY_OPTIONS]).map((c) => <option key={c} value={c}>{regionName(c)}</option>)}
            </select></label>
          <label className="block text-xs text-slate-600">{t("settings.display_currency")}
            <select data-testid="loc-currency" className={inp} value={f.display_currency} onChange={(e) => setF({ ...f, display_currency: e.target.value })}>
              <option value="">{t("settings.currency_default")}</option>
              {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select></label>
          <div className="sm:col-span-3"><button data-testid="loc-save" className={btnPrimary} onClick={save}>{t("common.save")}</button></div>
        </div>
      )}
      <ErrorLine msg={err} />
      {ok && <Notice testId="loc-saved">{t("settings.saved")}</Notice>}
    </Card>
  );
}

/** Brändi (GET/PATCH /api/org/branding, logo POST/DELETE). Muokkaus: valmistajan owner. */
function BrandCard({ canEdit }: { canEdit: boolean }) {
  const [srv, setSrv] = useState<BrandAdmin | null>(null);
  const [f, setF] = useState({ slug: "", brand_name: "", custom_domain: "", primary_color: "", secondary_color: "", published: false });
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = (b: BrandAdmin) => {
    setSrv(b);
    setF({ slug: b.slug ?? "", brand_name: b.brand_name ?? "", custom_domain: b.custom_domain ?? "", primary_color: b.primary_color ?? "", secondary_color: b.secondary_color ?? "", published: b.published });
  };
  useEffect(() => { getOrgBranding().then(load).catch((e) => setErr(errMsg(e))); }, []);
  if (!srv) return <Card title={t("settings.brand")} testId="brand-editor"><ErrorLine msg={err} />{!err && <p className="text-sm text-slate-500">{t("common.loading")}</p>}</Card>;
  const set = (p: Partial<typeof f>) => { setF({ ...f, ...p }); setOk(false); };
  const colorBad = (v: string) => !!v && !isHexColor(v);
  const slugBad = !!f.slug && !SLUG_RE.test(f.slug);
  const domainBad = !!f.custom_domain && !isValidDomain(f.custom_domain);
  const needSlug = f.published && !f.slug;
  const hasErr = colorBad(f.primary_color) || colorBad(f.secondary_color) || slugBad || domainBad || needSlug;
  const prim = f.primary_color && isHexColor(f.primary_color) ? normalizeHex(f.primary_color) : DEFAULT_PRIMARY;
  const sec = f.secondary_color && isHexColor(f.secondary_color) ? normalizeHex(f.secondary_color) : DEFAULT_SECONDARY;
  const logoSrc = srv.logo_uploaded && srv.logo_path ? absoluteUrl(srv.logo_path) : null;
  const onFile = (file: File | undefined) => {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) { setErr(t("settings.logo_type")); return; }
    if (file.size > MAX_LOGO_BYTES) { setErr(t("settings.logo_size", { kb: MAX_LOGO_BYTES / 1024 })); return; }
    const r = new FileReader();
    r.onload = () => {
      const b64 = String(r.result).split(",")[1] ?? "";
      setBusy(true); setErr(null);
      uploadOrgLogo(file.type as "image/png", b64).then((b) => { load(b); setOk(true); }).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false));
    };
    r.readAsDataURL(file);
  };
  const save = () => {
    const patch: BrandPatch = {};
    const diff = <K extends keyof BrandPatch>(k: K, cur: string, old: string | null, conv: (s: string) => BrandPatch[K]) => { if (cur !== (old ?? "")) patch[k] = conv(cur); };
    diff("slug", f.slug, srv.slug, (s) => s.trim().toLowerCase() || null);
    diff("brand_name", f.brand_name, srv.brand_name, (s) => s.trim() || null);
    diff("custom_domain", f.custom_domain, srv.custom_domain, (s) => s.trim().toLowerCase() || null);
    diff("primary_color", f.primary_color, srv.primary_color, (s) => (s ? normalizeHex(s) : null));
    diff("secondary_color", f.secondary_color, srv.secondary_color, (s) => (s ? normalizeHex(s) : null));
    if (f.published !== srv.published) patch.published = f.published;
    setBusy(true); setErr(null); setOk(false);
    patchOrgBranding(patch).then((b) => {
      load(b); setOk(true);
      if (b.published) { const br = sanitizeBrand({ slug: b.slug, name: b.brand_name ?? "Brand", logo_url: b.logo_path, colors: { primary: b.primary_color, secondary: b.secondary_color, accent: b.accent_color } }); if (br) applyBrand(br); }
    }).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false));
  };
  const removeLogo = () => { setBusy(true); deleteOrgLogo().then(load).catch((e) => setErr(errMsg(e))).finally(() => setBusy(false)); };
  return (
    <Card title={t("settings.brand")} hint={t("settings.brand_hint")} testId="brand-editor">
      <div className="grid sm:grid-cols-2 gap-3">
        <label className="block text-xs text-slate-600">{t("settings.brand_name")}
          <input data-testid="brand-name-input" className={inp} value={f.brand_name} onChange={(e) => set({ brand_name: e.target.value })} maxLength={100} disabled={!canEdit} /></label>
        <label className="block text-xs text-slate-600">{t("settings.slug")}
          <input data-testid="brand-slug" className={`${inp} ${slugBad ? "border-red-500" : ""}`} value={f.slug} placeholder="oma-yritys" onChange={(e) => set({ slug: e.target.value })} disabled={!canEdit} />
          {slugBad && <span className="text-red-700" data-testid="brand-slug-error">{t("settings.slug_invalid")}</span>}</label>
        <label className="block text-xs text-slate-600">{t("settings.domain")}
          <input data-testid="brand-domain" className={`${inp} ${domainBad ? "border-red-500" : ""}`} value={f.custom_domain} placeholder="suunnittelu.example.fi" onChange={(e) => set({ custom_domain: e.target.value })} disabled={!canEdit} />
          {domainBad && <span className="text-red-700" data-testid="brand-domain-error">{t("settings.domain_invalid")}</span>}
          {f.custom_domain && <span className="block text-slate-500" data-testid="brand-domain-status">{srv.custom_domain_verified ? t("settings.domain_verified") : t("settings.domain_unverified")}</span>}</label>
        <label className="flex items-center gap-2 text-xs text-slate-700 self-end"><input data-testid="brand-published" type="checkbox" checked={f.published} onChange={(e) => set({ published: e.target.checked })} disabled={!canEdit} />{t("settings.published")}</label>
        <ColorField label={t("settings.primary")} value={f.primary_color} fallback={DEFAULT_PRIMARY} testId="brand-primary" onChange={(v) => canEdit && set({ primary_color: v })} />
        <ColorField label={t("settings.secondary")} value={f.secondary_color} fallback={DEFAULT_SECONDARY} testId="brand-secondary" onChange={(v) => canEdit && set({ secondary_color: v })} />
        <div className="text-xs text-slate-600 sm:col-span-2 space-y-1">
          <span>{t("settings.logo")}</span>
          <span className="flex gap-2 items-center">
            <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => onFile(e.target.files?.[0])} aria-label={t("settings.logo_file")} disabled={!canEdit || busy} />
            {(srv.logo_uploaded || srv.logo_url) && canEdit && <button className="text-xs underline whitespace-nowrap" onClick={removeLogo}>{t("settings.logo_remove")}</button>}
          </span>
        </div>
      </div>
      <div className="border rounded p-2" data-testid="brand-preview">
        <div className="text-xs text-slate-500 mb-1">{t("settings.preview")}</div>
        <div className="flex items-center gap-2 rounded px-2 py-1" style={{ backgroundColor: sec, color: "#fff" }}>
          {logoSrc && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={logoSrc} alt="" className="h-5 w-auto" />
          )}
          <b>{f.brand_name || t("app.title")}</b>
          <span className="ml-auto rounded px-2 py-0.5 text-xs" style={{ backgroundColor: prim, color: "#fff" }}>{t("settings.preview_button")}</span>
        </div>
      </div>
      {needSlug && <p className="text-xs text-red-700">{t("settings.publish_needs_slug")}</p>}
      <ErrorLine msg={err} />
      {ok && <Notice testId="brand-saved">{t("settings.saved")}</Notice>}
      {canEdit && <button data-testid="brand-save" disabled={busy || hasErr} className={btnPrimary} onClick={save}>{t("common.save")}</button>}
    </Card>
  );
}

/** Upotus (GET/PATCH /api/org/embed): käyttöönotto ja sallitut origin-osoitteet (frame-ancestors + CORS). */
function EmbedCard({ canEdit, slug }: { canEdit: boolean; slug: string | null }) {
  const [srv, setSrv] = useState<EmbedSettings | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const own = typeof window !== "undefined" ? window.location.origin : "";
  const load = (e: EmbedSettings) => { setSrv(e); setEnabled(e.enabled); setText(e.allowed_origins.filter((o) => o !== own).join("\n")); };
  useEffect(() => { getOrgEmbed().then(load).catch((e) => setErr(errMsg(e))); // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const parsed = parseOrigins(text);
  const save = () => {
    setErr(null); setOk(false);
    // iframe tekee API-kutsut sovelluksen omasta originista, joten se kuuluu listaan (docs/PHASE5.md "Upotus").
    const origins = Array.from(new Set([...parsed.origins, ...(own && parsed.origins.length ? [own] : [])]));
    patchOrgEmbed({ enabled, allowed_origins: origins }).then((e) => { load(e); setOk(true); }).catch((x) => setErr(errMsg(x)));
  };
  const code = slug && own ? `<iframe src="${own}/embed/${slug}" title="Log designer" width="100%" height="900" style="border:0" loading="lazy"></iframe>` : null;
  return (
    <Card title={t("settings.embed")} hint={t("settings.embed_hint")} testId="embed-editor">
      {!srv ? <p className="text-sm text-slate-500">{err ? "" : t("common.loading")}</p> : (
        <>
          <label className="flex items-center gap-2 text-sm"><input data-testid="embed-enabled" type="checkbox" checked={enabled} disabled={!canEdit} onChange={(e) => { setEnabled(e.target.checked); setOk(false); }} />{t("settings.embed_enabled")}</label>
          <label className="block text-xs text-slate-600">{t("settings.origins")}
            <textarea data-testid="brand-origins" className={`${inp} font-mono`} rows={3} value={text} disabled={!canEdit} placeholder="https://www.example.fi" onChange={(e) => { setText(e.target.value); setOk(false); }} />
            <span className="block text-slate-500">{t("settings.origins_hint")}</span>
            {parsed.invalid.length > 0 && <span className="block text-red-700" data-testid="brand-origins-error">{t("settings.origins_invalid", { list: parsed.invalid.join(", ") })}</span>}
          </label>
          {srv.csp_frame_ancestors && <p className="text-[11px] text-slate-500 font-mono break-all" data-testid="embed-csp">{srv.csp_frame_ancestors}</p>}
          {code && <pre className="text-[11px] bg-slate-100 rounded p-2 overflow-auto" data-testid="embed-snippet">{code}</pre>}
          {!slug && <p className="text-xs text-amber-800">{t("settings.embed_needs_slug")}</p>}
          {canEdit && <button data-testid="embed-save" className={btnPrimary} disabled={parsed.invalid.length > 0} onClick={save}>{t("common.save")}</button>}
        </>
      )}
      <ErrorLine msg={err} />
      {ok && <Notice testId="embed-saved">{t("settings.saved")}</Notice>}
    </Card>
  );
}

/** Kuluttajakonfiguraattori (GET/PATCH /api/org/configurator): käyttöönotto, hintojen näkyvyys ja sallitut originit. Vain owner muokkaa. */
function ConfiguratorCard({ canEdit, slug }: { canEdit: boolean; slug: string | null }) {
  const [srv, setSrv] = useState<CfgOrgSettings | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [prices, setPrices] = useState(true);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const own = typeof window !== "undefined" ? window.location.origin : "";
  const load = (e: CfgOrgSettings) => { setSrv(e); setEnabled(e.enabled); setPrices(e.configurator_show_prices); setText(e.allowed_origins.filter((o) => o !== own).join("\n")); };
  useEffect(() => { getOrgConfigurator().then(load).catch((e) => setErr(errMsg(e))); // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const parsed = parseOrigins(text);
  const save = () => {
    setErr(null); setOk(false);
    // selain kutsuu rajapintaa sovelluksen omasta originista, joten se kuuluu listaan (kuten upotuksessa)
    const origins = Array.from(new Set([...parsed.origins, ...(own && enabled ? [own] : [])]));
    patchOrgConfigurator({ enabled, configurator_show_prices: prices, allowed_origins: origins }).then((e) => { load(e); setOk(true); }).catch((x) => setErr(errMsg(x)));
  };
  const link = slug && own ? `${own}/rakenna/${slug}` : null;
  return (
    <Card title={t("cfg.set.title")} hint={t("cfg.set.hint")} testId="configurator-editor">
      {!srv ? <p className="text-sm text-slate-500">{err ? "" : t("common.loading")}</p> : (
        <>
          <label className="flex items-center gap-2 text-sm"><input data-testid="cfg-set-enabled" type="checkbox" checked={enabled} disabled={!canEdit} onChange={(e) => { setEnabled(e.target.checked); setOk(false); }} />{t("cfg.set.enabled")}</label>
          <label className="flex items-center gap-2 text-sm"><input data-testid="cfg-set-prices" type="checkbox" checked={prices} disabled={!canEdit} onChange={(e) => { setPrices(e.target.checked); setOk(false); }} />{t("cfg.set.show_prices")}</label>
          <label className="block text-xs text-slate-600">{t("cfg.set.origins")}
            <textarea data-testid="cfg-set-origins" className={`${inp} font-mono`} rows={3} value={text} disabled={!canEdit} placeholder="https://www.example.fi" onChange={(e) => { setText(e.target.value); setOk(false); }} />
            <span className="block text-slate-500">{t("cfg.set.origins_hint")}</span>
            {parsed.invalid.length > 0 && <span className="block text-red-700">{t("settings.origins_invalid", { list: parsed.invalid.join(", ") })}</span>}
          </label>
          {link && <p className="text-xs">{t("cfg.set.link")}: <a className="underline font-mono" data-testid="cfg-set-link" href={link} target="_blank" rel="noreferrer">{link}</a></p>}
          {!slug && <p className="text-xs text-amber-800">{t("cfg.set.needs_slug")}</p>}
          {canEdit ? <button data-testid="cfg-set-save" className={btnPrimary} disabled={parsed.invalid.length > 0} onClick={save}>{t("common.save")}</button> : <p className="text-xs text-slate-500">{t("cfg.set.owner_only")}</p>}
        </>
      )}
      <ErrorLine msg={err} />
      {ok && <Notice testId="cfg-set-saved">{t("settings.saved")}</Notice>}
    </Card>
  );
}

/** Hakemistoprofiili (GET/PATCH /api/org/marketplace-profile). */
function MarketCard({ canEdit }: { canEdit: boolean }) {
  const [p, setP] = useState<MarketplaceProfile | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  useEffect(() => { getMarketplaceProfile().then(setP).catch((e) => setErr(errMsg(e))); }, []);
  if (!p) return <Card title={t("settings.market")} testId="market-editor"><ErrorLine msg={err} />{!err && <p className="text-sm text-slate-500">{t("common.loading")}</p>}</Card>;
  const set = (x: Partial<MarketplaceProfile>) => { setP({ ...p, ...x }); setOk(false); };
  const toggle = (arr: string[], v: string) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);
  const save = () => {
    setErr(null); setOk(false);
    patchMarketplaceProfile({ listed: p.listed, description: p.description ?? "", website: p.website || null, ships_to_countries: p.ships_to_countries, languages: p.languages })
      .then((x) => { setP(x); setOk(true); }).catch((e) => setErr(errMsg(e)));
  };
  return (
    <Card title={t("settings.market")} hint={t("settings.market_hint")} testId="market-editor">
      <label className="flex items-center gap-2 text-sm"><input data-testid="market-listed" type="checkbox" checked={p.listed} disabled={!canEdit} onChange={(e) => set({ listed: e.target.checked })} />{t("settings.market_listed")}</label>
      <label className="block text-xs text-slate-600">{t("settings.market_desc")}
        <textarea className={inp} rows={2} maxLength={2000} value={p.description ?? ""} disabled={!canEdit} onChange={(e) => set({ description: e.target.value })} /></label>
      <label className="block text-xs text-slate-600">{t("settings.market_website")}
        <input className={inp} value={p.website ?? ""} placeholder="https://www.example.fi" disabled={!canEdit} onChange={(e) => set({ website: e.target.value })} /></label>
      <fieldset className="text-xs text-slate-600"><legend>{t("market.ships_to")}</legend>
        <span className="flex flex-wrap gap-3">{COUNTRY_OPTIONS.map((c) => <label key={c} className="flex items-center gap-1"><input type="checkbox" checked={p.ships_to_countries.includes(c)} disabled={!canEdit} onChange={() => set({ ships_to_countries: toggle(p.ships_to_countries, c) })} />{regionName(c)}</label>)}</span></fieldset>
      <fieldset className="text-xs text-slate-600"><legend>{t("market.language")}</legend>
        <span className="flex flex-wrap gap-3">{LOCALES.map((l) => <label key={l} className="flex items-center gap-1"><input type="checkbox" checked={p.languages.includes(l)} disabled={!canEdit} onChange={() => set({ languages: toggle(p.languages, l) })} />{LOCALE_NAME[l]}</label>)}</span></fieldset>
      <ErrorLine msg={err} />
      {ok && <Notice testId="market-saved">{t("settings.saved")}</Notice>}
      {canEdit && <button data-testid="market-save" className={btnPrimary} onClick={save}>{t("common.save")}</button>}
    </Card>
  );
}

export default function SettingsView({ org }: { org: OrgInfo }) {
  const locale = useLocale();
  const isManufacturer = org.kind === "manufacturer";
  const isOwner = isManufacturer && org.role === "owner";
  const canSee = isManufacturer && (org.role === "owner" || org.role === "designer");
  return (
    <div className="p-4 max-w-3xl space-y-4" data-testid="settings-view">
      <h1 className="text-lg font-semibold">{t("settings.title")}</h1>
      <Card title={t("settings.language")} hint={t("settings.language_hint")} testId="settings-language">
        <LanguageSwitcher />
        <ul className="text-xs text-slate-600 space-y-0.5">
          {LOCALES.map((l) => (
            <li key={l}>{LOCALE_NAME[l]}{l === locale ? ` · ${t("settings.selected")}` : ""}
              {isDraftTranslation(l) && <span className="ml-1 rounded px-1 bg-amber-100 text-amber-900 border border-amber-300" data-testid={`draft-${l}`}>{t("lang.draft")}</span>}</li>
          ))}
        </ul>
        {isDraftTranslation(locale) && <p className="text-xs bg-amber-50 border border-amber-300 text-amber-900 rounded px-2 py-1" data-testid="draft-notice">{t("settings.draft_notice")}</p>}
      </Card>
      <LocaleCard org={org} isOwner={org.role === "owner"} />
      {canSee ? (
        <>
          <BrandCard canEdit={isOwner} />
          <EmbedCard canEdit={isOwner} slug={org.slug ?? null} />
          <ConfiguratorCard canEdit={isOwner} slug={org.slug ?? null} />
          <MarketCard canEdit={isOwner} />
        </>
      ) : <p className="text-xs text-slate-500">{t("settings.brand_owner_only")}</p>}
    </div>
  );
}

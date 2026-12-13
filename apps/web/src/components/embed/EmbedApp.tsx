"use client";
import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { fmtNumber, getLocale, t } from "@/i18n";
import { LanguageSwitcher } from "@/i18n/react";
import { ApiError } from "@/lib/api";
import { EMBED_DEFAULTS, EMBED_LIMITS, designFromSpec, embedBuildingArgs, footprintM2, validateDesign, validateLead, type EmbedDesign, type EmbedErrorKey } from "@/lib/embed";
import { allWalls } from "@/lib/geometry";
import { callEmbedTool, createEmbedSession, getEmbedSession, submitEmbedLead } from "@/lib/phase5";
import { useStore } from "@/lib/store";
import type { Library } from "@/types";
import libraryFx from "@/fixtures/library_vaara.json";
import { errMsg } from "../sales/common";
import Plan2D from "../Plan2D";
import { BrandLoader, BrandLogo, useBrand } from "../Brand";

const View3D = dynamic(() => import("../View3D"), { ssr: false, loading: () => <div className="p-4 text-sm">…</div> });
const LIB = libraryFx as unknown as Library;
const PROFILES = LIB.profiles as unknown as { id: string; name: string }[];
const tokenKey = (slug: string) => `lappilog.embed.${slug}`;

/** Kevennetty upotettava suunnittelija: oikea (deterministinen) malli anonyymissä sessiossa + tarjouspyyntö liidinä. Ei hintoja, ei kirjautumista. */
export default function EmbedApp() {
  const params = useParams<{ slug: string }>();
  const slug = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const brand = useBrand();
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [fatal, setFatal] = useState<string | null>(null);
  const [d, setD] = useState<EmbedDesign>({ ...EMBED_DEFAULTS });
  const [view, setView] = useState<"3d" | "plan">("3d");
  const [errs, setErrs] = useState<EmbedErrorKey[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [lead, setLead] = useState({ name: "", email: "", phone: "", message: "", consent: false });
  const [sent, setSent] = useState<string | null>(null);
  const started = useRef(false);

  const show = useCallback((spec: NonNullable<ReturnType<typeof useStore.getState>["spec"]>, model: NonNullable<ReturnType<typeof useStore.getState>["model"]>) => {
    useStore.setState({ spec, model, library: LIB, projectId: null, projectName: "", role: "viewer", ready: true, selection: null, placing: null, mock: false, canUndo: false, canRedo: false, needsLogin: false });
    const dd = designFromSpec(spec, LIB);
    if (dd) setD(dd);
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    (async () => {
      try {
        let tok: string | null = null;
        try { tok = window.sessionStorage.getItem(tokenKey(slug)); } catch { /* ei tallennusta */ }
        let st = null;
        if (tok) { try { st = await getEmbedSession(slug, tok); } catch { tok = null; } }
        if (!st || !tok) {
          const c = await createEmbedSession(slug, getLocale());
          tok = c.session_token;
          st = c;
          try { window.sessionStorage.setItem(tokenKey(slug), tok); } catch { /* ei tallennusta */ }
        }
        if (allWalls(st.spec).length === 0) st = await callEmbedTool(slug, tok, "create_building", embedBuildingArgs(EMBED_DEFAULTS));
        setToken(tok);
        show(st.spec, st.model);
        if (st.limits?.locked) setSent("locked");
        setReady(true);
      } catch (e) { setFatal(e instanceof ApiError && e.status === 404 ? t("embed.not_found") : e instanceof ApiError && e.code === "EMBED_DISABLED" ? t("embed.disabled") : errMsg(e)); }
    })();
  }, [slug, show]);

  const run = async (tool: string, args: Record<string, unknown>) => {
    if (!token) return;
    setBusy(true); setErr(null);
    try { const r = await callEmbedTool(slug, token, tool, args); show(r.spec, r.model); } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  const apply = (next: EmbedDesign, tool: "dims" | "pitch" | "profile") => {
    setD(next);
    const e = validateDesign(next);
    setErrs(e);
    if (e.length) return;
    if (tool === "dims") void run("update_building_dimensions", { width_mm: next.width_mm, depth_mm: next.depth_mm, target_wall_height_mm: next.wall_height_mm });
    else if (tool === "pitch") void run("set_roof_pitch", { pitch_deg: next.roof_pitch_deg });
    else void run("create_building", embedBuildingArgs(next));
  };
  const submit = async () => {
    const v = validateLead({ ...lead });
    setErrs(v);
    if (v.length || !token) return;
    setBusy(true); setErr(null);
    try {
      const r = await submitEmbedLead(slug, token, { name: lead.name.trim(), email: lead.email.trim(), ...(lead.phone.trim() ? { phone: lead.phone.trim() } : {}), ...(lead.message.trim() ? { message: lead.message.trim() } : {}), language: getLocale(), consent: lead.consent });
      setSent(r.reference);
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  const bad = (k: EmbedErrorKey) => errs.includes(k);
  const cls = (k: EmbedErrorKey) => `border rounded px-1.5 py-0.5 text-sm w-full ${bad(k) ? "border-red-500" : ""}`;
  const num = (k: "width_mm" | "depth_mm" | "wall_height_mm" | "roof_pitch_deg") => (e: React.ChangeEvent<HTMLInputElement>) => setD((x) => ({ ...x, [k]: Number(e.target.value) }));
  return (
    <BrandLoader slug={slug}>
      <main className="max-w-5xl mx-auto p-3 space-y-3 text-slate-900" data-testid="embed-root" data-embed-slug={slug}>
        <header className="brand-nav flex items-center gap-2 rounded px-3 py-2">
          <BrandLogo className="h-6" />
          <b data-testid="embed-brand">{brand?.name ?? t("app.title")}</b>
          <span className="ml-auto"><LanguageSwitcher /></span>
        </header>
        <h1 className="text-lg font-semibold">{t("embed.title")}</h1>
        <p className="text-xs text-slate-600">{t("embed.draft_notice")}</p>
        {fatal && <p role="alert" data-testid="embed-fatal" className="text-sm text-red-800 bg-red-50 border border-red-300 rounded px-2 py-2">{fatal}</p>}
        {!fatal && !ready && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
        {ready && (
          <section className="grid md:grid-cols-[16rem_1fr] gap-3">
            <div className="space-y-2" data-testid="embed-controls">
              <label className="block text-xs text-slate-600">{t("embed.width")}<input data-testid="embed-width" type="number" className={cls("width")} value={d.width_mm} min={EMBED_LIMITS.width[0]} max={EMBED_LIMITS.width[1]} step={100} onChange={num("width_mm")} onBlur={() => apply(d, "dims")} /></label>
              <label className="block text-xs text-slate-600">{t("embed.depth")}<input data-testid="embed-depth" type="number" className={cls("depth")} value={d.depth_mm} min={EMBED_LIMITS.depth[0]} max={EMBED_LIMITS.depth[1]} step={100} onChange={num("depth_mm")} onBlur={() => apply(d, "dims")} /></label>
              <label className="block text-xs text-slate-600">{t("embed.wall")}<input type="number" className={cls("wall")} value={d.wall_height_mm} step={100} onChange={num("wall_height_mm")} onBlur={() => apply(d, "dims")} /></label>
              <label className="block text-xs text-slate-600">{t("embed.pitch")}<input type="number" className={cls("pitch")} value={d.roof_pitch_deg} step={1} onChange={num("roof_pitch_deg")} onBlur={() => apply(d, "pitch")} /></label>
              <label className="block text-xs text-slate-600">{t("embed.profile")}
                <select data-testid="embed-profile" className="border rounded px-1.5 py-0.5 text-sm w-full" value={d.profile} onChange={(e) => apply({ ...d, profile: e.target.value }, "profile")}>
                  {PROFILES.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select></label>
              {errs.some((k) => ["width", "depth", "wall", "pitch"].includes(k)) && <p className="text-xs text-red-700" data-testid="embed-design-error">{t("embed.err_design")}</p>}
              <p className="text-sm" data-testid="embed-area">{t("embed.area")}: {fmtNumber(footprintM2(d.width_mm, d.depth_mm), { maximumFractionDigits: 1 })} m²</p>
              <p className="text-[11px] text-slate-500">{t("embed.no_prices")}</p>
            </div>
            <div className="border rounded bg-white min-w-0">
              <div className="flex border-b text-sm">
                {(["3d", "plan"] as const).map((k) => <button key={k} data-testid={`embed-tab-${k}`} onClick={() => setView(k)} className={`px-3 py-1.5 ${view === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{t(`tab.${k}`)}</button>)}
                {busy && <span className="ml-auto text-xs text-slate-500 px-2 self-center">{t("common.processing")}</span>}
              </div>
              <div className="relative h-[24rem]" data-testid="embed-view">
                {view === "3d" ? <div className="absolute inset-0"><View3D /></div> : <div className="absolute inset-0"><Plan2D /></div>}
              </div>
            </div>
          </section>
        )}
        {ready && (sent ? (
          <p role="status" data-testid="embed-sent" className="text-sm bg-emerald-50 border border-emerald-300 text-emerald-900 rounded px-2 py-2">{sent === "locked" ? t("embed.locked") : `${t("embed.sent")} (${t("embed.reference")}: ${sent})`}</p>
        ) : (
          <section className="border rounded p-3 space-y-2 bg-white" data-testid="embed-lead">
            <h2 className="font-semibold">{t("embed.request")}</h2>
            <label className="block text-xs text-slate-600">{t("embed.name")}<input data-testid="embed-name" className={cls("name")} value={lead.name} onChange={(e) => setLead({ ...lead, name: e.target.value })} autoComplete="name" /></label>
            <label className="block text-xs text-slate-600">{t("login.email")}<input data-testid="embed-email" type="email" className={cls("email")} value={lead.email} onChange={(e) => setLead({ ...lead, email: e.target.value })} autoComplete="email" /></label>
            <label className="block text-xs text-slate-600">{t("embed.phone")}<input className="border rounded px-1.5 py-0.5 text-sm w-full" value={lead.phone} onChange={(e) => setLead({ ...lead, phone: e.target.value })} autoComplete="tel" /></label>
            <label className="block text-xs text-slate-600">{t("embed.message")}<textarea className="border rounded px-1.5 py-0.5 text-sm w-full" rows={3} value={lead.message} onChange={(e) => setLead({ ...lead, message: e.target.value })} /></label>
            <label className={`flex gap-2 items-start text-xs ${bad("consent") ? "text-red-700" : ""}`}>
              <input data-testid="embed-consent" type="checkbox" checked={lead.consent} onChange={(e) => setLead({ ...lead, consent: e.target.checked })} />{t("embed.consent", { name: brand?.name ?? "" })}</label>
            {errs.some((k) => k === "name" || k === "email" || k === "consent") && <p className="text-xs text-red-700" data-testid="embed-form-error">{t("embed.err_form")}</p>}
            <button data-testid="embed-submit" disabled={busy} onClick={() => void submit()} className="brand-btn bg-emerald-700 text-white rounded px-3 py-1 text-sm disabled:opacity-50">{t("embed.submit")}</button>
          </section>
        ))}
        {err && <p role="alert" className="text-sm text-red-800 bg-red-50 border border-red-300 rounded px-2 py-1" data-testid="embed-error">{err}</p>}
      </main>
    </BrandLoader>
  );
}

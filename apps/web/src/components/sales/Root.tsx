"use client";
import { regionName, setCountry, t } from "@/i18n";
import { LanguageSwitcher } from "@/i18n/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, FORCE_MOCK, demoLogin, realBackend, setToken, getToken } from "@/lib/api";
import { getOrg } from "@/lib/sales";
import { KIND_FI, ROLE_FI, SECTIONS, surfaceFor, type SectionKey } from "@/lib/salesLogic";
import { useStore } from "@/lib/store";
import type { OrgInfo } from "@/types";
import AppShell from "../AppShell";
import { ErrorLine, errMsg } from "./common";
import QuoteRequests from "./QuoteRequests";
import Orders from "./Orders";
import Resellers, { ResellerSummaryView } from "./Resellers";
import Customers from "./Customers";
import Portal from "./Portal";
import ProductionApp from "../production/ProductionApp";
import Claims from "../production/Claims";
import { fetchBrand } from "@/lib/phase5";
import Link from "next/link";
import SettingsView from "./Settings";
import Marketplace from "./Marketplace";
import { BrandLogo, applyBrand, useBrand } from "../Brand";

type Phase = { k: "loading" } | { k: "login" } | { k: "legacy" } | { k: "error"; msg: string } | { k: "ready"; org: OrgInfo };

export function LoginForm({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [auto, setAuto] = useState(true);
  const done = useRef(onDone);
  useEffect(() => { done.current = onDone; }, [onDone]);
  useEffect(() => {
    let alive = true;
    demoLogin().then((tok) => { if (!alive) return; if (tok) { setToken(tok); done.current(); } else setAuto(false); });
    return () => { alive = false; };
  }, []);
  if (auto) return <div className="fixed inset-0 bg-slate-100 grid place-items-center z-50 text-sm text-slate-500" data-testid="demo-login-wait">{t("login.auto")}</div>;
  return (
    <div className="fixed inset-0 bg-slate-100 grid place-items-center z-50">
      <form className="bg-white rounded border p-4 w-80 space-y-2" onSubmit={(e) => {
        e.preventDefault(); setBusy(true); setErr(null);
        realBackend.login(email, pw).then(({ token }) => { setToken(token); onDone(); }).catch((x) => setErr(errMsg(x))).finally(() => setBusy(false));
      }}>
        <div className="flex items-center justify-between"><h1 className="font-semibold">{t("app.title")} – {t("login.signin_lc")}</h1><LanguageSwitcher /></div>
        <input aria-label={t("login.email")} className="w-full border rounded px-2 py-1" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={t("login.email")} autoComplete="username" />
        <input aria-label={t("login.password")} className="w-full border rounded px-2 py-1" type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder={t("login.password")} autoComplete="current-password" />
        <ErrorLine msg={err} />
        <button disabled={busy} className="w-full bg-emerald-700 text-white rounded py-1 disabled:opacity-50">{t("login.signin")}</button>
        <p className="text-xs text-slate-500">{t("login.invite_only")}</p>
        <Link href="/rakenna" data-testid="login-build-link" className="block text-center text-sm font-medium underline text-emerald-800">{t("cfg.build_link")}</Link>
        <p className="text-xs text-slate-500" data-testid="login-platform">{t("login.platform_host", { host: typeof window !== "undefined" ? window.location.host : "" })}</p>
      </form>
    </div>
  );
}

// Kielen vaihto muodostaa puun uudelleen (i18n/react.tsx): näkymä ja organisaatio säilytetään moduulitasolla, jotta käyttäjä pysyy samassa näkymässä.
let keptSection: SectionKey | null = null;
let keptOrg: OrgInfo | null = null;
const keepSection = (k: SectionKey | null) => { keptSection = k; };
const keepOrg = (o: OrgInfo | null) => { keptOrg = o; };

export default function Root() {
  const [phase, setPhase] = useState<Phase>(() => (keptOrg ? { k: "ready", org: keptOrg } : { k: "loading" }));
  const [section, setSectionState] = useState<SectionKey | null>(() => keptSection);
  const setSection = (k: SectionKey | null) => { keepSection(k); setSectionState(k); };
  const brand = useBrand();
  const resolve = useCallback(async () => {
    if (FORCE_MOCK) { setPhase({ k: "legacy" }); return; }
    try {
      const org = await getOrg();
      keepOrg(org);
      setPhase({ k: "ready", org });
      setCountry(org.country ?? null);
      if (org.slug) fetchBrand({ slug: org.slug }).then((b) => { if (b) applyBrand(b); }).catch(() => { /* ei julkaistua brändiä */ });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setPhase({ k: "login" });
      else if (e instanceof ApiError && e.status === 0) setPhase({ k: "legacy" }); // palvelin ei tavoitettavissa → esittelytila
      else setPhase({ k: "error", msg: errMsg(e) });
    }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- org haetaan kerran käynnistyessä
  useEffect(() => { if (!keptOrg) void resolve(); }, [resolve]);

  const logout = () => { setToken(null); keepOrg(null); keepSection(null); window.location.reload(); };

  if (phase.k === "loading") return <div className="p-6 text-slate-500">{t("common.loading")}</div>;
  if (phase.k === "legacy") return <div className="h-dvh"><AppShell /></div>;
  if (phase.k === "login") return <LoginForm onDone={() => { setPhase({ k: "loading" }); void resolve(); }} />;
  if (phase.k === "error") return <div className="p-6 space-y-2"><ErrorLine msg={phase.msg} /><button className="underline text-sm" onClick={() => { setPhase({ k: "loading" }); void resolve(); }}>{t("common.retry")}</button>{getToken() && <button className="underline text-sm ml-3" onClick={logout}>{t("common.signout")}</button>}</div>;

  const org = phase.org;
  const surface = surfaceFor(org)!;
  const sections = SECTIONS[surface];
  const cur: SectionKey = section ?? sections[0][0];

  const openProject = async (projectId: string, tab: "quotations" | "3d" | "share" = "quotations") => {
    const st = useStore.getState();
    await st.init();
    await useStore.getState().loadProject(projectId);
    try { useStore.setState({ projects: await useStore.getState().backend.listProjects() }); } catch { /* lista päivittyy myöhemmin */ }
    useStore.getState().setTab(tab);
    setSection("design");
  };

  return (
    <div className="h-dvh flex flex-col text-slate-900" data-testid="app-root" data-surface={surface}>
      <nav className="brand-nav flex flex-wrap items-center gap-1 px-3 py-1 border-b bg-slate-800 text-white text-sm" aria-label={t("nav.main")}>
        <BrandLogo className="h-5 mr-1" /><b className="mr-3" data-testid="brand-name">{brand?.name ?? t("app.title")}</b>
        {sections.map(([k, l]) => (
          <button key={k} data-testid={`nav-${k}`} aria-current={cur === k ? "page" : undefined} onClick={() => setSection(k)}
            className={`px-2 py-0.5 rounded ${cur === k ? "bg-white text-slate-900 font-medium" : "hover:bg-slate-700"}`}>{l}</button>
        ))}
        <span className="ml-auto text-xs opacity-80" data-testid="org-badge">{org.name} · {KIND_FI[org.kind]} · {ROLE_FI[org.role]}{org.country ? ` · ${regionName(org.country)}` : ""}{org.display_currency ? ` · ${org.display_currency}` : ""}</span>
        <LanguageSwitcher />
        <button className="px-2 py-0.5 rounded border border-slate-500 hover:bg-slate-700 text-xs" onClick={logout}>{t("common.signout")}</button>
      </nav>
      <div className="flex-1 min-h-0 overflow-auto">
        {cur === "design" && <div className="h-full min-h-0"><AppShell /></div>}
        {cur === "requests" && <QuoteRequests org={org} surface={surface} onOpenProject={openProject} />}
        {cur === "orders" && <Orders org={org} onOpenProject={openProject} />}
        {cur === "resellers" && <Resellers org={org} />}
        {cur === "customers" && <Customers org={org} surface={surface} onOpenProject={openProject} />}
        {cur === "summary" && <ResellerSummaryView />}
        {cur === "portal" && <Portal org={org} />}
        {cur === "production" && <ProductionApp org={org} />}
        {cur === "claims" && <Claims org={org} />}
        {cur === "settings" && <SettingsView org={org} />}
        {cur === "marketplace" && <Marketplace org={org} onOpenRequests={() => setSection("requests")} />}
      </div>
    </div>
  );
}

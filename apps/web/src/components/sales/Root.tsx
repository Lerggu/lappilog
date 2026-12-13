"use client";
import { useCallback, useEffect, useState } from "react";
import { ApiError, FORCE_MOCK, realBackend, setToken, getToken } from "@/lib/api";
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

type Phase = { k: "loading" } | { k: "login" } | { k: "legacy" } | { k: "error"; msg: string } | { k: "ready"; org: OrgInfo };

export function LoginForm({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="fixed inset-0 bg-slate-100 grid place-items-center z-50">
      <form className="bg-white rounded border p-4 w-80 space-y-2" onSubmit={(e) => {
        e.preventDefault(); setBusy(true); setErr(null);
        realBackend.login(email, pw).then(({ token }) => { setToken(token); onDone(); }).catch((x) => setErr(errMsg(x))).finally(() => setBusy(false));
      }}>
        <h1 className="font-semibold">AI Log Designer – kirjaudu</h1>
        <input aria-label="Sähköposti" className="w-full border rounded px-2 py-1" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Sähköposti" autoComplete="username" />
        <input aria-label="Salasana" className="w-full border rounded px-2 py-1" type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Salasana" autoComplete="current-password" />
        <ErrorLine msg={err} />
        <button disabled={busy} className="w-full bg-emerald-700 text-white rounded py-1 disabled:opacity-50">Kirjaudu</button>
        <p className="text-xs text-slate-500">Asiakkaat ja jälleenmyyjät saavat tunnuksen kutsulinkillä; itserekisteröintiä ei ole.</p>
      </form>
    </div>
  );
}

export default function Root() {
  const [phase, setPhase] = useState<Phase>({ k: "loading" });
  const [section, setSection] = useState<SectionKey | null>(null);
  const resolve = useCallback(async () => {
    if (FORCE_MOCK) { setPhase({ k: "legacy" }); return; }
    try {
      const org = await getOrg();
      setPhase({ k: "ready", org });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setPhase({ k: "login" });
      else if (e instanceof ApiError && e.status === 0) setPhase({ k: "legacy" }); // palvelin ei tavoitettavissa → esittelytila
      else setPhase({ k: "error", msg: errMsg(e) });
    }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- org haetaan kerran käynnistyessä
  useEffect(() => { void resolve(); }, [resolve]);

  const logout = () => { setToken(null); window.location.reload(); };

  if (phase.k === "loading") return <div className="p-6 text-slate-500">Ladataan…</div>;
  if (phase.k === "legacy") return <div className="h-dvh"><AppShell /></div>;
  if (phase.k === "login") return <LoginForm onDone={() => { setPhase({ k: "loading" }); void resolve(); }} />;
  if (phase.k === "error") return <div className="p-6 space-y-2"><ErrorLine msg={phase.msg} /><button className="underline text-sm" onClick={() => { setPhase({ k: "loading" }); void resolve(); }}>Yritä uudelleen</button>{getToken() && <button className="underline text-sm ml-3" onClick={logout}>Kirjaudu ulos</button>}</div>;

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
      <nav className="flex flex-wrap items-center gap-1 px-3 py-1 border-b bg-slate-800 text-white text-sm" aria-label="Päävalikko">
        <b className="mr-3">AI Log Designer</b>
        {sections.map(([k, l]) => (
          <button key={k} data-testid={`nav-${k}`} aria-current={cur === k ? "page" : undefined} onClick={() => setSection(k)}
            className={`px-2 py-0.5 rounded ${cur === k ? "bg-white text-slate-900 font-medium" : "hover:bg-slate-700"}`}>{l}</button>
        ))}
        <span className="ml-auto text-xs text-slate-300" data-testid="org-badge">{org.name} · {KIND_FI[org.kind]} · {ROLE_FI[org.role]}</span>
        <button className="px-2 py-0.5 rounded border border-slate-500 hover:bg-slate-700 text-xs" onClick={logout}>Kirjaudu ulos</button>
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
      </div>
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { MOCK_EDIT_MESSAGE } from "@/lib/mock";
import type { ViewTab } from "@/types";
import Header from "./Header";
import LeftPanel from "./LeftPanel";
import CenterTabs from "./CenterTabs";
import RightPanel from "./RightPanel";

function LoginDialog() {
  const { login, error } = useStore();
  const [email, setEmail] = useState("demo@lappilog.local");
  const [pw, setPw] = useState("");
  return (
    <div className="fixed inset-0 bg-black/40 grid place-items-center z-50">
      <form className="bg-white rounded p-4 w-80 space-y-2" onSubmit={(e) => { e.preventDefault(); void login(email, pw); }}>
        <h2 className="font-semibold">Kirjaudu</h2>
        <input aria-label="Sähköposti" className="w-full border rounded px-2 py-1" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Sähköposti" />
        <input aria-label="Salasana" className="w-full border rounded px-2 py-1" type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Salasana" />
        {error && <p className="text-sm text-red-700">{error}</p>}
        <button className="w-full bg-emerald-700 text-white rounded py-1">Kirjaudu</button>
        <p className="text-xs text-slate-500">Kehitystilassa: demo@lappilog.local / demo</p>
      </form>
    </div>
  );
}

export default function AppShell() {
  const { init, ready, needsLogin, error, dismiss, pendingLock, confirmLock, cancelLock, undo, redo, mock, spec, busy, notice } = useStore();
  useEffect(() => { void init(); }, [init]);
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    if (t && ["3d", "plan", "elevations", "diagrams", "exploded"].includes(t)) useStore.getState().setTab(t as ViewTab);
  }, []);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); void (e.shiftKey ? redo() : undo()); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); void redo(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [undo, redo]);

  return (
    <div className="h-dvh flex flex-col text-slate-900">
      <Header />
      {mock && (
        <div className="bg-amber-50 border-b border-amber-300 text-amber-900 text-xs px-3 py-1">
          Esittelytila – ei palvelinta. {MOCK_EDIT_MESSAGE}
        </div>
      )}
      {error && (
        <div className="bg-red-50 border-b border-red-300 text-red-900 text-sm px-3 py-1 flex justify-between">
          <span>{error}</span><button onClick={dismiss}>✕</button>
        </div>
      )}
      {!error && notice && !mock && (
        <div className="bg-emerald-50 border-b border-emerald-300 text-emerald-900 text-xs px-3 py-1" data-testid="notice">{notice}</div>
      )}
      {needsLogin && <LoginDialog />}
      {pendingLock && (
        <div className="fixed inset-0 bg-black/40 grid place-items-center z-50">
          <div className="bg-white rounded p-4 w-96 space-y-3">
            <h2 className="font-semibold">🔒 Lukittu ominaisuus</h2>
            <p className="text-sm">{pendingLock.message}</p>
            <div className="flex justify-end gap-2">
              <button className="border rounded px-3 py-1" onClick={cancelLock}>Peruuta</button>
              <button className="bg-amber-600 text-white rounded px-3 py-1" onClick={() => void confirmLock()}>Hyväksy muutos</button>
            </div>
          </div>
        </div>
      )}
      {!ready || !spec ? (
        <div className="p-6 text-slate-500">{needsLogin ? "Kirjaudu sisään." : "Ladataan…"}</div>
      ) : (
        <main className={`flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-[18rem_1fr_22rem] ${busy ? "cursor-progress" : ""}`}>
          <section className="border-r min-h-0 hidden lg:block"><LeftPanel /></section>
          <section className="min-h-[60vh] lg:min-h-0 min-w-0"><CenterTabs /></section>
          <section className="border-l min-h-0 overflow-hidden"><RightPanel /></section>
        </main>
      )}
    </div>
  );
}

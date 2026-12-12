"use client";
import { useEffect, useRef, useState } from "react";
import { useStore } from "@/lib/store";

interface SpeechRec { lang: string; interimResults: boolean; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null; onend: (() => void) | null; onerror: (() => void) | null; start(): void; stop(): void }
type SpeechCtor = new () => SpeechRec;

function useVoice(onText: (t: string) => void) {
  const [listening, setListening] = useState(false);
  const rec = useRef<SpeechRec | null>(null);
  const w = typeof window !== "undefined" ? (window as unknown as { SpeechRecognition?: SpeechCtor; webkitSpeechRecognition?: SpeechCtor }) : {};
  const Ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  const supported = !!Ctor;
  const toggle = () => {
    if (!Ctor) return;
    if (listening) { rec.current?.stop(); return; }
    const r = new Ctor();
    r.lang = "fi-FI"; r.interimResults = false;
    r.onresult = (e) => onText(Array.from(e.results).map((x) => x[0].transcript).join(" "));
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    rec.current = r; r.start(); setListening(true);
  };
  return { supported, listening, toggle };
}

function Chat() {
  const { chat, sendChat, busy, mock, chatMode, approve } = useStore();
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [chat]);
  const voice = useVoice((t) => setText((p) => (p ? p + " " : "") + t));
  const send = () => { if (text.trim()) { void sendChat(text.trim()); setText(""); } };
  return (
    <div className="flex flex-col h-full min-h-0">
      {chatMode === "simulator" && (
        <div className="bg-amber-100 text-amber-900 text-xs px-2 py-1 border-b" title="Ei Claude-API-avainta: sääntöpohjainen simulaattori tulkitsee käskyt" data-testid="sim-badge">
          Simulaattoritila – sääntöpohjainen, ei oikea tekoäly
        </div>
      )}
      <div className="flex-1 overflow-auto space-y-2 p-2 text-sm" data-testid="chat-log">
        {chat.length === 0 && (
          <p className="text-slate-500 text-xs">Esim. ”Suunnittele 60 m² mökki, kaksi makuuhuonetta ja sauna, VAARA 202 × 260.” AI käyttää vain palvelimen validoituja työkaluja.</p>
        )}
        {chat.map((m) => (
          <div key={m.id} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block rounded px-2 py-1 max-w-[95%] text-left whitespace-pre-wrap ${m.role === "user" ? "bg-emerald-100" : m.role === "system" ? "bg-red-100 text-red-900" : "bg-slate-100"}`}>{m.text}</div>
            {m.tools?.map((t, i) => (
              <div key={i} className={`text-[10px] ${t.ok ? "text-slate-500" : "text-red-700"}`} data-testid="tool-call">
                ⚙ {t.name}{t.ok ? "" : " (epäonnistui)"}{t.result_summary ? `: ${t.result_summary}` : ""}
              </div>
            ))}
            {m.pending?.map((p, i) => (
              <div key={`p${i}`} className="mt-1 border border-amber-400 bg-amber-50 rounded p-1 text-xs text-left">
                <div>🔒 {p.reason ?? "Muutos koskee lukittua ominaisuutta."} <span className="text-slate-500">({p.name})</span></div>
                <button disabled={busy} onClick={() => void approve(m.id, i)} className="mt-1 bg-amber-600 text-white rounded px-2 py-0.5 disabled:opacity-50">Hyväksy muutos</button>
              </div>
            ))}
          </div>
        ))}
        {busy && <div className="text-xs text-slate-500">Käsitellään…</div>}
        <div ref={end} />
      </div>
      <div className="border-t p-2 flex gap-1 items-end">
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} placeholder={mock ? "Chat vaatii palvelimen" : "Kirjoita käsky…"}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          className="flex-1 border rounded px-2 py-1 text-sm resize-none" />
        <div className="flex flex-col gap-1">
          <button title={voice.supported ? "Puheohjaus (fi-FI)" : "Selain ei tue puheentunnistusta – kirjoita käsky"} disabled={!voice.supported}
            onClick={voice.toggle} className={`border rounded px-2 py-1 text-sm disabled:opacity-40 ${voice.listening ? "bg-red-100" : ""}`}>🎤</button>
          <button onClick={send} disabled={busy} className="border rounded px-2 py-1 text-sm bg-emerald-700 text-white disabled:opacity-50">Lähetä</button>
        </div>
      </div>
    </div>
  );
}

function Projects() {
  const { projects, projectId, loadProject, createProject, role } = useStore();
  const [name, setName] = useState("");
  const [tpl, setTpl] = useState<"test_building" | "empty">("test_building");
  const canCreate = role !== "viewer";
  return (
    <div className="p-2 text-sm space-y-1">
      {projects.map((p) => (
        <button key={p.id} onClick={() => loadProject(p.id)} className={`block w-full text-left px-2 py-1 rounded hover:bg-slate-100 ${p.id === projectId ? "bg-emerald-50 font-medium" : ""}`}>
          {p.name}{p.current_version != null && <span className="text-xs text-slate-400"> · v{p.current_version}</span>}
        </button>
      ))}
      {!projects.length && <p className="text-slate-500">Ei projekteja.</p>}
      {canCreate && (
        <div className="pt-1 space-y-1">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Uusi projekti" aria-label="Uuden projektin nimi" className="w-full border rounded px-1 py-0.5" />
          <div className="flex gap-1">
            <select value={tpl} onChange={(e) => setTpl(e.target.value as "test_building" | "empty")} aria-label="Pohja" className="flex-1 border rounded px-1 py-0.5">
              <option value="test_building">Testirakennus §17</option>
              <option value="empty">Tyhjä</option>
            </select>
            <button className="border rounded px-2" onClick={() => { if (name.trim()) { void createProject(name.trim(), tpl); setName(""); } }}>Luo</button>
          </div>
        </div>
      )}
    </div>
  );
}

function Templates() {
  const { createProject, role } = useStore();
  const items = [
    { n: "Testirakennus §17 (6 × 8 m)", t: "test_building" as const, on: role !== "viewer" },
    { n: "Tyhjä projekti", t: "empty" as const, on: role !== "viewer" },
    { n: "Sauna", on: false }, { n: "Mökki", on: false }, { n: "Vierasmaja", on: false }, { n: "Autotalli", on: false },
  ];
  return (
    <div className="p-2 text-sm space-y-1">
      <p className="text-xs text-slate-500">Mallikirjasto (paikkamerkki): parametriset mallit lisätään myöhemmin.</p>
      {items.map((i) => (
        <button key={i.n} disabled={!i.on} onClick={() => i.t && createProject(i.n, i.t)}
          className="block w-full text-left px-2 py-1 border rounded disabled:opacity-40 hover:bg-slate-50">{i.n}{!i.on && " (tulossa)"}</button>
      ))}
    </div>
  );
}

function History() {
  const { versions, undo, redo, busy, canUndo, canRedo, restoreVersion, role } = useStore();
  const canEdit = role !== "viewer";
  return (
    <div className="p-2 text-sm space-y-2">
      <div className="flex gap-2">
        <button className="border rounded px-2 py-1 disabled:opacity-40" disabled={busy || !canUndo || !canEdit} onClick={() => undo()}>↶ Kumoa</button>
        <button className="border rounded px-2 py-1 disabled:opacity-40" disabled={busy || !canRedo || !canEdit} onClick={() => redo()}>↷ Palauta</button>
      </div>
      <p className="text-xs text-slate-500">Muutokset tallentuvat palvelimelle automaattisesti jokaisen työkalukutsun yhteydessä. Versio palautetaan uutena versiona (kumottavissa).</p>
      <ol className="text-xs space-y-0.5 max-h-96 overflow-auto" data-testid="versions">
        {versions.map((v) => (
          <li key={v.version} className={`border-b py-0.5 flex items-start gap-1 ${v.current ? "bg-emerald-50" : ""} ${v.undone ? "opacity-50" : ""}`}>
            <span className="flex-1">
              <b>v{v.version}</b> {v.source === "ai" ? "🤖 " : ""}{v.summary ?? v.tool ?? ""}{v.undone ? " (kumottu)" : ""}
              <span className="block text-slate-400">{v.created_at ? new Date(v.created_at).toLocaleString("fi-FI") : ""}</span>
            </span>
            {v.current ? <span className="text-emerald-700">nykyinen</span> : canEdit && (
              <button disabled={busy} onClick={() => void restoreVersion(v.version)} className="border rounded px-1 disabled:opacity-40">Palauta</button>
            )}
          </li>
        ))}
        {!versions.length && <li className="text-slate-500">Ei versioita.</li>}
      </ol>
    </div>
  );
}

export default function LeftPanel() {
  const [tab, setTab] = useState<"chat" | "projects" | "templates" | "history">("chat");
  const tabs = [["chat", "Chat"], ["projects", "Projektit"], ["templates", "Mallit"], ["history", "Historia"]] as const;
  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex border-b text-sm">
        {tabs.map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`flex-1 py-2 ${tab === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{l}</button>
        ))}
      </div>
      <div className="flex-1 min-h-0 overflow-auto">
        {tab === "chat" && <Chat />}
        {tab === "projects" && <Projects />}
        {tab === "templates" && <Templates />}
        {tab === "history" && <History />}
      </div>
    </div>
  );
}

"use client";
import { t as tr, fmtDateIso, speechLang } from "@/i18n";
import { useEffect, useRef, useState } from "react";
import { useStore } from "@/lib/store";
import TemplatesTab from "./Templates";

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
    r.lang = speechLang(); r.interimResults = false;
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
        <div className="bg-amber-100 text-amber-900 text-xs px-2 py-1 border-b" title={tr("chat.sim_title")} data-testid="sim-badge">
          {tr("chat.sim")}
        </div>
      )}
      <div className="flex-1 overflow-auto space-y-2 p-2 text-sm" data-testid="chat-log">
        {chat.length === 0 && (
          <p className="text-slate-500 text-xs">{tr("chat.hint")}</p>
        )}
        {chat.map((m) => (
          <div key={m.id} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block rounded px-2 py-1 max-w-[95%] text-left whitespace-pre-wrap ${m.role === "user" ? "bg-emerald-100" : m.role === "system" ? "bg-red-100 text-red-900" : "bg-slate-100"}`}>{m.text}</div>
            {m.tools?.map((t, i) => (
              <div key={i} className={`text-[10px] ${t.ok ? "text-slate-500" : "text-red-700"}`} data-testid="tool-call">
                ⚙ {t.name}{t.ok ? "" : ` (${tr("chat.failed")})`}{t.result_summary ? `: ${t.result_summary}` : ""}
              </div>
            ))}
            {m.pending?.map((p, i) => (
              <div key={`p${i}`} className="mt-1 border border-amber-400 bg-amber-50 rounded p-1 text-xs text-left">
                <div>🔒 {p.reason ?? tr("chat.locked_default")} <span className="text-slate-500">({p.name})</span></div>
                <button disabled={busy} onClick={() => void approve(m.id, i)} className="mt-1 bg-amber-600 text-white rounded px-2 py-0.5 disabled:opacity-50">{tr("common.approve_change")}</button>
              </div>
            ))}
          </div>
        ))}
        {busy && <div className="text-xs text-slate-500">{tr("common.processing")}</div>}
        <div ref={end} />
      </div>
      <div className="border-t p-2 flex gap-1 items-end">
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} placeholder={mock ? tr("chat.needs_server") : tr("chat.placeholder")}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          className="flex-1 border rounded px-2 py-1 text-sm resize-none" />
        <div className="flex flex-col gap-1">
          <button title={voice.supported ? tr("chat.voice", { lang: speechLang() }) : tr("chat.voice_unsupported")} disabled={!voice.supported}
            onClick={voice.toggle} className={`border rounded px-2 py-1 text-sm disabled:opacity-40 ${voice.listening ? "bg-red-100" : ""}`}>🎤</button>
          <button onClick={send} disabled={busy} className="border rounded px-2 py-1 text-sm bg-emerald-700 text-white disabled:opacity-50">{tr("common.send")}</button>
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
      {!projects.length && <p className="text-slate-500">{tr("proj.none")}</p>}
      {canCreate && (
        <div className="pt-1 space-y-1">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder={tr("proj.new")} aria-label={tr("proj.new_name")} className="w-full border rounded px-1 py-0.5" />
          <div className="flex gap-1">
            <select value={tpl} onChange={(e) => setTpl(e.target.value as "test_building" | "empty")} aria-label={tr("proj.template")} className="flex-1 border rounded px-1 py-0.5">
              <option value="test_building">{tr("proj.test_building")}</option>
              <option value="empty">{tr("proj.empty")}</option>
            </select>
            <button className="border rounded px-2" onClick={() => { if (name.trim()) { void createProject(name.trim(), tpl); setName(""); } }}>{tr("common.create")}</button>
          </div>
        </div>
      )}
    </div>
  );
}

function History() {
  const { versions, undo, redo, busy, canUndo, canRedo, restoreVersion, role } = useStore();
  const canEdit = role !== "viewer";
  return (
    <div className="p-2 text-sm space-y-2">
      <div className="flex gap-2">
        <button className="border rounded px-2 py-1 disabled:opacity-40" disabled={busy || !canUndo || !canEdit} onClick={() => undo()}>↶ {tr("common.undo")}</button>
        <button className="border rounded px-2 py-1 disabled:opacity-40" disabled={busy || !canRedo || !canEdit} onClick={() => redo()}>↷ {tr("common.redo")}</button>
      </div>
      <p className="text-xs text-slate-500">{tr("hist.hint")}</p>
      <ol className="text-xs space-y-0.5 max-h-96 overflow-auto" data-testid="versions">
        {versions.map((v) => (
          <li key={v.version} className={`border-b py-0.5 flex items-start gap-1 ${v.current ? "bg-emerald-50" : ""} ${v.undone ? "opacity-50" : ""}`}>
            <span className="flex-1">
              <b>v{v.version}</b> {v.source === "ai" ? "🤖 " : ""}{v.summary ?? v.tool ?? ""}{v.undone ? ` (${tr("hist.undone")})` : ""}
              <span className="block text-slate-400">{v.created_at ? fmtDateIso(v.created_at, true) : ""}</span>
            </span>
            {v.current ? <span className="text-emerald-700">{tr("hist.current")}</span> : canEdit && (
              <button disabled={busy} onClick={() => void restoreVersion(v.version)} className="border rounded px-1 disabled:opacity-40">{tr("hist.restore")}</button>
            )}
          </li>
        ))}
        {!versions.length && <li className="text-slate-500">{tr("hist.none")}</li>}
      </ol>
    </div>
  );
}

export default function LeftPanel() {
  const [tab, setTab] = useState<"chat" | "projects" | "templates" | "history">("chat");
  const tabs = (["chat", "projects", "templates", "history"] as const).map((k) => [k, tr(`left.${k}`)] as const);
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
        {tab === "templates" && <TemplatesTab />}
        {tab === "history" && <History />}
      </div>
    </div>
  );
}

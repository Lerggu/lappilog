"use client";
import { t } from "@/i18n";
import { create } from "zustand";
import { ApiError, FORCE_MOCK, realBackend, setToken, type Backend } from "./api";
import { mockBackend } from "./mock";
import type {
  BuildingSpec, ChatToolCall, GeneratedModel, Library, Materials, PendingApproval, Project, Role, ToolName,
  VersionEntry, ViewTab,
} from "@/types";
import libraryFx from "@/fixtures/library_vaara.json";

export interface ChatMsg {
  id: number; role: "user" | "assistant" | "system"; text: string;
  tools?: ChatToolCall[]; pending?: PendingApproval[]; mode?: "claude" | "simulator";
}
export type Selection = { kind: "log" | "wall" | "opening" | "terrace" | "room" | "fixture" | "member"; id: string } | null;
export interface ConfirmDialog { title: string; message: string; confirmLabel: string; danger?: boolean; onConfirm: () => void | Promise<void> }
/** Kalusteen sijoitus 2D-pohjassa: valittu tuote odottaa klikkausta pohjakuvassa. */
export interface Placing { kind: "chimney" | "sauna_heater" | "sauna_bench"; product_ref: string | null; room_id: string | null; label: string }
export interface PendingLock { tool: ToolName; args: Record<string, unknown>; message: string }

interface State {
  backend: Backend;
  mock: boolean;
  needsLogin: boolean;
  ready: boolean;
  projects: Project[];
  projectId: string | null;
  projectName: string;
  spec: BuildingSpec | null;
  model: GeneratedModel | null;
  materials: Materials | null;
  library: Library | null;
  versions: VersionEntry[];
  selection: Selection;
  tab: ViewTab;
  colorMode: "wall" | "course";
  showRoof: boolean;
  /** Kattorakenteen (ristikot, parret, orret) näyttö 3D:ssä; käyttäjän pilarit ja palkit näkyvät aina. */
  showStructure: boolean;
  errorCode: string | null;
  explode: number;
  busy: boolean;
  notice: string | null;
  error: string | null;
  chat: ChatMsg[];
  pendingLock: PendingLock | null;
  dialog: ConfirmDialog | null;
  role: Role | null;
  version: number | null;
  canUndo: boolean;
  canRedo: boolean;
  materialsLoading: boolean;
  chatMode: "claude" | "simulator" | null;
  placing: Placing | null;
  /** Pilarin/palkin lisäys pohjakuvassa klikkaamalla. */
  structTool: "column" | "beam" | null;
  setStructTool(v: "column" | "beam" | null): void;
  setPlacing(p: Placing | null): void;
  createFromTemplate(name: string, templateId: string, params?: Record<string, number | string>): Promise<boolean>;
  init(): Promise<void>;
  login(email: string, password: string): Promise<void>;
  loadProject(id: string): Promise<void>;
  createProject(name: string, template: "test_building" | "empty"): Promise<void>;
  runTool(tool: ToolName, args: Record<string, unknown>, opts?: { lockedEntity?: { locked: boolean } | null }): Promise<boolean>;
  confirmLock(): Promise<void>;
  cancelLock(): void;
  restoreVersion(n: number): Promise<void>;
  approve(msgId: number, index: number): Promise<void>;
  refreshMaterials(): Promise<void>;
  undo(): Promise<void>;
  redo(): Promise<void>;
  sendChat(text: string): Promise<void>;
  select(sel: Selection): void;
  setTab(t: ViewTab): void;
  setColorMode(m: "wall" | "course"): void;
  setShowRoof(v: boolean): void;
  setShowStructure(v: boolean): void;
  reportError(e: unknown): void;
  ask(d: ConfirmDialog): void;
  closeDialog(): void;
  reload(): Promise<void>;
  setExplode(v: number): void;
  dismiss(): void;
}

let msgId = 1;

/** Työkaluvastauksen info-issuet (esim. FOOTPRINT_CLEARED) ilmoituksena. */
export function toolIssueNotice(issues: { code: string; message: string; severity?: string }[] | undefined): string | null {
  const m = (issues ?? []).filter((i) => i.code === "FOOTPRINT_CLEARED").map((i) => i.message);
  return m.length ? m.join(" ") : null;
}

function errText(e: unknown): string {
  return e instanceof ApiError ? e.message : e instanceof Error ? e.message : t("err.unknown");
}

type Applicable = { spec: BuildingSpec; model: GeneratedModel; version: number; can_undo?: boolean; can_redo?: boolean; summary?: string };

export const useStore = create<State>((set, get) => {
  let matSeq = 0;
  let refreshTimer: ReturnType<typeof setTimeout> | null = null;

  /** Päivittää spekin ja mallin suoraan vastauksesta (ei lisähakuja); materiaalit ja versiolista haetaan viiveellä. */
  const apply = (r: Applicable) => {
    set((s) => ({
      spec: r.spec, model: r.model, version: r.version,
      canUndo: r.can_undo ?? s.canUndo, canRedo: r.can_redo ?? s.canRedo,
      notice: r.summary && !s.mock ? r.summary : s.notice,
    }));
    if (refreshTimer) clearTimeout(refreshTimer);
    set({ materialsLoading: true });
    refreshTimer = setTimeout(() => {
      void get().refreshMaterials();
      const id = get().projectId;
      if (id) get().backend.getVersions(id).then((versions) => set({ versions })).catch(() => {});
    }, 350);
  };

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) set({ needsLogin: true });
    set({ error: errText(e), errorCode: e instanceof ApiError ? e.code : null });
  };

  return {
    backend: realBackend, mock: false, needsLogin: false, ready: false, projects: [], projectId: null, projectName: "",
    spec: null, model: null, materials: null, library: null, versions: [], selection: null, tab: "3d",
    colorMode: "wall", showRoof: true, showStructure: true, errorCode: null, explode: 0, busy: false, notice: null, error: null, chat: [], pendingLock: null, dialog: null,
    role: null, version: null, canUndo: false, canRedo: false, materialsLoading: false, chatMode: null, placing: null, structTool: null,
    setStructTool(structTool) { set({ structTool, placing: null }); if (structTool) set({ tab: "plan" }); },
    setPlacing(placing) { set({ placing }); if (placing) set({ tab: "plan" }); },

    async refreshMaterials() {
      const { projectId, backend } = get();
      if (!projectId) return;
      const seq = ++matSeq;
      set({ materialsLoading: true });
      try {
        const m = await backend.getMaterials(projectId);
        if (seq === matSeq) set({ materials: m });
      } catch (e) {
        if (seq === matSeq) { set({ materials: null }); if (e instanceof ApiError && e.status === 401) set({ needsLogin: true }); }
      } finally { if (seq === matSeq) set({ materialsLoading: false }); }
    },

    async init() {
      if (get().ready) return;
      let backend: Backend = realBackend;
      if (FORCE_MOCK) backend = mockBackend;
      else {
        try {
          const projects = await realBackend.listProjects();
          set({ projects });
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) {
            set({ needsLogin: true, ready: true });
            return;
          }
          backend = mockBackend; // palvelin ei tavoitettavissa
        }
      }
      set({ backend, mock: backend.mock });
      const projects = backend.mock ? await backend.listProjects() : get().projects;
      set({ projects, ready: true });
      if (projects.length) await get().loadProject(projects[0].id);
    },

    async login(email, password) {
      try {
        const { token } = await realBackend.login(email, password);
        setToken(token);
        set({ needsLogin: false, ready: false, error: null });
        await get().init();
      } catch (e) { fail(e); }
    },

    async loadProject(id) {
      const { backend } = get();
      set({ busy: true, error: null, errorCode: null, selection: null, chat: [], chatMode: null, placing: null });
      try {
        const [detail, model] = await Promise.all([backend.getProject(id), backend.getModel(id)]);
        let library: Library;
        try { library = await backend.getLibrary(detail.spec.manufacturer); }
        catch { library = libraryFx as unknown as Library; }
        let versions: VersionEntry[] = [];
        try { versions = await backend.getVersions(id); } catch { /* ok */ }
        set({
          projectId: id, projectName: detail.project.name, spec: detail.spec, model, materials: null, library, versions,
          role: detail.role, version: detail.version, canUndo: detail.can_undo, canRedo: detail.can_redo,
          notice: backend.mock ? "mock" : null,
        });
        void get().refreshMaterials();
      } catch (e) { fail(e); } finally { set({ busy: false }); }
    },

    async createProject(name, template) {
      set({ busy: true });
      try {
        const p = await get().backend.createProject(name, template);
        set({ projects: await get().backend.listProjects() });
        await get().loadProject(p.id);
      } catch (e) { fail(e); } finally { set({ busy: false }); }
    },

    async createFromTemplate(name, templateId, params) {
      set({ busy: true, error: null });
      try {
        const p = await get().backend.createProjectFromTemplate(name, templateId, params);
        set({ projects: await get().backend.listProjects() });
        await get().loadProject(p.id);
        return true;
      } catch (e) { fail(e); return false; } finally { set({ busy: false }); }
    },

    async runTool(tool, args, opts) {
      const { projectId, backend } = get();
      if (!projectId) return false;
      if (opts?.lockedEntity?.locked && !args.confirm_locked) {
        set({ pendingLock: { tool, args, message: t("lock.confirm") } });
        return false;
      }
      set({ busy: true, error: null });
      try {
        const r = await backend.callTool(projectId, tool, args);
        apply(r);
        const note = toolIssueNotice(r.issues);
        if (note && !get().mock) set({ notice: [r.summary, note].filter(Boolean).join(" – ") });
        return true;
      } catch (e) {
        if (e instanceof ApiError && e.isLocked) {
          set({ pendingLock: { tool, args, message: e.message } });
        } else fail(e);
        return false;
      } finally { set({ busy: false }); }
    },

    async confirmLock() {
      const p = get().pendingLock;
      if (!p) return;
      set({ pendingLock: null });
      await get().runTool(p.tool, { ...p.args, confirm_locked: true });
    },
    cancelLock() { set({ pendingLock: null }); },

    async undo() {
      const { projectId, backend, canUndo } = get();
      if (!projectId || !canUndo) return;
      set({ busy: true, error: null });
      try { apply(await backend.undo(projectId)); } catch (e) { fail(e); } finally { set({ busy: false }); }
    },
    async redo() {
      const { projectId, backend, canRedo } = get();
      if (!projectId || !canRedo) return;
      set({ busy: true, error: null });
      try { apply(await backend.redo(projectId)); } catch (e) { fail(e); } finally { set({ busy: false }); }
    },
    async restoreVersion(n) {
      const { projectId, backend } = get();
      if (!projectId) return;
      set({ busy: true, error: null });
      try { apply(await backend.restoreVersion(projectId, n)); } catch (e) { fail(e); } finally { set({ busy: false }); }
    },

    async sendChat(text) {
      const { projectId, backend } = get();
      if (!projectId || !text.trim()) return;
      set((s) => ({ chat: [...s.chat, { id: msgId++, role: "user", text }], busy: true, error: null }));
      try {
        const r = await backend.chat(projectId, text);
        apply({ ...r, can_undo: r.can_undo ?? (r.tool_calls.some((t) => t.ok) ? true : undefined) });
        set((s) => ({
          chatMode: r.mode,
          chat: [...s.chat, { id: msgId++, role: "assistant", text: r.reply, tools: r.tool_calls, pending: r.pending_approvals, mode: r.mode }],
        }));
      } catch (e) {
        set((s) => ({ chat: [...s.chat, { id: msgId++, role: "system", text: errText(e) }] }));
        fail(e);
      } finally { set({ busy: false }); }
    },

    /** Hyväksyy chatin ehdottaman lukitun muutoksen: sama työkalukutsu uudelleen confirm_locked: true. */
    async approve(msgId, index) {
      const msg = get().chat.find((m) => m.id === msgId);
      const p = msg?.pending?.[index];
      if (!p) return;
      const ok = await get().runTool(p.name as ToolName, { ...p.args, confirm_locked: true });
      if (ok) set((s) => ({ chat: s.chat.map((m) => (m.id === msgId ? { ...m, pending: m.pending?.filter((_, i) => i !== index) } : m)) }));
    },

    select(selection) { set({ selection }); },
    setTab(tab) { set({ tab }); },
    setColorMode(colorMode) { set({ colorMode }); },
    setShowRoof(showRoof) { set({ showRoof }); },
    setShowStructure(showStructure) { set({ showStructure }); },
    reportError(e) { fail(e); },
    ask(dialog) { set({ dialog }); },
    closeDialog() { set({ dialog: null }); },
    async reload() { const id = get().projectId; set({ error: null, errorCode: null }); if (id) await get().loadProject(id); },
    setExplode(explode) { set({ explode }); },
    dismiss() { set({ error: null, errorCode: null }); },
  };
});

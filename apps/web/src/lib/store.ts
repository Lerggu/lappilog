"use client";
import { create } from "zustand";
import { ApiError, FORCE_MOCK, realBackend, setToken, type Backend } from "./api";
import { mockBackend } from "./mock";
import type {
  BuildingSpec, GeneratedModel, Library, Materials, Project, ToolName, ToolResult, VersionEntry, ViewTab,
} from "@/types";
import libraryFx from "@/fixtures/library_vaara.json";

export interface ChatMsg { id: number; role: "user" | "assistant" | "system"; text: string; tools?: string[] }
export type Selection = { kind: "log" | "wall" | "opening"; id: string } | null;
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
  explode: number;
  busy: boolean;
  notice: string | null;
  error: string | null;
  chat: ChatMsg[];
  pendingLock: PendingLock | null;
  undoDepth: number;
  redoDepth: number;
  init(): Promise<void>;
  login(email: string, password: string): Promise<void>;
  loadProject(id: string): Promise<void>;
  createProject(name: string, template: "test_building" | "empty"): Promise<void>;
  runTool(tool: ToolName, args: Record<string, unknown>, opts?: { lockedEntity?: { locked: boolean } | null }): Promise<boolean>;
  confirmLock(): Promise<void>;
  cancelLock(): void;
  undo(): Promise<void>;
  redo(): Promise<void>;
  sendChat(text: string): Promise<void>;
  select(sel: Selection): void;
  setTab(t: ViewTab): void;
  setColorMode(m: "wall" | "course"): void;
  setExplode(v: number): void;
  dismiss(): void;
}

let msgId = 1;

function errText(e: unknown): string {
  return e instanceof ApiError ? e.message : e instanceof Error ? e.message : "Tuntematon virhe";
}

export const useStore = create<State>((set, get) => {
  const apply = async (r: { spec: BuildingSpec; model: GeneratedModel }) => {
    set({ spec: r.spec, model: r.model });
    const id = get().projectId;
    if (!id) return;
    try { set({ materials: await get().backend.getMaterials(id) }); } catch { /* materiaalit saattavat puuttua */ }
    try { set({ versions: await get().backend.getVersions(id) }); } catch { /* ei kriittinen */ }
  };

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) set({ needsLogin: true });
    set({ error: errText(e) });
  };

  return {
    backend: realBackend, mock: false, needsLogin: false, ready: false, projects: [], projectId: null, projectName: "",
    spec: null, model: null, materials: null, library: null, versions: [], selection: null, tab: "3d",
    colorMode: "wall", explode: 0, busy: false, notice: null, error: null, chat: [], pendingLock: null,
    undoDepth: 0, redoDepth: 0,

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
      set({ busy: true, error: null, selection: null, undoDepth: 0, redoDepth: 0 });
      try {
        const [detail, model] = await Promise.all([backend.getProject(id), backend.getModel(id)]);
        let materials: Materials | null = null;
        try { materials = await backend.getMaterials(id); } catch { /* ok */ }
        let library: Library;
        try { library = await backend.getLibrary(detail.spec.manufacturer); }
        catch { library = libraryFx as unknown as Library; }
        let versions: VersionEntry[] = [];
        try { versions = await backend.getVersions(id); } catch { /* ok */ }
        set({
          projectId: id, projectName: detail.project.name, spec: detail.spec, model, materials, library, versions,
          notice: backend.mock ? "mock" : null,
        });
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

    async runTool(tool, args, opts) {
      const { projectId, backend } = get();
      if (!projectId) return false;
      if (opts?.lockedEntity?.locked && !args.confirm_locked) {
        set({ pendingLock: { tool, args, message: "Tämä ominaisuus on lukittu. Haluatko varmasti muuttaa sitä?" } });
        return false;
      }
      set({ busy: true, error: null });
      try {
        const r: ToolResult = await backend.callTool(projectId, tool, args);
        await apply(r);
        set((s) => ({ undoDepth: s.undoDepth + 1, redoDepth: 0 }));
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
      const { projectId, backend } = get();
      if (!projectId) return;
      set({ busy: true, error: null });
      try {
        await apply(await backend.undo(projectId));
        set((s) => ({ undoDepth: Math.max(0, s.undoDepth - 1), redoDepth: s.redoDepth + 1 }));
      } catch (e) { fail(e); } finally { set({ busy: false }); }
    },
    async redo() {
      const { projectId, backend } = get();
      if (!projectId) return;
      set({ busy: true, error: null });
      try {
        await apply(await backend.redo(projectId));
        set((s) => ({ redoDepth: Math.max(0, s.redoDepth - 1), undoDepth: s.undoDepth + 1 }));
      } catch (e) { fail(e); } finally { set({ busy: false }); }
    },

    async sendChat(text) {
      const { projectId, backend } = get();
      if (!projectId || !text.trim()) return;
      set((s) => ({ chat: [...s.chat, { id: msgId++, role: "user", text }], busy: true, error: null }));
      try {
        const r = await backend.chat(projectId, text);
        await apply(r);
        set((s) => ({
          chat: [...s.chat, { id: msgId++, role: "assistant", text: r.reply, tools: r.tool_calls.map((t) => t.result_summary ? `${t.name}: ${t.result_summary}` : t.name) }],
          undoDepth: s.undoDepth + (r.tool_calls.length ? 1 : 0),
        }));
      } catch (e) {
        set((s) => ({ chat: [...s.chat, { id: msgId++, role: "system", text: errText(e) }] }));
        fail(e);
      } finally { set({ busy: false }); }
    },

    select(selection) { set({ selection }); },
    setTab(tab) { set({ tab }); },
    setColorMode(colorMode) { set({ colorMode }); },
    setExplode(explode) { set({ explode }); },
    dismiss() { set({ error: null }); },
  };
});

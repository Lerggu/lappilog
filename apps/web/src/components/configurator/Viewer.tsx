"use client";
import dynamic from "next/dynamic";
import { Component, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { t } from "@/i18n";
import { VIEW_PRESETS, type CfgState, type ViewPreset } from "@/lib/configurator";
import { allWalls, profileWidth } from "@/lib/geometry";
import { useStore } from "@/lib/store";
import type { Library } from "@/types";
import libraryFx from "@/fixtures/library_vaara.json";
import type { FoundationUi } from "../FoundationControls";
import Plan2D from "../Plan2D";

const View3D = dynamic(() => import("../View3D"), { ssr: false, loading: () => <div className="p-4 text-sm text-slate-500">…</div> });
const SceneView = dynamic(() => import("../scene/SceneView"), { ssr: false, loading: () => <div className="p-4 text-sm text-slate-500">…</div> });
const LIB = libraryFx as unknown as Library;

let webglCache: boolean | null = null;
function detectWebgl(): boolean {
  if (webglCache != null) return webglCache;
  try {
    const c = document.createElement("canvas");
    webglCache = !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch { webglCache = false; }
  return webglCache;
}
const noSub = () => () => {};

class Boundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

const chip = (on: boolean) => `shrink-0 rounded-full border px-2.5 py-1 text-xs whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)] ${on ? "bg-[var(--brand-primary,#047857)] text-[var(--brand-on-primary,#fff)] border-transparent" : "bg-white border-slate-300 hover:border-slate-500"}`;

/** Leikkausnäkymän korkeus (mm): seinät näytetään noin ikkunalaudan yläpuolelle asti, jolloin huoneet, lauteet ja kiuas näkyvät. */
const CUT_Z_MM = 1300;

/** 3D-esikatselu (olemassa oleva View3D) ja pohjakuva samasta mallista (store), kuvakulmat ja kytkimet. WebGL puuttuu → pohja ja mitat. */
export default function Viewer({ st, slug, foundation }: { st: CfgState; slug: string; foundation: FoundationUi }) {
  const webgl = useSyncExternalStore(noSub, detectWebgl, () => true);
  const [tab, setTab] = useState<"3d" | "scene" | "plan">("3d");
  const [view, setView] = useState<{ preset: ViewPreset; nonce: number }>({ preset: "corner", nonce: 0 });
  const [dims, setDims] = useState(true);
  const [human, setHuman] = useState(false);
  const [roofMode, setRoofMode] = useState<"on" | "aside" | "off">("on");
  const [cut, setCut] = useState(false);
  const [structure, setStructure] = useState(true);
  const hasStructure = st.model.structure?.members.some((m) => m.source === "roof") ?? false;

  useEffect(() => {
    useStore.setState({ spec: st.spec, model: st.model, library: LIB, projectId: null, projectName: "", role: "viewer", ready: true, selection: null, placing: null, mock: false, canUndo: false, canRedo: false, needsLogin: false });
  }, [st.spec, st.model]);

  const geo = useMemo(() => {
    const ext = allWalls(st.spec).filter((w) => w.kind === "exterior");
    if (!ext.length) return null;
    const thk = profileWidth(LIB, ext[0].profile_id);
    const xs = ext.flatMap((w) => [w.start.x, w.end.x]), ys = ext.flatMap((w) => [w.start.y, w.end.y]);
    const bounds = { minX: Math.min(...xs) - thk / 2, maxX: Math.max(...xs) + thk / 2, minY: Math.min(...ys) - thk / 2, maxY: Math.max(...ys) + thk / 2 };
    const height = Math.max(0, ...st.model.walls.map((w) => w.top_z_mm));
    return { bounds, dims: { width_mm: bounds.maxX - bounds.minX, depth_mm: bounds.maxY - bounds.minY, height_mm: height } };
  }, [st.spec, st.model]);

  const plan = <div className="absolute inset-0"><Plan2D /></div>;
  const use3d = tab === "3d" && webgl;
  return (
    <div className="flex h-full min-h-0 flex-col bg-white" data-testid="cfg-viewer">
      <div className="flex items-center gap-1.5 overflow-x-auto border-b px-2 py-1.5" role="toolbar" aria-label={t("cfg.views")}>
        {webgl && (["3d", "scene", "plan"] as const).map((k) => <button key={k} type="button" data-testid={`cfg-tab-${k}`} aria-pressed={tab === k} className={chip(tab === k)} onClick={() => setTab(k)}>{t(k === "3d" ? "cfg.tab_3d" : k === "scene" ? "tab.scene" : "cfg.tab_plan")}</button>)}
        {use3d && <span className="mx-1 h-4 w-px shrink-0 bg-slate-300" aria-hidden />}
        {use3d && VIEW_PRESETS.map((p) => (
          <button key={p} type="button" data-testid={`cfg-view-${p}`} aria-pressed={view.preset === p} className={chip(view.preset === p)} onClick={() => setView((v) => ({ preset: p, nonce: v.nonce + 1 }))}>{t(`cfg.view.${p}`)}</button>
        ))}
        {use3d && <span className="mx-1 h-4 w-px shrink-0 bg-slate-300" aria-hidden />}
        {use3d && <button type="button" data-testid="cfg-toggle-dims" aria-pressed={dims} className={chip(dims)} onClick={() => setDims((v) => !v)}>{t("cfg.toggle_dims")}</button>}
        {use3d && <button type="button" data-testid="cfg-toggle-human" aria-pressed={human} className={chip(human)} onClick={() => setHuman((v) => !v)}>{t("cfg.toggle_human")}</button>}
        {use3d && <button type="button" data-testid="cfg-toggle-roof-aside" aria-pressed={roofMode === "aside" && !cut} className={chip(roofMode === "aside" && !cut)} onClick={() => { setCut(false); setRoofMode((m) => (m === "aside" ? "on" : "aside")); }}>{t("cfg.toggle_roof_aside")}</button>}
        {use3d && <button type="button" data-testid="cfg-toggle-roof" aria-pressed={roofMode === "off" && !cut} className={chip(roofMode === "off" && !cut)} onClick={() => { setCut(false); setRoofMode((m) => (m === "off" ? "on" : "off")); }}>{t("cfg.toggle_roof_off")}</button>}
        {use3d && hasStructure && <button type="button" data-testid="cfg-toggle-structure" aria-pressed={structure} className={chip(structure)} onClick={() => setStructure((v) => !v)}>{t("cfg.toggle_structure")}</button>}
        {use3d && <button type="button" data-testid="cfg-toggle-cut" aria-pressed={cut} className={chip(cut)} onClick={() => setCut((v) => !v)}>{t("cfg.toggle_cut")}</button>}
      </div>
      <div className="relative min-h-0 flex-1" role={tab === "scene" ? "group" : "img"} aria-label={t("cfg.model_label")} data-testid="cfg-canvas" data-view={view.preset}>
        {tab === "scene" && webgl ? (
          <Boundary fallback={plan}><div className="absolute inset-0"><SceneView storageKey={`cfg:${slug}`} foundation={foundation} /></div></Boundary>
        ) : use3d ? (
          <Boundary fallback={<>{plan}<p className="absolute left-2 top-2 rounded bg-amber-50 px-2 py-1 text-xs text-amber-900" role="status">{t("cfg.webgl_missing")}</p></>}>
            <div className="absolute inset-0"><View3D lowPower view={view} human={human} roofMode={roofMode} showStructure={structure} cutZ={cut ? CUT_Z_MM : null} dims={dims ? geo?.dims ?? null : null} bounds={geo?.bounds ?? null} /></div>
          </Boundary>
        ) : (
          <>{plan}{!webgl && <p className="absolute left-2 top-2 right-2 rounded bg-amber-50 px-2 py-1 text-xs text-amber-900" role="status" data-testid="cfg-nowebgl">{t("cfg.webgl_missing")}</p>}</>
        )}
      </div>
    </div>
  );
}

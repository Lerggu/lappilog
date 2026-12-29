"use client";
import { t } from "@/i18n";
import dynamic from "next/dynamic";
import { useStore } from "@/lib/store";
import type { ViewTab } from "@/types";
import Plan2D from "./Plan2D";
import SitePlan from "./SitePlan";
import Elevations from "./Elevations";
import LogDiagrams from "./LogDiagrams";
import Section from "./Section";
import Quotations from "./Quotations";
import ShareTab from "./sales/Share";

const View3D = dynamic(() => import("./View3D"), { ssr: false, loading: () => <div className="p-4 text-sm">{t("tab.loading3d")}</div> });

const SceneView = dynamic(() => import("./scene/ProjectScene"), { ssr: false, loading: () => <div className="p-4 text-sm">{t("tab.loading3d")}</div> });

const TAB_KEYS: ViewTab[] = ["3d", "plan", "site", "scene", "elevations", "section", "diagrams", "exploded", "quotations", "share"];

export default function CenterTabs() {
  const { tab, setTab, colorMode, setColorMode, explode, setExplode, model, showRoof, setShowRoof, showStructure, setShowStructure } = useStore();
  const maxCourse = model ? Math.max(0, ...model.logs.map((l) => l.course)) : 0;
  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex items-center border-b bg-white text-sm">
        {TAB_KEYS.map((k) => (
          <button key={k} onClick={() => setTab(k)} data-testid={`tab-${k}`} className={`px-3 py-2 ${tab === k ? "border-b-2 border-emerald-700 font-medium" : "text-slate-500"}`}>{t(`tab.${k}`)}</button>
        ))}
        {(tab === "3d" || tab === "exploded") && (
          <div className="ml-auto flex items-center gap-3 pr-3 text-xs">
            {model?.roof && (
              <label className="flex items-center gap-1"><input type="checkbox" checked={showRoof} onChange={(e) => setShowRoof(e.target.checked)} data-testid="roof-toggle" />{t("tab.roof")}</label>
            )}
            {model?.structure && model.structure.members.some((m) => m.source === "roof") && (
              <label className="flex items-center gap-1"><input type="checkbox" checked={showStructure} onChange={(e) => setShowStructure(e.target.checked)} data-testid="structure-toggle" />{t("struct.toggle")}</label>
            )}
            <label>{t("tab.color")}{" "}
              <select value={colorMode} onChange={(e) => setColorMode(e.target.value as "wall" | "course")} className="border rounded">
                <option value="wall">{t("tab.by_wall")}</option><option value="course">{t("tab.by_course")}</option>
              </select>
            </label>
            {tab === "exploded" && (
              <label className="flex items-center gap-1">{t("tab.explode")}
                <input type="range" min={0} max={0.3} step={0.005} value={explode} onChange={(e) => setExplode(Number(e.target.value))} />
                <span>{Math.round(explode * 1000)} {t("tab.mm_per_course")}</span>
              </label>
            )}
          </div>
        )}
      </div>
      <div className="flex-1 min-h-0 relative">
        {model && tab !== "scene" && <div className="absolute right-2 bottom-2 z-10 text-xs bg-white/90 border rounded px-2 py-0.5" data-testid="log-count">{t("tab.logs")}: {model.logs.length}</div>}
        {tab === "3d" && <div className="absolute inset-0"><View3D /></div>}
        {tab === "exploded" && <div className="absolute inset-0"><View3D exploded key={`ex-${maxCourse}`} /></div>}
        {tab === "plan" && <div className="absolute inset-0"><Plan2D /></div>}
        {tab === "site" && <div className="absolute inset-0"><SitePlan /></div>}
        {tab === "scene" && <div className="absolute inset-0"><SceneView /></div>}
        {tab === "elevations" && <div className="absolute inset-0"><Elevations /></div>}
        {tab === "section" && <div className="absolute inset-0"><Section /></div>}
        {tab === "quotations" && <div className="absolute inset-0"><Quotations /></div>}
        {tab === "share" && <div className="absolute inset-0"><ShareTab /></div>}
        {tab === "diagrams" && <div className="absolute inset-0"><LogDiagrams /></div>}
      </div>
    </div>
  );
}

"use client";
import { fmtNumber, t } from "@/i18n";
import { useMemo, useState } from "react";
import { downloadExport } from "@/lib/api";
import { useStore } from "@/lib/store";
import { allWalls, elevationExtent, fmtM3, groupLogsByWall, logElevationPolygon, polygonPoints } from "@/lib/geometry";

export default function LogDiagrams() {
  const { spec, model, projectId, backend, selection, select } = useStore();
  const [err, setErr] = useState<string | null>(null);
  const byWall = useMemo(() => groupLogsByWall(model?.logs ?? []), [model]);
  if (!spec || !model || !projectId) return null;
  const walls = allWalls(spec);
  const sorted = [...model.logs].sort((a, b) => a.number - b.number);
  const csvUrl = backend.exportUrl(projectId, "logs.csv");
  return (
    <div className="h-full overflow-auto p-3 bg-white space-y-4">
      {walls.map((w) => {
        const logs = byWall.get(w.id) ?? [];
        if (!logs.length) return null;
        const ex = elevationExtent(logs);
        const pad = 200;
        const vw = ex.maxX - ex.minX + 2 * pad, vh = ex.maxZ + 2 * pad;
        const font = Math.max(60, Math.min(vw, vh) / 30);
        return (
          <figure key={w.id} className="border rounded p-2">
            <figcaption className="text-sm font-medium mb-1">{t("diag.caption", { id: w.id })}</figcaption>
            <svg viewBox={`${ex.minX - pad} 0 ${vw} ${vh}`} className="w-full h-auto bg-slate-50">
              {logs.map((l) => {
                const poly = logElevationPolygon(l);
                const cx = l.start_mm + l.length_mm / 2, cz = l.origin.z + Math.min(l.height_mm, 200) / 2;
                const sel = selection?.kind === "log" && selection.id === l.id;
                return (
                  <g key={l.id} onClick={() => select({ kind: "log", id: l.id })} className="cursor-pointer">
                    <polygon points={polygonPoints(poly, (x) => x, (z) => ex.maxZ + pad - z)} fill={sel ? "#fde68a" : "#e8d3aa"}
                      stroke="#6b4f2a" strokeWidth={font * 0.06} />
                    {l.length_mm > font * 3 && (
                      <text x={cx} y={ex.maxZ + pad - cz} fontSize={font} textAnchor="middle" dominantBaseline="middle" fill="#222">{l.number}</text>
                    )}
                  </g>
                );
              })}
            </svg>
          </figure>
        );
      })}
      <div>
        <div className="flex items-center gap-3 mb-2">
          <h3 className="font-medium">{t("loglist.heading", { n: sorted.length })}</h3>
          {!backend.mock && (
            <button className="text-sm px-2 py-1 border rounded hover:bg-slate-100"
              onClick={() => downloadExport(csvUrl, "hirsilista.csv").catch((e) => setErr(e.message))}>
              {t("loglist.lataa_csv_export_logs_csv")}
            </button>
          )}
          {backend.mock && <span className="text-xs text-slate-500">{t("loglist.csv_lataus_vaatii_palvelimen")}</span>}
          {err && <span className="text-xs text-red-600">{err}</span>}
        </div>
        <table className="text-sm w-full border-collapse">
          <thead><tr className="text-left bg-slate-100">
            {["no", "id", "wall", "course", "length", "volume"].map((h) => <th key={h} className="px-2 py-1 border-b">{t(`diag.th_${h}`)}</th>)}
          </tr></thead>
          <tbody>
            {sorted.map((l) => (
              <tr key={l.id} onClick={() => select({ kind: "log", id: l.id })}
                className={`cursor-pointer hover:bg-amber-50 ${selection?.kind === "log" && selection.id === l.id ? "bg-amber-100" : ""}`}>
                <td className="px-2 py-0.5">{l.number}</td><td className="px-2">{l.id}</td><td className="px-2">{l.wall_id}</td>
                <td className="px-2">{l.course + 1}</td><td className="px-2">{fmtNumber(l.length_mm)}</td>
                <td className="px-2">{fmtM3(l.volume_m3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

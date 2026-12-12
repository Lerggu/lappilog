"use client";
import { useStore } from "@/lib/store";
import { DESIGN_STATUS_FI } from "@/lib/geometry";
import { MOCK_NOTICE } from "@/lib/mock";
import { downloadExport } from "@/lib/api";

export default function Header() {
  const { spec, model, projectName, mock, undo, redo, busy, backend, projectId } = useStore();
  return (
    <header className="flex flex-wrap items-center gap-2 px-3 py-1.5 border-b bg-white">
      <h1 className="font-semibold">AI Log Designer</h1>
      <span className="text-slate-500 text-sm truncate max-w-[16rem]">{projectName}</span>
      {spec && <span className="text-xs rounded px-2 py-0.5 bg-slate-200">{DESIGN_STATUS_FI[spec.status] ?? spec.status}</span>}
      <span className="text-xs rounded px-2 py-0.5 bg-red-100 text-red-800 font-medium">LUONNOS – ei tuotantoon</span>
      {mock && <span className="text-xs rounded px-2 py-0.5 bg-amber-200 text-amber-900 font-medium">{MOCK_NOTICE}</span>}
      <div className="ml-auto flex gap-1">
        <button title="Kumoa (Ctrl+Z)" disabled={busy} onClick={() => undo()} className="border rounded px-2 py-0.5 text-sm disabled:opacity-40">↶ Kumoa</button>
        <button title="Palauta (Ctrl+Shift+Z)" disabled={busy} onClick={() => redo()} className="border rounded px-2 py-0.5 text-sm disabled:opacity-40">↷ Palauta</button>
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" onClick={() => downloadExport(backend.exportUrl(projectId, "report.pdf"), "raportti.pdf").catch(() => {})}>Raportti PDF</button>
        )}
      </div>
      {model?.production_blocked && (
        <div className="basis-full text-sm bg-orange-100 border border-orange-400 text-orange-900 rounded px-2 py-1 font-medium">
          Tuotanto estetty: puuttuvia valmistajatietoja
        </div>
      )}
    </header>
  );
}

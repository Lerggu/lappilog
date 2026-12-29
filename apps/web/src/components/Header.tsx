"use client";
import { t } from "@/i18n";
import { useStore } from "@/lib/store";
import { DESIGN_STATUS_FI } from "@/lib/geometry";
import { MOCK_NOTICE } from "@/lib/mock";
import { downloadExport } from "@/lib/api";
import { ROLE_FI } from "@/lib/salesLogic";
import { LanguageSwitcher } from "@/i18n/react";

 
export default function Header() {
  const { spec, model, projectName, mock, undo, redo, busy, backend, projectId, canUndo, canRedo, role, version } = useStore();
  const canEdit = role !== "viewer";
  return (
    <header className="flex flex-wrap items-center gap-2 px-3 py-1.5 border-b bg-white">
      <h1 className="font-semibold">{t("app.title")}</h1>
      <span className="text-slate-500 text-sm truncate max-w-[16rem]">{projectName}</span>
      {spec && <span className="text-xs rounded px-2 py-0.5 bg-slate-200">{DESIGN_STATUS_FI[spec.status] ?? spec.status}</span>}
      <span className="text-xs rounded px-2 py-0.5 bg-red-100 text-red-800 font-medium">{t("header.draft")}</span>
      {mock && <span className="text-xs rounded px-2 py-0.5 bg-amber-200 text-amber-900 font-medium">{MOCK_NOTICE()}</span>}
      {version != null && !mock && <span className="text-xs text-slate-500" data-testid="version">v{version}</span>}
      {role && !mock && <span className="text-xs text-slate-500">{ROLE_FI[role]}</span>}
      <div className="ml-auto flex items-center gap-1">
        <LanguageSwitcher />
        <button title={t("header.undo_title")} disabled={busy || !canUndo || !canEdit} onClick={() => undo()} className="border rounded px-2 py-0.5 text-sm disabled:opacity-40">↶ {t("common.undo")}</button>
        <button title={t("header.redo_title")} disabled={busy || !canRedo || !canEdit} onClick={() => redo()} className="border rounded px-2 py-0.5 text-sm disabled:opacity-40">↷ {t("common.redo")}</button>
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" onClick={() => downloadExport(backend.exportUrl(projectId, "report.pdf"), t("header.report_file")).catch(() => {})}>{t("header.report_pdf")}</button>
        )}
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" title={t("header.permit_title")} data-testid="export-permit-drawings" onClick={() => downloadExport(backend.exportUrl(projectId, "permit-drawings.pdf"), t("header.permit_file")).catch(() => {})}>{t("header.permit_pdf")}</button>
        )}
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" title={t("header.ifc_title")} data-testid="export-ifc" onClick={() => downloadExport(backend.exportUrl(projectId, "model.ifc"), t("header.ifc_file")).catch(() => {})}>{t("header.ifc")}</button>
        )}
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" title={t("header.wall_title")} data-testid="export-wall-drawings" onClick={() => downloadExport(backend.exportUrl(projectId, "wall-drawings.pdf"), t("header.wall_file")).catch(() => {})}>{t("header.wall_pdf")}</button>
        )}
        {!mock && projectId && model?.structure?.preliminary && (
          <button className="border rounded px-2 py-0.5 text-sm" title={t("header.brief_title")} data-testid="export-structural-brief" onClick={() => downloadExport(backend.exportUrl(projectId, "structural-brief.pdf"), t("header.brief_file")).catch(() => {})}>{t("header.brief_pdf")}</button>
        )}
        {!mock && projectId && (
          <button className="border rounded px-2 py-0.5 text-sm" title={t("header.xlsx_title")} data-testid="export-materials-xlsx" onClick={() => downloadExport(backend.exportUrl(projectId, "materials.xlsx"), t("header.xlsx_file")).catch(() => {})}>{t("header.xlsx")}</button>
        )}
      </div>
      {model?.production_blocked && (
        <div className="basis-full text-sm bg-orange-100 border border-orange-400 text-orange-900 rounded px-2 py-1 font-medium">
          {t("header.blocked")}
        </div>
      )}
    </header>
  );
}

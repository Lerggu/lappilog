"use client";
import { fmtDateIso, t } from "@/i18n";
import { DESIGN_STATUS_FI, fmtMm } from "@/lib/geometry";

/** Vaakamittaviiva (SVG-koordinaatit): viiva x1..x2 korolla y, päätyviivat ja teksti. */
export function DimH({ x1, x2, y, label, font, testId }: { x1: number; x2: number; y: number; label?: string; font: number; testId?: string }) {
  const tick = font * 0.5;
  return (
    <g stroke="#475569" strokeWidth={font * 0.07} fill="#334155" data-dim={testId ?? "h"}>
      <line x1={x1} y1={y} x2={x2} y2={y} />
      <line x1={x1} y1={y - tick} x2={x1} y2={y + tick} />
      <line x1={x2} y1={y - tick} x2={x2} y2={y + tick} />
      <line x1={x1 - tick * 0.6} y1={y + tick * 0.6} x2={x1 + tick * 0.6} y2={y - tick * 0.6} />
      <line x1={x2 - tick * 0.6} y1={y + tick * 0.6} x2={x2 + tick * 0.6} y2={y - tick * 0.6} />
      <text x={(x1 + x2) / 2} y={y - font * 0.35} fontSize={font} textAnchor="middle" stroke="none">{label ?? fmtMm(Math.abs(x2 - x1))}</text>
    </g>
  );
}

/** Pystymittaviiva: viiva y1..y2 (SVG, y alaspäin) paikassa x; teksti käännetty. */
export function DimV({ y1, y2, x, label, font, testId }: { y1: number; y2: number; x: number; label?: string; font: number; testId?: string }) {
  const tick = font * 0.5;
  const mid = (y1 + y2) / 2;
  return (
    <g stroke="#475569" strokeWidth={font * 0.07} fill="#334155" data-dim={testId ?? "v"}>
      <line x1={x} y1={y1} x2={x} y2={y2} />
      <line x1={x - tick} y1={y1} x2={x + tick} y2={y1} />
      <line x1={x - tick} y1={y2} x2={x + tick} y2={y2} />
      <line x1={x - tick * 0.6} y1={y1 + tick * 0.6} x2={x + tick * 0.6} y2={y1 - tick * 0.6} />
      <line x1={x - tick * 0.6} y1={y2 + tick * 0.6} x2={x + tick * 0.6} y2={y2 - tick * 0.6} />
      <text x={x - font * 0.35} y={mid} fontSize={font} textAnchor="middle" stroke="none" transform={`rotate(-90 ${x - font * 0.35} ${mid})`}>
        {label ?? fmtMm(Math.abs(y2 - y1))}
      </text>
    </g>
  );
}

export interface TitleBlockProps {
  project: string; view: string; version: number | null; status: string; scale: number;
  date?: Date;
}

/** Otsikkolohko: projekti, näkymä, versio, päiväys, tila ja mittakaava (CLAUDE.md §10). */
export function TitleBlock({ project, view, version, status, scale, date = new Date() }: TitleBlockProps) {
  return (
    <table className="w-full text-xs border-collapse border mt-1" data-testid="title-block">
      <tbody>
        <tr>
          <td className="border px-1"><span className="text-slate-500">{t("draw.project")}</span><br /><b>{project}</b></td>
          <td className="border px-1"><span className="text-slate-500">{t("draw.drawing")}</span><br /><b>{view}</b></td>
          <td className="border px-1"><span className="text-slate-500">{t("draw.version")}</span><br />{version != null ? `v${version}` : "–"}</td>
          <td className="border px-1"><span className="text-slate-500">{t("draw.date")}</span><br />{fmtDateIso(date)}</td>
          <td className="border px-1"><span className="text-slate-500">{t("draw.status")}</span><br />{DESIGN_STATUS_FI[status] ?? status}</td>
          <td className="border px-1"><span className="text-slate-500">{t("draw.scale")}</span><br />1:{scale} (A3)</td>
        </tr>
        <tr><td colSpan={6} className="border px-1 text-red-800 font-medium">{t("draw.draft")}</td></tr>
      </tbody>
    </table>
  );
}

"use client";
import { fmtNumber, t } from "@/i18n";
import { trOr, type CfgAlternative, type CfgPatch, type CfgStructural, type CfgTemplate } from "@/lib/configurator";

const mm = (v: number | null | undefined) => (v == null ? "–" : fmtNumber(Math.round(v)));

function altText(a: CfgAlternative, tpl: CfgTemplate | undefined): string {
  if (a.kind === "roof_structure") return t("cfg.st_alt_structure", { name: trOr(`cfg.structure.${a.id}`, a.id) });
  const label = tpl?.params.find((p) => p.name === a.id)?.label ?? a.id;
  return t("cfg.st_alt_param", { name: trOr(`cfg.param.${a.id}`, label), mm: mm(a.value) });
}

/** Alustava mitoitus: koot, ylitykset ja palvelimen laskemat vaihtoehdot. compact = vain ylitys (muut vaiheet). */
export function StructuralCard({ s, tpl, onApply, pending, compact }: {
  s: CfgStructural | null | undefined; tpl: CfgTemplate | undefined; onApply?: (p: CfgPatch) => void; pending?: boolean; compact?: boolean;
}) {
  if (!s || (compact && s.status === "ok")) return null;
  const bad = s.status === "exceeds";
  const open = s.status === "partial";
  return (
    <section className={`space-y-2 rounded border p-2.5 text-sm ${bad ? "border-red-300 bg-red-50" : open ? "border-amber-300 bg-amber-50" : "border-emerald-300 bg-emerald-50"}`} data-testid={compact ? "structural-alert" : "structural-card"} data-status={s.status} aria-label={t("cfg.st_title")}>
      <h3 className="font-semibold">{bad ? t("cfg.st_exceeds") : open ? t("cfg.st_partial") : t("cfg.st_ok")}</h3>
      {!compact && <p className="text-xs">{t("cfg.st_loads", { ground: fmtNumber(s.loads.snow_ground_kn_m2), roof: fmtNumber(s.loads.snow_roof_kn_m2, { maximumFractionDigits: 2 }), wind: fmtNumber(s.loads.wind_peak_kn_m2, { maximumFractionDigits: 2 }) })}{s.snow_unknown ? ` ${t("cfg.st_snow_assumed")}` : ""}{s.terrain_assumed ? ` ${t("cfg.st_terrain_assumed")}` : ""}</p>}
      <ul className="space-y-1 text-xs">
        {s.members.filter((m) => !compact || !m.ok).map((m, i) => (
          <li key={i} data-testid={`member-${m.kind}`} data-ok={m.ok}>
            <b>{trOr(`cfg.member.${m.kind}`, m.kind)}</b>{" "}
            {m.ok == null ? t("cfg.st_not_calculated") : m.ok ? `${m.section ?? "–"} · ${t(m.kind === "column" ? "cfg.st_height" : "cfg.st_span", { mm: mm(m.span_mm) })}${m.spacing_mm ? ` · k${mm(m.spacing_mm)}` : ""}`
              : m.max_span_mm ? t("cfg.st_too_long", { mm: mm(m.span_mm), max: mm(m.max_span_mm) }) : t("cfg.st_no_section")}
          </li>
        ))}
        {!compact && s.trusses.map((x, i) => <li key={`t${i}`}><b>{t("cfg.member.truss")}</b> {t("cfg.st_truss", { n: x.count, mm: mm(x.span_mm) })}</li>)}
        {s.openings.filter((o) => !compact || !o.lintel).map((o) => (
          <li key={o.id} data-testid={`opening-${o.id}`}><b>{t("cfg.st_opening", { id: o.id, mm: mm(o.width_mm) })}</b> {!o.calculated ? t("cfg.st_not_calculated") : o.lintel ? t("cfg.st_lintel", { section: o.lintel }) : t("cfg.st_opening_wide", { max: mm(o.max_width_mm) })}</li>
        ))}
      </ul>
      {bad && onApply && (
        <div className="space-y-1.5" data-testid="structural-alternatives">
          <p className="text-xs font-medium">{s.alternatives.length ? t("cfg.st_alts") : t("cfg.st_no_alts")}</p>
          <div className="flex flex-wrap gap-1.5">
            {s.alternatives.map((a) => (
              <button key={`${a.kind}-${a.id}`} type="button" disabled={pending} data-testid={`alt-${a.id}`} onClick={() => onApply(a.patch)}
                className="rounded-full border border-slate-500 bg-white px-2.5 py-1 text-xs hover:bg-slate-100 disabled:opacity-40 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)]">{altText(a, tpl)}</button>
            ))}
          </div>
        </div>
      )}
      <p className="text-[11px] text-slate-600">{t("cfg.st_note")}</p>
    </section>
  );
}

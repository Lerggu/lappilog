"use client";
import { fmtNumber, t } from "@/i18n";
import {
  deltaMap, deltaView, effectiveStructure, structureAvailable, numParam, outerAreaM2, trOr, type CfgConfig, type CfgDeltas, type CfgOptions, type CfgParamDef, type CfgPatch, type CfgTemplate, type DeltaView,
} from "@/lib/configurator";
import { fmtEur } from "@/lib/configurator";
import { OptionCard, ParamSlider, SectionTitle } from "./parts";

export interface StepCtx {
  options: CfgOptions;
  config: CfgConfig;
  tpl: CfgTemplate | undefined;
  deltas: CfgDeltas | null;
  showPrices: boolean;
  currency: string;
  draft: Record<string, number>;
  setParam: (name: string, v: number) => void;
  patch: (p: CfgPatch) => void;
  pending: boolean;
}
const val = (c: StepCtx, name: string, fb: number) => c.draft[name] ?? numParam(c.config, name, fb);
const paramsOf = (c: StepCtx, stepId: string): CfgParamDef[] => (c.tpl?.params ?? []).filter((p) => p.step_id === stepId);
const dv = (c: StepCtx, map: ReturnType<typeof deltaMap>, optionId: string, current: boolean): DeltaView => deltaView(map.get(optionId), c.showPrices, current);
const pname = (p: CfgParamDef) => trOr(`cfg.param.${p.name}`, p.label);
const Grid = ({ children, cols = 2 }: { children: React.ReactNode; cols?: 1 | 2 }) => <div className={`grid gap-2 ${cols === 2 ? "grid-cols-2" : "grid-cols-1"}`}>{children}</div>;

/** Pohjan siluetti (kuvakortin kuva): mittasuhteet oletusmitoista. */
function Footprint({ w, d, terrace }: { w: number; d: number; terrace: boolean }) {
  const k = 64 / Math.max(w, d, 1);
  const rw = Math.max(18, w * k), rh = Math.max(14, d * k);
  return (
    <svg viewBox="0 0 84 76" className="h-14 w-full text-slate-700" aria-hidden="true">
      <rect x={(84 - rw) / 2} y={(76 - rh) / 2 - (terrace ? 4 : 0)} width={rw} height={rh} fill="#e7d3b0" stroke="currentColor" strokeWidth="2" />
      {terrace && <rect x={(84 - rw) / 2 + 2} y={(76 - rh) / 2 - 4 + rh} width={rw - 4} height="6" fill="#a98467" stroke="currentColor" strokeWidth="1" />}
      <line x1={(84 - rw) / 2} y1={(76 - rh) / 2 - (terrace ? 4 : 0) + rh / 2} x2={(84 + rw) / 2} y2={(76 - rh) / 2 - (terrace ? 4 : 0) + rh / 2} stroke="currentColor" strokeWidth="1" strokeDasharray="3 2" />
    </svg>
  );
}

function TemplateStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  return (
    <div className="space-y-2" data-testid="step-template">
      <Grid>
        {c.options.templates.map((tp) => {
          const sel = c.config.template_id === tp.id;
          const price = !c.showPrices ? null : tp.price_from ? fmtEur(tp.price_from.gross_cents, c.currency) : null;
          const area = tp.preview.area_m2;
          return (
            <OptionCard key={tp.id} id={tp.id} testId={`tpl-${tp.id}`} title={trOr(`cfg.tpl.${tp.id}`, tp.name)} selected={sel} delta={dv(c, map, tp.id, sel)} currency={c.currency}
              sub={area != null ? t("cfg.m2", { area: fmtNumber(area, { maximumFractionDigits: 1 }) }) : undefined} onSelect={() => c.patch({ template_id: tp.id })}>
              <Footprint w={tp.preview.width_mm ?? 4000} d={tp.preview.depth_mm ?? 3000} terrace={(tp.preview.terrace_m2 ?? 0) > 0} />
              <span className="flex flex-wrap gap-1">{tp.features.slice(0, 4).map((f) => <span key={f} className="rounded bg-slate-100 px-1 text-[10px] text-slate-700">{trOr(`cfg.feature.${f}`, f)}</span>)}</span>
              {c.showPrices && <span className="text-xs text-slate-700" data-testid={`tpl-${tp.id}-from`}>{t("cfg.from")} <b className="tabular-nums">{price ?? t("cfg.quote")}</b></span>}
            </OptionCard>
          );
        })}
      </Grid>
    </div>
  );
}

function SliderStep({ c, stepId, hint }: { c: StepCtx; stepId: string; hint?: string }) {
  const ps = paramsOf(c, stepId).filter((p) => p.kind === "number");
  const w = val(c, "width_mm", 0), d = val(c, "depth_mm", 0);
  return (
    <div className="space-y-4" data-testid={`step-${stepId}`}>
      {hint && <p className="text-xs text-slate-600">{hint}</p>}
      {ps.map((p) => <ParamSlider key={p.name} def={p} label={pname(p)} value={val(c, p.name, Number(p.default))} onChange={(v) => c.setParam(p.name, v)} />)}
      {stepId === "size" && w > 0 && d > 0 && (
        <p className="text-sm rounded bg-slate-100 px-2 py-1.5" data-testid="size-summary">{t("cfg.outer_dims", { w: fmtNumber(w), d: fmtNumber(d) })} · {t("cfg.m2", { area: fmtNumber(outerAreaM2(w, d), { maximumFractionDigits: 1 }) })}</p>
      )}
    </div>
  );
}

function ProfileStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const cur = String(c.config.params.profile_id ?? "");
  return (
    <div className="space-y-2" data-testid="step-profile">
      <p className="text-xs text-slate-600">{t("cfg.profile_hint")}</p>
      <Grid>
        {c.options.profiles.map((p) => (
          <OptionCard key={p.id} id={p.id} testId={`profile-${p.id}`} title={p.name} sub={`${fmtNumber(p.width_mm)} × ${fmtNumber(p.height_mm)} mm${p.status === "preliminary" ? ` · ${t("cfg.profile_draft")}` : ""}`}
            selected={cur === p.id} delta={dv(c, map, p.id, cur === p.id)} currency={c.currency} onSelect={() => c.patch({ params: { profile_id: p.id } })} />
        ))}
      </Grid>
    </div>
  );
}

function RoofStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const roofType = String(c.config.params.roof_type ?? "gable");
  const pitch = paramsOf(c, "roof").find((p) => p.name === "roof_pitch_deg");
  const types = c.options.roof.types;
  const mat = c.options.roof.materials.find((m) => m.id === c.config.roof.material_ref);
  return (
    <div className="space-y-4" data-testid="step-roof">
      <SectionTitle>{t("cfg.roof_type")}</SectionTitle>
      <Grid>
        {types.map((r) => (
          <OptionCard key={r.id} id={`roof_type:${r.id}`} testId={`roof-type-${r.id}`} title={trOr(`cfg.choice.${r.id}`, r.label)} selected={roofType === r.id}
            delta={dv(c, map, `roof_type:${r.id}`, roofType === r.id)} currency={c.currency} onSelect={() => c.patch({ params: { roof_type: r.id } })} />
        ))}
      </Grid>
      {pitch && <ParamSlider def={pitch} label={pname(pitch)} value={val(c, "roof_pitch_deg", Number(pitch.default))} onChange={(v) => c.setParam("roof_pitch_deg", v)} />}
      {(c.options.roof.structures?.length ?? 0) > 0 && (
        <div className="space-y-2" data-testid="roof-structures">
          <SectionTitle hint={t("cfg.structure_hint")}>{t("cfg.roof_structure")}</SectionTitle>
          <Grid>
            {c.options.roof.structures!.map((r) => {
              const cur = effectiveStructure(c.config, c.tpl) === r.id;
              const d = dv(c, map, `roof_structure:${r.id}`, cur);
              const blocked = !structureAvailable(r, roofType) || d.kind === "unavailable";
              return (
                <OptionCard key={r.id} id={`roof_structure:${r.id}`} testId={`roof-structure-${r.id}`} title={trOr(`cfg.structure.${r.id}`, r.label)} selected={cur}
                  disabled={blocked && !cur} delta={blocked && !cur ? { kind: "unavailable" } : d} currency={c.currency} onSelect={() => c.patch({ roof: { structure: r.id } })}>
                  <span className="block text-[11px] text-slate-600">{trOr(`cfg.structure_desc.${r.id}`, r.description ?? "")}</span>
                  {blocked && !cur && <span className="block text-[11px] text-slate-500" data-testid={`roof-structure-${r.id}-why`}>{t("cfg.structure_unavailable", { roof: trOr(`cfg.choice.${roofType}`, roofType) })}</span>}
                </OptionCard>
              );
            })}
          </Grid>
          <p className="text-[11px] text-slate-500">{t("cfg.structure_note")}</p>
        </div>
      )}
      <SectionTitle>{t("cfg.roof_cover")}</SectionTitle>
      <Grid>
        <OptionCard id="roof_material:none" testId="roof-mat-none" title={t("cfg.no_roof_cover")} selected={!c.config.roof.material_ref}
          delta={dv(c, map, "roof_material:none", !c.config.roof.material_ref)} currency={c.currency} onSelect={() => c.patch({ roof: { material_ref: null, color_code: null } })} />
        {c.options.roof.materials.map((m) => (
          <OptionCard key={m.id} id={`roof_material:${m.id}`} testId={`roof-mat-${m.id}`} title={m.label} selected={c.config.roof.material_ref === m.id}
            swatch={m.colors[0]?.hex ?? null} delta={dv(c, map, `roof_material:${m.id}`, c.config.roof.material_ref === m.id)} currency={c.currency}
            onSelect={() => c.patch({ roof: { material_ref: m.id } })} />
        ))}
      </Grid>
      {mat && mat.colors.length > 0 && (
        <div className="space-y-1.5" data-testid="roof-colors">
          <SectionTitle hint={mat.colors.some((x) => x.hex_status === "approximate") ? t("cfg.color_approx") : undefined}>{t("cfg.roof_color")}</SectionTitle>
          <div className="flex flex-wrap gap-2">
            {mat.colors.map((col) => (
              <button key={col.code} type="button" title={`${col.name} (${col.code})`} aria-label={`${col.name} (${col.code})`} aria-pressed={c.config.roof.color_code === col.code} data-testid={`roof-color-${col.code}`}
                onClick={() => c.patch({ roof: { color_code: col.code } })}
                className={`h-8 w-8 rounded-full border-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary,#047857)] ${c.config.roof.color_code === col.code ? "border-[var(--brand-primary,#047857)] ring-2 ring-[var(--brand-primary,#047857)]" : "border-slate-300"}`} style={{ background: col.hex }} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ProductList({ c, kind }: { c: StepCtx; kind: "windows" | "doors" }) {
  const map = deltaMap(c.deltas);
  const list = kind === "windows" ? c.options.windows : c.options.doors;
  const cur = (kind === "windows" ? c.config.windows.product_ref : c.config.doors.product_ref) ?? null;
  const set = (id: string | null) => c.patch(kind === "windows" ? { windows: { product_ref: id } } : { doors: { product_ref: id } });
  return (
    <div className="space-y-2" data-testid={`products-${kind}`}>
      <SectionTitle hint={kind === "windows" ? t("cfg.windows_hint") : t("cfg.doors_hint")}>{kind === "windows" ? t("cfg.windows") : t("cfg.doors")}</SectionTitle>
      <Grid>
        <OptionCard id={`${kind}:none`} testId={`${kind}-none`} title={t("cfg.standard_option")} selected={cur == null} delta={dv(c, map, `${kind}:none`, cur == null)} currency={c.currency} onSelect={() => set(null)} />
        {list.map((p) => (
          <OptionCard key={p.id} id={`${kind}:${p.id}`} testId={`${kind}-${p.id}`} title={p.label} sub={p.u_value != null ? `U ${fmtNumber(p.u_value)}` : undefined} selected={cur === p.id}
            delta={dv(c, map, `${kind}:${p.id}`, cur === p.id)} currency={c.currency} onSelect={() => set(p.id)} />
        ))}
      </Grid>
    </div>
  );
}

function FinishList({ c, side }: { c: StepCtx; side: "exterior" | "interior" }) {
  const map = deltaMap(c.deltas);
  const list = c.options.finishes[side];
  const cur = (side === "exterior" ? c.config.finish.exterior_ref : c.config.finish.interior_ref) ?? null;
  const set = (id: string | null) => c.patch({ finish: side === "exterior" ? { exterior_ref: id } : { interior_ref: id } });
  return (
    <div className="space-y-2" data-testid={`finish-${side}`}>
      <SectionTitle>{side === "exterior" ? t("cfg.finish_exterior") : t("cfg.finish_interior")}</SectionTitle>
      <Grid>
        <OptionCard id={`finish_${side}:none`} testId={`finish-${side}-none`} title={t("cfg.no_finish")} selected={cur == null} delta={dv(c, map, `finish_${side}:none`, cur == null)} currency={c.currency} onSelect={() => set(null)} />
        {list.map((f) => (
          <OptionCard key={f.id} id={`finish_${side}:${f.id}`} testId={`finish-${side}-${f.id}`} title={f.color_name} sub={f.label} swatch={f.hex} selected={cur === f.id}
            delta={dv(c, map, `finish_${side}:${f.id}`, cur === f.id)} currency={c.currency} onSelect={() => set(f.id)} />
        ))}
      </Grid>
      {side === "exterior" && list.some((f) => f.hex_status && f.hex_status !== "from_source") && <p className="text-[11px] text-slate-500">{t("cfg.color_approx")}</p>}
    </div>
  );
}

function ExtrasStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const ps = paramsOf(c, "extras");
  return (
    <div className="space-y-5" data-testid="step-extras">
      {ps.map((p) => {
        if (p.kind === "choice" && Array.isArray(p.choices)) {
          const cur = String(c.config.params[p.name] ?? p.default);
          return (
            <div key={p.name} className="space-y-2" data-testid={`extra-${p.name}`}>
              <SectionTitle>{pname(p)}</SectionTitle>
              <Grid>{p.choices.map((ch) => (
                <OptionCard key={ch.id} id={`${p.name}:${ch.id}`} testId={`extra-${p.name}-${ch.id}`} title={trOr(`cfg.choice.${ch.id}`, ch.label)} selected={cur === ch.id}
                  delta={dv(c, map, `${p.name}:${ch.id}`, cur === ch.id)} currency={c.currency} onSelect={() => c.patch({ params: { [p.name]: ch.id } })} />
              ))}</Grid>
            </div>
          );
        }
        if (p.kind !== "number") return null;
        const min = p.min ?? 0, max = p.max ?? Number(p.default), def = Number(p.default);
        const cur = val(c, p.name, def);
        const marks = Array.from(new Set([min, def, max]));
        return (
          <div key={p.name} className="space-y-2" data-testid={`extra-${p.name}`}>
            <SectionTitle>{pname(p)}</SectionTitle>
            <Grid>{marks.map((m) => {
              const title = m === 0 ? t("cfg.terrace_none") : t("cfg.terrace_add", { mm: fmtNumber(m) });
              return <OptionCard key={m} id={`${p.name}:${m}`} testId={`extra-${p.name}-${m}`} title={title} selected={cur === m} delta={dv(c, map, `${p.name}:${m}`, cur === m)} currency={c.currency} onSelect={() => c.setParam(p.name, m)} />;
            })}</Grid>
            <ParamSlider def={p} label={pname(p)} value={cur} onChange={(v) => c.setParam(p.name, v)} />
          </div>
        );
      })}
    </div>
  );
}

function DeliveryStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  return (
    <div className="space-y-2" data-testid="step-delivery">
      <Grid cols={1}>
        {c.options.delivery_levels.map((l) => (
          <OptionCard key={l.id} id={`delivery:${l.id}`} testId={`delivery-${l.id}`} title={trOr(`cfg.level.${l.id}`, l.label)} selected={c.config.delivery_level === l.id}
            delta={dv(c, map, `delivery:${l.id}`, c.config.delivery_level === l.id)} currency={c.currency} onSelect={() => c.patch({ delivery_level: l.id })}>
            <span className="block text-[11px] text-slate-600"><b>{t("cfg.includes")}:</b> {l.includes.join(" · ")}</span>
            {l.price_status === "quote" && c.showPrices && <span className="block text-[11px] text-slate-600">{t("cfg.price_includes_note")}</span>}
          </OptionCard>
        ))}
      </Grid>
      <p className="text-xs text-slate-600">{t("cfg.delivery_note")}</p>
    </div>
  );
}

/** Valitun vaiheen sisältö (yhteenveto-vaihe on Summary.tsx). */
export default function StepContent({ c, stepId }: { c: StepCtx; stepId: string }) {
  switch (stepId) {
    case "template": return <TemplateStep c={c} />;
    case "size": return <SliderStep c={c} stepId="size" hint={t("cfg.size_hint")} />;
    case "layout": return <SliderStep c={c} stepId="layout" />;
    case "profile": return <ProfileStep c={c} />;
    case "roof": return <RoofStep c={c} />;
    case "windows_doors": return <div className="space-y-5" data-testid="step-windows_doors"><ProductList c={c} kind="windows" /><ProductList c={c} kind="doors" /></div>;
    case "surface_treatment": return <div className="space-y-5" data-testid="step-surface_treatment"><FinishList c={c} side="exterior" /><FinishList c={c} side="interior" /></div>;
    case "extras": return <ExtrasStep c={c} />;
    case "delivery": return <DeliveryStep c={c} />;
    default: return null;
  }
}

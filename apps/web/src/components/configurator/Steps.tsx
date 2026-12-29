"use client";
import { fmtNumber, t } from "@/i18n";
import { useState } from "react";
import {
  addWindowPatch, BENCH_SHAPES, benchShapeOf, benchTiersOf, deltaMap, deltaView, effectiveStructure, exteriorWalls, removeWindowPatch, structureAvailable, numParam, outerAreaM2, trOr, windowsOf,
  type BenchShape, type CfgConfig, type CfgDeltas, type CfgOptions, type CfgParamDef, type CfgPatch, type CfgTemplate, type DeltaView, type CfgStructural,
} from "@/lib/configurator";
import type { BuildingSpec } from "@/types";
import { fmtEur } from "@/lib/configurator";
import { CornerIcon } from "../CornerIcon";
import { cornerLabel } from "@/lib/corners";
import { StructuralCard } from "./Structural";
import { HeightSlider } from "../FoundationControls";
import { OptionCard, ParamSlider, SectionTitle } from "./parts";

export interface StepCtx {
  options: CfgOptions;
  config: CfgConfig;
  spec?: BuildingSpec | null;
  structural?: CfgStructural | null;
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
              {tp.variants && tp.variants.length > 0 && <span className="text-[10px] text-slate-600" data-testid={`cfg-sizes-${tp.id}`}>{t("cfg.sizes", { list: tp.variants.map((v) => v.id).join(" / ") })}</span>}
              {c.showPrices && <span className="text-xs text-slate-700" data-testid={`tpl-${tp.id}-from`}>{t("cfg.from")} <b className="tabular-nums">{price ?? t("cfg.quote")}</b></span>}
            </OptionCard>
          );
        })}
      </Grid>
    </div>
  );
}

/** Valintaparametrit (kokovariantti, oma sisäänkäynti, kiuastyyppi) kuvakortteina. */
function ChoiceParams({ c, stepId }: { c: StepCtx; stepId: string }) {
  const map = deltaMap(c.deltas);
  const ps = paramsOf(c, stepId).filter((p) => p.kind === "choice" && Array.isArray(p.choices));
  return (
    <>
      {ps.map((p) => {
        const cur = String(c.config.params[p.name] ?? p.default);
        const variants = p.name === "size" ? c.tpl?.variants ?? [] : [];
        return (
          <div key={p.name} className="space-y-2" data-testid={`choice-${p.name}`}>
            <SectionTitle hint={p.name === "size" ? t("cfg.size_variant_hint") : undefined}>{pname(p)}</SectionTitle>
            <Grid>{(p.choices as { id: string; label: string }[]).map((ch) => {
              const v = variants.find((x) => x.id === ch.id);
              return (
                <OptionCard key={ch.id} id={`${p.name}:${ch.id}`} testId={`choice-${p.name}-${ch.id}`} title={trOr(`cfg.choice.${ch.id}`, ch.label)} selected={cur === ch.id}
                  sub={v ? `${fmtNumber(v.width_mm)} × ${fmtNumber(v.depth_mm)} mm · ${t("cfg.m2", { area: fmtNumber(v.area_m2, { maximumFractionDigits: 1 }) })}` : undefined}
                  delta={dv(c, map, `${p.name}:${ch.id}`, cur === ch.id)} currency={c.currency} onSelect={() => c.patch({ params: { [p.name]: ch.id } })} />
              );
            })}</Grid>
          </div>
        );
      })}
    </>
  );
}

function SliderStep({ c, stepId, hint }: { c: StepCtx; stepId: string; hint?: string }) {
  const ps = paramsOf(c, stepId).filter((p) => p.kind === "number");
  const w = val(c, "width_mm", 0), d = val(c, "depth_mm", 0);
  return (
    <div className="space-y-4" data-testid={`step-${stepId}`}>
      {hint && <p className="text-xs text-slate-600">{hint}</p>}
      <ChoiceParams c={c} stepId={stepId} />
      {ps.map((p) => <ParamSlider key={p.name} def={p} label={pname(p)} value={val(c, p.name, Number(p.default))} onChange={(v) => c.setParam(p.name, v)} />)}
      {stepId === "size" && w > 0 && d > 0 && (
        <p className="text-sm rounded bg-slate-100 px-2 py-1.5" data-testid="size-summary">{t("cfg.outer_dims", { w: fmtNumber(w), d: fmtNumber(d) })} · {t("cfg.m2", { area: fmtNumber(outerAreaM2(w, d), { maximumFractionDigits: 1 }) })}</p>
      )}
    </div>
  );
}

/** Perustustapa hintavaikutuksineen ja korkeus; näkyy myös maisemanäkymässä. */
function FoundationStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas), o = c.options.foundation, cur = c.config.foundation?.system ?? null;
  const item = o?.items.find((x) => x.id === cur);
  return (
    <div className="space-y-4" data-testid="step-foundation">
      <p className="text-xs text-slate-600">{t("found.hint")}</p>
      <Grid>
        <OptionCard id="foundation:none" testId="foundation-none" title={t("found.none")} selected={!cur} delta={dv(c, map, "foundation:none", !cur)} currency={c.currency} onSelect={() => c.patch({ foundation: { system: null } })} />
        {o?.items.map((x) => (
          <OptionCard key={x.id} id={`foundation:${x.id}`} testId={`foundation-${x.id}`} title={t(`found.${x.id}`)} sub={t(`found.${x.id}.desc`)} selected={cur === x.id}
            delta={dv(c, map, `foundation:${x.id}`, cur === x.id)} currency={c.currency} onSelect={() => c.patch({ foundation: { system: x.id } })} />
        ))}
      </Grid>
      {item && <HeightSlider value={c.config.foundation?.height_mm ?? item.default_height_mm} disabled={c.pending} onCommit={(height_mm) => c.patch({ foundation: { height_mm } })} />}
      <p className="text-xs text-slate-600">{t("found.draft")}{c.showPrices && ` ${t("found.price_note")}`}</p>
    </div>
  );
}

function ProfileStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const cur = String(c.config.params.profile_id ?? "");
  const showCorners = c.tpl?.has_log_corners !== false && (c.options.corner_types?.items.length ?? 0) > 0;
  const curCorner = c.config.corner_type ?? c.options.corner_types?.default ?? "cross";
  return (
    <div className="space-y-4" data-testid="step-profile">
      <p className="text-xs text-slate-600">{t("cfg.profile_hint")}</p>
      <Grid>
        {c.options.profiles.map((p) => (
          <OptionCard key={p.id} id={p.id} testId={`profile-${p.id}`} title={p.name} sub={`${fmtNumber(p.width_mm)} × ${fmtNumber(p.height_mm)} mm${p.status === "preliminary" ? ` · ${t("cfg.profile_draft")}` : ""}`}
            selected={cur === p.id} delta={dv(c, map, p.id, cur === p.id)} currency={c.currency} onSelect={() => c.patch({ params: { profile_id: p.id } })} />
        ))}
      </Grid>
      {showCorners && (
        <div className="space-y-2" data-testid="corner-types">
          <SectionTitle hint={t("cfg.corner_hint")}>{t("right.corner")}</SectionTitle>
          <Grid>
            {c.options.corner_types!.items.map((o) => {
              const sel = curCorner === o.id;
              return (
                <OptionCard key={o.id} id={`corner_type:${o.id}`} testId={`corner-${o.id}`} title={cornerLabel(o.id)} sub={t(`corner.${o.id}.desc`)} selected={sel}
                  delta={dv(c, map, `corner_type:${o.id}`, sel)} currency={c.currency} onSelect={() => c.patch({ corner_type: o.id })}>
                  <CornerIcon id={o.id} />
                </OptionCard>
              );
            })}
          </Grid>
          <p className="text-xs text-slate-600" data-testid="corner-note">{t("right.corner_note")}</p>
        </div>
      )}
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

/** Lauteen muodon kuva (pohjakuva ylhäältä): seinä ylhäällä, tasot portaittain. */
function BenchIcon({ shape }: { shape: BenchShape }) {
  const wood = "#d8a864", dark = "#a7773a";
  return (
    <svg viewBox="0 0 84 60" className="h-12 w-full" aria-hidden="true">
      <rect x="4" y="4" width="76" height="52" fill="#f8fafc" stroke="#475569" strokeWidth="3" />
      {shape !== "u_shape" && shape !== "l_shape" && <rect x="7" y="7" width="70" height="12" fill={wood} stroke={dark} />}
      {shape !== "u_shape" && shape !== "l_shape" && <rect x="7" y="19" width="70" height="8" fill="#e6bf88" stroke={dark} />}
      {shape === "stepped" && <rect x="7" y="27" width="70" height="6" fill="#f0d3a8" stroke={dark} />}
      {(shape === "l_shape" || shape === "u_shape") && <path d={shape === "l_shape" ? "M7 7 H77 V25 H25 V53 H7 Z" : "M7 7 H77 V53 H59 V25 H25 V53 H7 Z"} fill={wood} stroke={dark} />}
      <rect x={shape === "u_shape" ? 36 : 58} y="40" width="12" height="12" fill="#4b5563" />
    </svg>
  );
}

function SaunaStep({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const shapes = c.options.sauna?.bench_shapes ?? BENCH_SHAPES.map((id) => ({ id, label: id, description: "" }));
  const tiers = c.options.sauna?.bench_tiers ?? [1, 2, 3];
  const curShape = benchShapeOf(c.config) ?? "straight";
  const curTiers = benchTiersOf(c.config);
  return (
    <div className="space-y-5" data-testid="step-sauna">
      <div className="space-y-2" data-testid="bench-shapes">
        <SectionTitle hint={t("cfg.bench_hint")}>{t("cfg.bench_shape")}</SectionTitle>
        <Grid>{shapes.map((sh) => (
          <OptionCard key={sh.id} id={`bench_shape:${sh.id}`} testId={`bench-shape-${sh.id}`} title={trOr(`cfg.bench.${sh.id}`, sh.label)} selected={curShape === sh.id}
            delta={dv(c, map, `bench_shape:${sh.id}`, curShape === sh.id)} currency={c.currency} onSelect={() => c.patch({ sauna: { bench_shape: sh.id } })}>
            <BenchIcon shape={sh.id} />
            <span className="block text-[11px] text-slate-600">{trOr(`cfg.bench_desc.${sh.id}`, sh.description ?? "")}</span>
          </OptionCard>
        ))}</Grid>
      </div>
      <div className="space-y-2" data-testid="bench-tiers">
        <SectionTitle>{t("cfg.bench_tiers")}</SectionTitle>
        <Grid cols={2}>
          <OptionCard id="bench_tiers:auto" testId="bench-tiers-auto" title={t("cfg.bench_tiers_auto")} selected={curTiers == null} delta={dv(c, map, "bench_tiers:auto", curTiers == null)} currency={c.currency}
            onSelect={() => c.patch({ sauna: { bench_tiers: null } })} />
          {tiers.map((n) => (
            <OptionCard key={n} id={`bench_tiers:${n}`} testId={`bench-tiers-${n}`} title={t("cfg.bench_tiers_n", { n })} selected={curTiers === n}
              delta={dv(c, map, `bench_tiers:${n}`, curTiers === n)} currency={c.currency} onSelect={() => c.patch({ sauna: { bench_tiers: n } })} />
          ))}
        </Grid>
      </div>
      <ChoiceParams c={c} stepId="sauna" />
      <p className="text-[11px] text-slate-500">{t("cfg.bench_note")}</p>
    </div>
  );
}

const SIDE_KEY = { n: "cfg.side.n", e: "cfg.side.e", s: "cfg.side.s", w: "cfg.side.w" } as const;

/** Ikkunoiden lisäys (seinä, laudeikkuna) ja poisto. Ovia ja seiniä ei voi poistaa. Sijainti automaattisesti palvelimella. */
function WindowEditor({ c }: { c: StepCtx }) {
  const map = deltaMap(c.deltas);
  const walls = exteriorWalls(c.spec);
  const wins = windowsOf(c.spec);
  const [wall, setWall] = useState<string>("");
  const [bench, setBench] = useState(false);
  const [prod, setProd] = useState<string>("");
  const sel = walls.find((w) => w.id === wall) ?? walls[0];
  const max = c.options.window_edit?.max_added ?? 6;
  const full = (c.config.windows.added ?? []).length >= max;
  const wallLabel = (id: string) => { const w = walls.find((x) => x.id === id); return w ? t(SIDE_KEY[w.side]) : id; };
  const addDelta = sel ? dv(c, map, `window_add:${sel.id}`, false) : ({ kind: "none" } as DeltaView);
  return (
    <div className="space-y-3" data-testid="window-editor">
      <SectionTitle hint={t("cfg.window_edit_hint")}>{t("cfg.window_edit")}</SectionTitle>
      <ul className="space-y-1" data-testid="window-list">
        {wins.map((w) => (
          <li key={w.id} className="flex items-center justify-between gap-2 rounded border border-slate-200 bg-white px-2 py-1 text-sm" data-testid={`window-row-${w.id}`}>
            <span className="min-w-0">
              <b>{w.id}</b> · {wallLabel(w.wall_id)} · {fmtNumber(w.width_mm)} × {fmtNumber(w.height_mm)} mm
              {w.added && <span className="ml-1 rounded bg-emerald-100 px-1 text-[10px] text-emerald-800">{t("cfg.window_added")}</span>}
            </span>
            <span className="flex shrink-0 items-center gap-2">
              <DeltaInline v={dv(c, map, `window_remove:${w.id}`, false)} currency={c.currency} />
              <button type="button" disabled={c.pending} data-testid={`window-remove-${w.id}`} aria-label={t("cfg.window_remove_aria", { id: w.id })}
                className="rounded-full border border-red-300 px-2 py-0.5 text-xs text-red-700 hover:bg-red-50 disabled:opacity-40" onClick={() => c.patch(removeWindowPatch(c.config, w.id))}>{t("cfg.window_remove")}</button>
            </span>
          </li>
        ))}
        {!wins.length && <li className="text-xs text-slate-500">{t("cfg.no_windows")}</li>}
      </ul>
      <div className="flex flex-wrap items-end gap-2 rounded border border-slate-200 bg-white p-2" data-testid="window-add-form">
        <label className="text-xs">
          <span className="block font-medium">{t("cfg.window_wall")}</span>
          <select className="mt-0.5 rounded border border-slate-300 px-1 py-1 text-sm" value={sel?.id ?? ""} data-testid="window-add-wall" onChange={(e) => { setWall(e.target.value); setBench(false); }}>
            {walls.map((w) => <option key={w.id} value={w.id}>{t(SIDE_KEY[w.side])} ({w.id}){w.sauna ? ` · ${t("cfg.window_wall_sauna")}` : ""}</option>)}
          </select>
        </label>
        <label className="text-xs">
          <span className="block font-medium">{t("cfg.window_product")}</span>
          <select className="mt-0.5 max-w-[12rem] rounded border border-slate-300 px-1 py-1 text-sm" value={prod} data-testid="window-add-product" onChange={(e) => setProd(e.target.value)}>
            <option value="">{t("cfg.window_product_same")}</option>
            {c.options.windows.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
        {c.tpl?.has_sauna && sel?.sauna && (
          <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={bench} onChange={(e) => setBench(e.target.checked)} data-testid="window-add-bench" />{t("cfg.bench_window")}</label>
        )}
        <button type="button" disabled={!sel || full || c.pending} data-testid="window-add" className="rounded-full bg-[var(--brand-primary,#047857)] px-3 py-1 text-xs font-medium text-white disabled:opacity-40"
          onClick={() => sel && c.patch(addWindowPatch(c.config, sel.id, bench && sel.sauna, prod || null))}>{t("cfg.window_add")}</button>
        {!bench && <DeltaInline v={addDelta} currency={c.currency} />}
        {full && <span className="text-[11px] text-slate-500">{t("cfg.window_max", { n: max })}</span>}
      </div>
      <p className="text-[11px] text-slate-500">{t("cfg.window_auto_note")}</p>
    </div>
  );
}

function DeltaInline({ v, currency }: { v: DeltaView; currency: string }) {
  if (v.kind !== "delta" && v.kind !== "quote") return null;
  if (v.kind === "quote") return <span className="text-[11px] text-slate-600">{t("cfg.quote")}</span>;
  return <span className="text-xs font-semibold tabular-nums" data-testid="delta-inline">{fmtEur(v.cents, currency, true)}</span>;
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

/** Rakennuspaikka: lumikuorma ja maasto. Valinta käynnistää alustavan mitoituksen palvelimella. */
function SiteStep({ c }: { c: StepCtx }) {
  const o = c.options.site;
  const site = c.config.site ?? { snow_load: null, terrain: null };
  if (!o) return null;
  return (
    <div className="space-y-4" data-testid="step-site">
      <p className="text-sm text-slate-700">{t("cfg.site_intro")}</p>
      <SectionTitle hint={t("cfg.snow_hint")}>{t("cfg.snow_load")}</SectionTitle>
      <Grid>
        {o.snow_loads.map((v) => (
          <OptionCard key={v} id={`snow:${v}`} testId={`snow-${v}`} title={v === "unknown" ? t("cfg.dont_know") : `${fmtNumber(Number(v))} kN/m²`} sub={v === "unknown" ? t("cfg.snow_unknown_sub") : undefined}
            selected={site.snow_load === v} delta={{ kind: "none" }} onSelect={() => c.patch({ site: { snow_load: v } })} />
        ))}
      </Grid>
      <SectionTitle hint={t("cfg.terrain_hint")}>{t("cfg.terrain")}</SectionTitle>
      <Grid>
        {o.terrains.map((x) => (
          <OptionCard key={x.id} id={`terrain:${x.id}`} testId={`terrain-${x.id}`} title={trOr(`cfg.terrain.${x.id}`, x.label)} selected={site.terrain === x.id} disabled={!site.snow_load}
            delta={{ kind: "none" }} onSelect={() => c.patch({ site: { terrain: x.id } })} />
        ))}
      </Grid>
      {site.snow_load && <button type="button" className="text-xs underline" data-testid="site-clear" onClick={() => c.patch({ site: { snow_load: null, terrain: null } })}>{t("cfg.site_clear")}</button>}
      <StructuralCard s={c.structural} tpl={c.tpl} onApply={c.patch} pending={c.pending} />
    </div>
  );
}

/** Valitun vaiheen sisältö (yhteenveto-vaihe on Summary.tsx). */
export default function StepContent({ c, stepId }: { c: StepCtx; stepId: string }) {
  switch (stepId) {
    case "template": return <TemplateStep c={c} />;
    case "size": return <SliderStep c={c} stepId="size" hint={t("cfg.size_hint")} />;
    case "site": return <SiteStep c={c} />;
    case "foundation": return <FoundationStep c={c} />;
    case "layout": return <SliderStep c={c} stepId="layout" />;
    case "sauna": return <SaunaStep c={c} />;
    case "profile": return <ProfileStep c={c} />;
    case "roof": return <RoofStep c={c} />;
    case "windows_doors": return <div className="space-y-5" data-testid="step-windows_doors"><WindowEditor c={c} /><ProductList c={c} kind="windows" /><ProductList c={c} kind="doors" /></div>;
    case "surface_treatment": return <div className="space-y-5" data-testid="step-surface_treatment"><FinishList c={c} side="exterior" /><FinishList c={c} side="interior" /></div>;
    case "extras": return <ExtrasStep c={c} />;
    case "delivery": return <DeliveryStep c={c} />;
    default: return null;
  }
}

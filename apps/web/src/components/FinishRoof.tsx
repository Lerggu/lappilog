"use client";
import { numLocale, t } from "@/i18n";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { useComponents, useProduct } from "@/lib/componentData";
import { FAMILY_LABEL, ROOF_TYPE_LABEL, displayColor, packsLabel, priceLabel, type ComponentItem, type RoofColor } from "@/lib/components";
import { setRoofMaterial, setWallFinish } from "@/lib/tools";
import { issueHint, issueTitle } from "@/lib/issues";
import ProductPicker, { ProductSummary, StatusBadge } from "./ProductPicker";

/** Värilaatta: hex → valmistajan arvo; color_family → neutraali paletti; muuten harmaa laatta ja teksti. */
export function ColorTile({ hex, status, family, code, name, selected, onClick, disabled }: {
  hex?: string | null; status?: string | null; family?: string | null; code?: string | null; name?: string | null;
  selected?: boolean; onClick?: () => void; disabled?: boolean;
}) {
  const d = displayColor({ hex, hex_status: status, color_family: family });
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-pressed={!!selected} data-color-code={code ?? ""} data-color-source={d.source}
      title={`${code ?? ""} ${name ?? ""} – ${d.label}${hex && d.source === "hex" ? ` (${hex})` : ""}`.trim()}
      className={`relative h-11 w-11 rounded border text-[8px] leading-tight overflow-hidden flex items-end justify-center disabled:opacity-50 ${selected ? "ring-2 ring-amber-500 border-amber-700" : "border-slate-400"}`}
      style={{ background: d.color ?? "#d1d5db" }}>
      {d.source === "none" && <span className="absolute inset-0 grid place-items-center text-slate-700 px-0.5 text-center">{t("finish.ei_varia")}</span>}
      {d.approximate && <span className="absolute right-0 top-0 bg-white/80 text-slate-800 px-0.5 rounded-bl" aria-label={t("finish.likimaarainen_vari")}>≈</span>}
      <span className="bg-white/75 text-slate-900 w-full text-center truncate">{code ?? name}</span>
    </button>
  );
}

const sideLabel = (s: "exterior" | "interior") => (s === "exterior" ? t("finish.side_exterior") : t("finish.sisapinta"));

function StainBlock({ side }: { side: "exterior" | "interior" }) {
  const { spec, model, runTool, busy, role, mock } = useStore();
  const ref = side === "exterior" ? spec?.finish?.exterior_stain_ref : spec?.finish?.interior_stain_ref;
  const surf = model?.finish?.surfaces.find((s) => s.side === side);
  const [open, setOpen] = useState(false);
  const { data, loading, error } = useComponents(open ? { category: side === "exterior" ? "wall_stain" : "interior_stain", limit: 200 } : null);
  const product = useProduct(ref);
  const canEdit = role !== "viewer" && !mock;
  const key = side === "exterior" ? "exterior_stain_ref" : "interior_stain_ref";
  const choose = (it: ComponentItem) => { const c = setWallFinish({ [key]: it.id }); void runTool(c.tool, c.args); };
  return (
    <div className="border rounded p-2 space-y-1" data-testid={`stain-${side}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium text-sm">{side === "exterior" ? t("mat.stain_ext") : t("mat.stain_int")}</span>
        <span className="flex gap-1">
          {ref && canEdit && <button disabled={busy} className="text-xs border rounded px-1.5 py-0.5 disabled:opacity-40" onClick={() => { const c = setWallFinish({ [key]: null }); void runTool(c.tool, c.args); }}>{t("common.poista")}</button>}
          <button className="text-xs border rounded px-1.5 py-0.5" onClick={() => setOpen((o) => !o)} data-testid={`stain-toggle-${side}`}>{open ? t("finish.sulje_savykartta") : ref ? t("finish.vaihda_savy") : t("finish.valitse_savy")}</button>
        </span>
      </div>
      {surf ? (
        <div className="text-xs space-y-0.5" data-testid={`stain-summary-${side}`}>
          <div className="flex items-center gap-2">
            <ColorTile hex={surf.hex} status={surf.hex_status} code={surf.color_code} name={surf.color_name} selected />
            <span>{surf.color_code} {surf.color_name}<span className="block text-slate-500">{product ? `${product.manufacturer} ${product.model}` : surf.product_ref}</span></span>
          </div>
          <div>{sideLabel(side)} {surf.area_m2.toLocaleString(numLocale())} m² · {t("finish.coats_default", { n: surf.coats })}</div>
          <div data-testid={`stain-liters-${side}`}>
            {surf.liters == null ? t("finish.litramaaraa_ei_voi_laskea_riittoisuus") : `${surf.liters.toLocaleString(numLocale())} l`}
            {surf.liters_range && t("finish.liters_range", { range: surf.liters_range.map((x) => x.toLocaleString(numLocale())).join("–") })}
          </div>
          <div>{t("finish.pakkausehdotus")} {packsLabel(surf.packs)}</div>
          {product && <div className="text-slate-600">{priceLabel(product)} {t("finish.savyttamaton_savytys_erikseen")}</div>}
          {surf.hex == null && <div className="text-amber-800">{t("finish.savylle_ei_ole_nayttovaria_3d")}</div>}
        </div>
      ) : <p className="text-xs text-slate-500">{t("finish.ei_valittu_puu_nakyy_luonnonvarisena")}</p>}
      {open && (
        <div data-testid={`swatch-map-${side}`}>
          {loading && <p className="text-xs text-slate-500">{t("finish.haetaan_savyja")}</p>}
          {error && <p className="text-xs text-red-700">{error}</p>}
          <div className="flex flex-wrap gap-1.5 max-h-64 overflow-auto p-0.5">
            {data?.items.map((it) => (
              <ColorTile key={it.id} hex={it.hex as string | null} status={it.hex_status as string | null} code={it.color_code as string | null} name={it.color_name as string | null}
                selected={it.id === ref} disabled={busy || !canEdit} onClick={() => choose(it)} />
            ))}
          </div>
          {data && <p className="text-[10px] text-slate-500 mt-1">{t("finish.shades_by", { n: data.total })} {Array.from(new Set(data.items.map((i) => `${i.manufacturer} ${i.model}`))).join(", ")}</p>}
        </div>
      )}
    </div>
  );
}

export function FinishSection() {
  return (
    <div className="space-y-2" data-testid="finish-section">
      <StainBlock side="exterior" />
      <StainBlock side="interior" />
      <p className="text-[11px] text-slate-500">{t("finish.nayton_vari_on_suuntaa_antava")}</p>
    </div>
  );
}

export function RoofMaterialSection() {
  const { spec, model, runTool, busy, role, mock } = useStore();
  const [picking, setPicking] = useState(false);
  const [onlyFits, setOnlyFits] = useState(false);
  const ref = spec?.finish?.roof_material_ref ?? null;
  const code = spec?.finish?.roof_color_code ?? null;
  const product = useProduct(ref);
  if (!spec || !model) return null;
  const canEdit = role !== "viewer" && !mock;
  const r = model.finish?.roofing;
  const pitch = spec.roof.pitch_deg;
  const issues = model.issues.filter((i) => i.code === "ROOF_PITCH_MATERIAL" || i.code === "ROOF_COLOR_UNKNOWN" || i.code === "ROOF_COLOR_WITHOUT_MATERIAL" || i.code === "ROOF_MATERIAL_NO_ROOF");
  const colors: RoofColor[] = (product?.colors as RoofColor[] | undefined) ?? [];
  const pick = (it: ComponentItem) => { setPicking(false); const c = setRoofMaterial(it.id); void runTool(c.tool, c.args); };
  return (
    <div className="space-y-2" data-testid="roof-material">
      {product ? <ProductSummary item={product} compact /> : ref ? <p className="text-sm">{ref}</p> : <p className="text-xs text-slate-500">{t("finish.katemateriaalia_ei_ole_valittu_kate")}</p>}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button disabled={busy || !canEdit} className="border rounded px-2 py-1 disabled:opacity-40" data-testid="choose-roof" onClick={() => setPicking(true)}>{ref ? t("finish.vaihda_kate") : t("finish.valitse_kate")}</button>
        {ref && <button disabled={busy || !canEdit} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => { const c = setRoofMaterial(null); void runTool(c.tool, c.args); }}>{t("finish.poista_kate")}</button>}
        <label className="flex items-center gap-1"><input type="checkbox" checked={onlyFits} onChange={(e) => setOnlyFits(e.target.checked)} />{t("finish.only_fits_pitch", { pitch })}</label>
      </div>
      {issues.map((i, k) => (
        <div key={k} className="border rounded px-2 py-1 text-xs bg-amber-50 border-amber-300 text-amber-900" data-testid={`roof-issue-${i.code}`}>
          <b>{issueTitle(i) ?? i.code}</b> {i.message}{issueHint(i) && <div className="opacity-80">{issueHint(i)}</div>}
        </div>
      ))}
      {ref && colors.length > 0 && (
        <div data-testid="roof-colors">
          <div className="text-xs font-medium mb-1">{t("finish.vari")}</div>
          <div className="flex flex-wrap gap-1.5 max-h-48 overflow-auto p-0.5">
            {colors.map((c) => (
              <ColorTile key={c.code} hex={c.hex} status={c.hex_status} family={c.color_family} code={c.code} name={c.name} selected={c.code === code}
                disabled={busy || !canEdit} onClick={() => { const cmd = setRoofMaterial(ref, c.code); void runTool(cmd.tool, cmd.args); }} />
            ))}
          </div>
          <p className="text-[10px] text-slate-500 mt-1">{t("finish.likimaarainen_nayttovari_valmistaja_ei_julkaise")}</p>
        </div>
      )}
      {ref && colors.length === 0 && product && <p className="text-xs text-amber-800">{t("finish.katteen_varivaihtoehtoja_ei_ole_kirjastossa")}</p>}
      {r && (
        <dl className="grid grid-cols-2 gap-x-2 text-xs" data-testid="roof-summary">
          <dt>{t("finish.vari")}</dt><dd className="text-right">{r.color_code ? `${r.color_code} ${r.color_name ?? ""}` : t("common.ei_valittu_2")}{r.color_family && r.hex == null ? ` (${FAMILY_LABEL[r.color_family] ?? r.color_family})` : ""}</dd>
          <dt>{t("common.tyyppi")}</dt><dd className="text-right">{ROOF_TYPE_LABEL[r.type ?? ""] ?? "–"}</dd>
          <dt>{t("common.lappeiden_ala")}</dt><dd className="text-right">{r.roof_area_m2 == null ? "–" : `${r.roof_area_m2.toLocaleString(numLocale())} m²`}</dd>
          <dt>{t("finish.roofing_waste", { pct: r.waste_pct })}</dt><dd className="text-right" data-testid="roofing-area">{r.area_m2 == null ? "–" : `${r.area_m2.toLocaleString(numLocale())} m²`}</dd>
          <dt>{t("right.weight")}</dt><dd className="text-right">{r.weight_kg == null ? "–" : `${r.weight_kg.toLocaleString(numLocale())} kg`}</dd>
          <dt>{t("finish.sallittu_kaltevuus")}</dt><dd className="text-right">{r.min_pitch_deg == null ? t("finish.ei_tiedossa") : `${r.min_pitch_deg}°${r.max_pitch_deg == null ? "–" : `–${r.max_pitch_deg}°`}`} {t("finish.roof_pitch", { pitch })}</dd>
          <dt>{t("common.status")}</dt><dd className="text-right"><StatusBadge status={product?.status} /></dd>
        </dl>
      )}
      {picking && <ProductPicker title={t("finish.valitse_katemateriaali")} categories={["roofing"]} base={onlyFits ? { pitch_deg: pitch } : undefined} onPick={pick} onClose={() => setPicking(false)} />}
    </div>
  );
}

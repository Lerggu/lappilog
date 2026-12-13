"use client";
import { useEffect, useState, type ReactNode } from "react";
import { useComponents } from "@/lib/componentData";
import {
  CATEGORY_LABEL, ROOF_TYPE_LABEL, fieldsMissingText, STATUS_HINT, STATUS_LABEL, keyDims, priceLabel, statusKind,
  type ComponentCategory, type ComponentItem, type ComponentQuery,
} from "@/lib/components";
import { t as tr } from "@/i18n";

const PAGE = 8;

export function StatusBadge({ status }: { status: string | null | undefined }) {
  const k = statusKind(status);
  const cls = k === "verified" ? "bg-emerald-100 text-emerald-900" : k === "guideline" ? "bg-sky-100 text-sky-900" : k === "unverified" ? "bg-amber-100 text-amber-900" : "bg-slate-200 text-slate-700";
  return <span className={`text-[10px] rounded px-1 py-px ${cls}`} title={STATUS_HINT[k]} data-status={k}>{STATUS_LABEL[k]}</span>;
}

/** Tuoterivin yhteinen esitys: valmistaja, malli, keskeiset mitat, status, lähde, julkinen hinta. */
export function ProductSummary({ item, compact }: { item: ComponentItem; compact?: boolean }) {
  return (
    <div className="min-w-0 text-left">
      <div className="text-sm font-medium break-words">{item.manufacturer ?? "–"} · {item.model ?? item.id}</div>
      <div className="text-xs text-slate-600 break-words">{keyDims(item)}</div>
      <div className="flex flex-wrap items-center gap-1.5 mt-0.5 text-xs">
        <StatusBadge status={item.status} />
        {fieldsMissingText(item) && <span data-testid="fields-missing" className="text-[10px] rounded px-1 py-px bg-orange-100 text-orange-900 border border-orange-300" title={tr("picker.status_ei_kata_puuttuvia_kenttia")}>{fieldsMissingText(item)}</span>}
        <span className={item.price_eur == null ? "text-amber-800" : "text-slate-700"} data-testid="price">{priceLabel(item)}</span>
        {item.source ? <a href={item.source} target="_blank" rel="noopener noreferrer" className="underline text-sky-800">{tr("picker.lahde")}</a> : <span className="text-slate-500">{tr("picker.lahde_puuttuu")}</span>}
        {!compact && item.price_status && item.price_eur != null && <span className="text-[10px] text-slate-400" title={item.price_status}>{tr("picker.vahittaishinta_ei_tarjous")}</span>}
      </div>
    </div>
  );
}

export interface PickerProps {
  title: string;
  /** Valittavat kategoriat; useampi → kategoriavalitsin (tuoteselain). */
  categories: ComponentCategory[];
  base?: ComponentQuery;
  /** Aloitusarvo kiukaan tilavuussuodattimelle (m³). */
  roomVolume?: number | null;
  onPick?: (item: ComponentItem) => void;
  onClose: () => void;
  footer?: ReactNode;
  /** Lisävalinta ilman tuotetta (esim. parametrinen laude, "poista tuote"). */
  extraChoice?: { label: string; onChoose: () => void };
  pickLabel?: string;
}

/** Yleinen komponenttivalitsin: suodattimet (GET /api/components), sivutus (offset), tuoterivit. */
export default function ProductPicker({ title, categories, base, roomVolume, onPick, onClose, footer, extraChoice, pickLabel }: PickerProps) {
  const [category, setCategory] = useState<ComponentCategory>(categories[0]);
  const [type, setType] = useState("");
  const [manufacturer, setManufacturer] = useState("");
  const [status, setStatus] = useState("");
  const [use, setUse] = useState(base?.use ?? "");
  const [volume, setVolume] = useState(roomVolume ? String(roomVolume) : "");
  const [offset, setOffset] = useState(0);
  const [applied, setApplied] = useState({ manufacturer: "", volume: roomVolume ? String(roomVolume) : "" });
  useEffect(() => {
    const t = setTimeout(() => { setApplied({ manufacturer: manufacturer.trim(), volume: volume.trim() }); setOffset(0); }, 300);
    return () => clearTimeout(t);
  }, [manufacturer, volume]);

  const q: ComponentQuery = { ...base, category, limit: PAGE, offset };
  if (type) q.type = type;
  if (status) q.status = status;
  if (use) q.use = use;
  if (applied.manufacturer) q.manufacturer = applied.manufacturer;
  const v = Number(applied.volume.replace(",", "."));
  if (category === "sauna_heaters" && Number.isFinite(v) && v > 0) q.room_volume_m3 = v;
  const { data, loading, error } = useComponents(q);
  const total = data?.total ?? 0;
  const reset = <T,>(set: (x: T) => void) => (x: T) => { set(x); setOffset(0); };

  const typeOptions: [string, string][] =
    category === "sauna_heaters" ? [["wood", tr("picker.t_wood")], ["electric", tr("picker.sahkokiuas")]]
      : category === "roofing" ? Object.entries(ROOF_TYPE_LABEL).filter(([k]) => k !== "other")
        : category === "windows" ? [["side_hung", tr("picker.t_side")], ["top_hung", tr("picker.paalta_avattava")], ["tilt_turn", tr("picker.t_tilt")], ["fixed", tr("picker.kiintea")]]
          : category === "doors" ? [["exterior", tr("picker.d_exterior")], ["terrace", tr("picker.d_terrace")], ["sauna_glass", tr("picker.d_sauna_glass")], ["interior", tr("picker.valiovi")]]
            : category === "chimneys" ? [["steel", tr("picker.teras")], ["element", tr("picker.c_element")], ["masonry", tr("picker.c_masonry")]] : [];

  return (
    <div className="fixed inset-0 bg-black/40 grid place-items-center z-50 p-2" role="dialog" aria-modal="true" aria-label={title} data-testid="product-picker">
      <div className="bg-white rounded shadow-lg w-[44rem] max-w-full max-h-[90vh] flex flex-col">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <h2 className="font-semibold">{title}</h2>
          <button onClick={onClose} aria-label={tr("picker.sulje_valitsin")} className="px-2" data-testid="picker-close">✕</button>
        </div>
        <div className="px-3 py-2 border-b grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
          {categories.length > 1 && (
            <label>{tr("picker.tuoteryhma")}
              <select aria-label={tr("picker.tuoteryhma")} value={category} onChange={(e) => { setCategory(e.target.value as ComponentCategory); setType(""); setUse(""); setOffset(0); }} className="block w-full border rounded px-1 py-1">
                {categories.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c] ?? c}</option>)}
              </select>
            </label>
          )}
          {typeOptions.length > 0 && (
            <label>{tr("common.tyyppi")}
              <select aria-label={tr("common.tyyppi")} value={type} onChange={(e) => reset(setType)(e.target.value)} className="block w-full border rounded px-1 py-1">
                <option value="">{tr("market.all")}</option>
                {typeOptions.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          )}
          {category === "trims" && (
            <label>{tr("picker.kaytto")}
              <select aria-label={tr("picker.kaytto")} value={use} onChange={(e) => reset(setUse)(e.target.value)} className="block w-full border rounded px-1 py-1">
                <option value="">{tr("market.all")}</option><option value="exterior">{tr("picker.ulko")}</option><option value="interior">{tr("picker.sisa")}</option>
              </select>
            </label>
          )}
          {category === "sauna_heaters" && (
            <label>{tr("picker.huoneen_tilavuus_m")}
              <input aria-label={tr("picker.huoneen_tilavuus")} inputMode="decimal" value={volume} onChange={(e) => setVolume(e.target.value)} placeholder={tr("picker.ei_rajausta")} className="block w-full border rounded px-1 py-1" />
            </label>
          )}
          <label>{tr("kind.manufacturer")}
            <input aria-label={tr("kind.manufacturer")} value={manufacturer} onChange={(e) => setManufacturer(e.target.value)} placeholder={tr("picker.esim_harvia")} className="block w-full border rounded px-1 py-1" />
          </label>
          <label>{tr("common.status")}
            <select aria-label={tr("common.status")} value={status} onChange={(e) => reset(setStatus)(e.target.value)} className="block w-full border rounded px-1 py-1">
              <option value="">{tr("market.all")}</option><option value="verified_from_source">{tr("picker.vahvistettu_lahteesta")}</option><option value="guideline">{tr("picker.ohjearvo")}</option>
              <option value="unverified">{tr("check.unverified")}</option><option value="missing">{tr("picker.puuttuu")}</option>
            </select>
          </label>
        </div>
        {category === "sauna_heaters" && applied.volume && (
          <p className="px-3 pt-1 text-[11px] text-slate-500">{tr("picker.volume_filter_note", { volume: applied.volume })}</p>
        )}
        <div className="flex-1 min-h-0 overflow-auto px-3 py-2 space-y-1" data-testid="product-list">
          {extraChoice && (
            <button onClick={extraChoice.onChoose} className="w-full text-left border border-dashed rounded px-2 py-1.5 text-sm hover:bg-slate-50" data-testid="picker-extra">{extraChoice.label}</button>
          )}
          {loading && <p className="text-sm text-slate-500">{tr("picker.haetaan_tuotteita")}</p>}
          {error && <p className="text-sm text-red-700" data-testid="picker-error">{error}</p>}
          {!loading && !error && data?.items.length === 0 && <p className="text-sm text-slate-500">{tr("picker.ei_hakua_vastaavia_tuotteita_loysenna")}</p>}
          {data?.items.map((it) => (
            <div key={it.id} className="border rounded px-2 py-1.5 flex items-start gap-2 hover:bg-slate-50" data-product={it.id}>
              <div className="flex-1 min-w-0"><ProductSummary item={it} /></div>
              {onPick && <button onClick={() => onPick(it)} className="shrink-0 border rounded px-2 py-1 text-sm bg-emerald-700 text-white" data-testid="pick-product">{pickLabel ?? tr("picker.pick")}</button>}
            </div>
          ))}
        </div>
        <div className="border-t px-3 py-2 flex items-center justify-between text-xs gap-2">
          <span data-testid="picker-count">{total ? `${offset + 1}–${Math.min(offset + PAGE, total)} / ${total}` : tr("picker.0_tuotetta")}</span>
          <span className="flex gap-1">
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="border rounded px-2 py-1 disabled:opacity-40">{tr("picker.edellinen")}</button>
            <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)} className="border rounded px-2 py-1 disabled:opacity-40" data-testid="picker-next">{tr("picker.seuraava")}</button>
          </span>
        </div>
        {footer && <div className="border-t px-3 py-2 text-sm">{footer}</div>}
        <p className="px-3 pb-2 text-[10px] text-slate-500">{tr("picker.tuotetiedot_ovat_julkista_lahdetietoa_hinnat")}</p>
      </div>
    </div>
  );
}

"use client";
import { useEffect, useState, type ReactNode } from "react";
import { useComponents } from "@/lib/componentData";
import {
  CATEGORY_LABEL, ROOF_TYPE_LABEL, fieldsMissingText, STATUS_HINT, STATUS_LABEL, keyDims, priceLabel, statusKind,
  type ComponentCategory, type ComponentItem, type ComponentQuery,
} from "@/lib/components";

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
        {fieldsMissingText(item) && <span data-testid="fields-missing" className="text-[10px] rounded px-1 py-px bg-orange-100 text-orange-900 border border-orange-300" title="Status ei kata puuttuvia kenttiä">{fieldsMissingText(item)}</span>}
        <span className={item.price_eur == null ? "text-amber-800" : "text-slate-700"} data-testid="price">{priceLabel(item)}</span>
        {item.source ? <a href={item.source} target="_blank" rel="noopener noreferrer" className="underline text-sky-800">lähde</a> : <span className="text-slate-500">lähde puuttuu</span>}
        {!compact && item.price_status && item.price_eur != null && <span className="text-[10px] text-slate-400" title={item.price_status}>(vähittäishinta, ei tarjous)</span>}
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
export default function ProductPicker({ title, categories, base, roomVolume, onPick, onClose, footer, extraChoice, pickLabel = "Valitse" }: PickerProps) {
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
    category === "sauna_heaters" ? [["wood", "Puukiuas"], ["electric", "Sähkökiuas"]]
      : category === "roofing" ? Object.entries(ROOF_TYPE_LABEL).filter(([k]) => k !== "other")
        : category === "windows" ? [["side_hung", "Sivusta avattava"], ["top_hung", "Päältä avattava"], ["tilt_turn", "Kallistettava"], ["fixed", "Kiinteä"]]
          : category === "doors" ? [["exterior", "Ulko-ovi"], ["terrace", "Terassiovi"], ["sauna_glass", "Saunan lasiovi"], ["interior", "Väliovi"]]
            : category === "chimneys" ? [["steel", "Teräs"], ["element", "Elementti"], ["masonry", "Muuraus"]] : [];

  return (
    <div className="fixed inset-0 bg-black/40 grid place-items-center z-50 p-2" role="dialog" aria-modal="true" aria-label={title} data-testid="product-picker">
      <div className="bg-white rounded shadow-lg w-[44rem] max-w-full max-h-[90vh] flex flex-col">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <h2 className="font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Sulje valitsin" className="px-2" data-testid="picker-close">✕</button>
        </div>
        <div className="px-3 py-2 border-b grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
          {categories.length > 1 && (
            <label>Tuoteryhmä
              <select aria-label="Tuoteryhmä" value={category} onChange={(e) => { setCategory(e.target.value as ComponentCategory); setType(""); setUse(""); setOffset(0); }} className="block w-full border rounded px-1 py-1">
                {categories.map((c) => <option key={c} value={c}>{CATEGORY_LABEL[c] ?? c}</option>)}
              </select>
            </label>
          )}
          {typeOptions.length > 0 && (
            <label>Tyyppi
              <select aria-label="Tyyppi" value={type} onChange={(e) => reset(setType)(e.target.value)} className="block w-full border rounded px-1 py-1">
                <option value="">Kaikki</option>
                {typeOptions.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          )}
          {category === "trims" && (
            <label>Käyttö
              <select aria-label="Käyttö" value={use} onChange={(e) => reset(setUse)(e.target.value)} className="block w-full border rounded px-1 py-1">
                <option value="">Kaikki</option><option value="exterior">Ulko</option><option value="interior">Sisä</option>
              </select>
            </label>
          )}
          {category === "sauna_heaters" && (
            <label>Huoneen tilavuus (m³)
              <input aria-label="Huoneen tilavuus" inputMode="decimal" value={volume} onChange={(e) => setVolume(e.target.value)} placeholder="ei rajausta" className="block w-full border rounded px-1 py-1" />
            </label>
          )}
          <label>Valmistaja
            <input aria-label="Valmistaja" value={manufacturer} onChange={(e) => setManufacturer(e.target.value)} placeholder="esim. Harvia" className="block w-full border rounded px-1 py-1" />
          </label>
          <label>Status
            <select aria-label="Status" value={status} onChange={(e) => reset(setStatus)(e.target.value)} className="block w-full border rounded px-1 py-1">
              <option value="">Kaikki</option><option value="verified_from_source">Vahvistettu lähteestä</option><option value="guideline">Ohjearvo</option>
              <option value="unverified">Vahvistamaton</option><option value="missing">Puuttuu</option>
            </select>
          </label>
        </div>
        {category === "sauna_heaters" && applied.volume && (
          <p className="px-3 pt-1 text-[11px] text-slate-500">Näytetään kiukaat, joiden tilavuusalue sisältää {applied.volume} m³. Tuotteen, jolta alue puuttuu, ei näytetä.</p>
        )}
        <div className="flex-1 min-h-0 overflow-auto px-3 py-2 space-y-1" data-testid="product-list">
          {extraChoice && (
            <button onClick={extraChoice.onChoose} className="w-full text-left border border-dashed rounded px-2 py-1.5 text-sm hover:bg-slate-50" data-testid="picker-extra">{extraChoice.label}</button>
          )}
          {loading && <p className="text-sm text-slate-500">Haetaan tuotteita…</p>}
          {error && <p className="text-sm text-red-700" data-testid="picker-error">{error}</p>}
          {!loading && !error && data?.items.length === 0 && <p className="text-sm text-slate-500">Ei hakua vastaavia tuotteita. Löysennä suodattimia.</p>}
          {data?.items.map((it) => (
            <div key={it.id} className="border rounded px-2 py-1.5 flex items-start gap-2 hover:bg-slate-50" data-product={it.id}>
              <div className="flex-1 min-w-0"><ProductSummary item={it} /></div>
              {onPick && <button onClick={() => onPick(it)} className="shrink-0 border rounded px-2 py-1 text-sm bg-emerald-700 text-white" data-testid="pick-product">{pickLabel}</button>}
            </div>
          ))}
        </div>
        <div className="border-t px-3 py-2 flex items-center justify-between text-xs gap-2">
          <span data-testid="picker-count">{total ? `${offset + 1}–${Math.min(offset + PAGE, total)} / ${total}` : "0 tuotetta"}</span>
          <span className="flex gap-1">
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="border rounded px-2 py-1 disabled:opacity-40">Edellinen</button>
            <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)} className="border rounded px-2 py-1 disabled:opacity-40" data-testid="picker-next">Seuraava</button>
          </span>
        </div>
        {footer && <div className="border-t px-3 py-2 text-sm">{footer}</div>}
        <p className="px-3 pb-2 text-[10px] text-slate-500">Tuotetiedot ovat julkista lähdetietoa; hinnat ovat vähittäishintoja eivätkä tarjouksia. Ihmisen tarkistus ennen tilausta.</p>
      </div>
    </div>
  );
}

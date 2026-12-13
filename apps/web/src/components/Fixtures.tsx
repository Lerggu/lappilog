"use client";
import { numLocale } from "@/i18n";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { useProduct } from "@/lib/componentData";
import { keyDims, localSize, type ComponentItem } from "@/lib/components";
import { removeFixture, rotate90, setOpeningProduct, setOpeningTrim, updateFixture, type FixtureKind, type ToolCall } from "@/lib/tools";
import { fmtMm, polygonCentroid } from "@/lib/geometry";
import { issueHint, issueTitle } from "@/lib/issues";
import type { Fixture, Opening } from "@/types";
import ProductPicker, { ProductSummary } from "./ProductPicker";
import { NumField } from "./ui";

export const FIXTURE_LABEL: Record<FixtureKind, string> = { sauna_heater: "Kiuas", chimney: "Savupiippu", sauna_bench: "Lauteet" };

/** Huoneen mitoitustilavuuden arvio kiukaan suodatukseen: ala × matalin seinän yläpinta × 1,5 (moottorin hirsikerroin, ei lasipintoja). Vain ehdotus. */
export function estimateRoomVolume(areaM2: number | undefined, wallTopMm: number | undefined): number | null {
  if (!areaM2 || !wallTopMm) return null;
  return Math.round(areaM2 * (wallTopMm / 1000) * 1.5 * 10) / 10;
}

function useRoomChoice() {
  const { spec, model, selection } = useStore();
  const rooms = spec?.floors.flatMap((f) => f.rooms) ?? [];
  const sel = selection?.kind === "room" ? rooms.find((r) => r.id === selection.id) : undefined;
  const sauna = rooms.find((r) => /sauna|löyly/i.test(`${r.function ?? ""} ${r.name}`));
  const room = sel ?? sauna ?? rooms[0];
  const modelRoom = model?.rooms.find((r) => r.room_id === room?.id);
  const minTop = model?.walls.length ? Math.min(...model.walls.map((w) => w.top_z_mm)) : undefined;
  const heater = model?.fixtures?.find((f) => f.kind === "sauna_heater" && f.room_id === room?.id);
  const volume = heater?.effective_room_volume_m3 ?? estimateRoomVolume(modelRoom?.area_m2, minTop);
  return { room, volume, fromHeater: heater?.effective_room_volume_m3 != null };
}

/** Kalusteet-osio: lisää kiuas / savupiippu / lauteet valittuun huoneeseen; sijoitus 2D-pohjassa klikkaamalla. */
export function FixturesSection() {
  const { spec, model, select, selection, setPlacing, busy, role, mock } = useStore();
  const { room, volume, fromHeater } = useRoomChoice();
  const [picking, setPicking] = useState<FixtureKind | null>(null);
  if (!spec || !model) return null;
  const canEdit = role !== "viewer" && !mock;
  const fixtures = model.fixtures ?? [];
  const start = (kind: FixtureKind, item: ComponentItem | null) => {
    setPicking(null);
    setPlacing({ kind, product_ref: item?.id ?? null, room_id: room?.id ?? null, label: item ? `${item.manufacturer} ${item.model}` : "Parametrinen laude" });
  };
  return (
    <div className="space-y-2" data-testid="fixtures-section">
      <div className="text-xs text-slate-600">Kohdehuone: <b>{room?.name ?? "–"}</b>{room && selection?.kind !== "room" ? " (valitse toinen huone pohjakuvasta)" : ""}</div>
      <div className="flex flex-wrap gap-1">
        {(["sauna_heater", "chimney", "sauna_bench"] as const).map((k) => (
          <button key={k} disabled={busy || !canEdit || !room} onClick={() => setPicking(k)} data-testid={`add-${k}`}
            className="border rounded px-2 py-1 text-sm disabled:opacity-40 hover:bg-slate-50">+ {FIXTURE_LABEL[k]}</button>
        ))}
      </div>
      <ul className="text-sm space-y-0.5" data-testid="fixture-list">
        {fixtures.map((f) => (
          <li key={f.fixture_id}>
            <button className={`hover:underline text-left ${selection?.kind === "fixture" && selection.id === f.fixture_id ? "font-semibold" : ""}`} onClick={() => select({ kind: "fixture", id: f.fixture_id })}>
              {f.fixture_id} · {FIXTURE_LABEL[f.kind]}{f.product_ref ? ` · ${f.product_ref}` : " · parametrinen"}
            </button>
          </li>
        ))}
        {!fixtures.length && <li className="text-xs text-slate-500">Ei kalusteita.</li>}
      </ul>
      {picking === "sauna_heater" && (
        <ProductPicker title="Valitse kiuas" categories={["sauna_heaters"]} roomVolume={volume} onPick={(it) => start("sauna_heater", it)} onClose={() => setPicking(null)} pickLabel="Valitse kiuas"
          footer={<span className="text-xs text-slate-600">{volume != null ? `Huoneen mitoitustilavuus ${volume.toLocaleString(numLocale())} m³ (${fromHeater ? "moottorin laskema" : "arvio: ala × korkeus × 1,5, ei lasipintoja"}).` : "Huoneen tilavuutta ei tiedetä: anna se käsin."}</span>} />
      )}
      {picking === "chimney" && <ProductPicker title="Valitse savupiippu" categories={["chimneys"]} onPick={(it) => start("chimney", it)} onClose={() => setPicking(null)} />}
      {picking === "sauna_bench" && (
        <ProductPicker title="Valitse lauteet" categories={["sauna_benches"]} onPick={(it) => start("sauna_bench", it)} onClose={() => setPicking(null)}
          extraChoice={{ label: "Parametrinen laude (ei tuotetta): pituus, syvyys ja tasot säädettävissä", onChoose: () => start("sauna_bench", null) }} />
      )}
    </div>
  );
}

/** Kalusteen sijoituskehotus 2D-pohjan päällä (Plan2D käyttää). Palauttaa huoneen keskipisteen. */
export function roomCenter(spec: NonNullable<ReturnType<typeof useStore.getState>["spec"]>, roomId: string | null): { x: number; y: number } {
  const r = spec.floors.flatMap((f) => f.rooms).find((x) => x.id === roomId);
  if (r) return polygonCentroid(r.polygon);
  const ws = spec.floors.flatMap((f) => f.walls);
  const xs = ws.flatMap((w) => [w.start.x, w.end.x]), ys = ws.flatMap((w) => [w.start.y, w.end.y]);
  return { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: (Math.min(...ys) + Math.max(...ys)) / 2 };
}

const BENCH_PARAMS: [string, string][] = [["length_mm", "Pituus (mm)"], ["depth_mm", "Syvyys (mm)"], ["tiers", "Tasoja"]];

export function FixtureEditor({ id }: { id: string }) {
  const { spec, model, runTool, ask, select, busy, role, mock } = useStore();
  const fx: Fixture | undefined = spec?.floors.flatMap((f) => f.fixtures ?? []).find((f) => f.id === id);
  const res = model?.fixtures?.find((f) => f.fixture_id === id);
  const product = useProduct(fx?.product_ref);
  const [picking, setPicking] = useState(false);
  if (!spec || !model || !fx) return <p className="text-sm">Kalustetta ei löydy.</p>;
  const canEdit = role !== "viewer" && !mock;
  const call = (c: ToolCall) => runTool(c.tool, c.args, { lockedEntity: fx });
  const size = res ? localSize(res.footprint, res.rotation_deg) : null;
  const issues = model.issues.filter((i) => i.entity_id === id);
  const cat = fx.kind === "sauna_heater" ? "sauna_heaters" : fx.kind === "chimney" ? "chimneys" : "sauna_benches";
  return (
    <div className="text-sm space-y-1" data-testid="fixture-detail">
      <div className="text-lg font-semibold">{FIXTURE_LABEL[fx.kind]} {fx.id} {fx.locked && "🔒"}</div>
      {product ? <ProductSummary item={product} /> : <p className="text-xs text-slate-600">{fx.product_ref ?? "Parametrinen laude (ei tuotetta)"}</p>}
      {size && res && <div className="text-xs text-slate-600">Pohja {fmtMm(size.w)} × {fmtMm(size.d)} · korkeus {fmtMm(res.height_mm)} · kierto {res.rotation_deg}°{res.room_id ? ` · huone ${res.room_id}` : ""}</div>}
      {res?.kind === "sauna_heater" && (
        <div className="text-xs" data-testid="heater-volume">Löylyhuoneen mitoitustilavuus {res.effective_room_volume_m3 ?? "–"} m³ (huone {res.room_volume_m3 ?? "–"} m³){res.connects_to ? ` · piippu ${res.connects_to}` : ""}</div>
      )}
      {product && <div className="text-[11px] text-slate-500">{keyDims(product)}</div>}
      <NumField label="Keskipiste x (mm)" value={Math.round(fx.x_mm)} step={10} disabled={!canEdit || busy} testId="fx-x" onCommit={(v) => call(updateFixture(fx.id, { x_mm: v }))} />
      <NumField label="Keskipiste y (mm)" value={Math.round(fx.y_mm)} step={10} disabled={!canEdit || busy} testId="fx-y" onCommit={(v) => call(updateFixture(fx.id, { y_mm: v }))} />
      {fx.kind === "sauna_bench" && BENCH_PARAMS.map(([k, l]) => (
        <NumField key={k} label={l} value={Number(fx.params?.[k] ?? res?.params_used?.[k] ?? 0)} disabled={!canEdit || busy} onCommit={(v) => call(updateFixture(fx.id, { params: { [k]: v } }))} />
      ))}
      <div className="flex flex-wrap gap-1 pt-1">
        <button disabled={!canEdit || busy} data-testid="fx-rotate" className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => call(updateFixture(fx.id, { rotation_deg: rotate90(fx.rotation_deg) }))}>↻ Käännä 90°</button>
        {fx.kind !== "sauna_bench" || fx.product_ref ? <button disabled={!canEdit || busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => setPicking(true)}>Vaihda tuote</button> : null}
        <button disabled={!canEdit || busy} data-testid="fx-remove" className="border border-red-300 text-red-700 rounded px-2 py-1 disabled:opacity-40 hover:bg-red-50"
          onClick={() => ask({ title: `Poista ${FIXTURE_LABEL[fx.kind].toLowerCase()} ${fx.id}?`, message: "Kaluste poistetaan mallista. Muutos on kumottavissa (Kumoa).", confirmLabel: "Poista kaluste", danger: true,
            onConfirm: () => { const c = removeFixture(fx.id); select(null); void runTool(c.tool, c.args, { lockedEntity: fx }); } })}>Poista</button>
      </div>
      {res?.notes?.map((n, i) => <p key={i} className="text-xs text-slate-500">{n}</p>)}
      {issues.map((i, k) => (
        <div key={k} className="border rounded px-2 py-1 text-xs bg-amber-50 border-amber-300 text-amber-900"><b>{issueTitle(i) ?? i.code}</b> {i.message}{issueHint(i) && <div className="opacity-80">{issueHint(i)}</div>}</div>
      ))}
      {picking && (
        <ProductPicker title="Vaihda tuote" categories={[cat]} onClose={() => setPicking(false)}
          onPick={(it) => { setPicking(false); void call(updateFixture(fx.id, { product_ref: it.id })); }} />
      )}
    </div>
  );
}

function TrimRow({ o, side }: { o: Opening; side: "exterior" | "interior" }) {
  const { runTool, busy, role, mock, model } = useStore();
  const ref = side === "exterior" ? o.trim_exterior_ref : o.trim_interior_ref;
  const product = useProduct(ref);
  const [picking, setPicking] = useState(false);
  const canEdit = role !== "viewer" && !mock;
  const key = side === "exterior" ? "exterior_ref" : "interior_ref";
  const detail = model?.opening_details?.find((d) => d.opening_id === o.id)?.trims.find((t) => t.side === side);
  const set = (v: string | null) => { const c = setOpeningTrim(o.id, { [key]: v }); void runTool(c.tool, c.args, { lockedEntity: o }); };
  return (
    <div className="border rounded p-1.5 space-y-1" data-testid={`trim-${side}`}>
      <div className="flex items-center justify-between text-xs">
        <b>{side === "exterior" ? "Ulkovuorilauta" : "Sisävuorilauta"}</b>
        <span className="flex gap-1">
          <button disabled={busy || !canEdit} className="border rounded px-1.5 py-0.5 disabled:opacity-40" data-testid={`trim-pick-${side}`} onClick={() => setPicking(true)}>{ref ? "Vaihda" : "Valitse"}</button>
          {ref && <button disabled={busy || !canEdit} className="border rounded px-1.5 py-0.5 disabled:opacity-40" onClick={() => set(null)}>Poista</button>}
        </span>
      </div>
      {ref ? (product ? <ProductSummary item={product} compact /> : <span className="text-xs">{ref}</span>) : <span className="text-xs text-slate-500">Ei vuorilautaa.</span>}
      {detail && <div className="text-[11px] text-slate-500">Lautaa yhteensä {(detail.total_length_mm / 1000).toLocaleString(numLocale(), { maximumFractionDigits: 2 })} jm · leveys {detail.width_mm ?? "–"} mm</div>}
      {picking && <ProductPicker title={side === "exterior" ? "Valitse ulkovuorilauta" : "Valitse sisävuorilauta"} categories={["trims"]} base={{ use: side }} onClose={() => setPicking(false)}
        onPick={(it) => { setPicking(false); set(it.id); }} />}
    </div>
  );
}

/** Aukon tuotevalinta ja vuorilaudat (set_opening_product, set_opening_trim). */
export function OpeningProducts({ o }: { o: Opening }) {
  const { runTool, busy, role, mock, model } = useStore();
  const product = useProduct(o.product_ref);
  const [picking, setPicking] = useState(false);
  const [resize, setResize] = useState(false);
  const canEdit = role !== "viewer" && !mock;
  const detail = model?.opening_details?.find((d) => d.opening_id === o.id);
  const sizeIssue = model?.issues.find((i) => i.code === "OPENING_PRODUCT_SIZE_MISMATCH" && i.entity_id === o.id);
  const cat = o.kind === "door" ? "doors" : "windows";
  const set = (ref: string | null, rs: boolean) => { const c = setOpeningProduct(o.id, ref, rs); void runTool(c.tool, c.args, { lockedEntity: o }); };
  return (
    <div className="border-t pt-2 mt-2 space-y-2" data-testid="opening-products">
      <div className="flex items-center justify-between">
        <b className="text-sm">Tuote</b>
        <span className="flex gap-1 text-xs">
          <button disabled={busy || !canEdit} data-testid="choose-product" className="border rounded px-2 py-0.5 disabled:opacity-40" onClick={() => setPicking(true)}>Valitse tuote</button>
          {o.product_ref && <button disabled={busy || !canEdit} className="border rounded px-2 py-0.5 disabled:opacity-40" onClick={() => set(null, false)}>Poista</button>}
        </span>
      </div>
      {o.product_ref ? (product ? <ProductSummary item={product} /> : <p className="text-xs">{o.product_ref}</p>) : <p className="text-xs text-slate-500">Ei tuotetta: aukko on pelkkä mitta (oletuskustannus).</p>}
      {detail && detail.frame_depth_mm != null && <div className="text-[11px] text-slate-500">Karmin syvyys {detail.frame_depth_mm} mm ({detail.frame_depth_status})</div>}
      {sizeIssue && <div className="text-xs border rounded px-2 py-1 bg-amber-50 border-amber-300 text-amber-900" data-testid="size-mismatch">{sizeIssue.message}</div>}
      <TrimRow o={o} side="exterior" />
      <TrimRow o={o} side="interior" />
      {picking && (
        <ProductPicker title={o.kind === "door" ? "Valitse ovi" : "Valitse ikkuna"} categories={[cat]} onClose={() => setPicking(false)}
          onPick={(it) => { setPicking(false); set(it.id, resize); }}
          footer={<label className="flex items-center gap-2"><input type="checkbox" checked={resize} onChange={(e) => setResize(e.target.checked)} data-testid="resize-opening" />Mitoita aukko tuotteen mukaan (muuten aukon koko säilyy)</label>} />
      )}
    </div>
  );
}

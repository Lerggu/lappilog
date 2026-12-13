"use client";
import { numLocale, t as tr, tmap } from "@/i18n";
import { useState } from "react";
import { useStore } from "@/lib/store";
import { useProduct } from "@/lib/componentData";
import { keyDims, localSize, type ComponentItem } from "@/lib/components";
import { BENCH_SHAPE_IDS, removeFixture, rotate90, setOpeningProduct, setOpeningTrim, setSaunaBench, updateFixture, type BenchShape, type FixtureKind, type ToolCall } from "@/lib/tools";
import { fmtMm, polygonCentroid } from "@/lib/geometry";
import { issueHint, issueTitle } from "@/lib/issues";
import type { Fixture, Opening } from "@/types";
import ProductPicker, { ProductSummary } from "./ProductPicker";
import { NumField } from "./ui";

export const FIXTURE_LABEL: Record<FixtureKind, string> = tmap("fixture");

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
    setPlacing({ kind, product_ref: item?.id ?? null, room_id: room?.id ?? null, label: item ? `${item.manufacturer} ${item.model}` : tr("fixt.parametric_bench") });
  };
  return (
    <div className="space-y-2" data-testid="fixtures-section">
      <div className="text-xs text-slate-600">{tr("fixt.kohdehuone")} <b>{room?.name ?? "–"}</b>{room && selection?.kind !== "room" ? tr("fixt.valitse_toinen_huone_pohjakuvasta") : ""}</div>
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
              {f.fixture_id} · {FIXTURE_LABEL[f.kind]}{f.product_ref ? ` · ${f.product_ref}` : tr("fixt.parametrinen")}
            </button>
          </li>
        ))}
        {!fixtures.length && <li className="text-xs text-slate-500">{tr("fixt.ei_kalusteita")}</li>}
      </ul>
      {picking === "sauna_heater" && (
        <ProductPicker title={tr("fixt.valitse_kiuas")} categories={["sauna_heaters"]} roomVolume={volume} onPick={(it) => start("sauna_heater", it)} onClose={() => setPicking(null)} pickLabel={tr("fixt.valitse_kiuas")}
          footer={<span className="text-xs text-slate-600">{volume != null ? tr("fixt.room_volume_note", { volume: volume.toLocaleString(numLocale()), basis: fromHeater ? tr("fixt.basis_engine") : tr("fixt.arvio_ala_korkeus_1_5") }) : tr("fixt.huoneen_tilavuutta_ei_tiedeta_anna")}</span>} />
      )}
      {picking === "chimney" && <ProductPicker title={tr("fixt.valitse_savupiippu")} categories={["chimneys"]} onPick={(it) => start("chimney", it)} onClose={() => setPicking(null)} />}
      {picking === "sauna_bench" && (
        <ProductPicker title={tr("fixt.valitse_lauteet")} categories={["sauna_benches"]} onPick={(it) => start("sauna_bench", it)} onClose={() => setPicking(null)}
          extraChoice={{ label: tr("fixt.parametrinen_laude_ei_tuotetta_pituus"), onChoose: () => start("sauna_bench", null) }} />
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

const benchParams = (): [string, string][] => [["length_mm", tr("fixt.bench_length")], ["depth_mm", tr("fixt.bench_depth")], ["tiers", tr("fixt.bench_tiers")]];

export function FixtureEditor({ id }: { id: string }) {
  const { spec, model, runTool, ask, select, busy, role, mock } = useStore();
  const fx: Fixture | undefined = spec?.floors.flatMap((f) => f.fixtures ?? []).find((f) => f.id === id);
  const res = model?.fixtures?.find((f) => f.fixture_id === id);
  const product = useProduct(fx?.product_ref);
  const [picking, setPicking] = useState(false);
  if (!spec || !model || !fx) return <p className="text-sm">{tr("fixt.kalustetta_ei_loydy")}</p>;
  const canEdit = role !== "viewer" && !mock;
  const call = (c: ToolCall) => runTool(c.tool, c.args, { lockedEntity: fx });
  const size = res ? localSize(res.footprint, res.rotation_deg) : null;
  const issues = model.issues.filter((i) => i.entity_id === id);
  const cat = fx.kind === "sauna_heater" ? "sauna_heaters" : fx.kind === "chimney" ? "chimneys" : "sauna_benches";
  return (
    <div className="text-sm space-y-1" data-testid="fixture-detail">
      <div className="text-lg font-semibold">{FIXTURE_LABEL[fx.kind]} {fx.id} {fx.locked && "🔒"}</div>
      {product ? <ProductSummary item={product} /> : <p className="text-xs text-slate-600">{fx.product_ref ?? tr("fixt.parametrinen_laude_ei_tuotetta")}</p>}
      {size && res && <div className="text-xs text-slate-600">{tr("proj.template")} {fmtMm(size.w)} × {fmtMm(size.d)} {tr("common.korkeus")} {fmtMm(res.height_mm)} {tr("fixt.kierto")} {res.rotation_deg}°{res.room_id ? ` · ${tr("fixt.room_ref", { id: res.room_id })}` : ""}</div>}
      {res?.kind === "sauna_heater" && (
        <div className="text-xs" data-testid="heater-volume">{tr("fixt.loylyhuoneen_mitoitustilavuus")} {tr("fixt.heater_volume_vals", { eff: res.effective_room_volume_m3 ?? "–", room: res.room_volume_m3 ?? "–" })}{res.connects_to ? ` · ${tr("fixt.chimney", { id: res.connects_to })}` : ""}</div>
      )}
      {product && <div className="text-[11px] text-slate-500">{keyDims(product)}</div>}
      <NumField label={tr("fixt.keskipiste_x_mm")} value={Math.round(fx.x_mm)} step={10} disabled={!canEdit || busy} testId="fx-x" onCommit={(v) => call(updateFixture(fx.id, { x_mm: v }))} />
      <NumField label={tr("fixt.keskipiste_y_mm")} value={Math.round(fx.y_mm)} step={10} disabled={!canEdit || busy} testId="fx-y" onCommit={(v) => call(updateFixture(fx.id, { y_mm: v }))} />
      {fx.kind === "sauna_bench" && (res?.room_id ?? fx.room_id) && (
        <div className="flex flex-wrap items-end gap-2" data-testid="fx-bench-shape-row">
          <label className="text-xs">{tr("fixt.bench_shape")}
            <select className="ml-1 border rounded px-1 py-0.5" data-testid="fx-bench-shape" disabled={!canEdit || busy}
              value={String(res?.params_used?.shape ?? fx.params?.shape ?? "straight")}
              onChange={(e) => call(setSaunaBench(String(res?.room_id ?? fx.room_id), e.target.value as BenchShape, { tiers: Number(res?.params_used?.tiers ?? fx.params?.tiers) || null }))}>
              {BENCH_SHAPE_IDS.map((s) => <option key={s} value={s}>{tr(`cfg.bench.${s}`)}</option>)}
            </select>
          </label>
          <label className="text-xs">{tr("fixt.bench_tiers")}
            <select className="ml-1 border rounded px-1 py-0.5" data-testid="fx-bench-tiers" disabled={!canEdit || busy}
              value={String(res?.params_used?.tiers ?? fx.params?.tiers ?? "")}
              onChange={(e) => call(setSaunaBench(String(res?.room_id ?? fx.room_id), (String(res?.params_used?.shape ?? fx.params?.shape ?? "straight") as BenchShape), { tiers: Number(e.target.value) }))}>
              {[1, 2, 3].map((n) => <option key={n} value={String(n)}>{n}</option>)}
            </select>
          </label>
          {(res?.params_used?.shape === "l_shape" || fx.params?.shape === "l_shape") && (
            <button disabled={!canEdit || busy} data-testid="fx-bench-wing" className="border rounded px-2 py-0.5 text-xs disabled:opacity-40"
              onClick={() => call(setSaunaBench(String(res?.room_id ?? fx.room_id), "l_shape", { tiers: Number(res?.params_used?.tiers ?? fx.params?.tiers) || null, wing_side: (res?.params_used?.wing_side ?? fx.params?.wing_side) === "right" ? "left" : "right" }))}>{tr("fixt.bench_wing_flip")}</button>
          )}
        </div>
      )}
      {fx.kind === "sauna_bench" && benchParams().map(([k, l]) => (
        <NumField key={k} label={l} value={Number(fx.params?.[k] ?? res?.params_used?.[k] ?? 0)} disabled={!canEdit || busy} onCommit={(v) => call(updateFixture(fx.id, { params: { [k]: v } }))} />
      ))}
      <div className="flex flex-wrap gap-1 pt-1">
        <button disabled={!canEdit || busy} data-testid="fx-rotate" className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => call(updateFixture(fx.id, { rotation_deg: rotate90(fx.rotation_deg) }))}>{tr("fixt.kaanna_90")}</button>
        {fx.kind !== "sauna_bench" || fx.product_ref ? <button disabled={!canEdit || busy} className="border rounded px-2 py-1 disabled:opacity-40" onClick={() => setPicking(true)}>{tr("fixt.vaihda_tuote")}</button> : null}
        <button disabled={!canEdit || busy} data-testid="fx-remove" className="border border-red-300 text-red-700 rounded px-2 py-1 disabled:opacity-40 hover:bg-red-50"
          onClick={() => ask({ title: tr("fixt.poista", { toLowerCase: FIXTURE_LABEL[fx.kind].toLowerCase(), id: fx.id }), message: tr("fixt.remove_msg"), confirmLabel: tr("fixt.poista_kaluste"), danger: true,
            onConfirm: () => { const c = removeFixture(fx.id); select(null); void runTool(c.tool, c.args, { lockedEntity: fx }); } })}>{tr("common.poista")}</button>
      </div>
      {res?.notes?.map((n, i) => <p key={i} className="text-xs text-slate-500">{n}</p>)}
      {issues.map((i, k) => (
        <div key={k} className="border rounded px-2 py-1 text-xs bg-amber-50 border-amber-300 text-amber-900"><b>{issueTitle(i) ?? i.code}</b> {i.message}{issueHint(i) && <div className="opacity-80">{issueHint(i)}</div>}</div>
      ))}
      {picking && (
        <ProductPicker title={tr("fixt.vaihda_tuote")} categories={[cat]} onClose={() => setPicking(false)}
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
        <b>{side === "exterior" ? tr("fixt.ulkovuorilauta") : tr("fixt.sisavuorilauta")}</b>
        <span className="flex gap-1">
          <button disabled={busy || !canEdit} className="border rounded px-1.5 py-0.5 disabled:opacity-40" data-testid={`trim-pick-${side}`} onClick={() => setPicking(true)}>{ref ? tr("fixt.vaihda") : tr("fixt.valitse")}</button>
          {ref && <button disabled={busy || !canEdit} className="border rounded px-1.5 py-0.5 disabled:opacity-40" onClick={() => set(null)}>{tr("common.poista")}</button>}
        </span>
      </div>
      {ref ? (product ? <ProductSummary item={product} compact /> : <span className="text-xs">{ref}</span>) : <span className="text-xs text-slate-500">{tr("fixt.ei_vuorilautaa")}</span>}
      {detail && <div className="text-[11px] text-slate-500">{tr("fixt.board_totals", { len: (detail.total_length_mm / 1000).toLocaleString(numLocale(), { maximumFractionDigits: 2 }), width: detail.width_mm ?? "–" })}</div>}
      {picking && <ProductPicker title={side === "exterior" ? tr("fixt.valitse_ulkovuorilauta") : tr("fixt.valitse_sisavuorilauta")} categories={["trims"]} base={{ use: side }} onClose={() => setPicking(false)}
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
        <b className="text-sm">{tr("fixt.tuote")}</b>
        <span className="flex gap-1 text-xs">
          <button disabled={busy || !canEdit} data-testid="choose-product" className="border rounded px-2 py-0.5 disabled:opacity-40" onClick={() => setPicking(true)}>{tr("fixt.valitse_tuote")}</button>
          {o.product_ref && <button disabled={busy || !canEdit} className="border rounded px-2 py-0.5 disabled:opacity-40" onClick={() => set(null, false)}>{tr("common.poista")}</button>}
        </span>
      </div>
      {o.product_ref ? (product ? <ProductSummary item={product} /> : <p className="text-xs">{o.product_ref}</p>) : <p className="text-xs text-slate-500">{tr("fixt.ei_tuotetta_aukko_on_pelkka")}</p>}
      {detail && detail.frame_depth_mm != null && <div className="text-[11px] text-slate-500">{tr("fixt.frame_depth", { mm: detail.frame_depth_mm, status: detail.frame_depth_status })}</div>}
      {sizeIssue && <div className="text-xs border rounded px-2 py-1 bg-amber-50 border-amber-300 text-amber-900" data-testid="size-mismatch">{sizeIssue.message}</div>}
      <TrimRow o={o} side="exterior" />
      <TrimRow o={o} side="interior" />
      {picking && (
        <ProductPicker title={o.kind === "door" ? tr("fixt.valitse_ovi") : tr("fixt.valitse_ikkuna")} categories={[cat]} onClose={() => setPicking(false)}
          onPick={(it) => { setPicking(false); set(it.id, resize); }}
          footer={<label className="flex items-center gap-2"><input type="checkbox" checked={resize} onChange={(e) => setResize(e.target.checked)} data-testid="resize-opening" />{tr("fixt.mitoita_aukko_tuotteen_mukaan_muuten")}</label>} />
      )}
    </div>
  );
}

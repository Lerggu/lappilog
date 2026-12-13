"use client";
import { Fragment, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { listInventory, listMovements, receiveStock, scrapStock } from "@/lib/production";
import { MOVEMENT_FI, SPECIES_FI, fmtMm, newIdempotencyKey, noteOk, receiveError, type ProdRights } from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { InventoryItem, StockMovement } from "@/types";
import { ErrorLine, Field, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "../sales/common";
import { t } from "@/i18n";

function Movements({ itemId }: { itemId: string }) {
  const p = usePaged<StockMovement>((o) => listMovements({ item_id: itemId }, o), [itemId]);
  return (
    <div className="bg-slate-50 border rounded p-2 mt-1" data-testid="movements">
      <table className="text-xs w-full"><tbody>{p.items.map((m) => (
        <tr key={m.id} data-testid="movement"><td className="pr-2">{fmtDateTime(m.created_at)}</td><td className="pr-2">{MOVEMENT_FI[m.kind] ?? m.kind_label}</td><td className="pr-2">{m.quantity} {t("common.pcs")}</td><td className="pr-2">{t("inv.saldo_2")} {m.on_hand_after}{t("inv.varattu_2")} {m.reserved_after}</td><td>{m.reason ?? ""}</td></tr>))}</tbody></table>
      {!p.items.length && !p.loading && <p className="text-xs text-slate-500">{t("common.ei_tapahtumia")}</p>}
      <Pager p={p} />
    </div>
  );
}

export default function Inventory({ rights }: { rights: ProdRights }) {
  const [onlyAvail, setOnlyAvail] = useState(false);
  const [species, setSpecies] = useState("");
  const p = usePaged<InventoryItem>((o) => listInventory({ available_only: onlyAvail, species: species || undefined }, o), [onlyAvail, species]);
  const [open, setOpen] = useState<string | null>(null);
  const [kind, setKind] = useState<"raw" | "profile">("raw");
  const [f, setF] = useState({ id: "", length: "12200", qty: "", loc: "", batch: "", species: "" });
  const [err, setErr] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const key = useRef(newIdempotencyKey()); // sama lähetys → sama avain; onnistuminen vaihtaa avaimen
  const [scrap, setScrap] = useState<Record<string, { q: string; r: string }>>({});
  const receive = () => {
    const ve = receiveError(f);
    if (ve) return setErr(ve);
    setErr(null);
    receiveStock({
      kind, ...(kind === "raw" ? { raw_material_id: f.id.trim() } : { profile_id: f.id.trim() }), length_mm: Number(f.length), quantity: Number(f.qty),
      ...(f.species ? { species: f.species as "pine" | "spruce" } : {}), ...(f.loc.trim() ? { location: f.loc.trim() } : {}), ...(f.batch.trim() ? { batch: f.batch.trim() } : {}), idempotency_key: key.current,
    }).then((it) => {
      setInfo(it.duplicate ? t("inv.vastaanotto_oli_jo_kirjattu_sama") : t("inv.received", { qty: f.qty, balance: it.quantity_on_hand }));
      if (!it.duplicate) { key.current = newIdempotencyKey(); setF({ ...f, qty: "", batch: "" }); }
      void p.reload();
    }).catch((e) => {
      // BUG-036: sama avain eri sisällöllä → uusi avain seuraavaan yritykseen
      if (e instanceof ApiError && e.code === "IDEMPOTENCY_MISMATCH") key.current = newIdempotencyKey();
      setErr(errMsg(e));
    });
  };
  return (
    <div className="p-4 grid grid-cols-1 xl:grid-cols-[1fr_24rem] gap-6" data-testid="inventory-view">
      <section className="space-y-2 min-w-0">
        <h2 className="font-semibold text-lg">{t("common.varasto")}</h2>
        <div className="flex gap-3 items-center text-sm flex-wrap">
          <label className="flex items-center gap-1"><input type="checkbox" data-testid="inv-avail" checked={onlyAvail} onChange={(e) => setOnlyAvail(e.target.checked)} />{t("inv.vain_vapaa_saldo")}</label>
          <select aria-label={t("common.puulaji")} className="border rounded px-1 text-sm" value={species} onChange={(e) => setSpecies(e.target.value)}><option value="">{t("inv.kaikki_puulajit")}</option><option value="pine">{t("species.pine")}</option><option value="spruce">{t("species.spruce")}</option></select>
        </div>
        <ErrorLine msg={err ?? p.error} />
        <table className="w-full text-sm border-collapse" data-testid="inventory-table">
          <thead><tr className="text-left text-xs text-slate-500 border-b"><th>{t("inv.aihio_profiili")}</th><th>{t("common.puulaji")}</th><th>{t("right.length")}</th><th className="text-right">{t("inv.saldo")}</th><th className="text-right">{t("inv.varattu")}</th><th className="text-right">{t("inv.vapaa")}</th><th>{t("inv.sijainti_era")}</th><th>{t("inv.lahde")}</th><th /></tr></thead>
          <tbody>{p.items.map((it) => (
            <Fragment key={it.id}>
              <tr className="border-b" data-testid="inventory-row">
                <td>{it.raw_material_id ?? it.profile_id}<span className="text-[10px] text-slate-500"> {it.kind === "raw" ? t("inv.kind_raw") : t("inv.kind_profile")}</span></td><td>{it.species ? SPECIES_FI[it.species] : "–"}</td><td>{fmtMm(it.length_mm)}</td>
                <td className="text-right" data-testid="qty-on-hand">{it.quantity_on_hand}</td><td className="text-right">{it.quantity_reserved}</td><td className="text-right">{it.quantity_available}</td>
                <td className="text-xs">{it.location ?? "–"} / {it.batch ?? "–"}</td><td className="text-xs">{{ purchase: "osto", offcut: t("inv.ylijaama"), adjustment: "korjaus" }[it.source]}</td>
                <td className="whitespace-nowrap"><button className={btn} onClick={() => setOpen(open === it.id ? null : it.id)}>{t("common.tapahtumat")}</button></td>
              </tr>
              {open === it.id && <tr><td colSpan={9}>
                <Movements itemId={it.id} />
                {rights.edit && it.quantity_available > 0 && (
                  <div className="flex gap-1 items-center mt-1"><input aria-label={t("inv.hylattava_maara")} className="border rounded px-1 w-16 text-xs" placeholder={t("common.pcs")} value={scrap[it.id]?.q ?? ""} onChange={(e) => setScrap({ ...scrap, [it.id]: { q: e.target.value, r: scrap[it.id]?.r ?? "" } })} />
                    <input aria-label={t("inv.hylkayksen_syy")} className="border rounded px-1 text-xs flex-1" placeholder={t("inv.syy_pakollinen")} value={scrap[it.id]?.r ?? ""} onChange={(e) => setScrap({ ...scrap, [it.id]: { q: scrap[it.id]?.q ?? "", r: e.target.value } })} />
                    <button className={`${btn} text-red-700 border-red-400`} data-testid="scrap" onClick={() => {
                      const s = scrap[it.id]; const q = Number(s?.q);
                      if (!Number.isInteger(q) || q < 1 || q > it.quantity_available || !noteOk(s?.r ?? "")) return setErr(t("inv.hylattava_maara_1_ja_syy", { quantity_available: it.quantity_available }));
                      scrapStock(it.id, q, s.r.trim()).then(() => { setErr(null); void p.reload(); }).catch((e) => setErr(errMsg(e)));
                    }}>{t("qaction.reject")}</button></div>)}
              </td></tr>}
            </Fragment>))}
            {!p.items.length && !p.loading && <tr><td colSpan={9} className="text-slate-500 py-2">{t("inv.varasto_on_tyhja")}</td></tr>}</tbody>
        </table>
        <Pager p={p} />
      </section>
      <section className="space-y-2 border rounded p-3 bg-slate-50 h-fit" data-testid="receive-form">
        <h3 className="font-medium">{t("movement.receipt")}</h3>
        <p className="text-xs text-slate-600">{t("inv.kirjaa_saapunut_era_saldoon_sama")}</p>
        <Field label={t("right.species")}><select aria-label={t("inv.vastaanoton_laji")} className={inp} value={kind} onChange={(e) => setKind(e.target.value as "raw" | "profile")}><option value="raw">{t("inv.aihio_raw")}</option><option value="profile">{t("inv.valmis_profiili")}</option></select></Field>
        <Field label={kind === "raw" ? t("inv.raw_id_label") : t("inv.profile_id_label")}><input aria-label={t("inv.aihion_tai_profiilin_tunniste")} className={inp} value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label={t("diag.th_length")}><input aria-label={t("right.length")} className={inp} value={f.length} onChange={(e) => setF({ ...f, length: e.target.value })} /></Field>
          <Field label={t("inv.maara_kpl")}><input aria-label={t("common.maara")} className={inp} value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} /></Field>
          <Field label={t("common.puulaji")}><select aria-label={t("inv.vastaanoton_puulaji")} className={inp} value={f.species} onChange={(e) => setF({ ...f, species: e.target.value })}><option value="">{t("inv.ei_maaritelty")}</option><option value="pine">{t("species.pine")}</option><option value="spruce">{t("species.spruce")}</option></select></Field>
          <Field label={t("inv.sijainti")}><input aria-label={t("inv.sijainti")} className={inp} value={f.loc} onChange={(e) => setF({ ...f, loc: e.target.value })} /></Field>
          <Field label={t("inv.era_lahetenumero")}><input aria-label={t("common.era")} className={inp} value={f.batch} onChange={(e) => setF({ ...f, batch: e.target.value })} /></Field>
        </div>
        {info && <Notice testId="receive-info">{info}</Notice>}
        <button className={btnPrimary} data-testid="receive-submit" onClick={receive}>{t("inv.kirjaa_vastaanotto")}</button>
      </section>
    </div>
  );
}

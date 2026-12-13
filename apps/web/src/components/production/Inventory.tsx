"use client";
import { Fragment, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { listInventory, listMovements, receiveStock, scrapStock } from "@/lib/production";
import { MOVEMENT_FI, SPECIES_FI, fmtMm, newIdempotencyKey, noteOk, receiveError, type ProdRights } from "@/lib/productionLogic";
import { fmtDateTime } from "@/lib/salesLogic";
import type { InventoryItem, StockMovement } from "@/types";
import { ErrorLine, Field, Notice, Pager, btn, btnPrimary, errMsg, inp, usePaged } from "../sales/common";

function Movements({ itemId }: { itemId: string }) {
  const p = usePaged<StockMovement>((o) => listMovements({ item_id: itemId }, o), [itemId]);
  return (
    <div className="bg-slate-50 border rounded p-2 mt-1" data-testid="movements">
      <table className="text-xs w-full"><tbody>{p.items.map((m) => (
        <tr key={m.id} data-testid="movement"><td className="pr-2">{fmtDateTime(m.created_at)}</td><td className="pr-2">{MOVEMENT_FI[m.kind] ?? m.kind_label}</td><td className="pr-2">{m.quantity} kpl</td><td className="pr-2">saldo {m.on_hand_after}, varattu {m.reserved_after}</td><td>{m.reason ?? ""}</td></tr>))}</tbody></table>
      {!p.items.length && !p.loading && <p className="text-xs text-slate-500">Ei tapahtumia.</p>}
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
      setInfo(it.duplicate ? "Vastaanotto oli jo kirjattu (sama lähetys): saldoa ei lisätty uudelleen." : `Vastaanotettu ${f.qty} kpl. Saldo ${it.quantity_on_hand} kpl.`);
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
        <h2 className="font-semibold text-lg">Varasto</h2>
        <div className="flex gap-3 items-center text-sm flex-wrap">
          <label className="flex items-center gap-1"><input type="checkbox" data-testid="inv-avail" checked={onlyAvail} onChange={(e) => setOnlyAvail(e.target.checked)} />Vain vapaa saldo</label>
          <select aria-label="Puulaji" className="border rounded px-1 text-sm" value={species} onChange={(e) => setSpecies(e.target.value)}><option value="">(kaikki puulajit)</option><option value="pine">Mänty</option><option value="spruce">Kuusi</option></select>
        </div>
        <ErrorLine msg={err ?? p.error} />
        <table className="w-full text-sm border-collapse" data-testid="inventory-table">
          <thead><tr className="text-left text-xs text-slate-500 border-b"><th>Aihio / profiili</th><th>Puulaji</th><th>Pituus</th><th className="text-right">Saldo</th><th className="text-right">Varattu</th><th className="text-right">Vapaa</th><th>Sijainti / erä</th><th>Lähde</th><th /></tr></thead>
          <tbody>{p.items.map((it) => (
            <Fragment key={it.id}>
              <tr className="border-b" data-testid="inventory-row">
                <td>{it.raw_material_id ?? it.profile_id}<span className="text-[10px] text-slate-500"> {it.kind === "raw" ? "aihio" : "profiili"}</span></td><td>{it.species ? SPECIES_FI[it.species] : "–"}</td><td>{fmtMm(it.length_mm)}</td>
                <td className="text-right" data-testid="qty-on-hand">{it.quantity_on_hand}</td><td className="text-right">{it.quantity_reserved}</td><td className="text-right">{it.quantity_available}</td>
                <td className="text-xs">{it.location ?? "–"} / {it.batch ?? "–"}</td><td className="text-xs">{{ purchase: "osto", offcut: "ylijäämä", adjustment: "korjaus" }[it.source]}</td>
                <td className="whitespace-nowrap"><button className={btn} onClick={() => setOpen(open === it.id ? null : it.id)}>Tapahtumat</button></td>
              </tr>
              {open === it.id && <tr><td colSpan={9}>
                <Movements itemId={it.id} />
                {rights.edit && it.quantity_available > 0 && (
                  <div className="flex gap-1 items-center mt-1"><input aria-label="Hylättävä määrä" className="border rounded px-1 w-16 text-xs" placeholder="kpl" value={scrap[it.id]?.q ?? ""} onChange={(e) => setScrap({ ...scrap, [it.id]: { q: e.target.value, r: scrap[it.id]?.r ?? "" } })} />
                    <input aria-label="Hylkäyksen syy" className="border rounded px-1 text-xs flex-1" placeholder="Syy (pakollinen)" value={scrap[it.id]?.r ?? ""} onChange={(e) => setScrap({ ...scrap, [it.id]: { q: scrap[it.id]?.q ?? "", r: e.target.value } })} />
                    <button className={`${btn} text-red-700 border-red-400`} data-testid="scrap" onClick={() => {
                      const s = scrap[it.id]; const q = Number(s?.q);
                      if (!Number.isInteger(q) || q < 1 || q > it.quantity_available || !noteOk(s?.r ?? "")) return setErr(`Hylättävä määrä 1–${it.quantity_available} ja syy (≥ 3 merkkiä) vaaditaan. Vain vapaata saldoa voi hylätä.`);
                      scrapStock(it.id, q, s.r.trim()).then(() => { setErr(null); void p.reload(); }).catch((e) => setErr(errMsg(e)));
                    }}>Hylkää</button></div>)}
              </td></tr>}
            </Fragment>))}
            {!p.items.length && !p.loading && <tr><td colSpan={9} className="text-slate-500 py-2">Varasto on tyhjä.</td></tr>}</tbody>
        </table>
        <Pager p={p} />
      </section>
      <section className="space-y-2 border rounded p-3 bg-slate-50 h-fit" data-testid="receive-form">
        <h3 className="font-medium">Vastaanotto</h3>
        <p className="text-xs text-slate-600">Kirjaa saapunut erä saldoon. Sama lähetys kirjataan vain kerran (idempotenssiavain). Vastaanottaa saa myös tuotantokäyttäjä.</p>
        <Field label="Laji"><select aria-label="Vastaanoton laji" className={inp} value={kind} onChange={(e) => setKind(e.target.value as "raw" | "profile")}><option value="raw">Aihio (RAW)</option><option value="profile">Valmis profiili</option></select></Field>
        <Field label={kind === "raw" ? "Aihion tunniste (esim. raw-…)" : "Profiilin tunniste"}><input aria-label="Aihion tai profiilin tunniste" className={inp} value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Pituus mm"><input aria-label="Pituus" className={inp} value={f.length} onChange={(e) => setF({ ...f, length: e.target.value })} /></Field>
          <Field label="Määrä kpl"><input aria-label="Määrä" className={inp} value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} /></Field>
          <Field label="Puulaji"><select aria-label="Vastaanoton puulaji" className={inp} value={f.species} onChange={(e) => setF({ ...f, species: e.target.value })}><option value="">(ei määritelty)</option><option value="pine">Mänty</option><option value="spruce">Kuusi</option></select></Field>
          <Field label="Sijainti"><input aria-label="Sijainti" className={inp} value={f.loc} onChange={(e) => setF({ ...f, loc: e.target.value })} /></Field>
          <Field label="Erä / lähetenumero"><input aria-label="Erä" className={inp} value={f.batch} onChange={(e) => setF({ ...f, batch: e.target.value })} /></Field>
        </div>
        {info && <Notice testId="receive-info">{info}</Notice>}
        <button className={btnPrimary} data-testid="receive-submit" onClick={receive}>Kirjaa vastaanotto</button>
      </section>
    </div>
  );
}

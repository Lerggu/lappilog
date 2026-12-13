"""Varasto (vaihe 4): aihiot ja profiilit, varastotapahtumat, varaus työlle, otto, hylky ja ylijäämän palautus.

Saldo ei voi mennä negatiiviseksi (rivilukko + tietokannan CHECK-rajoitteet). Tapahtumat (`inventory_movements`) ovat vain
lisättäviä; korjaus = vastatapahtuma. Hyödynnettävä ylijäämä (`offcut_reusable`) palautetaan varastoon uutena eränä.
Katkaisuoptimointi käyttää varastopätkät ennen uusia aihioita (engine: `optimize_with_inventory`).
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Optional

from logengine.optimize import InventoryPiece, optimize_with_inventory
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..config import get_settings
from ..db.models import (InventoryItem, InventoryMovement, InventoryReservation, ProductionJob)
from ..errors import ApiError, not_found
from ..ratelimit import heavy_compute
from . import engine as eng
from . import production as prod
from .audit import audit

MOVEMENT_FI = {"receipt": "vastaanotto", "reserve": "varaus työlle", "unreserve": "varauksen purku", "issue": "otto",
               "scrap": "hylky", "return_offcut": "ylijäämän palautus"}
MAX_ITEMS_FOR_PLAN = 2000      # SQL-haun yläraja (varastoerärivit / suunnitelma); pätkämäärän raja: INVENTORY_PLAN_MAX_PIECES


def item_json(i: InventoryItem) -> dict[str, Any]:
    return {"id": str(i.id), "kind": i.kind, "raw_material_id": i.raw_material_id, "profile_id": i.profile_id,
            "species": i.species, "length_mm": prod.num(i.length_mm), "quantity_on_hand": i.quantity_on_hand,
            "quantity_reserved": i.quantity_reserved, "quantity_available": i.quantity_on_hand - i.quantity_reserved,
            "location": i.location, "batch": i.batch, "source": i.source, "created_at": prod.iso(i.created_at),
            "updated_at": prod.iso(i.updated_at)}


def movement_json(m: InventoryMovement) -> dict[str, Any]:
    return {"id": str(m.id), "item_id": str(m.item_id), "kind": m.kind, "kind_label": MOVEMENT_FI[m.kind],
            "quantity": m.quantity, "job_id": str(m.job_id) if m.job_id else None, "reason": m.reason,
            "on_hand_after": m.on_hand_after, "reserved_after": m.reserved_after, "created_at": prod.iso(m.created_at)}


def _move(db: Session, ctx: Optional[Ctx], org_id: uuid.UUID, item: InventoryItem, kind: str, qty: int, *,
          job: Optional[ProductionJob] = None, reason: Optional[str] = None,
          key: Optional[str] = None) -> InventoryMovement:
    m = InventoryMovement(organization_id=org_id, item_id=item.id, kind=kind, quantity=qty,
                          job_id=job.id if job else None, reason=reason, idempotency_key=key,
                          on_hand_after=item.quantity_on_hand, reserved_after=item.quantity_reserved,
                          user_id=ctx.user_id if ctx else None)
    db.add(m)
    item.updated_at = prod.now()
    return m


def _lock(db: Session, ctx: Ctx, item_id: uuid.UUID) -> InventoryItem:
    i = db.scalar(select(InventoryItem).where(InventoryItem.id == item_id, InventoryItem.organization_id == ctx.org_id)
                  .with_for_update().execution_options(populate_existing=True))
    if i is None:
        raise not_found("Varastoerää")
    return i


def load_item(db: Session, ctx: Ctx, item_id: str) -> InventoryItem:
    i = db.scalar(select(InventoryItem).where(InventoryItem.id == prod.uid(item_id, "Varastoerää"),
                                              InventoryItem.organization_id == ctx.org_id))
    if i is None:
        raise not_found("Varastoerää")
    return i


def _raw_for(spec_manufacturer: str, kind: str, raw_id: Optional[str], profile_id: Optional[str]) -> tuple[str, Optional[str]]:
    """Validoi erän tunnisteet kirjastoa vasten; palauttaa (raw_material_id, profile_id)."""
    lib = eng.library(spec_manufacturer)
    raws = {r.id for r in lib.raw_materials}
    profs = {p.id: p for p in lib.profiles}
    if kind == "profile":
        if not profile_id or profile_id not in profs:
            raise ApiError(422, "VALIDATION_ERROR", "Tuntematon profile_id (kirjastossa ei ole).")
        return profs[profile_id].raw_material_id, profile_id
    if not raw_id or raw_id not in raws:
        raise ApiError(422, "VALIDATION_ERROR", "Tuntematon raw_material_id (kirjastossa ei ole).")
    if profile_id is not None and profile_id not in profs:
        raise ApiError(422, "VALIDATION_ERROR", "Tuntematon profile_id (kirjastossa ei ole).")
    return raw_id, profile_id


def _lot_stmt(ctx: Ctx, kind: str, raw_id: str, profile_id: Optional[str], species: Optional[str], length_mm: float,
              location: Optional[str], batch: Optional[str], source: str):
    return select(InventoryItem).where(
        InventoryItem.organization_id == ctx.org_id, InventoryItem.kind == kind, InventoryItem.raw_material_id == raw_id,
        InventoryItem.length_mm == round(length_mm, 2),
        InventoryItem.profile_id.is_(None) if profile_id is None else InventoryItem.profile_id == profile_id,
        InventoryItem.species.is_(None) if species is None else InventoryItem.species == species,
        InventoryItem.location.is_(None) if location is None else InventoryItem.location == location,
        InventoryItem.batch.is_(None) if batch is None else InventoryItem.batch == batch,
        InventoryItem.source == source).order_by(InventoryItem.created_at, InventoryItem.id).limit(1) \
        .with_for_update().execution_options(populate_existing=True)


def _find_or_create(db: Session, ctx: Ctx, kind: str, raw_id: str, profile_id: Optional[str], species: Optional[str],
                    length_mm: float, location: Optional[str], batch: Optional[str], source: str,
                    *, enforce_cap: bool = False) -> InventoryItem:
    """Hakee erän (rivilukolla) tai luo sen. BUG-037: erän tunniste on uniikki (`uq_inventory_items_lot`); rinnakkainen
    luonti päätyy IntegrityErroriin, jolloin haetaan toisen luoma rivi (ei kaksoiseriä)."""
    stmt = _lot_stmt(ctx, kind, raw_id, profile_id, species, length_mm, location, batch, source)
    it = db.scalar(stmt)
    if it is not None:
        return it
    if enforce_cap:
        n = db.scalar(select(func.count()).select_from(InventoryItem).where(InventoryItem.organization_id == ctx.org_id)) or 0
        if n >= get_settings().INVENTORY_MAX_ITEMS_PER_ORG:
            raise ApiError(409, "LIMIT", f"Varastoeriä voi olla enintään {get_settings().INVENTORY_MAX_ITEMS_PER_ORG} "
                           "organisaatiota kohden.", details={"max_items": get_settings().INVENTORY_MAX_ITEMS_PER_ORG})
    sp = db.begin_nested()
    try:
        it = InventoryItem(organization_id=ctx.org_id, kind=kind, raw_material_id=raw_id, profile_id=profile_id,
                           species=species, length_mm=round(length_mm, 2), location=location, batch=batch,
                           source=source, quantity_on_hand=0, quantity_reserved=0)
        db.add(it)
        db.flush()
        sp.commit()
        return it
    except IntegrityError:
        sp.rollback()
        it = db.scalar(stmt)
        if it is None:
            raise
        return it


def _same_receipt(db: Session, prev: InventoryMovement, item: InventoryItem, body: dict[str, Any], raw_id: str,
                  profile_id: Optional[str]) -> bool:
    """BUG-036: sama idempotency_key on sallittu vain samalle sisällölle (laji, aihio/profiili, puulaji, pituus, määrä, paikka, erä)."""
    return (prev.kind == "receipt" and prev.quantity == body["quantity"] and item.kind == body["kind"]
            and item.raw_material_id == raw_id and item.profile_id == profile_id and item.species == body.get("species")
            and float(item.length_mm) == round(float(body["length_mm"]), 2) and item.location == body.get("location")
            and item.batch == body.get("batch"))


def _dup_or_mismatch(db: Session, ctx: Ctx, key: str, body: dict[str, Any], raw_id: str, profile_id: Optional[str]):
    prev = db.scalar(select(InventoryMovement).where(InventoryMovement.organization_id == ctx.org_id,
                                                     InventoryMovement.idempotency_key == key))
    if prev is None:
        return None
    item = load_item(db, ctx, str(prev.item_id))
    if not _same_receipt(db, prev, item, body, raw_id, profile_id):
        raise ApiError(409, "IDEMPOTENCY_MISMATCH", "Sama idempotency_key on jo käytetty eri sisällöllä: vastaanottoa ei "
                       "kirjattu. Käytä uutta avainta (esim. uusi lähetenumero).", details={"idempotency_key": key})
    return item


def receive(db: Session, ctx: Ctx, body: dict[str, Any], manufacturer: str = "vaara") -> tuple[InventoryItem, bool]:
    """Vastaanotto varastoon. `idempotency_key` (esim. lähetteen numero): sama avain + sama sisältö toistettuna ei lisää saldoa
    (duplicate=true); sama avain eri sisällöllä → 409 IDEMPOTENCY_MISMATCH. Rajat: INVENTORY_MAX_QTY_PER_RECEIPT,
    INVENTORY_MAX_PIECES_PER_ORG, INVENTORY_MAX_ITEMS_PER_ORG (409 LIMIT)."""
    cfg = get_settings()
    key = body.get("idempotency_key")
    qty = body["quantity"]
    raw_id, profile_id = _raw_for(manufacturer, body["kind"], body.get("raw_material_id"), body.get("profile_id"))
    if key:
        dup = _dup_or_mismatch(db, ctx, key, body, raw_id, profile_id)
        if dup is not None:
            return dup, True
    if qty > cfg.INVENTORY_MAX_QTY_PER_RECEIPT:
        raise ApiError(409, "LIMIT", f"Yhdessä vastaanotossa enintään {cfg.INVENTORY_MAX_QTY_PER_RECEIPT} kpl.",
                       details={"max_quantity": cfg.INVENTORY_MAX_QTY_PER_RECEIPT})
    on_hand = db.scalar(select(func.coalesce(func.sum(InventoryItem.quantity_on_hand), 0)).where(
        InventoryItem.organization_id == ctx.org_id)) or 0
    if on_hand + qty > cfg.INVENTORY_MAX_PIECES_PER_ORG:
        raise ApiError(409, "LIMIT", f"Varastossa voi olla enintään {cfg.INVENTORY_MAX_PIECES_PER_ORG} pätkää yhteensä "
                       "(organisaatiokohtainen raja).", details={"max_pieces": cfg.INVENTORY_MAX_PIECES_PER_ORG,
                                                                  "on_hand": int(on_hand)})
    sp = db.begin_nested()
    try:
        it = _find_or_create(db, ctx, body["kind"], raw_id, profile_id, body.get("species"), body["length_mm"],
                             body.get("location"), body.get("batch"), "purchase", enforce_cap=True)
        it.quantity_on_hand += qty
        _move(db, ctx, ctx.org_id, it, "receipt", qty, reason=body.get("note"), key=key)
        db.flush()
        sp.commit()
    except IntegrityError:
        sp.rollback()           # peruu myös tässä luodun tyhjän erärivin (BUG-037)
        dup = _dup_or_mismatch(db, ctx, key, body, raw_id, profile_id) if key else None
        if dup is None:
            raise
        return dup, True
    audit(db, ctx, "inventory.receive", "inventory_item", str(it.id),
          {"quantity": qty, "length_mm": prod.num(it.length_mm), "raw_material_id": raw_id, "key": key})
    return it, False


def scrap(db: Session, ctx: Ctx, item_id: str, qty: int, reason: str) -> InventoryItem:
    it = _lock(db, ctx, prod.uid(item_id, "Varastoerää"))
    if qty > it.quantity_on_hand - it.quantity_reserved:
        raise ApiError(409, "INSUFFICIENT_STOCK", "Hylättävää määrää ei ole vapaana (varatut kappaleet eivät ole hylättävissä).",
                       details={"available": it.quantity_on_hand - it.quantity_reserved, "requested": qty})
    it.quantity_on_hand -= qty
    _move(db, ctx, ctx.org_id, it, "scrap", qty, reason=reason)
    audit(db, ctx, "inventory.scrap", "inventory_item", str(it.id), {"quantity": qty, "reason": reason})
    return it


def list_items(db: Session, ctx: Ctx, *, raw_material_id: Optional[str], profile_id: Optional[str], species: Optional[str],
               location: Optional[str], min_length_mm: Optional[float], available_only: bool, limit: int, offset: int):
    cond = [InventoryItem.organization_id == ctx.org_id]
    if raw_material_id:
        cond.append(InventoryItem.raw_material_id == raw_material_id)
    if profile_id:
        cond.append(InventoryItem.profile_id == profile_id)
    if species:
        cond.append(InventoryItem.species == species)
    if location:
        cond.append(InventoryItem.location == location)
    if min_length_mm is not None:
        cond.append(InventoryItem.length_mm >= min_length_mm)
    if available_only:
        cond.append(InventoryItem.quantity_on_hand > InventoryItem.quantity_reserved)
    total = db.scalar(select(func.count()).select_from(InventoryItem).where(*cond)) or 0
    rows = db.scalars(select(InventoryItem).where(*cond).order_by(InventoryItem.raw_material_id, InventoryItem.length_mm,
                                                                  InventoryItem.id).limit(limit).offset(offset)).all()
    return [item_json(i) for i in rows], total


def list_movements(db: Session, ctx: Ctx, item_id: Optional[uuid.UUID], job_id: Optional[uuid.UUID], limit: int, offset: int):
    cond = [InventoryMovement.organization_id == ctx.org_id]
    if item_id:
        cond.append(InventoryMovement.item_id == item_id)
    if job_id:
        cond.append(InventoryMovement.job_id == job_id)
    total = db.scalar(select(func.count()).select_from(InventoryMovement).where(*cond)) or 0
    rows = db.scalars(select(InventoryMovement).where(*cond).order_by(InventoryMovement.seq.desc()).limit(limit).offset(offset)).all()
    return [movement_json(m) for m in rows], total


# ------------------------------------------------------------------ työn varaus ja optimointi

def reservations_of(db: Session, job_id: uuid.UUID, status: Optional[str] = None) -> list[InventoryReservation]:
    stmt = select(InventoryReservation).where(InventoryReservation.job_id == job_id)
    if status:
        stmt = stmt.where(InventoryReservation.status == status)
    return list(db.scalars(stmt.order_by(InventoryReservation.item_id)))


def unissued_reservations(db: Session, job_id: uuid.UUID) -> list[InventoryReservation]:
    return reservations_of(db, job_id, "reserved")


def available_pieces(db: Session, ctx: Ctx, job: ProductionJob, min_length_mm: float = 0.0) -> list[InventoryPiece]:
    """Varastoerät optimointia varten: vapaa määrä + tämän työn oma varaus. Rajattu (SCALING §3): vain erät, joihin mahtuu
    lyhin hirsi (`min_length_mm`), lyhin pituus ensin, enintään MAX_ITEMS_FOR_PLAN riviä. Puulaji `any`/null = ei rajausta."""
    own = {r.item_id: r.quantity for r in reservations_of(db, job.id, "reserved")}
    cond = [InventoryItem.organization_id == ctx.org_id, InventoryItem.quantity_on_hand > 0]
    if min_length_mm > 0:
        cond.append(InventoryItem.length_mm >= min_length_mm)
    if job.species and job.species != "any":
        cond.append((InventoryItem.species.is_(None)) | (InventoryItem.species == job.species))
    rows = db.scalars(select(InventoryItem).where(*cond).order_by(InventoryItem.length_mm, InventoryItem.id)
                      .limit(MAX_ITEMS_FOR_PLAN)).all()
    out = []
    for i in rows:
        avail = i.quantity_on_hand - i.quantity_reserved + own.get(i.id, 0)
        if avail > 0:
            out.append(InventoryPiece(id=str(i.id), raw_material_id=i.raw_material_id or "", length_mm=float(i.length_mm),
                                      quantity=avail, profile_id=i.profile_id, kind=i.kind))
    return out


def compute_plan(db: Session, ctx: Ctx, job: ProductionJob, overrides: Optional[dict], use_inventory: bool) -> dict[str, Any]:
    spec, model = prod.job_logs(db, job)
    lib = eng.library(spec.manufacturer)
    params = eng.cutting_params(overrides)
    min_len = min((l.length_mm for l in model.logs), default=0.0)
    pieces = available_pieces(db, ctx, job, min_len) if use_inventory else []
    cfg = get_settings()
    # BUG-040/SEC-040: raskas laskenta heavy_compute-portin kautta; pätkiä enintään INVENTORY_PLAN_MAX_PIECES / profiiliryhmä
    with heavy_compute():
        res = optimize_with_inventory(model.logs, lib, params, pieces, None, cfg.MATERIALS_TIME_LIMIT_S,
                                      max_pieces=cfg.INVENTORY_PLAN_MAX_PIECES)
    plan = res.plan.model_dump(mode="json")
    new_by_raw: dict[str, dict[str, Any]] = {}
    for b in res.plan.bars:
        r = next(r for r in lib.raw_materials if r.id == b.raw_material_id)
        row = new_by_raw.setdefault(f"{b.raw_material_id}:{b.stock_length_mm:g}", {
            "raw_material_id": b.raw_material_id, "length_mm": b.stock_length_mm, "quantity": 0, "volume_m3": 0.0})
        row["quantity"] += 1
        row["volume_m3"] = round(row["volume_m3"] + r.width_mm * r.height_mm * b.stock_length_mm * 1e-9, 6)
    return {"use_inventory": use_inventory, "params": params.model_dump(mode="json"),
            "inventory_bars": [b.model_dump(mode="json") for b in res.inventory_bars], "new_bars": plan["bars"],
            "summary": {"logs": len(model.logs), "new_bars": res.new_bars, "inventory_bars_used": res.inventory_bars_used,
                        "pieces_from_inventory": res.pieces_from_inventory, "inventory_used": res.inventory_used,
                        "to_purchase": sorted(new_by_raw.values(), key=lambda x: (x["raw_material_id"], x["length_mm"])),
                        "purchased_volume_m3": plan["purchased_volume_m3"], "nominal_volume_m3": plan["nominal_volume_m3"],
                        "reusable_offcuts": res.reusable_offcuts, "inventory_truncated": res.inventory_truncated,
                        "inventory_max_pieces": cfg.INVENTORY_PLAN_MAX_PIECES},
            "issues": plan["issues"], "spec_hash": model.spec_hash, "draft": True}


def reserve_for_job(db: Session, ctx: Ctx, job: ProductionJob, overrides: Optional[dict]) -> dict[str, Any]:
    if job.status not in ("released", "in_progress"):
        raise prod.invalid("reserve_stock", job.status, ("released", "in_progress"))
    if reservations_of(db, job.id, "reserved") or reservations_of(db, job.id, "issued"):
        raise ApiError(409, "ALREADY_RESERVED", "Työllä on jo varaus: vapauta se ensin (release-reservation).")
    # vanhat 'released'-rivit poistetaan, jotta uniikki (job, item) sallii uuden varauksen
    for r in reservations_of(db, job.id, "released"):
        db.delete(r)
    db.flush()
    plan = compute_plan(db, ctx, job, overrides, True)
    used = plan["summary"]["inventory_used"]
    for item_id in sorted(used):                 # lukitusjärjestys: id (ei ristiriitaisia lukkoja)
        it = _lock(db, ctx, uuid.UUID(item_id))
        n = used[item_id]
        if n > it.quantity_on_hand - it.quantity_reserved:
            raise ApiError(409, "INSUFFICIENT_STOCK", "Varastosaldo muuttui suunnittelun jälkeen: laske suunnitelma uudelleen.",
                           details={"item_id": item_id, "available": it.quantity_on_hand - it.quantity_reserved,
                                    "requested": n})
        it.quantity_reserved += n
        _move(db, ctx, ctx.org_id, it, "reserve", n, job=job)
        db.add(InventoryReservation(organization_id=ctx.org_id, job_id=job.id, item_id=it.id, quantity=n,
                                    status="reserved", updated_at=prod.now()))
    job.cutting_plan = plan
    job.updated_at = prod.now()
    prod.job_event(db, ctx, job, "stock", "reserve", data={"items": used, "new_bars": plan["summary"]["new_bars"]})
    audit(db, ctx, "inventory.reserve", "production_job", str(job.id), {"items": used})
    return plan


def release_reservations(db: Session, ctx: Optional[Ctx], job: ProductionJob, *, reason: str = "Varaus vapautettu") -> int:
    n = 0
    for r in sorted(reservations_of(db, job.id, "reserved"), key=lambda r: str(r.item_id)):
        it = db.scalar(select(InventoryItem).where(InventoryItem.id == r.item_id).with_for_update().execution_options(populate_existing=True))
        it.quantity_reserved -= r.quantity
        _move(db, ctx, job.organization_id, it, "unreserve", r.quantity, job=job, reason=reason)
        r.status, r.updated_at = "released", prod.now()
        n += 1
    if n:
        job.cutting_plan = None if job.stock_issued_at is None else job.cutting_plan
        prod.job_event(db, ctx, job, "stock", "release_reservation", note=reason, data={"items": n})
        if ctx:
            audit(db, ctx, "inventory.release_reservation", "production_job", str(job.id), {"items": n, "reason": reason})
    return n


def issue_for_job(db: Session, ctx: Ctx, job: ProductionJob) -> int:
    """Otto: varatut kappaleet kulutetaan varastosta, kun katkaisu on aloitettu."""
    if job.status not in ("in_progress", "released"):
        raise prod.invalid("issue_stock", job.status, ("released", "in_progress"))
    cut = prod.load_step(db, job, "cutting")
    if cut.status not in ("in_progress", "done"):
        raise ApiError(409, "CUTTING_NOT_STARTED", "Varasto otetaan vasta, kun katkaisu on aloitettu.")
    rs = unissued_reservations(db, job.id)
    if not rs:
        raise ApiError(409, "NO_RESERVATION", "Työllä ei ole varattua varastoa otettavaksi.")
    for r in sorted(rs, key=lambda r: str(r.item_id)):
        it = db.scalar(select(InventoryItem).where(InventoryItem.id == r.item_id).with_for_update().execution_options(populate_existing=True))
        it.quantity_reserved -= r.quantity
        it.quantity_on_hand -= r.quantity
        _move(db, ctx, ctx.org_id, it, "issue", r.quantity, job=job)
        r.status, r.updated_at = "issued", prod.now()
    job.stock_issued_at = prod.now()
    prod.job_event(db, ctx, job, "stock", "issue", data={"items": len(rs)})
    audit(db, ctx, "inventory.issue", "production_job", str(job.id), {"items": len(rs)})
    return len(rs)


def return_offcuts(db: Session, ctx: Ctx, job: ProductionJob) -> list[dict[str, Any]]:
    """Hyödynnettävä ylijäämä takaisin varastoon uutena eränä (source=offcut, erä = työn numero). Kerran per työ."""
    if job.offcuts_returned_at is not None:
        raise ApiError(409, "ALREADY_RETURNED", "Ylijäämä on jo palautettu varastoon.")
    if job.status not in ("in_progress", "completed", "released"):
        raise prod.invalid("return_offcuts", job.status, ("released", "in_progress", "completed"))
    cut = prod.load_step(db, job, "cutting")
    if cut.status != "done":
        raise ApiError(409, "CUTTING_NOT_DONE", "Ylijäämä palautetaan vasta, kun katkaisu on valmis.")
    plan = job.cutting_plan
    if plan is None:                                  # ei varausta: laske suunnitelma ilman varastoa
        plan = compute_plan(db, ctx, job, None, False)
        job.cutting_plan = plan
    out: list[dict[str, Any]] = []
    # BUG-038: ylijäämä palautuu samana lajina kuin lähde (profiilipätkä pysyy profiilina, profile_id säilyy)
    groups: dict[tuple[str, float, str, Optional[str]], int] = {}
    for o in plan["summary"]["reusable_offcuts"]:
        length = math.floor(float(o["length_mm"]) * 10) / 10          # alas 0,1 mm: ei koskaan ylimitoitettu
        if length <= 0:
            continue
        k = (o["raw_material_id"], length, o.get("kind") or "raw", o.get("profile_id"))
        groups[k] = groups.get(k, 0) + 1
    species = None if job.species in (None, "any") else job.species
    for (raw_id, length, kind, profile_id), n in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3] or "")):
        it = _find_or_create(db, ctx, kind, raw_id, profile_id, species, length, None, job.number, "offcut")
        it.quantity_on_hand += n
        _move(db, ctx, ctx.org_id, it, "return_offcut", n, job=job, reason="Hyödynnettävä ylijäämä")
        out.append({"item_id": str(it.id), "kind": kind, "raw_material_id": raw_id, "profile_id": profile_id,
                    "length_mm": length, "quantity": n})
    job.offcuts_returned_at = prod.now()
    prod.job_event(db, ctx, job, "stock", "return_offcuts", data={"items": out})
    audit(db, ctx, "inventory.return_offcuts", "production_job", str(job.id), {"items": out})
    return out

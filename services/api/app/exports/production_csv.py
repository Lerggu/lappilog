"""Tuotannon CSV/JSON-viennit LUONNOKSINA ("LUONNOS – ei valmistukseen"). Ei CNC/BTLx-tiedostoja (ks. docs/PRODUCTION.md).

Jokaisella CSV-rivillä on `stamp`-sarake ja JSON-vastauksessa `stamp` + `draft: true`, jotta tiedostoa ei voi erehtyä
pitämään vapautettuna valmistustiedostona. Sisältö on deterministinen (ei aikaleimoja).
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from logengine.model import GeneratedModel

STAMP = "LUONNOS – ei valmistukseen"


def _csv(header: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header + ["stamp"])
    for r in rows:
        w.writerow(list(r) + [STAMP])
    return buf.getvalue().encode("utf-8")


def _json(payload: dict[str, Any]) -> bytes:
    return json.dumps({"stamp": STAMP, "draft": True, **payload}, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")


def cutting_rows(plan: dict[str, Any], numbers: dict[str, int]) -> list[dict[str, Any]]:
    """Rivi per kappale: varastopätkät (inventory) ja uudet aihiot (new)."""
    rows = []
    for src, bars in (("inventory", plan.get("inventory_bars", [])), ("new", plan.get("new_bars", []))):
        for b in bars:
            for p in b["pieces"]:
                rows.append({"source": src, "bar_id": b["id"], "inventory_item_id": b.get("inventory_item_id"),
                             "raw_material_id": b["raw_material_id"], "profile_id": b["profile_id"],
                             "stock_length_mm": b["stock_length_mm"], "log_number": numbers.get(p["log_id"]),
                             "log_id": p["log_id"], "length_mm": p["length_mm"], "offset_mm": p["offset_mm"]})
    return sorted(rows, key=lambda r: (r["source"], r["bar_id"], r["offset_mm"]))


def cutting_csv(plan: dict[str, Any], numbers: dict[str, int]) -> bytes:
    rows = cutting_rows(plan, numbers)
    keys = ["source", "bar_id", "inventory_item_id", "raw_material_id", "profile_id", "stock_length_mm", "log_number",
            "log_id", "length_mm", "offset_mm"]
    return _csv(keys, [[("" if r[k] is None else r[k]) for k in keys] for r in rows])


def cutting_json(plan: dict[str, Any], numbers: dict[str, int], job: dict[str, Any]) -> bytes:
    return _json({"job": job, "pieces": cutting_rows(plan, numbers), "summary": plan.get("summary")})


def machining_rows(model: GeneratedModel) -> list[dict[str, Any]]:
    rows = []
    for lg in sorted(model.logs, key=lambda l: (l.number, l.id)):
        for op in lg.machining:
            rows.append({"log_number": lg.number, "log_id": lg.id, "floor_id": lg.floor_id, "wall_id": lg.wall_id,
                         "course": lg.course, "log_length_mm": lg.length_mm, "operation_id": op.id,
                         "kind": op.kind.value, "position_mm": op.position_mm, "length_mm": op.length_mm,
                         "params": op.params})
    return rows


def machining_csv(model: GeneratedModel) -> bytes:
    keys = ["log_number", "log_id", "floor_id", "wall_id", "course", "log_length_mm", "operation_id", "kind",
            "position_mm", "length_mm"]
    rows = machining_rows(model)
    return _csv(keys + ["params"], [[("" if r[k] is None else r[k]) for k in keys] + [json.dumps(r["params"], sort_keys=True)]
                                    for r in rows])


def machining_json(model: GeneratedModel, job: dict[str, Any]) -> bytes:
    return _json({"job": job, "operations": machining_rows(model)})


def packing_csv(plan: dict[str, Any]) -> bytes:
    keys = ["bundle", "floor_id", "assembly_from", "assembly_to", "logs", "max_length_mm", "volume_m3", "weight_kg"]
    rows = [[b["number"], b["floor_id"], b["assembly_from"], b["assembly_to"], len(b["log_ids"]), b["max_length_mm"],
             b["volume_m3"], "" if b["weight_kg"] is None else b["weight_kg"]] for b in plan["plan"]["bundles"]]
    return _csv(keys, rows)

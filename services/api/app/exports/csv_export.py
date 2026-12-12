"""CSV-viennit (RFC 4180, pilkkuerotin, desimaalipiste, UTF-8)."""
from __future__ import annotations

import csv
import io

from logengine.model import GeneratedModel


def _w() -> tuple[io.StringIO, csv.writer]:
    buf = io.StringIO()
    return buf, csv.writer(buf, lineterminator="\r\n")


def logs_csv(model: GeneratedModel) -> bytes:
    buf, w = _w()
    w.writerow(["number", "id", "floor_id", "wall_id", "course", "segment", "profile_id", "length_mm", "start_mm",
                "origin_x_mm", "origin_y_mm", "origin_z_mm", "direction_x", "direction_y", "height_mm",
                "volume_m3", "weight_kg", "machining_count", "machining", "joint_ids", "assembly_order", "qr_payload"])
    for l in model.logs:
        w.writerow([l.number, l.id, l.floor_id, l.wall_id, l.course, l.segment, l.profile_id, f"{l.length_mm:.1f}",
                    f"{l.start_mm:.1f}", f"{l.origin.x:.1f}", f"{l.origin.y:.1f}", f"{l.origin.z:.1f}",
                    f"{l.direction.x:g}", f"{l.direction.y:g}", f"{l.height_mm:.1f}", f"{l.volume_m3:.6f}",
                    "" if l.weight_kg is None else f"{l.weight_kg:.1f}", len(l.machining),
                    " ".join(f"{m.kind.value}@{m.position_mm:.1f}" for m in l.machining), " ".join(l.joint_ids),
                    l.assembly_order, l.qr_payload])
    return buf.getvalue().encode("utf-8")


def cutting_csv(plan: dict) -> bytes:
    buf, w = _w()
    w.writerow(["bar_id", "raw_material_id", "profile_id", "stock_length_mm", "piece_index", "log_id",
                "piece_length_mm", "offset_mm", "bar_waste_mm", "bar_offcut_mm", "offcut_reusable"])
    for b in plan["bars"]:
        for i, p in enumerate(b["pieces"], start=1):
            w.writerow([b["id"], b["raw_material_id"], b["profile_id"], f"{b['stock_length_mm']:.1f}", i, p["log_id"],
                        f"{p['length_mm']:.1f}", f"{p['offset_mm']:.2f}", f"{b['waste_mm']:.2f}",
                        f"{b['offcut_mm']:.2f}", "true" if b["offcut_reusable"] else "false"])
    return buf.getvalue().encode("utf-8")

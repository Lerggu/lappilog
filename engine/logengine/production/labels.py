"""Hirsitarran sisältö: tunniste (projekti, versio, hirsinumero, seinä, kerros, asennusjärjestys). Ei henkilötietoja."""
from __future__ import annotations

from typing import Any

from ..model import Log


def label_lines(project_name: str, version: int, lg: Log) -> list[str]:
    """Tarran ihmisluettavat rivit (QR-koodi tulee erikseen; sen sisältö on lyhyt URL/tunniste)."""
    return [f"{project_name[:40]} v{version}",
            f"Hirsi {lg.number:04d}",
            f"Seinä {lg.wall_id} · kerros {lg.floor_id} · kerta {lg.course + 1}",
            f"Asennusjärjestys {lg.assembly_order}"]


def label_record(lg: Log) -> dict[str, Any]:
    return {"log_id": lg.id, "number": lg.number, "floor_id": lg.floor_id, "wall_id": lg.wall_id, "course": lg.course,
            "assembly_order": lg.assembly_order, "profile_id": lg.profile_id, "length_mm": lg.length_mm}

"""Kokoonpanojärjestys kerroksittain, kerroittain (hirsikerta) ja seinittäin asennusjärjestyksessä."""
from __future__ import annotations

from typing import Any

from ..model import Log


def assembly_sequence(logs: list[Log]) -> list[dict[str, Any]]:
    """[{floor_id, courses: [{course, walls: [{wall_id, logs: [{number, log_id, assembly_order, length_mm, segment}]}]}]}]
    Kerrokset ja kerrat järjestetään pienimmän asennusjärjestysnumeron mukaan; hirret asennusjärjestyksessä."""
    floors: dict[str, dict[int, dict[str, list[Log]]]] = {}
    for lg in sorted(logs, key=lambda l: (l.assembly_order, l.number, l.id)):
        floors.setdefault(lg.floor_id, {}).setdefault(lg.course, {}).setdefault(lg.wall_id, []).append(lg)

    out = []
    for fid in sorted(floors, key=lambda f: min(l.assembly_order for c in floors[f].values() for ls in c.values() for l in ls)):
        courses = []
        for cno in sorted(floors[fid]):
            walls = []
            for wid, ls in sorted(floors[fid][cno].items(), key=lambda kv: kv[1][0].assembly_order):
                walls.append({"wall_id": wid, "logs": [{"number": l.number, "log_id": l.id,
                                                        "assembly_order": l.assembly_order, "length_mm": l.length_mm,
                                                        "segment": l.segment} for l in ls]})
            courses.append({"course": cno, "walls": walls})
        out.append({"floor_id": fid, "courses": courses})
    return out

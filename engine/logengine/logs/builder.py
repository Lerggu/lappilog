"""Hirsien muodostus: kerrat → aukkojen katkaisu → jatkokset → työstöt → päätykolmiot.

Kaikki laskenta seinän paikallisella akselilla s (mm, keskilinjaa pitkin alkupisteestä). Rajat
pyöristetään 0,1 mm:iin ennen pituuksien laskemista, jotta kappaleiden summat täsmäävät tarkasti.
Säännöt: docs/LOG_RULES.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from ..geometry import CourseSlot, WallGeom, fmt_mm, r1, r6
from ..model import (BuildingSpec, CornerType, Issue, Joint, JointKind, Library, Log, MachiningKind,
                     MachiningOperation, Point2, Point3, Severity)
from ..optimize.capacity import max_piece_length_mm
from ..validate import EPS, FloorPrep
from .corners import CORNER_RULES
from .params import LogRuleParams

CORNER_JOINT_KIND = {ct: r.joint_kind for ct, r in CORNER_RULES.items()}


@dataclass(frozen=True)
class Tag:
    """Hirsikappaleen pään tyyppi."""
    kind: str                  # "wall_end" | "opening" | "splice" | "roof"
    ref: Optional[str] = None  # seinän pää ("start"/"end"), aukon tai jatkosliitoksen tunniste


@dataclass(frozen=True)
class GableCut:
    a: float          # kattolinjan rajaama alapinnan alku (koko kerta)
    b: float          # ... ja loppu
    tan_p: float
    pitch_deg: float
    left: bool = True     # alkupää viisto (False = pystysuora pää, pulpettipääty korkeaa seinää vasten)
    right: bool = True    # loppupää viisto


@dataclass
class BuiltLog:
    sort_key: tuple
    log: Log


FIT_TOL = 1e-6   # mm: vain liukulukukohina; pituudet ovat 0,1 mm:n monikertoja (optimointi pyöristää 1e-6:een)


def usable_stock_length(g: WallGeom, lib: Library, params: LogRuleParams) -> Optional[float]:
    """Pisin hirsikappale, joka mahtuu aihioon terineen (R-09). Sama laskenta kuin katkaisuoptimoinnissa:
    aihio − 2 × päätyvara − terä (optimize/capacity.py). None = aihiota/vakiopituutta ei tunneta."""
    raw = next((r for r in lib.raw_materials if r.id == g.profile.raw_material_id), None)
    return max_piece_length_mm(raw, params.cutting)


def splice_positions(a: float, b: float, usable: Optional[float], course: int,
                     params: LogRuleParams) -> Optional[list[float]]:
    """Jatkoskohdat välille [a, b]. Tasajako m osaan, siirto ±porrastus/2 kerran pariteetin mukaan,
    jolloin vierekkäisten kertojen jatkokset ovat vähintään splice_min_stagger_mm erillään.
    Jos porrastettua jakoa ei löydy (hyvin lyhyt aihio), yritetään ilman porrastusta. Jokainen kappale on
    ≤ usable (ilman toleranssia: mahtuminen ratkaistaan samoin kuin optimoinnissa).
    Palauttaa None, jos jakoa ei ole (aihio lyhyempi kuin lyhin sallittu kappale)."""
    length = b - a
    if usable is None or length <= usable + FIT_TOL:
        return []
    if usable < params.min_log_segment_mm:
        return None
    for shift in (params.splice_min_stagger_mm / 2 * (-1 if course % 2 == 0 else 1), 0.0):
        m = math.ceil(length / usable)
        while length / m >= params.min_log_segment_mm - FIT_TOL:
            pos = [r1(a + length * i / m + shift) for i in range(1, m)]
            edges = [a, *pos, b]
            pieces = [edges[i + 1] - edges[i] for i in range(m)]
            if max(pieces) <= usable + FIT_TOL and min(pieces) >= params.min_log_segment_mm - FIT_TOL:
                return pos
            m += 1
    return None


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


def _gable_profile(pa: float, pb: float, gc: GableCut, h: float) -> tuple[float, float]:
    """Päätykolmiohirren [pa, pb] poikkileikkauksen pinta-ala (mm²) ja yläpinnan pituus.
    Pituus korkeudella t on paloittain lineaarinen; integroidaan tarkasti taitekohtien välillä."""
    def f(t: float) -> float:
        d = t / gc.tan_p
        return max(0.0, min(pb, gc.b - (d if gc.right else 0.0)) - max(pa, gc.a + (d if gc.left else 0.0)))
    cands = {0.0, h, (pa - gc.a) * gc.tan_p, (gc.b - pb) * gc.tan_p, (gc.b - gc.a) / 2 * gc.tan_p,
             (pb - gc.a) * gc.tan_p, (gc.b - pa) * gc.tan_p}
    ts = sorted(t for t in cands if 0.0 <= t <= h)
    area = sum((f(ts[i]) + f(ts[i + 1])) / 2 * (ts[i + 1] - ts[i]) for i in range(len(ts) - 1))
    return area, f(h)


def build_floor(spec: BuildingSpec, fp: FloorPrep, lib: Library, params: LogRuleParams,
                floor_index: int) -> tuple[list[BuiltLog], list[Joint], list[Issue]]:
    by_id = {g.id: g for g in fp.geoms}
    topo = fp.topo
    issues: list[Issue] = []
    built: list[BuiltLog] = []
    joints: list[Joint] = []

    crule = CORNER_RULES[spec.corner_type]
    for j in topo.joints:
        kind = (CORNER_JOINT_KIND[spec.corner_type] if j.kind == "corner"
                else JointKind.x_joint if j.kind == "x" else JointKind.t_joint)
        joints.append(Joint(id=j.id, kind=kind, wall_ids=list(j.wall_ids), position=Point2(x=r1(j.point[0]), y=r1(j.point[1]))))

    def end_extension(g: WallGeom, which: str) -> float:
        e = topo.end(g.id, which)
        if e.kind == "corner":
            o = by_id[e.other_id]
            # Sisänurkka (R-04g, vaihe 2): ei ulkonemaa, ettei hirren pää työnny huonetilaan.
            over = spec.corner_overhang_mm if crule.overhang and (params.inner_corner_overhang or not e.inner) else 0.0
            return o.thickness / 2 + over
        if e.kind == "t_stem":
            h = by_id[e.other_id]
            return h.thickness * params.t_joint_entry_ratio - h.thickness / 2
        return 0.0

    for g in fp.geoms:
        lay = fp.layouts[g.id]
        usable = usable_stock_length(g, lib, params)
        s0, s1 = r1(-end_extension(g, "start")), r1(g.length + end_extension(g, "end"))
        openings = fp.openings.get(g.id, [])
        density = g.profile.density_kg_m3.value

        def make_pieces(course: int, a: float, b: float, lt: Tag, rt: Tag, counter: list[int]) -> list[tuple[float, float, Tag, Tag]]:
            pos = splice_positions(a, b, usable, course, params)
            if pos is None:
                issues.append(Issue(code="SPLICE_NOT_POSSIBLE", severity=Severity.error,
                                    message=f"Seinän {g.id} kerran {course} hirttä ({fmt_mm(b - a)} mm) ei voi jatkaa: "
                                            f"aihioon mahtuu enintään {fmt_mm(usable or 0)} mm, lyhin sallittu kappale "
                                            f"{fmt_mm(params.min_log_segment_mm)} mm.", entity_id=g.id))
                pos = []
            out = []
            edges = [a, *pos, b]
            tags = [lt]
            for p in pos:
                counter[0] += 1
                jid = f"{g.floor_id}-{g.id}-C{course:02d}-SP{counter[0]}"
                x, y = g.point_at(p)
                joints.append(Joint(id=jid, kind=JointKind.splice, wall_ids=[g.id], position=Point2(x=r1(x), y=r1(y))))
                tags.append(Tag("splice", jid))
                near = [n for n in topo.notches[g.id]
                        if abs(p - n.s_center) < n.width / 2 + params.splice_min_dist_to_notch_mm]
                if near:
                    issues.append(Issue(code="SPLICE_NEAR_JOINT", severity=Severity.warning,
                                        message=f"Jatkos {jid} on alle {fmt_mm(params.splice_min_dist_to_notch_mm)} mm "
                                                f"salvoksesta {near[0].joint_id}.", entity_id=jid))
            tags.append(rt)
            for i in range(len(edges) - 1):
                out.append((edges[i], edges[i + 1], tags[i], tags[i + 1]))
            return out

        def emit(slot: CourseSlot, pieces: list[tuple[float, float, Tag, Tag]], gc: Optional[GableCut],
                 seg_start: int = 1) -> None:
            z0, z1 = slot.z_bottom, slot.z_bottom + slot.eff_height
            for seg_no, (a, b, lt, rt) in enumerate(pieces, start=seg_start):
                log_id = f"{g.floor_id}-{g.id}-C{slot.index:02d}-S{seg_no}"
                length = r1(b - a)
                ops: list[tuple[float, MachiningKind, Optional[float], dict]] = []
                jids: list[tuple[float, str]] = []
                for n in topo.notches[g.id]:
                    lo, hi = n.s_center - n.width / 2, n.s_center + n.width / 2
                    ov = _overlap(a, b, lo, hi)
                    other_top = fp.layouts[n.other_id].top_z
                    zov = _overlap(z0, z1, 0.0, other_top)
                    if ov <= EPS or zov <= EPS:
                        continue
                    pos = r1(max(a, lo) - a)
                    if n.kind == "x":
                        ops.append((pos, MachiningKind.cross_notch, r1(ov),
                                    {"crossing_wall_id": n.other_id, "joint_id": n.joint_id, "joint": "x",
                                     "z_from_mm": r1(max(z0, 0.0)), "z_to_mm": r1(min(z1, other_top)),
                                     "dimensions_status": "missing", "rule_status": "simulated"}))
                    elif n.kind == "corner":
                        prm: dict = {"corner_type": spec.corner_type.value, "crossing_wall_id": n.other_id,
                                     "joint_id": n.joint_id, "rule_status": "simulated"}
                        if n.inner:
                            prm["inner_corner"] = "yes"
                        if spec.corner_type == CornerType.miter:
                            prm["miter_deg"] = params.miter_angle_deg
                        if crule.machining_kind != MachiningKind.corner_notch:
                            # Uudet nurkkatyypit (D-007): muoto lähteiden tasolla, mitat puuttuvat → simuloitu.
                            prm.update({
                                "status": "simulated", "shape": crule.shape,
                                "log_end": "start" if lo <= a + EPS else ("end" if hi >= b - EPS else "middle"),
                                "flush_with_outer_face": "yes", "end_grain_visible": crule.end_grain_visible,
                                "joint_concealed": crule.joint_concealed, "dimensions_status": "missing",
                                "notch_width_mm": r1(n.width),
                            })
                        ops.append((pos, crule.machining_kind, r1(ov), prm))
                    else:
                        ops.append((pos, MachiningKind.t_notch, r1(ov),
                                    {"stem_wall_id": n.other_id, "joint_id": n.joint_id,
                                     "z_from_mm": r1(max(z0, 0.0)), "z_to_mm": r1(min(z1, other_top)),
                                     "rule_status": "simulated"}))
                    jids.append((pos, n.joint_id))
                for tag, at_pos in ((lt, 0.0), (rt, length)):
                    side = "start" if at_pos == 0.0 else "end"
                    if tag.kind == "wall_end":
                        e = topo.end(g.id, tag.ref)
                        if e.kind == "t_stem":
                            entry = r1(by_id[e.other_id].thickness * params.t_joint_entry_ratio)
                            ops.append((0.0 if side == "start" else r1(length - entry), MachiningKind.t_notch, entry,
                                        {"host_wall_id": e.other_id, "joint_id": e.joint_id, "entry_mm": entry,
                                         "rule_status": "simulated"}))
                            jids.append((at_pos, e.joint_id))
                        elif e.kind == "free":
                            ops.append((at_pos, MachiningKind.end_cut, None, {"reason": "free_wall_end", "log_end": side}))
                    elif tag.kind == "opening":
                        ops.append((at_pos, MachiningKind.opening_cut, None,
                                    {"opening_id": tag.ref, "log_end": side,
                                     "karapuu_groove": "vahvistettava (simuloitu, ei mitoitettu)"}))
                    elif tag.kind == "splice":
                        ops.append((at_pos, MachiningKind.end_cut, None,
                                    {"reason": "splice", "splice_joint_id": tag.ref, "splice_type": "butt_simulated",
                                     "log_end": side}))
                        jids.append((at_pos, tag.ref))
                    elif tag.kind == "roof" and gc is not None:
                        ops.append((at_pos, MachiningKind.gable_cut, None,
                                    {"slope_deg": gc.pitch_deg, "log_end": side, "rule_status": "simulated"}))
                    elif tag.kind in ("shed_abut", "shed_raise"):
                        ops.append((at_pos, MachiningKind.end_cut, None,
                                    {"reason": "shed_high_wall_abutment" if tag.kind == "shed_abut"
                                     else "shed_raised_wall_end", "log_end": side, "rule_status": "simulated"}))

                top_cut = None
                if gc is not None:
                    area, top_len = _gable_profile(a, b, gc, slot.height_mm)
                    h = slot.height_mm
                    top_cut = {
                        "slope_deg": gc.pitch_deg,
                        "bottom_length_mm": length,
                        "top_length_mm": r1(top_len),
                        "cut_height_mm": r1(h),
                        "start_setback_mm": r1(min(length, max(0.0, gc.a + h / gc.tan_p - a))) if gc.left else 0.0,
                        "end_setback_mm": r1(min(length, max(0.0, b - (gc.b - h / gc.tan_p)))) if gc.right else 0.0,
                    }
                    volume = r6(g.thickness * area / 1e9)
                else:
                    volume = r6(g.thickness * slot.height_mm * length / 1e9)

                ops.sort(key=lambda o: (o[0], o[1].value, o[2] if o[2] is not None else -1.0, str(sorted(o[3].items()))))
                machining = [MachiningOperation(id=f"{log_id}-M{i:02d}", kind=k, position_mm=r1(p), length_mm=ln, params=prm)
                             for i, (p, k, ln, prm) in enumerate(ops, start=1)]
                joint_ids: list[str] = []
                for _, jid in sorted(jids):
                    if jid not in joint_ids:
                        joint_ids.append(jid)
                x, y = g.point_at(a)
                log = Log(
                    id=log_id, number=0, floor_id=g.floor_id, wall_id=g.id, course=slot.index, segment=seg_no,
                    profile_id=g.profile.id, length_mm=length, start_mm=r1(a),
                    origin=Point3(x=r1(x), y=r1(y), z=r1(z0)), direction=Point2(x=g.ux + 0.0, y=g.uy + 0.0),
                    height_mm=r1(slot.height_mm), top_cut=top_cut, volume_m3=volume,
                    weight_kg=r1(volume * density) if density is not None else None,
                    machining=machining, joint_ids=joint_ids, assembly_order=0,
                    qr_payload=f"LL1|{spec.id}|{log_id}|{fmt_mm(length)}|{g.profile.id}",
                )
                if length < params.min_log_segment_mm - EPS and gc is None:
                    issues.append(Issue(code="SHORT_LOG_SEGMENT", severity=Severity.warning,
                                        message=f"Hirsikappale {log_id} on vain {fmt_mm(length)} mm (simuloitu raja "
                                                f"{fmt_mm(params.min_log_segment_mm)} mm).", entity_id=log_id))
                built.append(BuiltLog((r1(z0), floor_index, g.index, r1(a), slot.index, seg_no), log))

        def split_by_openings(course: int, a: float, b: float, lt: Tag, rt: Tag, z0: float, z1: float,
                              counter: list[int]) -> list[tuple[float, float, Tag, Tag]]:
            """Päätykolmio-/pulpettikerran kappaleet: aukot (schema 1.6, päätyikkunat) katkaisevat kerran. Ilman
            päätyaukkoja sama kuin make_pieces (aiemmat mallit ennallaan)."""
            blocked = sorted(
                (r1(o.offset_mm), r1(o.offset_mm + o.width_mm), o.id) for o in openings
                if _overlap(z0, z1, o.sill_mm, o.sill_mm + o.height_mm + params.opening_top_allowance_mm) > EPS
                and _overlap(a, b, o.offset_mm, o.offset_mm + o.width_mm) > EPS)
            out: list[tuple[float, float, Tag, Tag]] = []
            cur, ltag = a, lt
            for lo, hi, oid in blocked:
                if lo - cur > EPS:
                    out += make_pieces(course, cur, lo, ltag, Tag("opening", oid), counter)
                cur = max(cur, hi)
                ltag = Tag("opening", oid)
            if b - cur > EPS:
                out += make_pieces(course, cur, b, ltag, rt, counter)
            return out

        # --- seinän suorakaiteen muotoiset kerrat
        for slot in lay.slots:
            z0, z1 = slot.z_bottom, slot.z_bottom + slot.eff_height
            blocked = sorted(
                (r1(o.offset_mm), r1(o.offset_mm + o.width_mm), o.id) for o in openings
                if _overlap(z0, z1, o.sill_mm, o.sill_mm + o.height_mm + params.opening_top_allowance_mm) > EPS)
            counter = [0]
            pieces: list[tuple[float, float, Tag, Tag]] = []
            cur, ltag = s0, Tag("wall_end", "start")
            for lo, hi, oid in blocked:
                if lo - cur > EPS:
                    pieces += make_pieces(slot.index, cur, lo, ltag, Tag("opening", oid), counter)
                cur = max(cur, hi)
                ltag = Tag("opening", oid)
            if s1 - cur > EPS:
                pieces += make_pieces(slot.index, cur, s1, ltag, Tag("wall_end", "end"), counter)
            emit(slot, pieces, None)

        # --- päätykolmiot ja pulpettipäädyt (alueet geometry/roof.py:stä, R-10 / R-10b)
        regions = fp.roof_regions.get(g.id, []) if g.is_exterior else []
        if regions:
            roof = spec.roof
            tan_p = math.tan(math.radians(roof.pitch_deg))
            T, H = lay.top_z, lay.course_height
            base_idx = lay.slots[-1].index + 1
            next_seg: dict[int, int] = {}     # kerta → seuraava vapaa osanumero (useampi alue samalla seinällä)
            sp_count: dict[int, list[int]] = {}   # kerta → jatkoslaskuri (jatkostunnisteet yksilöllisiä)
            for reg in regions:
                sl, sr = reg.s_left, reg.s_right
                if reg.kind == "shed_raise":
                    cap = float(reg.z_cap or T)
                    j = 0
                    while True:
                        zb = T + j * H
                        h = min(float(g.profile.height_mm), cap - zb)
                        if h < params.shed_min_top_log_height_mm - EPS:
                            break
                        idx = base_idx + j
                        slot = CourseSlot(idx, zb, min(H, cap - zb), h, "full")
                        counter = sp_count.setdefault(idx, [0])
                        pieces = split_by_openings(idx, r1(sl), r1(sr), Tag("shed_raise"), Tag("shed_raise"), zb,
                                                   zb + slot.eff_height, counter)
                        emit(slot, pieces, None, next_seg.get(idx, 1))
                        next_seg[idx] = next_seg.get(idx, 1) + len(pieces)
                        j += 1
                    continue
                nslopes = int(reg.slope_left) + int(reg.slope_right)
                apex = T + (sr - sl) / max(nslopes, 1) * tan_p
                j = 0
                while True:
                    zb = T + j * H
                    d = (zb - T) / tan_p
                    a = r1(sl + d) if reg.slope_left else r1(sl)
                    b = r1(sr - d) if reg.slope_right else r1(sr)
                    h = min(float(g.profile.height_mm), apex - zb)
                    if b - a < params.gable_min_log_length_mm or h <= EPS:
                        break
                    idx = base_idx + j
                    slot = CourseSlot(idx, zb, min(H, apex - zb), h, "full")
                    gc = GableCut(sl + d if reg.slope_left else sl, sr - d if reg.slope_right else sr, tan_p,
                                  float(roof.pitch_deg), reg.slope_left, reg.slope_right)
                    counter = sp_count.setdefault(idx, [0])
                    lt = Tag("roof") if reg.slope_left else Tag("shed_abut")
                    rt = Tag("roof") if reg.slope_right else Tag("shed_abut")
                    pieces = split_by_openings(idx, a, b, lt, rt, zb, zb + slot.eff_height, counter)
                    emit(slot, pieces, gc, next_seg.get(idx, 1))
                    next_seg[idx] = next_seg.get(idx, 1) + len(pieces)
                    j += 1
    return built, joints, issues

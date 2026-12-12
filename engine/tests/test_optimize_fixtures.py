"""Testisyötteiden apufunktiot (ei testejä). Rakentaa Log-olioita suoraan ilman geometriamoottoria."""
from logengine.library import load_library, profile
from logengine.model import Log, MachiningKind, MachiningOperation, Point2, Point3

LIB = load_library("vaara")


def mk_log(i: int, profile_id: str, length: float, wall="W1", course=0, segment=0, volume=None, machining=()) -> Log:
    p = profile(LIB, profile_id)
    return Log(
        id=f"L{i:03d}", number=i, floor_id="F0", wall_id=wall, course=course, segment=segment,
        profile_id=profile_id, length_mm=length, start_mm=0, origin=Point3(x=0, y=0, z=0),
        direction=Point2(x=1, y=0), height_mm=p.height_mm,
        volume_m3=volume if volume is not None else p.width_mm * p.height_mm * length * 1e-9,
        assembly_order=i, qr_payload=f"QR{i}",
        machining=[MachiningOperation(id=f"M{i}-{j}", kind=k, position_mm=0) for j, k in enumerate(machining)])


def building_logs(prefix_offset: int = 0) -> list[Log]:
    """Likimääräinen §17-rakennus: 10 kerrosta 202x260; N/S 6 500 mm, E/W 8 500 mm, ikkuna-/ovikerroissa
    katkaistuja pätkiä; sisäseinä 110x210 8 kerrosta."""
    logs: list[Log] = []
    n = prefix_offset
    ext = "vaara-stabil-202x260"
    for c in range(10):
        for wall, length in (("N", 6500), ("S", 6500), ("E", 8500), ("W", 8500)):
            segs = [length]
            if wall == "S" and 2 <= c <= 7:         # ovi + ikkuna: segmentit
                segs = [2400, 1500, 2300] if c < 4 else [2400, 4100]
            if wall in ("E", "W") and 3 <= c <= 6:  # ikkuna
                segs = [3000, 1900, 3300]
            for s, ln in enumerate(segs):
                n += 1
                logs.append(mk_log(n, ext, float(ln), wall=wall, course=c, segment=s,
                                   machining=(MachiningKind.corner_notch,) * 2 if s == 0 else ()))
    for c in range(8):
        for s, ln in enumerate((3000, 2800)):
            n += 1
            logs.append(mk_log(n, "vaara-stabil-110x210", float(ln), wall="I1", course=c, segment=s,
                               machining=(MachiningKind.t_notch,)))
    return logs

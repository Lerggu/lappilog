"""IFC4-vienti (`model.ifc`, CLAUDE.md §10): suunnitteluvienti BIM-katselimiin, EI valmistustiedosto (§9) eikä rakennesuunnitelma.

Rakennetaan IfcOpenShellillä (IFC4, SPF) samasta GeneratedModel/BuildingSpec-datasta kuin muut tulosteet:
IfcProject → (IfcSite) → IfcBuilding → IfcBuildingStorey → IfcWall (+ IfcOpeningElement, IfcWindow/IfcDoor),
IfcSpace, IfcRoof (+ IfcSlab ROOF), IfcColumn/IfcBeam/IfcMember (kantavat rakenteet), IfcSlab (terassit) ja
kalusteosat. Yksiköt mm; geometria IfcExtrudedAreaSolid. `detail=logs` jakaa seinät yksittäisiksi hirsiksi (IfcMember).

Tiedosto sisältää vain geometrian ja ominaisuudet (Pset_Lappilog*): ei hintoja eikä sisäisiä kustannuksia, joten
sama tulos kelpaa kaikille projektiin oikeutetuille rooleille. Sama malli + päiväys → samat tavut (GlobalId:t johdetaan
spec_hashista ja avaimesta).
"""
from __future__ import annotations

import math
import uuid
from typing import Any, Iterable, Optional

from logengine.model import BuildingSpec, GeneratedModel, Library, RoofType

NOTICE_FI = ("LUONNOS - ei valmistustiedosto, ei rakennesuunnitelma eikä rakennuslupa-asiakirja. "
             "Ei määräystenmukaisuustarkastusta; vaatii pätevän suunnittelijan tarkastuksen.")
NOTICE_EN = ("DRAFT - not a manufacturing file, not a structural design and not a building permit document. "
             "No regulatory compliance check; requires review by a qualified designer.")
NAMESPACE = uuid.UUID("5d0f6c0e-0a54-4e53-9f43-6c1c3b7d1a10")
# Nimellinen piirtopaksuus levymäisille osille, joille moottori ei anna paksuutta (EI suunnitteluarvo).
ROOF_RENDER_THICKNESS_MM = 150.0
TERRACE_RENDER_THICKNESS_MM = 50.0

Vec = tuple[float, float, float]


def available() -> bool:
    try:
        import ifcopenshell  # noqa: F401
        return True
    except Exception:  # pragma: no cover
        return False


def _r(v: float) -> float:
    return round(float(v), 3) + 0.0


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a: Vec) -> Vec:
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _perp(axis: Vec, hint: Vec) -> Vec:
    """Hint-vektorin axis-vastaisesta komponentista yksikkövektori (Gram-Schmidt); hint ∥ axis → mielivaltainen."""
    a = _norm(axis)
    d = _dot(hint, a)
    v = (hint[0] - d * a[0], hint[1] - d * a[1], hint[2] - d * a[2])
    if _dot(v, v) < 1e-12:
        v = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0)
        d = _dot(v, a)
        v = (v[0] - d * a[0], v[1] - d * a[1], v[2] - d * a[2])
    return _norm(v)


def _dms(deg: float) -> tuple[int, int, int, int]:
    sign = -1 if deg < 0 else 1
    a = abs(deg)
    d = int(a)
    m = int((a - d) * 60)
    s = int(((a - d) * 60 - m) * 60)
    us = int(round((((a - d) * 60 - m) * 60 - s) * 1_000_000))
    if us >= 1_000_000:
        us = 999_999
    return (sign * d, sign * m, sign * s, sign * us)


class _Builder:
    def __init__(self, spec: BuildingSpec, model: GeneratedModel, lib: Library, project_name: str, version: int,
                 date: str, detail: str):
        import ifcopenshell
        self.ifcopenshell = ifcopenshell
        self.f = ifcopenshell.file(schema="IFC4")
        self.spec, self.model, self.lib = spec, model, lib
        self.project_name, self.version, self.date, self.detail = project_name, version, date, detail
        self.profiles = {p.id: p for p in lib.profiles}
        self.contained: list[Any] = []              # IfcProduct-oliot, jotka sijoitetaan kerrokseen
        self.mat_users: dict[str, list[Any]] = {}
        self.materials: dict[str, Any] = {}
        self.counts: dict[str, int] = {}

    # ------------------------------------------------------------ perusoliot
    def gid(self, key: str) -> str:
        u = uuid.uuid5(NAMESPACE, f"{self.model.spec_hash}|{key}")
        return self.ifcopenshell.guid.compress(u.hex)

    def pt(self, x: float, y: float, z: Optional[float] = None) -> Any:
        c = (_r(x), _r(y)) if z is None else (_r(x), _r(y), _r(z))
        return self.f.createIfcCartesianPoint(c)

    def dr(self, v: Iterable[float]) -> Any:
        return self.f.createIfcDirection(tuple(float(round(a, 9)) + 0.0 for a in v))

    def ax2(self, origin: Vec = (0, 0, 0), axis: Optional[Vec] = None, ref: Optional[Vec] = None) -> Any:
        if ref is not None and axis is None:      # IFC: RefDirection edellyttää Axis-suuntaa
            axis = (0.0, 0.0, 1.0)
        return self.f.createIfcAxis2Placement3D(self.pt(*origin), self.dr(axis) if axis else None,
                                                self.dr(ref) if ref else None)

    def place(self, rel_to: Any = None, origin: Vec = (0, 0, 0), axis: Optional[Vec] = None,
              ref: Optional[Vec] = None) -> Any:
        return self.f.createIfcLocalPlacement(rel_to, self.ax2(origin, axis, ref))

    def prod_shape(self, items: list[Any], rep_type: str = "SweptSolid", ident: str = "Body") -> Any:
        rep = self.f.createIfcShapeRepresentation(self.body_ctx, ident, rep_type, items)
        return self.f.createIfcProductDefinitionShape(None, None, [rep])

    def rect_solid(self, xdim: float, ydim: float, depth: float, position: Any, center: tuple[float, float] = (0, 0)
                   ) -> Any:
        prof = self.f.createIfcRectangleProfileDef("AREA", None,
                                                    self.f.createIfcAxis2Placement2D(self.pt(*center), None),
                                                    _r(xdim), _r(ydim))
        return self.f.createIfcExtrudedAreaSolid(prof, position, self.dr((0, 0, 1)), _r(depth))

    def poly_profile(self, pts: list[tuple[float, float]]) -> Any:
        ring = [self.pt(x, y) for x, y in pts] + [self.pt(*pts[0])]
        return self.f.createIfcArbitraryClosedProfileDef("AREA", None, self.f.createIfcPolyline(ring))

    def poly_solid(self, pts: list[tuple[float, float]], depth: float, position: Any, direction: Vec = (0, 0, 1)) -> Any:
        return self.f.createIfcExtrudedAreaSolid(self.poly_profile(pts), position, self.dr(direction), _r(depth))

    def planar_solid(self, pts3: list[Vec], thickness: float, *, up: bool, center: bool = False) -> Optional[Any]:
        """Tasomainen 3D-monikulmio ekstrudoituna normaalin suuntaan (up=True: normaali ylös, paksuus alaspäin)."""
        if len(pts3) < 3:
            return None
        n: Vec = (0.0, 0.0, 0.0)
        for i, p in enumerate(pts3):                       # Newell
            q = pts3[(i + 1) % len(pts3)]
            n = (n[0] + (p[1] - q[1]) * (p[2] + q[2]), n[1] + (p[2] - q[2]) * (p[0] + q[0]),
                 n[2] + (p[0] - q[0]) * (p[1] + q[1]))
        if _dot(n, n) < 1e-9:
            return None
        n = _norm(n)
        if up and n[2] < 0:
            n = (-n[0], -n[1], -n[2])
        e1 = _perp(n, _sub(pts3[1], pts3[0]))
        e2 = _cross(n, e1)
        o = pts3[0]
        pts2 = [(_dot(_sub(p, o), e1), _dot(_sub(p, o), e2)) for p in pts3]
        if _dot(n, e1) != 0 and abs(_dot(n, e1)) > 1e-6:      # pragma: no cover
            return None
        shift = -thickness / 2 if center else 0.0
        origin = (o[0] + n[0] * shift, o[1] + n[1] * shift, o[2] + n[2] * shift)
        pos = self.ax2(origin, n, e1)
        # up=True: pinta on yläpinta → paksuus alas (-z); muuten normaalin suuntaan
        return self.poly_solid(pts2, thickness, pos, (0, 0, -1) if (up and not center) else (0, 0, 1))

    def new_element(self, cls: str, key: str, name: str, placement: Any, shape: Any = None, **attrs: Any) -> Any:
        self.counts[cls] = self.counts.get(cls, 0) + 1
        return self.f.create_entity(cls, GlobalId=self.gid(f"{cls}:{key}"), Name=name, ObjectPlacement=placement,
                                    Representation=shape, **attrs)

    # ------------------------------------------------------------ ominaisuudet
    def val(self, typ: str, v: Any) -> Any:
        if v is None:
            return None
        if typ in ("IfcLengthMeasure", "IfcVolumeMeasure", "IfcMassMeasure", "IfcReal", "IfcAreaMeasure",
                   "IfcPlaneAngleMeasure"):
            v = float(v)
        return self.f.create_entity(typ, v)

    def pset(self, owner: Any, name: str, props: list[tuple[str, str, Any]]) -> None:
        sv = [self.f.createIfcPropertySingleValue(n, None, self.val(t, v), None) for n, t, v in props]
        ps = self.f.createIfcPropertySet(self.gid(f"pset:{name}:{owner.GlobalId}"), None, name, None, sv)
        self.f.createIfcRelDefinesByProperties(self.gid(f"rdp:{name}:{owner.GlobalId}"), None, None, None, [owner], ps)

    def material_for(self, profile_id: str, user: Any) -> None:
        p = self.profiles.get(profile_id)
        if profile_id not in self.materials:
            nm = (p.name if p else profile_id)
            self.materials[profile_id] = self.f.createIfcMaterial(nm, "Hirsiprofiili", "Wood")
        self.mat_users.setdefault(profile_id, []).append(user)

    def profile_pset(self, owner: Any, profile_id: str) -> None:
        p = self.profiles.get(profile_id)
        if p is None:
            self.pset(owner, "Pset_LappilogLogProfile", [("ProfileId", "IfcLabel", profile_id)])
            return
        eff = p.effective_course_height
        self.pset(owner, "Pset_LappilogLogProfile", [
            ("ProfileId", "IfcLabel", p.id),
            ("ProfileName", "IfcLabel", p.name),
            ("ProductCode", "IfcLabel", p.product_code),
            ("NominalWidth", "IfcLengthMeasure", p.width_mm),
            ("NominalHeight", "IfcLengthMeasure", p.height_mm),
            ("EffectiveCourseHeight", "IfcLengthMeasure", eff.value),
            ("EffectiveCourseHeightStatus", "IfcLabel", eff.status.value),
            ("EffectiveCourseHeightSource", "IfcText", eff.source),
            ("RawMaterialId", "IfcLabel", p.raw_material_id),
            ("Species", "IfcText", ", ".join(p.species) if p.species else None),
            ("ProfileStatus", "IfcLabel", p.status.value),
            ("Source", "IfcText", f"VAARA-kirjasto {self.lib.version}"),
        ])

    # ------------------------------------------------------------ rakenne
    def build(self) -> bytes:
        f, spec, model = self.f, self.spec, self.model
        # yksiköt ja kontekstit
        units = [f.createIfcSIUnit(None, "LENGTHUNIT", "MILLI", "METRE"),
                 f.createIfcSIUnit(None, "AREAUNIT", None, "SQUARE_METRE"),
                 f.createIfcSIUnit(None, "VOLUMEUNIT", None, "CUBIC_METRE"),
                 f.createIfcSIUnit(None, "MASSUNIT", "KILO", "GRAM"),
                 f.createIfcSIUnit(None, "PLANEANGLEUNIT", None, "RADIAN")]
        site = spec.site
        north = site.north_deg if site is not None else 0.0
        tn = (math.sin(math.radians(north)), math.cos(math.radians(north)))
        ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5, self.ax2(), self.dr(tn))
        self.body_ctx = f.createIfcGeometricRepresentationSubContext("Body", "Model", None, None, None, None, ctx, None,
                                                                     "MODEL_VIEW", None)
        project = f.createIfcProject(self.gid("project"), None, self.project_name, NOTICE_FI, None, None, "LUONNOS",
                                     [ctx], f.createIfcUnitAssignment(units))
        self.pset(project, "Pset_LappilogDesign", self.design_props())

        # tontti ja rakennus
        site_el = None
        site_pl = None
        if site is not None:
            site_pl = self.place()
            rep = None
            if len(site.boundary) >= 3:
                ring = [self.pt(p.x, p.y, 0) for p in site.boundary] + [self.pt(site.boundary[0].x, site.boundary[0].y, 0)]
                rep = f.createIfcProductDefinitionShape(None, None, [f.createIfcShapeRepresentation(
                    self.body_ctx, "FootPrint", "Curve3D", [f.createIfcPolyline(ring)])])
            lat = _dms(site.latitude_deg) if site.latitude_deg is not None else None
            lon = _dms(site.longitude_deg) if site.longitude_deg is not None else None
            site_el = f.create_entity("IfcSite", GlobalId=self.gid("site"), Name="Tontti", ObjectPlacement=site_pl,
                                      Representation=rep, CompositionType="ELEMENT", RefLatitude=lat,
                                      RefLongitude=lon)
            self.pset(site_el, "Pset_LappilogSite", [
                ("NorthDeg", "IfcReal", site.north_deg),
                ("BoundarySource", "IfcText", site.boundary_source),
                ("BuildingRightsM2", "IfcReal", site.rules.building_rights_m2),
                ("RulesStatus", "IfcLabel", site.rules.status.value),
                ("RulesSource", "IfcText", site.rules.source),
                ("Notice", "IfcText", "Tontin tiedot ovat käyttäjän syöttämiä; ei määräystenmukaisuustarkastus."),
            ])
            f.createIfcRelAggregates(self.gid("agg:project-site"), None, None, None, project, [site_el])
        pl = site.placement if site is not None else None
        if pl is not None:
            cr, sr = math.cos(math.radians(pl.rotation_deg)), math.sin(math.radians(pl.rotation_deg))
            if pl.rotation_deg % 90 == 0:
                cr, sr = round(cr), round(sr)
            b_place = self.place(site_pl, (pl.x_mm, pl.y_mm, 0), None, (cr, sr, 0))
        else:
            b_place = self.place()
        building = f.create_entity("IfcBuilding", GlobalId=self.gid("building"), Name=spec.name,
                                   ObjectPlacement=b_place, CompositionType="ELEMENT")
        self.pset(building, "Pset_LappilogDesign", self.design_props())
        self.pset(building, "Pset_LappilogBuilding", [
            ("RoofType", "IfcLabel", spec.roof.type.value),
            ("RoofPitchDeg", "IfcReal", spec.roof.pitch_deg),
            ("FoundationType", "IfcLabel", spec.foundation.system.value if spec.foundation.system else spec.foundation.type),
            ("CornerType", "IfcLabel", spec.corner_type.value),
            ("TargetWallHeight", "IfcLengthMeasure", spec.target_wall_height_mm),
        ])
        f.createIfcRelAggregates(self.gid("agg:parent-building"), None, None, None, site_el or project, [building])
        floors = [fl for fl in spec.floors]
        storeys = []
        for fl in floors or []:
            st = f.create_entity("IfcBuildingStorey", GlobalId=self.gid(f"storey:{fl.id}"),
                                 Name=f"Kerros {fl.level + 1}", ObjectPlacement=self.place(b_place),
                                 CompositionType="ELEMENT", Elevation=0.0)
            storeys.append((fl, st))
        f.createIfcRelAggregates(self.gid("agg:building-storeys"), None, None, None, building, [s for _, s in storeys])

        for fl, st in storeys:
            self.contained = []
            self.storey_place = st.ObjectPlacement
            self.build_floor(fl, st)
            if self.contained:
                f.createIfcRelContainedInSpatialStructure(self.gid(f"contain:{fl.id}"), None, None, None,
                                                          self.contained, st)
        # kerrokseen kuulumattomat: katto, rakenteet, terassit → ensimmäiseen kerrokseen / päälle
        if storeys:
            self.contained = []
            self.storey_place = storeys[0][1].ObjectPlacement
            self.build_building_level(storeys[0][1])
            if self.contained:
                f.createIfcRelContainedInSpatialStructure(self.gid("contain:building-level"), None, None, None,
                                                          self.contained, storeys[0][1])
        if site is not None:
            self.build_site_buildings(site_el, site_pl)
        for pid, users in self.mat_users.items():
            f.createIfcRelAssociatesMaterial(self.gid(f"mat:{pid}"), None, None, None, users, self.materials[pid])
        return self.write()

    def design_props(self) -> list[tuple[str, str, Any]]:
        s, m = self.spec, self.model
        return [
            ("DesignStatus", "IfcLabel", s.status.value),
            ("DraftNotice", "IfcText", NOTICE_FI + " / " + NOTICE_EN),
            ("SpecHash", "IfcLabel", m.spec_hash),
            ("Version", "IfcInteger", self.version),
            ("EngineVersion", "IfcLabel", m.engine_version),
            ("SchemaVersion", "IfcLabel", m.schema_version),
            ("LibraryVersion", "IfcLabel", m.library_version),
            ("ProductionBlocked", "IfcBoolean", m.production_blocked),
            ("Source", "IfcText", "AI Log Designer (parametrinen moottori)"),
        ]

    def write(self) -> bytes:
        f = self.f
        h = f.header
        h.file_description.description = ("ViewDefinition [ReferenceView_V1.2]", "Comment: " + NOTICE_FI,
                                          "Comment: " + NOTICE_EN)
        h.file_name.name = "model.ifc"
        h.file_name.time_stamp = self.date + "T00:00:00" if self.date else "1970-01-01T00:00:00"
        h.file_name.author = ("AI Log Designer",)
        h.file_name.organization = ("-",)
        h.file_name.preprocessor_version = "IfcOpenShell " + self.ifcopenshell.version
        h.file_name.originating_system = "AI Log Designer"
        h.file_name.authorization = "LUONNOS"
        return f.to_string().encode("utf-8")

    # ------------------------------------------------------------ kerros: seinät, aukot, huoneet
    def wall_profile_pts(self, wall_id: str, length: float, top: float) -> list[tuple[float, float]]:
        """Seinän ääriviiva seinän paikallisessa (s, z) -tasossa hirsikerroksittain (päätykolmio porrastettuna)."""
        by_course: dict[int, list[Any]] = {}
        for lg in self.model.logs:
            if lg.wall_id == wall_id:
                by_course.setdefault(lg.course, []).append(lg)
        if not by_course:
            return [(0, 0), (length, 0), (length, top), (0, top)]
        rows = []
        for c in sorted(by_course):
            ls = by_course[c]
            rows.append((min(lg.start_mm for lg in ls), max(lg.start_mm + lg.length_mm for lg in ls),
                         min(lg.origin.z for lg in ls), max(lg.origin.z + lg.height_mm for lg in ls)))
        right: list[tuple[float, float]] = []
        left: list[tuple[float, float]] = []
        for x0, x1, z0, z1 in rows:
            right += [(x1, z0), (x1, z1)]
            left += [(x0, z0), (x0, z1)]
        pts = left[:1] + right + list(reversed(left[1:]))
        out: list[tuple[float, float]] = []
        for p in pts:                                                  # poista kaksoispisteet ja suorat välipisteet
            p = (_r(p[0]), _r(p[1]))
            if out and out[-1] == p:
                continue
            out.append(p)
        if out and out[0] == out[-1]:
            out.pop()
        changed = True
        while changed and len(out) > 3:
            changed = False
            for i in range(len(out)):
                a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
                if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) < 1e-6:
                    out.pop(i)
                    changed = True
                    break
        return out

    def build_floor(self, fl: Any, st: Any) -> None:
        f, model = self.f, self.model
        th = {p.id: p.width_mm for p in self.lib.profiles}
        results = {w.wall_id: w for w in model.walls}
        wall_el: dict[str, tuple[Any, float]] = {}
        for w in fl.walls:
            t = th.get(w.profile_id, 200.0)
            dx, dy = w.end.x - w.start.x, w.end.y - w.start.y
            length = math.hypot(dx, dy)
            if length <= 0:
                continue
            ux, uy = dx / length, dy / length
            res = results.get(w.id)
            top = res.top_z_mm if res else 0.0
            pl = self.place(self.storey_place, (w.start.x, w.start.y, 0), None, (ux, uy, 0))
            shape = None
            if self.detail != "logs":
                pts = self.wall_profile_pts(w.id, length, top)
                pos = self.ax2((0, t / 2, 0), (0, -1, 0), (1, 0, 0))
                shape = self.prod_shape([self.poly_solid(pts, t, pos)])
            el = self.new_element("IfcWall", w.id, w.id, pl, shape, ObjectType=f"Hirsiseinä {w.kind.value}",
                                  PredefinedType="SOLIDWALL")
            self.contained.append(el)
            wall_el[w.id] = (el, t)
            self.pset(el, "Pset_LappilogWall", [
                ("WallId", "IfcLabel", w.id), ("Kind", "IfcLabel", w.kind.value),
                ("CenterlineLength", "IfcLengthMeasure", length),
                ("Courses", "IfcInteger", res.courses if res else None),
                ("TopZ", "IfcLengthMeasure", top if res else None),
                ("DesignStatus", "IfcLabel", self.spec.status.value),
                ("Locked", "IfcBoolean", w.locked),
            ])
            self.profile_pset(el, w.profile_id)
            self.pset(el, "Pset_WallCommon", [("IsExternal", "IfcBoolean", w.kind.value == "exterior"),
                                              ("LoadBearing", "IfcBoolean", None)])
            self.material_for(w.profile_id, el)
        if self.detail == "logs":
            self.build_logs(fl, wall_el)
        # aukot
        details = {d.opening_id: d for d in model.opening_details}
        for o in fl.openings:
            host = wall_el.get(o.wall_id)
            if host is None:
                continue
            wall, t = host
            pos_open = self.ax2((o.offset_mm + o.width_mm / 2, t / 2 + 20, o.sill_mm + o.height_mm / 2), (0, -1, 0),
                                (1, 0, 0))
            opening = self.new_element("IfcOpeningElement", o.id, f"Aukko {o.id}", self.place(wall.ObjectPlacement),
                                       self.prod_shape([self.rect_solid(o.width_mm, o.height_mm, t + 40, pos_open)]),
                                       PredefinedType="OPENING")
            f.createIfcRelVoidsElement(self.gid(f"void:{o.id}"), None, None, None, wall, opening)
            pos_fill = self.ax2((o.offset_mm + o.width_mm / 2, t / 2, o.sill_mm + o.height_mm / 2), (0, -1, 0), (1, 0, 0))
            shape = self.prod_shape([self.rect_solid(o.width_mm, o.height_mm, t, pos_fill)])
            pl = self.place(wall.ObjectPlacement)
            if o.kind.value == "window":
                el = self.new_element("IfcWindow", o.id, o.id, pl, shape, OverallHeight=_r(o.height_mm),
                                      OverallWidth=_r(o.width_mm), PredefinedType="WINDOW")
            else:
                el = self.new_element("IfcDoor", o.id, o.id, pl, shape, OverallHeight=_r(o.height_mm),
                                      OverallWidth=_r(o.width_mm), PredefinedType="DOOR")
            f.createIfcRelFillsElement(self.gid(f"fill:{o.id}"), None, None, None, opening, el)
            self.contained.append(el)
            d = details.get(o.id)
            self.pset(el, "Pset_LappilogOpening", [
                ("OpeningId", "IfcLabel", o.id), ("WallId", "IfcLabel", o.wall_id), ("Kind", "IfcLabel", o.kind.value),
                ("Offset", "IfcLengthMeasure", o.offset_mm), ("Width", "IfcLengthMeasure", o.width_mm),
                ("Height", "IfcLengthMeasure", o.height_mm), ("SillHeight", "IfcLengthMeasure", o.sill_mm),
                ("ProductRef", "IfcLabel", o.product_ref),
                ("FrameDepth", "IfcLengthMeasure", d.frame_depth_mm if d else None),
                ("GeometryNote", "IfcText", "Karmi = aukon kokoinen laatikko; syvyys = seinän paksuus (ei tuotegeometriaa)"),
            ])
        # huoneet
        rooms = {r.room_id: r for r in model.rooms}
        spaces = []
        wall_top = max((r.top_z_mm for r in model.walls), default=spec_h(self.spec))
        for r in fl.rooms:
            if len(r.polygon) < 3:
                continue
            pts = [(p.x, p.y) for p in r.polygon]
            area = (rooms[r.id].area_m2 if r.id in rooms else None)
            sp = self.new_element("IfcSpace", r.id, r.name, self.place(self.storey_place),
                                  self.prod_shape([self.poly_solid(pts, wall_top, self.ax2())]),
                                  LongName=r.function, PredefinedType="INTERNAL", CompositionType="ELEMENT")
            spaces.append(sp)
            if area is not None:
                q = f.createIfcQuantityArea("NetFloorArea", None, None, float(area), None)
                eq = f.createIfcElementQuantity(self.gid(f"qto:{r.id}"), None, "Qto_SpaceBaseQuantities", None, "Lappilog",
                                                [q])
                f.createIfcRelDefinesByProperties(self.gid(f"rdq:{r.id}"), None, None, None, [sp], eq)
            self.pset(sp, "Pset_LappilogSpace", [("RoomId", "IfcLabel", r.id), ("Function", "IfcLabel", r.function),
                                                 ("AreaBasis", "IfcText", "sisäpinnat huonepolygonin mukaan (luonnos)")])
        if spaces:
            f.createIfcRelAggregates(self.gid(f"agg:spaces:{fl.id}"), None, None, None, st, spaces)

    def build_logs(self, fl: Any, wall_el: dict[str, tuple[Any, float]]) -> None:
        by_wall: dict[str, list[Any]] = {}
        for lg in self.model.logs:
            if lg.floor_id == fl.id and lg.wall_id in wall_el:
                w = wall_el[lg.wall_id][0]
                pr = self.profiles.get(lg.profile_id)
                width = pr.width_mm if pr else wall_el[lg.wall_id][1]
                pos = self.ax2((0, 0, 0))
                solid = self.rect_solid(lg.length_mm, width, lg.height_mm, pos, center=(lg.length_mm / 2, 0))
                pl = self.place(self.storey_place, (lg.origin.x, lg.origin.y, lg.origin.z), None,
                                (lg.direction.x, lg.direction.y, 0))
                el = self.new_element("IfcMember", lg.id, f"Hirsi {lg.number}", pl, self.prod_shape([solid]),
                                      ObjectType="LOG", PredefinedType="USERDEFINED")
                by_wall.setdefault(lg.wall_id, []).append(el)
                self.pset(el, "Pset_LappilogLog", [
                    ("LogId", "IfcLabel", lg.id), ("LogNumber", "IfcInteger", lg.number),
                    ("WallId", "IfcLabel", lg.wall_id), ("Course", "IfcInteger", lg.course),
                    ("Segment", "IfcInteger", lg.segment), ("Length", "IfcLengthMeasure", lg.length_mm),
                    ("Height", "IfcLengthMeasure", lg.height_mm), ("NominalVolume", "IfcVolumeMeasure", lg.volume_m3),
                    ("Weight", "IfcMassMeasure", lg.weight_kg), ("AssemblyOrder", "IfcInteger", lg.assembly_order),
                    ("JointIds", "IfcText", ", ".join(lg.joint_ids) if lg.joint_ids else None),
                    ("DesignStatus", "IfcLabel", self.spec.status.value),
                    ("Notice", "IfcText", "Luonnosgeometria (suorakulmio); ei valmistustiedosto"),
                ])
                self.profile_pset(el, lg.profile_id)
                self.material_for(lg.profile_id, el)
        for wid, els in by_wall.items():
            self.f.createIfcRelAggregates(self.gid(f"agg:wall-logs:{wid}"), None, None, None, wall_el[wid][0], els)

    # ------------------------------------------------------------ katto, rakenteet, terassit, kalusteet
    def build_building_level(self, st: Any) -> None:
        f, model, spec = self.f, self.model, self.spec
        roof = model.roof
        if roof is not None and roof.planes:
            ptype = {RoofType.gable: "GABLE_ROOF", RoofType.shed: "SHED_ROOF", RoofType.flat: "FLAT_ROOF"}.get(
                roof.type, "NOTDEFINED")
            r_el = self.new_element("IfcRoof", "roof", "Katto", self.place(self.storey_place), None,
                                    PredefinedType=ptype)
            self.contained.append(r_el)
            self.pset(r_el, "Pset_LappilogRoof", [
                ("PitchDeg", "IfcReal", roof.pitch_deg), ("Overhang", "IfcLengthMeasure", roof.overhang_mm),
                ("RidgeZ", "IfcLengthMeasure", roof.ridge_z_mm), ("EaveZ", "IfcLengthMeasure", roof.eave_z_mm),
                ("Area", "IfcAreaMeasure", roof.area_m2), ("Status", "IfcLabel", roof.status.value),
                ("GeometryNote", "IfcText", f"Lappeet {ROOF_RENDER_THICKNESS_MM:g} mm nimellisellä piirtopaksuudella "
                                            "(ei kattorakenteen mitoitus)"),
            ])
            slabs = []
            for pl_ in roof.planes:
                solid = self.planar_solid([(p.x, p.y, p.z) for p in pl_.polygon], ROOF_RENDER_THICKNESS_MM, up=True)
                if solid is None:
                    continue
                sl = self.new_element("IfcSlab", pl_.id, f"Lape {pl_.id}", self.place(self.storey_place),
                                      self.prod_shape([solid]), PredefinedType="ROOF")
                self.pset(sl, "Pset_LappilogRoofPlane", [("SlopeDeg", "IfcReal", pl_.slope_deg),
                                                         ("Area", "IfcAreaMeasure", pl_.area_m2),
                                                         ("PlanArea", "IfcAreaMeasure", pl_.plan_area_m2)])
                slabs.append(sl)
            if slabs:
                f.createIfcRelAggregates(self.gid("agg:roof-planes"), None, None, None, r_el, slabs)
        # terassit
        for t in model.terraces:
            tr = next((x for x in spec.terraces if x.id == t.terrace_id), None)
            if tr is None or len(tr.polygon) < 3:
                continue
            pts = [(p.x, p.y) for p in tr.polygon]
            pos = self.ax2((0, 0, t.level_mm - TERRACE_RENDER_THICKNESS_MM))
            sl = self.new_element("IfcSlab", t.terrace_id, f"Terassi {t.terrace_id}", self.place(self.storey_place),
                                  self.prod_shape([self.poly_solid(pts, TERRACE_RENDER_THICKNESS_MM, pos)]),
                                  ObjectType="Terassi", PredefinedType="FLOOR")
            self.contained.append(sl)
            self.pset(sl, "Pset_LappilogTerrace", [
                ("Area", "IfcAreaMeasure", t.area_m2), ("LevelZ", "IfcLengthMeasure", t.level_mm),
                ("GeometryNote", "IfcText", f"Nimellinen piirtopaksuus {TERRACE_RENDER_THICKNESS_MM:g} mm; "
                                            "ei rakenne- tai pintamateriaalitietoa")])
        # kantavat rakenteet
        if model.structure is not None:
            for m in model.structure.members:
                self.build_member(m)
        # kiintokalusteet (sauna: kiuas, lauteet, savupiippu)
        for fx in model.fixtures:
            for part in fx.parts:
                b = part.box
                dx, dy, dz = b.max.x - b.min.x, b.max.y - b.min.y, b.max.z - b.min.z
                if min(dx, dy, dz) <= 0:
                    continue
                pos = self.ax2((b.min.x, b.min.y, b.min.z))
                solid = self.rect_solid(dx, dy, dz, pos, center=(dx / 2, dy / 2))
                el = self.new_element("IfcBuildingElementProxy", f"{fx.fixture_id}:{part.id}", part.id,
                                      self.place(self.storey_place), self.prod_shape([solid]),
                                      ObjectType=f"{fx.kind.value}/{part.kind}", PredefinedType="NOTDEFINED")
                self.contained.append(el)
                self.pset(el, "Pset_LappilogFixture", [
                    ("FixtureId", "IfcLabel", fx.fixture_id), ("Kind", "IfcLabel", fx.kind.value),
                    ("PartKind", "IfcLabel", part.kind), ("ProductRef", "IfcLabel", fx.product_ref),
                    ("RoomId", "IfcLabel", fx.room_id), ("Status", "IfcLabel", fx.status.value),
                    ("GeometryNote", "IfcText", "Laatikkomuoto (luonnos)")])

    def build_member(self, m: Any) -> None:
        sp = (m.start.x, m.start.y, m.start.z)
        ep = (m.end.x, m.end.y, m.end.z)
        pl = self.place(self.storey_place)
        if m.kind == "truss" and m.outline:
            outline = [(p.x, p.y, p.z) for p in m.outline] + [(p.x, p.y, p.z) for p in reversed(m.bottom_chord)]
            solid = self.planar_solid(outline, m.render_width_mm, up=False, center=True)
            if solid is None:
                return
            shape = self.prod_shape([solid])
            el = self.new_element("IfcMember", m.id, f"Ristikko {m.id}", pl, shape, ObjectType="TRUSS",
                                  PredefinedType="USERDEFINED")
        else:
            axis = _sub(ep, sp)
            length = math.sqrt(_dot(axis, axis))
            if length <= 0:
                return
            up = _perp(axis, (m.up.x, m.up.y, m.up.z))
            pos = self.ax2(sp, axis, up)
            solid = self.rect_solid(m.render_height_mm, m.render_width_mm, length, pos)
            shape = self.prod_shape([solid])
            nm = f"{m.kind} {m.id}"
            if m.kind == "column":
                el = self.new_element("IfcColumn", m.id, nm, pl, shape, PredefinedType="COLUMN")
            elif m.kind in ("beam", "ridge_beam", "joist"):
                el = self.new_element("IfcBeam", m.id, nm, pl, shape, ObjectType=m.kind,
                                      PredefinedType="JOIST" if m.kind == "joist" else "BEAM")
            else:
                el = self.new_element("IfcMember", m.id, nm, pl, shape, ObjectType=m.kind,
                                      PredefinedType="RAFTER" if "rafter" in m.kind else "PURLIN")
        self.contained.append(el)
        self.pset(el, "Pset_LappilogStructure", [
            ("MemberId", "IfcLabel", m.id), ("Kind", "IfcLabel", m.kind), ("Source", "IfcLabel", m.source),
            ("SectionId", "IfcLabel", m.section_id), ("Material", "IfcLabel", m.material),
            ("Width", "IfcLengthMeasure", m.width_mm), ("Height", "IfcLengthMeasure", m.height_mm),
            ("Length", "IfcLengthMeasure", m.length_mm), ("Status", "IfcLabel", m.status.value),
            ("Notice", "IfcText", "Luonnosgeometria; ei rakennemitoitus. Piirtomitat: "
                                  f"{m.render_width_mm:g} x {m.render_height_mm:g} mm"),
        ])

    def build_site_buildings(self, site_el: Any, site_pl: Any) -> None:
        res = self.model.site
        if res is None:
            return
        extra = []
        for b in res.buildings:
            if b.is_main or len(b.polygon) < 3:
                continue
            pl = self.place(site_pl)
            bld = self.f.create_entity("IfcBuilding", GlobalId=self.gid(f"sitebuilding:{b.id}"), Name=b.name,
                                       ObjectType=b.kind, ObjectPlacement=pl, CompositionType="ELEMENT")
            h = b.height_mm
            solid_h = h if h else self.spec.target_wall_height_mm
            el = self.new_element("IfcBuildingElementProxy", f"massing:{b.id}", b.name, self.place(pl),
                                  self.prod_shape([self.poly_solid([(p.x, p.y) for p in b.polygon], solid_h, self.ax2())]),
                                  ObjectType="Massamalli", PredefinedType="NOTDEFINED")
            self.pset(el, "Pset_LappilogSiteBuilding", [
                ("SiteBuildingId", "IfcLabel", b.id), ("Kind", "IfcLabel", b.kind),
                ("FootprintArea", "IfcAreaMeasure", b.footprint_area_m2), ("Floors", "IfcInteger", b.floors),
                ("HeightGiven", "IfcBoolean", bool(h)),
                ("Notice", "IfcText", "Massamalli tontin hahmotukseen; korkeus nimellinen, jos HeightGiven = false")])
            self.f.createIfcRelContainedInSpatialStructure(self.gid(f"contain:sb:{b.id}"), None, None, None, [el], bld)
            extra.append(bld)
        if extra:
            self.f.createIfcRelAggregates(self.gid("agg:site-buildings"), None, None, None, site_el, extra)


def spec_h(spec: BuildingSpec) -> float:
    return float(spec.target_wall_height_mm)


def model_ifc(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lib: Library,
              date: str = "", detail: str = "walls") -> bytes:
    """IFC4 (SPF) -tiedosto. detail: "walls" (seinä = yksi kappale) tai "logs" (yksittäiset hirret IfcMember-osina)."""
    if detail not in ("walls", "logs"):
        raise ValueError("detail")
    return _Builder(spec, model, lib, project_name, version, date, detail).build()

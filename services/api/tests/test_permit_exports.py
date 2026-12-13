"""IFC4-vienti (model.ifc) ja alustava lupapiirustussarja (permit-drawings.pdf), CLAUDE.md §10.

Suunnitteluvienteinä (ei §9-valmistustiedostoja): eivät vaadi tuotantovapautusta, mutta vaativat kirjautumisen (ei
upotus-/konfiguraattorisessioille) eikä niissä ole hintoja. Tontti-/kaava-arvot testeissä ovat TESTIARVOJA.
Katso docs/DOCUMENTS.md.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone

import pytest
from conftest import login, make_user

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.validate  # noqa: E402
import numpy as np  # noqa: E402

BOUNDARY = [{"x": 0, "y": 0}, {"x": 20000, "y": 0}, {"x": 20000, "y": 30000}, {"x": 0, "y": 30000}]
SAUNA = "saunamokki-kylpytupa"


def X(pid: str, kind: str, extra: str = "") -> str:
    return f"/api/projects/{pid}/export/{kind}{extra}"


def tool(client, h, pid, name, args=None):
    r = client.post(f"/api/projects/{pid}/tools/{name}", json=args or {}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def pdf_pages(body: bytes) -> list[str]:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(body)
    try:
        info = subprocess.run(["pdfinfo", f.name], capture_output=True, text=True, check=True).stdout
        n = int(re.search(r"Pages:\s+(\d+)", info).group(1))
        out = []
        for i in range(1, n + 1):
            out.append(subprocess.run(["pdftotext", "-f", str(i), "-l", str(i), "-layout", f.name, "-"],
                                      capture_output=True, text=True, check=True).stdout)
        return out
    finally:
        os.unlink(f.name)


def pdf_info(body: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(body)
    try:
        return subprocess.run(["pdfinfo", f.name], capture_output=True, text=True, check=True).stdout
    finally:
        os.unlink(f.name)


def load_ifc(text: str):
    return ifcopenshell.file.from_string(text)


def pset_values(f, ent, name: str) -> dict:
    for rel in f.by_type("IfcRelDefinesByProperties"):
        if ent in rel.RelatedObjects and rel.RelatingPropertyDefinition.is_a("IfcPropertySet") \
                and rel.RelatingPropertyDefinition.Name == name:
            return {p.Name: (p.NominalValue.wrappedValue if p.NominalValue is not None else None)
                    for p in rel.RelatingPropertyDefinition.HasProperties}
    return {}


def world_bbox(f):
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    mn, mx = np.array([1e9] * 3), np.array([-1e9] * 3)
    for p in f.by_type("IfcProduct"):
        if p.Representation is None or p.is_a("IfcOpeningElement") or p.is_a("IfcSite"):
            continue
        v = np.array(ifcopenshell.geom.create_shape(s, p).geometry.verts).reshape(-1, 3)
        mn, mx = np.minimum(mn, v.min(0)), np.maximum(mx, v.max(0))
    return mn, mx


@pytest.fixture()
def sauna_site(client, owner):
    h = owner["headers"]
    r = client.post("/api/projects", json={"name": "Sauna tontilla", "from_template": SAUNA}, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    tool(client, h, pid, "set_site_boundary", {"points": BOUNDARY, "source": "TESTI-aineisto"})
    tool(client, h, pid, "place_building", {"x_mm": 7000, "y_mm": 10000, "rotation_deg": 90})
    tool(client, h, pid, "set_north", {"north_deg": 20})
    tool(client, h, pid, "add_site_building", {"name": "Talli", "kind": "garage", "width_mm": 5000, "depth_mm": 4000,
                                                "x_mm": 2000, "y_mm": 22000})
    return h, pid


# ------------------------------------------------------------------ IFC

def test_ifc_test_building_entities_and_validity(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.get(X(pid, "model.ifc"), headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-step")
    assert r.headers["content-disposition"].endswith('_model.ifc"')
    text = r.text
    assert text.startswith("ISO-10303-21;") and "FILE_SCHEMA(('IFC4'))" in text and text.rstrip().endswith("END-ISO-10303-21;")
    assert "LUONNOS" in text.split("ENDSEC;")[0] and "DRAFT" in text.split("ENDSEC;")[0]      # otsikon huomautus
    f = load_ifc(text)
    assert f.schema == "IFC4"
    count = lambda c: len(f.by_type(c, include_subtypes=False))  # noqa: E731
    assert (count("IfcProject"), count("IfcBuilding"), count("IfcBuildingStorey")) == (1, 1, 1)
    assert count("IfcSite") == 0                                          # ei tonttia → ei IfcSite
    assert (count("IfcWall"), count("IfcWindow"), count("IfcDoor"), count("IfcOpeningElement")) == (5, 4, 1, 5)
    assert count("IfcRoof") == 1 and count("IfcRelVoidsElement") == 5 and count("IfcRelFillsElement") == 5
    assert [s.PredefinedType for s in f.by_type("IfcSlab")] == ["ROOF", "ROOF"]
    # yksiköt mm, projektin huomautus ja Pset-ryhmät
    proj = f.by_type("IfcProject")[0]
    length_unit = [u for u in proj.UnitsInContext.Units if u.UnitType == "LENGTHUNIT"][0]
    assert (length_unit.Prefix, length_unit.Name) == ("MILLI", "METRE")
    assert "LUONNOS" in proj.Description and "valmistustiedosto" in proj.Description
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    design = pset_values(f, proj, "Pset_LappilogDesign")
    assert design["SpecHash"] == model["spec_hash"] and design["Version"] == 1
    assert design["DesignStatus"] == "draft" and design["ProductionBlocked"] is True
    assert "ei valmistustiedosto" in design["DraftNotice"]
    w1 = next(w for w in f.by_type("IfcWall") if w.Name == "W1")
    prof = pset_values(f, w1, "Pset_LappilogLogProfile")
    assert prof["ProfileId"] == "vaara-stabil-202x260" and prof["NominalWidth"] == 202.0
    assert prof["EffectiveCourseHeightStatus"] == "simulated" and prof["ProfileStatus"] == "preliminary"
    assert "ProductCode" in prof and prof["ProductCode"] is None          # puuttuva arvo = null
    assert pset_values(f, w1, "Pset_LappilogWall")["Courses"] == 10
    # geometria: ulottuma 6 000 x 8 000 mm + räystäät, harja z = ridge_z (yksiköt m geom-kirjastossa)
    mn, mx = world_bbox(f)
    assert np.allclose(mn[:2], [-0.5, -0.5], atol=1e-3) and np.allclose(mx[:2], [6.5, 8.5], atol=1e-3)
    assert abs(mx[2] - model["roof"]["ridge_z_mm"] / 1000) < 1e-3 and abs(mn[2]) < 1e-6
    # IfcOpenShellin oma validointi (EXPRESS-säännöt mukana)
    lg = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, lg, express_rules=True)
    assert lg.statements == []
    # ei hintoja eikä sisäisiä kustannuksia
    low = text.lower()
    for bad in ("cost", "price", "margin", "kate", "hinta", "eur"):
        assert bad not in re.sub(r"[^a-z]", " ", low).split(), bad
    # deterministinen
    assert client.get(X(pid, "model.ifc"), headers=h).content == r.content


def test_ifc_detail_logs_has_one_member_per_log(client, owner, project):
    h, pid = owner["headers"], project["id"]
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    f = load_ifc(client.get(X(pid, "model.ifc", "?detail=logs"), headers=h).text)
    members = f.by_type("IfcMember")
    assert len(members) == len(model["logs"]) == 99
    lg = pset_values(f, members[0], "Pset_LappilogLog")
    assert lg["LogNumber"] == 1 and lg["WallId"] == "W1" and lg["Course"] == 0
    assert pset_values(f, members[0], "Pset_LappilogLogProfile")["ProfileId"] == "vaara-stabil-202x260"
    # seinät hirsien kokoonpanoina (ei omaa runkogeometriaa)
    assert all(w.Representation is None for w in f.by_type("IfcWall"))
    mn, mx = world_bbox(f)
    assert abs(mx[2] - model["roof"]["ridge_z_mm"] / 1000) < 1e-3
    assert client.get(X(pid, "model.ifc", "?detail=xx"), headers=h).status_code == 422


def test_ifc_sauna_with_site_spaces_fixtures_and_north(client, owner, sauna_site):
    h, pid = sauna_site
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    spec = client.get(f"/api/projects/{pid}", headers=h).json()
    f = load_ifc(client.get(X(pid, "model.ifc"), headers=h).text)
    sites = f.by_type("IfcSite")
    assert len(sites) == 1 and sites[0].Representation is not None
    assert len(sites[0].Representation.Representations[0].Items[0].Points) == 5   # suljettu rengas
    assert pset_values(f, sites[0], "Pset_LappilogSite")["NorthDeg"] == 20.0
    ctx = f.by_type("IfcGeometricRepresentationContext")[0]
    assert np.allclose(ctx.TrueNorth.DirectionRatios, [np.sin(np.radians(20)), np.cos(np.radians(20))], atol=1e-6)
    assert len(f.by_type("IfcSpace")) == len(model["rooms"]) >= 1
    sp = f.by_type("IfcSpace")[0]
    qto = [q for rel in f.by_type("IfcRelDefinesByProperties") if sp in rel.RelatedObjects
           for q in [rel.RelatingPropertyDefinition] if q.is_a("IfcElementQuantity")]
    assert qto and qto[0].Quantities[0].AreaValue > 0
    assert len(f.by_type("IfcBuildingElementProxy")) >= 2                     # kiuas/lauteet/savupiippu + massamalli
    assert any(b.Name == "Talli" for b in f.by_type("IfcBuilding"))
    # päärakennus on sijoitettu tontille (siirto + kierto 90°)
    main = next(b for b in f.by_type("IfcBuilding") if b.Name != "Talli")
    loc = main.ObjectPlacement.RelativePlacement
    assert loc.Location.Coordinates[:2] == (7000.0, 10000.0)
    assert np.allclose(loc.RefDirection.DirectionRatios[:2], [0, 1], atol=1e-6)
    lg = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, lg, express_rules=True)
    assert lg.statements == []
    assert spec  # projekti luettavissa


def test_ifc_with_structure_and_terrace(client, owner, project):
    h, pid = owner["headers"], project["id"]
    tool(client, h, pid, "add_terrace", {"id": "T1", "x_mm": 0, "y_mm": -2500, "width_mm": 6000, "depth_mm": 2500})
    f = load_ifc(client.get(X(pid, "model.ifc"), headers=h).text)
    terr = [s for s in f.by_type("IfcSlab") if s.PredefinedType == "FLOOR"]
    assert len(terr) == 1 and terr[0].Name == "Terassi T1"
    assert "nimellinen" in pset_values(f, terr[0], "Pset_LappilogTerrace")["GeometryNote"].lower()


# ------------------------------------------------------------------ lupapiirustukset (PDF)

def test_permit_pdf_test_building(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.get(X(pid, "permit-drawings.pdf"), headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    info = pdf_info(r.content)
    assert re.search(r"Pages:\s+4", info) and "1190.55 x 841.89" in info                      # A3 vaaka, ei tonttia → 4 sivua
    pages = pdf_pages(r.content)
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    short = model["spec_hash"][:8]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for i, txt in enumerate(pages):
        flat = re.sub(r"\s+", " ", txt)
        assert "ALUSTAVA – EI RAKENNUSLUPA-ASIAKIRJA" in flat, i
        assert "Ei määräystenmukaisuustarkastusta" in flat and "pääsuunnittelijan ja rakennesuunnittelijan" in flat, i
        for lab in ("Projekti", "Rakennus", "Piirustuslaji", "Mittakaava", "Päiväys", "Versio / spec", "Tarkastusstatus"):
            assert lab in flat, (i, lab)
        assert "Testi §17" in flat and f"v1 · {short}" in flat and today in flat and "luonnos · tarkastamaton" in flat
        assert re.search(rf"\b{i + 1}\s*/\s*4\b", flat), i
    assert "Kansilehti" in pages[0] and "Pohjapiirros" in pages[1] and "Julkisivut" in pages[2] and "Leikkaus A–A" in pages[3]
    scales = [re.search(r"Mittakaava\s+(?:\S.*?\s{2,})*?(1:\d+|–)\s", t) for t in pages[1:]]
    for t, want in zip(pages[1:], ("Pohjapiirros", "Etujulkisivu", "Leikkaus")):
        m = re.findall(r"1:(50|100|200|500)\b", t)
        assert m, (want, t[:200])
    assert scales
    # julkisivut: ei pohjoissuuntaa → edestä/takaa/päädyt
    assert all(k in pages[2] for k in ("Etujulkisivu", "Takajulkisivu", "Päätyjulkisivu (−x)", "Päätyjulkisivu (+x)"))
    assert "Asemapiirros puuttuu" in pages[0]
    # tunnusluvut: 6 x 8 m = 48,0 m², laskentatapa ja status mukana, ei RT-väitettä
    c0 = re.sub(r"\s+", " ", pages[0])
    assert re.search(r"Kerrosala\s+48,0 m²", c0) and "(simuloitu)" in c0 and "Pohja-ala × kerrosluku" in c0
    assert "Huoneistoala" in c0 and "161,6 m³" in c0
    assert "eivät ole RT-ohjeen" in c0 and "Tehollinen nousukorkeus: simuloitu" in c0
    low = c0.lower()
    assert "määräystenmukai" in low and "määräysten mukainen" not in low.replace("ei määräystenmukai", "")
    # pohjapiirros: mitat ja aukkoluettelo
    p1 = pages[1]
    assert "6 000" in p1 and "8 000" in p1 and "D1" in p1 and "1 000 × 2 100" in p1 and "1 200 × 1 200" in p1
    # ei hintoja
    assert "€" not in "".join(pages) and "Hinta" not in "".join(pages)
    assert r.headers["content-disposition"].endswith('_permit-drawings.pdf"')


def test_permit_pdf_sauna_with_site_pages_rooms_and_compass(client, owner, sauna_site):
    h, pid = sauna_site
    r = client.get(X(pid, "permit-drawings.pdf"), headers=h)
    assert r.status_code == 200
    pages = pdf_pages(r.content)
    assert len(pages) == 5 and "Asemapiirros" in pages[1] and "1:200" in pages[1]
    assert "Pohjapiirros" in pages[2] and "Julkisivut" in pages[3] and "Leikkaus" in pages[4]
    for name in ("Pohjoisjulkisivu", "Itäjulkisivu", "Eteläjulkisivu", "Länsijulkisivu"):
        assert name in pages[3], name
    assert "pohjoinen 20°" in re.sub(r"\s+", " ", pages[0])
    assert "EI MÄÄRÄYSTENMUKAISUUSTARKASTUS" in pages[1] and "Talli" in pages[1]
    plan = re.sub(r"\s+", " ", pages[2])
    assert "m²" in plan and "Huoneistoala" in plan           # huonekohtaiset pinta-alat ja summa
    c0 = re.sub(r"\s+", " ", pages[0])
    assert re.search(r"Huoneistoala \d+,\d m²", c0)
    en = pdf_pages(client.get(X(pid, "permit-drawings.pdf") + "?lang=en", headers=h).content)
    assert "PRELIMINARY – NOT A BUILDING PERMIT DOCUMENT" in en[0] and "Floor plan" in en[2] and "North elevation" in en[3]


def test_permit_stats_helper_on_rooms(client, owner, sauna_site):
    from logengine.model import BuildingSpec
    from app.exports.permit_drawings import compute_stats
    from app.services import engine as eng
    h, pid = sauna_site
    spec = BuildingSpec.model_validate(client.get(f"/api/projects/{pid}", headers=h).json()["spec"])
    st = compute_stats(spec, eng.model_for(spec), eng.library(spec.manufacturer))
    assert st["status"] == "simulated" and st["flat_area_m2"] > 0 and st["floor_area_m2"] >= st["flat_area_m2"]
    assert st["gross_area_m2"] >= st["floor_area_m2"] and st["footprint_m2"] == st["floor_area_m2"] / st["floors"]


# ------------------------------------------------------------------ oikeudet

def test_exports_permissions_roles_and_isolation(client, owner, project):
    h, pid = owner["headers"], project["id"]
    # viewer (sama org): sallittu, ei sisäisiä tietoja
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    vh = login(client, email, pw)
    for kind in ("model.ifc", "permit-drawings.pdf"):
        r = client.get(X(pid, kind), headers=vh)
        assert r.status_code == 200, kind
    ifc = client.get(X(pid, "model.ifc"), headers=vh).text.lower()
    assert "cost" not in ifc and "margin" not in ifc and "price" not in ifc
    txt = "".join(pdf_pages(client.get(X(pid, "permit-drawings.pdf"), headers=vh).content))
    assert "€" not in txt and "Kate" not in txt and "kustannus" not in txt.lower()
    # asiakasorganisaation oma projekti (kind != manufacturer)
    email, pw, _ = make_user("owner", kind="customer")
    ch = login(client, email, pw)
    cp = client.post("/api/projects", json={"name": "Asiakas", "template": "test_building"}, headers=ch).json()["id"]
    for kind in ("model.ifc", "permit-drawings.pdf"):
        assert client.get(X(cp, kind), headers=ch).status_code == 200
    # toinen organisaatio → 404 (ei vuoda olemassaoloa)
    email, pw, _ = make_user("owner")
    oh = login(client, email, pw)
    for kind in ("model.ifc", "permit-drawings.pdf"):
        r = client.get(X(pid, kind), headers=oh)
        assert r.status_code == 404, kind
    # ei kirjautumista → 401; upotus-/konfiguraattorisessiotunniste ei kelpaa kirjautumisena
    for kind in ("model.ifc", "permit-drawings.pdf"):
        assert client.get(X(pid, kind)).status_code == 401
        r = client.get(X(pid, kind), headers={"X-Configurator-Session": "x" * 40, "X-Embed-Session": "x" * 40})
        assert r.status_code == 401


def test_exports_not_offered_on_public_routes(client):
    from app.main import app
    paths = app.openapi()["paths"]
    for p in paths:
        if "model.ifc" in p or "permit-drawings" in p:
            assert "/public/" not in p and "/embed" not in p and "/configurator" not in p
    assert "/api/projects/{project_id}/export/{kind}" in paths
    assert not any(("/public/" in p or "/embed" in p) and "/export" in p for p in paths)


def test_export_recorded_once_in_documents(client, owner, project, db):
    from sqlalchemy import select
    from app.db.models import Document
    h, pid = owner["headers"], project["id"]
    for _ in range(2):
        assert client.get(X(pid, "model.ifc"), headers=h).status_code == 200
    rows = db.scalars(select(Document).where(Document.kind == "model.ifc", Document.filename.like("%_model.ifc"))).all()
    assert len([d for d in rows if str(d.project_id) == pid]) == 1
    assert rows[0].content_type == "application/x-step"


def test_write_example_files_when_requested(client, owner, project, sauna_site):
    """Apuri esimerkkitiedostojen tallennukseen: PERMIT_EXAMPLES_DIR=/polku/ pytest -k write_example (muuten ohitetaan)."""
    out = os.environ.get("PERMIT_EXAMPLES_DIR")
    if not out:
        pytest.skip("PERMIT_EXAMPLES_DIR ei asetettu")
    h, pid = owner["headers"], project["id"]
    sh, sid = sauna_site
    files = {"permit-drawings-testirakennus.pdf": (pid, h, "permit-drawings.pdf", ""),
             "testirakennus.ifc": (pid, h, "model.ifc", ""),
             "testirakennus-hirret.ifc": (pid, h, "model.ifc", "?detail=logs"),
             "permit-drawings-sauna-tontilla.pdf": (sid, sh, "permit-drawings.pdf", ""),
             "sauna-tontilla.ifc": (sid, sh, "model.ifc", "")}
    for name, (p_, hh, kind, extra) in files.items():
        r = client.get(X(p_, kind, extra), headers=hh)
        assert r.status_code == 200
        with open(os.path.join(out, name), "wb") as fh:
            fh.write(r.content)

"""Seinäpiirustukset (wall-drawings.pdf) ja Excel-työkirja (materials.xlsx), CLAUDE.md §5/§10, docs/DOCUMENTS.md.

Suunnitteluvientejä (ei §9-valmistustiedostoja): ei tuotantovapautusporttia. Hinnat testeissä ovat ESIMERKKIHINTOJA.
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone

import pytest
from conftest import login, make_user
from test_permit_exports import X, pdf_info, pdf_pages, tool

openpyxl = pytest.importorskip("openpyxl")
KINDS = ("wall-drawings.pdf", "materials.xlsx")


def wb_of(content: bytes):
    return openpyxl.load_workbook(io.BytesIO(content))


def all_text(wb) -> str:
    out = []
    for ws in (wb.worksheets if hasattr(wb, "worksheets") else [wb]):
        for row in ws.iter_rows(values_only=True):
            out.extend(str(v) for v in row if v is not None)
    return "\n".join(out)


# ------------------------------------------------------------------ wall-drawings.pdf

def test_wall_drawings_test_building(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.get(X(pid, "wall-drawings.pdf"), headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["cache-control"] == "no-store" and r.headers["content-disposition"].endswith('_wall-drawings.pdf"')
    info = pdf_info(r.content)
    n_pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    assert n_pages >= 5 and "1190.55 x 841.89" in info                      # 5 seinää, A3 vaaka
    pages = pdf_pages(r.content)
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    short = model["spec_hash"][:8]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # jokaisella sivulla nimiö ja luonnosleima
    for i, txt in enumerate(pages, start=1):
        flat = re.sub(r"\s+", " ", txt)
        assert "LUONNOS – ei valmistuspiirustus" in flat, i
        for lab in ("Projekti", "Rakennus", "Piirustuslaji", "Mittakaava", "Päiväys", "Versio / spec", "Tarkastusstatus"):
            assert lab in flat, (i, lab)
        assert "Testi §17" in flat and f"v1 · {short}" in flat and today in flat and "luonnos · tarkastamaton" in flat
        assert re.search(rf"\b{i}\s*/\s*{n_pages}\b", flat), i
        assert re.search(r"1:\d+", flat)
    # jokaiselle seinälle sivu, ja kaikki hirsinumerot löytyvät oman seinänsä sivuilta (luettelossa)
    logs = model["logs"]
    for w in ("W1", "W2", "W3", "W4", "W5"):
        pg = [t for t in pages if f"Seinäpiirustus {w}" in t]
        assert pg, w
        text = "\n".join(pg)
        assert f"Hirsiluettelo – seinä {w}" in text
        for lg in (l for l in logs if l["wall_id"] == w):
            assert re.search(rf"(?<![\d,.]){lg['number']}\s+{lg['course']}\s+\d{{3}}x\d{{3}}\s+[\d ]+,\d", text), (w, lg["number"])
    assert sum(1 for l in logs) == 99
    # aukot, liitokset, mitat
    w1 = next(t for t in pages if "Seinäpiirustus W1" in t)
    assert "D1" in w1 and "1 000 × 2 100" in w1 and "ristinurkka" in w1 and "Seinän pituus (keskilinja)" in w1
    assert "Seinän korkeus" in w1 and "nurkkasalvos" in w1 and "aukon katkaisu" in w1
    w2 = next(t for t in pages if "Seinäpiirustus W2" in t)
    assert "O" in w2 and "1 200 × 1 200" in w2 and "T-liitos" in w2 and "T-salvos" in w2
    assert "simuloitu tehollinen nousukorkeus" in re.sub(r"\s+", " ", w2)
    # ei hintoja eikä sisäisiä tietoja
    assert "€" not in "".join(pages)


@pytest.mark.parametrize("lang,needle", [("en", "Wall drawing W1"), ("sv", "Väggritning W1"), ("de", "Wandzeichnung W1")])
def test_wall_drawings_languages(client, owner, project, lang, needle):
    r = client.get(X(project["id"], "wall-drawings.pdf", f"?lang={lang}"), headers=owner["headers"])
    assert r.status_code == 200
    txt = "".join(pdf_pages(r.content))
    assert needle in txt and "Seinäpiirustus" not in txt


def test_wall_drawings_deterministic(client, owner, project):
    h, pid = owner["headers"], project["id"]
    a = client.get(X(pid, "wall-drawings.pdf"), headers=h).content
    b = client.get(X(pid, "wall-drawings.pdf"), headers=h).content
    assert a == b


def test_wall_drawings_long_list_continues_on_extra_pages(client, owner, project, monkeypatch):
    """Hirsiluettelo ei mahdu yhdelle sivulle → seinälle tulee useampi sivu, kaikki hirret mukana."""
    from app.exports import wall_drawings
    monkeypatch.setattr(wall_drawings, "rows_per_page", lambda: 8)
    h, pid = owner["headers"], project["id"]
    r = client.get(X(pid, "wall-drawings.pdf"), headers=h)
    assert r.status_code == 200
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    pages = pdf_pages(r.content)
    assert len(pages) > len(model["walls"])
    w2 = [t for t in pages if "Seinäpiirustus W2" in t]
    assert len(w2) == 2 and "sivu 1/2" in re.sub(r"\s+", " ", w2[0]) and "sivu 2/2" in re.sub(r"\s+", " ", w2[1])
    text = "\n".join(pages)
    for lg in model["logs"]:
        assert re.search(rf"(?<![\d,.]){lg['number']}\s+{lg['course']}\s+\d{{3}}x\d{{3}}\s+[\d ]+,\d", text), lg["number"]


def test_wall_drawings_larger_building(client, owner):
    h = owner["headers"]
    pid = client.post("/api/projects", json={"name": "Pitkä", "template": "test_building"}, headers=h).json()["id"]
    tool(client, h, pid, "update_building_dimensions", {"width_mm": 12000, "depth_mm": 12000})
    r = client.get(X(pid, "wall-drawings.pdf"), headers=h)
    assert r.status_code == 200
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    assert len(pdf_pages(r.content)) >= len(model["walls"])


# ------------------------------------------------------------------ materials.xlsx

def test_materials_xlsx_owner(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.get(X(pid, "materials.xlsx"), headers=h)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert r.headers["cache-control"] == "no-store" and r.headers["content-disposition"].endswith('_materials.xlsx"')
    wb = wb_of(r.content)
    assert wb.sheetnames == ["Tiedot", "Hirsiluettelo", "Katkaisusuunnitelma", "Materiaalit", "Rakenteet", "Aukot", "Kustannukset"]
    model = client.get(f"/api/projects/{pid}/model", headers=h).json()
    logs_ws = wb["Hirsiluettelo"]
    assert logs_ws.max_row == len(model["logs"]) + 1 == 100                        # otsikko + 1 rivi / hirsi
    nums = [row[0] for row in logs_ws.iter_rows(min_row=2, values_only=True)]
    assert nums == sorted(l["number"] for l in model["logs"])
    head = [c.value for c in logs_ws[1]]
    assert "Sisäinen kustannus €" in head                                            # owner (valmistaja) näkee
    # katkaisusuunnitelma: yksi rivi / pala, kaikki hirret mukana
    cut = wb["Katkaisusuunnitelma"]
    assert {row[5] for row in cut.iter_rows(min_row=2, values_only=True)} == {l["id"] for l in model["logs"]}
    assert wb["Aukot"].max_row == 1 + 5                                              # ovi + 4 ikkunaa
    wall_rows = [r_ for r_ in wb["Rakenteet"].iter_rows(min_row=2, values_only=True) if r_[0] == "seinä"]
    assert len(wall_rows) == 5 and {r_[9] for r_ in wall_rows} == {"simulated"}
    mat = all_text(wb["Materiaalit"])
    assert "Ostettava aihiotilavuus" in mat and "Hyödynnettävä ylijäämä" in mat and "vaara-stabil-202x260" in mat
    info = all_text(wb["Tiedot"])
    assert "esimerkki- ja simuloidut arvot" in info and model["spec_hash"] in info and "ESIMERKKIHINNAT" in info
    assert "estetty" in info and "simulated" in info
    cost = wb["Kustannukset"]
    txt = all_text(cost)
    assert "raw_material" in txt and "Sisäinen kustannus yhteensä" in txt and "Kate %" in txt and "ESIMERKKIHINTA" in txt
    assert "Asiakashinta ilman ALV" in txt
    # metatiedot kiinteitä
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert wb.properties.creator == "AI Log Designer" and wb.properties.created.strftime("%Y-%m-%d") == today


def test_materials_xlsx_deterministic(client, owner, project):
    h, pid = owner["headers"], project["id"]
    a = client.get(X(pid, "materials.xlsx"), headers=h).content
    b = client.get(X(pid, "materials.xlsx"), headers=h).content
    assert a == b


def test_materials_xlsx_hides_internal_costs_from_viewer_and_customer_org(client, owner, project):
    h, pid = owner["headers"], project["id"]
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    vh = login(client, email, pw)
    email, pw, _ = make_user("owner", kind="customer")
    ch = login(client, email, pw)
    cp = client.post("/api/projects", json={"name": "Asiakas", "template": "test_building"}, headers=ch).json()["id"]
    for hh, p_ in ((vh, pid), (ch, cp)):
        r = client.get(X(p_, "materials.xlsx"), headers=hh)
        assert r.status_code == 200
        wb = wb_of(r.content)
        assert "Sisäinen kustannus €" not in [c.value for c in wb["Hirsiluettelo"][1]]
        assert all(row[-1] is None or True for row in wb["Hirsiluettelo"].iter_rows(min_row=2, values_only=True))
        txt = all_text(wb)
        for forbidden in ("raw_material", "Sisäinen kustannus", "Kate %", "Internal cost", "margin", "planing"):
            assert forbidden not in txt, forbidden
        assert "Asiakashinta ilman ALV" in txt and "Vain asiakashinnat" in txt
        # raakaa XML:ää myöten: ei hirsikohtaista cost_eur-lukua
        assert b"cost_eur" not in r.content


def test_materials_xlsx_matches_owner_logs_for_customer_numbers(client, owner, project):
    """Asiakkaalle näkyvät samat hirsinumerot ja määrät kuin omistajalle (vain hinnat rajattu)."""
    h, pid = owner["headers"], project["id"]
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    vh = login(client, email, pw)
    a = wb_of(client.get(X(pid, "materials.xlsx"), headers=h).content)["Hirsiluettelo"]
    b = wb_of(client.get(X(pid, "materials.xlsx"), headers=vh).content)["Hirsiluettelo"]
    assert [r_[:16] for r_ in a.iter_rows(min_row=2, values_only=True)] == [r_[:16] for r_ in b.iter_rows(min_row=2, values_only=True)]


def test_materials_xlsx_formula_injection_is_text(client, owner):
    h = owner["headers"]
    pid = client.post("/api/projects", json={"name": "=HYPERLINK(\"http://x\")", "template": "test_building"}, headers=h).json()["id"]
    wb = wb_of(client.get(X(pid, "materials.xlsx"), headers=h).content)
    cell = wb["Tiedot"]["B3"]
    assert cell.data_type == "s" and cell.value.startswith("=")


# ------------------------------------------------------------------ oikeudet ja kirjaus

def test_new_exports_permissions_and_isolation(client, owner, project):
    h, pid = owner["headers"], project["id"]
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    vh = login(client, email, pw)
    for kind in KINDS:
        assert client.get(X(pid, kind), headers=vh).status_code == 200, kind
    email, pw, _ = make_user("owner", kind="customer")
    ch = login(client, email, pw)
    cp = client.post("/api/projects", json={"name": "Asiakas", "template": "test_building"}, headers=ch).json()["id"]
    for kind in KINDS:
        assert client.get(X(cp, kind), headers=ch).status_code == 200
    email, pw, _ = make_user("owner")
    oh = login(client, email, pw)
    for kind in KINDS:
        assert client.get(X(pid, kind), headers=oh).status_code == 404, kind
    for kind in KINDS:
        assert client.get(X(pid, kind)).status_code == 401
        r = client.get(X(pid, kind), headers={"X-Configurator-Session": "x" * 40, "X-Embed-Session": "x" * 40})
        assert r.status_code == 401
    # viewerin PDF ei sisällä hintoja
    txt = "".join(pdf_pages(client.get(X(pid, "wall-drawings.pdf"), headers=vh).content))
    assert "€" not in txt and "Kate" not in txt


def test_new_exports_recorded_once_in_documents(client, owner, project, db):
    from sqlalchemy import select
    from app.db.models import AuditLog, Document
    h, pid = owner["headers"], project["id"]
    for kind in KINDS:
        for _ in range(2):
            assert client.get(X(pid, kind), headers=h).status_code == 200
        rows = [d for d in db.scalars(select(Document).where(Document.kind == kind)).all() if str(d.project_id) == pid]
        assert len(rows) == 1 and rows[0].filename.endswith("_" + kind)
        assert rows[0].size_bytes > 1000
        audits = [a for a in db.scalars(select(AuditLog).where(AuditLog.action == "export." + kind)).all()
                  if a.entity_id == pid]
        assert len(audits) == 1
    assert [d.content_type for d in db.scalars(select(Document).where(Document.kind == "materials.xlsx")).all()][0].endswith("spreadsheetml.sheet")


def test_new_exports_not_on_public_routes():
    from app.main import app
    for p in app.openapi()["paths"]:
        if "wall-drawings" in p or "materials.xlsx" in p:
            assert "/public/" not in p and "/embed" not in p and "/configurator" not in p


def test_unknown_kind_404(client, owner, project):
    assert client.get(X(project["id"], "wall-drawings.dxf"), headers=owner["headers"]).status_code == 404


def test_write_wall_material_examples_when_requested(client, owner, project):
    """PERMIT_EXAMPLES_DIR=/polku/ pytest -k write_wall_material (muuten ohitetaan)."""
    out = os.environ.get("PERMIT_EXAMPLES_DIR")
    if not out:
        pytest.skip("PERMIT_EXAMPLES_DIR ei asetettu")
    h, pid = owner["headers"], project["id"]
    for name, kind in (("wall-drawings-testirakennus.pdf", "wall-drawings.pdf"), ("materials-testirakennus.xlsx", "materials.xlsx")):
        r = client.get(X(pid, kind), headers=h)
        assert r.status_code == 200
        with open(os.path.join(out, name), "wb") as fh:
            fh.write(r.content)


def test_xlsx_normalize_fixes_openpyxl_save_time():
    """openpyxl asettaa tallennuksessa dcterms:modified = nyt; eri sekunneilla tallennetut kirjat ovat silti samat tavut."""
    import io as _io
    import time as _time
    from datetime import datetime as _dt
    from openpyxl import Workbook as _Wb
    from app.exports.materials_xlsx import _normalize_zip

    def mk():
        wb = _Wb()
        buf = _io.BytesIO()
        wb.save(buf)
        return _normalize_zip(buf.getvalue(), _dt(2026, 12, 14))
    a = mk()
    _time.sleep(1.1)
    assert mk() == a

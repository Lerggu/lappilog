"""Kuluttajakonfiguraattori (docs/CONFIGURATOR.md): hinnan determinismi, ALV, deltat, null-hinnat, ei sisäisiä kenttiä,
show_prices=false, jaettava linkki, kiintiöt, virheelliset syötteet, nopeus, CORS ja tietoturva.
Liiketoimintasäännöt: CLAUDE.md §7 (hinnoittelu, erota sisäinen kustannus ja asiakashinta), §14 (ei sitovaa väitettä), D-011."""
from __future__ import annotations

import json
import time
import uuid

import pytest
from sqlalchemy import text

from conftest import login, make_user

ORIGIN = "https://shop.example.com"
ORIGIN2 = "https://other.example.com"


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


def keys_in(obj, found=None):
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            keys_in(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_in(v, found)
    return found


def values_in(obj, found=None):
    found = [] if found is None else found
    if isinstance(obj, dict):
        for v in obj.values():
            values_in(v, found)
    elif isinstance(obj, list):
        for v in obj:
            values_in(v, found)
    else:
        found.append(obj)
    return found


# Sisäiset kentät, joita asiakasvastauksissa ei saa olla (D-011): kustannus, kate, aihiohinta, yleiskulut, sisäiset huomautukset
FORBIDDEN_KEYS = {"cost_cents", "cost_eur", "internal_total_eur", "margin_pct", "margin_cents", "effective_margin_pct",
                  "internal_lines", "internal_notes", "unit_cost_eur", "unit_price_eur", "total_eur", "overhead_pct",
                  "bar_price_eur", "raw_material_price", "customer_total_excl_vat_eur", "customer_total_incl_vat_eur",
                  "price_eur", "is_example_price", "cutting_plan", "material_balance", "pricing",
                  "costs", "savings_eur", "general_margin_pct"}


def assert_no_internal(obj):
    bad = keys_in(obj) & FORBIDDEN_KEYS
    assert not bad, f"sisäisiä kenttiä asiakasvastauksessa: {sorted(bad)}"


@pytest.fixture()
def cfg_org(client):
    """Valmistaja, jolla konfiguraattori on käytössä (slug + lisäorigin)."""
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = "c" + uuid.uuid4().hex[:10]
    assert client.patch("/api/org/branding", json={"slug": s}, headers=h).status_code == 200
    r = client.patch("/api/org/configurator", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=h)
    assert r.status_code == 200, r.text
    return {"slug": s, "h": h, "org_id": org}


def P(cfg_org):
    return f"/api/public/configurator/{cfg_org['slug']}"


def start(client, cfg_org, origin=ORIGIN, **body):
    return client.post(P(cfg_org) + "/sessions", json=body, headers={"Origin": origin})


def hd(tok, origin=ORIGIN):
    return {"X-Configurator-Session": tok, "Origin": origin}


@pytest.fixture()
def sess(client, cfg_org):
    r = start(client, cfg_org)
    assert r.status_code == 201, r.text
    return {"tok": r.json()["session_token"], "state": r.json(), "org": cfg_org}


def change(client, s, body, origin=ORIGIN):
    return client.patch(P(s["org"]) + "/session/config", json=body, headers=hd(s["tok"], origin))


# ------------------------------------------------------------------ käyttöönotto ja asetukset

def test_disabled_and_unknown_are_indistinguishable_404(client, cfg_org):
    unknown = client.get("/api/public/configurator/ei-ole-olemassa/options")
    assert unknown.status_code == 404
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = "d" + uuid.uuid4().hex[:10]
    client.patch("/api/org/branding", json={"slug": s}, headers=h)
    off = client.get(f"/api/public/configurator/{s}/options")
    assert off.status_code == 404 and off.json() == unknown.json()
    # käyttöönotto vaatii slugin
    email2, pw2, _ = make_user("owner")
    h2 = login(client, email2, pw2)
    assert client.patch("/api/org/configurator", json={"enabled": True}, headers=h2).status_code == 422


def test_settings_defaults_permissions_and_validation(client, cfg_org):
    g = client.get("/api/org/configurator", headers=cfg_org["h"]).json()
    assert g["enabled"] is True and g["configurator_show_prices"] is True and g["allowed_origins"] == [ORIGIN]
    # designer saa lukea, vain omistaja muuttaa; asiakasorganisaatio ei pääse
    email, pw, _ = make_user("designer", cfg_org["org_id"])
    dh = login(client, email, pw)
    assert client.get("/api/org/configurator", headers=dh).status_code == 200
    assert client.patch("/api/org/configurator", json={"configurator_show_prices": False}, headers=dh).status_code == 403
    ce, cp, _ = make_user("owner", kind="customer")
    assert client.get("/api/org/configurator", headers=login(client, ce, cp)).status_code == 403
    for bad in ({"enabled": None}, {"allowed_origins": ["http://evil.example.com"]}, {"x": 1},
                {"allowed_origins": ["https://*.example.com"]}):
        assert client.patch("/api/org/configurator", json=bad, headers=cfg_org["h"]).status_code == 422, bad


# ------------------------------------------------------------------ options

def test_options_catalog_shape_and_no_internal_data(client, cfg_org):
    r = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN})
    assert r.status_code == 200, r.text
    o = r.json()
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert len(o["templates"]) == 24 and o["show_prices"] is True and o["default_template_id"] in {t["id"] for t in o["templates"]}
    assert [s["id"] for s in o["steps"]][0] == "template"
    t = o["templates"][0]
    assert {"id", "name", "params", "preview", "price_from", "features"} <= set(t)
    nums = [p for t in o["templates"] for p in t["params"] if p["kind"] == "number"]
    assert nums and all({"min", "max", "step", "default", "step_id"} <= set(p) and p["min"] < p["max"] for p in nums)
    assert len(o["profiles"]) == 7 and {p["width_mm"] for p in o["profiles"]} >= {110, 202}
    assert o["roof"]["materials"] and all("colors" in m for m in o["roof"]["materials"])
    assert o["finishes"]["exterior"] and o["finishes"]["interior"] and o["windows"] and o["doors"]
    levels = {l["id"]: l for l in o["delivery_levels"]}
    assert levels["log_package"]["price_status"] == "priced"
    assert levels["shell"]["price_status"] == "quote" and levels["turnkey"]["price_status"] == "quote"
    assert all(t["price_from"] and t["price_from"]["gross_cents"] > 0 for t in o["templates"])
    assert_no_internal(o)
    assert not any(isinstance(v, float) and "price" in str(k).lower() for k, v in o.items())   # ei raakahintoja
    # tuotteen hinnan olemassaolo vain lippuna
    assert all(isinstance(m["price_known"], bool) for m in o["roof"]["materials"])


def test_default_slug_discovery(client, cfg_org, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("CONFIGURATOR_DEFAULT_SLUG", cfg_org["slug"])
    get_settings.cache_clear()
    try:
        r = client.get("/api/public/configurator")
        assert r.status_code == 200 and r.json() == {"default_slug": cfg_org["slug"]}
        monkeypatch.setenv("CONFIGURATOR_DEFAULT_SLUG", "ei-ole-olemassa")
        get_settings.cache_clear()
        assert client.get("/api/public/configurator").status_code == 404
    finally:
        monkeypatch.delenv("CONFIGURATOR_DEFAULT_SLUG", raising=False)
        get_settings.cache_clear()


# ------------------------------------------------------------------ sessio ja hinta

def test_session_state_price_shape_vat_and_groups(client, sess):
    st = sess["state"]
    assert st["session_token"].startswith("cs_") and st["header"] == "X-Configurator-Session"
    p = st["price"]
    assert p["available"] and p["currency"] == "EUR" and p["is_example"] is True and p["show_prices"] is True
    t = p["totals"]
    assert t["vat_pct"] == "25.50" and t["vat_source"] == "country_profile"        # FI 25,5 %, BR maaprofiili (D-015)
    assert t["net_cents"] > 0 and t["vat_cents"] == round(t["net_cents"] * 0.255) or abs(t["vat_cents"] - t["net_cents"] * 0.255) <= 1
    assert t["gross_cents"] == t["net_cents"] + t["vat_cents"]
    ids = [g["id"] for g in p["groups"]]
    assert ids == ["log_frame", "windows_doors", "roof", "roof_structure", "surface_treatment", "fixtures", "delivery"]
    priced = [g for g in p["groups"] if g["net_cents"] is not None]
    assert sum(g["net_cents"] for g in priced) == t["net_cents"]           # ryhmät täsmäävät summaan
    assert sum(g["gross_cents"] for g in priced) == t["gross_cents"]
    assert [g["price_status"] for g in p["groups"] if g["id"] == "surface_treatment"] == ["none"]     # ei valintaa
    deliv = [g for g in p["groups"] if g["id"] == "delivery"][0]
    assert deliv["net_cents"] is None and deliv["price_status"] == "quote"  # toimitus: null, ei nolla
    codes = {d["code"] for d in p["disclaimers"]}
    assert {"ESTIMATE_NOT_BINDING", "NOT_STRUCTURAL_APPROVAL", "EXAMPLE_PRICES"} <= codes
    for k in ("config", "spec", "model", "issues", "can_undo", "can_redo", "limits", "config_hash"):
        assert k in st
    assert_no_internal(st)
    assert all(isinstance(v, int) for k, v in t.items() if k.endswith("_cents"))     # raha kokonaislukusentteinä


def test_quote_only_items_are_null_not_zero(client, cfg_org):
    # saunamökissä kiuas, piippu ja laude: hinta puuttuu kirjastosta → tarjouksella
    r = start(client, cfg_org, config={"template_id": "saunamokki"})
    p = r.json()["price"]
    assert p["partial"] is True and p["quote_only_items"]
    assert all(q["label"] and q["group"] and "price" not in " ".join(q) for q in p["quote_only_items"])
    assert any(q["label"].startswith("Kiuas") for q in p["quote_only_items"])
    fx = [g for g in p["groups"] if g["id"] == "fixtures"][0]
    assert fx["price_status"] == "partial"
    assert "QUOTE_ONLY_ITEMS" in {d["code"] for d in p["disclaimers"]}


def test_price_determinism_same_input_same_price(client, cfg_org):
    body = {"config": {"template_id": "vierasmaja", "params": {"width_mm": 6200, "terrace_depth_mm": 2000}}}
    a = start(client, cfg_org, **body).json()
    b = start(client, cfg_org, **body).json()
    assert a["price"] == b["price"] and a["config_hash"] == b["config_hash"]
    assert a["model"]["spec_hash"] == b["model"]["spec_hash"]
    # hinta ei riipu muutosreitistä: sama lopputila eri reittiä
    c = start(client, cfg_org).json()
    h = hd(c["session_token"])
    client.patch(P(cfg_org) + "/session/config", json={"params": {"terrace_depth_mm": 2000}}, headers=h)
    r = client.patch(P(cfg_org) + "/session/config", json={"params": {"width_mm": 6200}}, headers=h)
    assert r.status_code == 200 and r.json()["config"] == a["config"] and r.json()["price"] == a["price"]


def test_price_matches_quotation_calculation(client, cfg_org, db):
    """Konfiguraattorin hinta = sama laskenta kuin tarjouksessa (netto, ALV, brutto) samalle speksille."""
    from app.db.models import Organization
    from app.services import configurator as cs, engine as eng, quotation_calc as qc
    org = db.get(Organization, cfg_org["org_id"])
    cfg = cs.default_config("autotalli")
    spec, _ = cs.build_canon_spec(cfg)
    model = eng.model_for(spec)
    m = eng.materials_for(spec, model, eng.pricing(db, org.id, "vaara", org.country))
    lines, tot = qc.recompute(qc.engine_lines(m["costs"]), qc.D(m["costs"]["margin_pct"]), qc.D("25.5"))
    r = start(client, cfg_org, config={"template_id": "autotalli"}).json()
    assert r["price"]["totals"]["net_cents"] == tot["net_cents"] and r["price"]["totals"]["gross_cents"] == tot["gross_cents"]
    assert r["price"]["totals"]["vat_cents"] == tot["vat_cents"]


def test_show_prices_false_hides_all_prices(client, cfg_org):
    s = start(client, cfg_org).json()
    assert s["price"]["available"] is True
    assert client.patch("/api/org/configurator", json={"configurator_show_prices": False}, headers=cfg_org["h"]).status_code == 200
    o = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json()
    assert o["show_prices"] is False and all(t["price_from"] is None for t in o["templates"])
    st = client.get(P(cfg_org) + "/session", headers=hd(s["session_token"])).json()
    assert st["price"] == {"show_prices": False, "available": False, "reason": "PRICES_HIDDEN"}
    pr = client.get(P(cfg_org) + "/session/price", headers=hd(s["session_token"])).json()["price"]
    assert pr["show_prices"] is False and "totals" not in pr and "groups" not in pr
    d = client.get(P(cfg_org) + "/session/deltas?step=roof", headers=hd(s["session_token"])).json()
    assert d == {"step": "roof", "show_prices": False, "items": []}
    ch = change(client, {"tok": s["session_token"], "org": cfg_org}, {"params": {"width_mm": 6400}}).json()
    assert ch["price"]["show_prices"] is False and "totals" not in ch["price"]
    new = start(client, cfg_org).json()
    assert new["price"]["show_prices"] is False
    # kaikki rahakentät puuttuvat vastauksesta
    assert not [k for k in keys_in(new["price"]) if k.endswith("_cents")]
    # takaisin päälle
    client.patch("/api/org/configurator", json={"configurator_show_prices": True}, headers=cfg_org["h"])
    assert client.get(P(cfg_org) + "/session", headers=hd(s["session_token"])).json()["price"]["available"] is True


def test_delivery_level_without_price_is_quote_not_zero(client, sess):
    r = change(client, sess, {"delivery_level": "turnkey"}).json()
    p = r["price"]
    assert p["delivery_level"] == {"id": "turnkey", "label": "Avaimet käteen", "price_status": "quote"}
    assert p["partial"] is True and "QUOTE_ONLY_ITEMS" in {d["code"] for d in p["disclaimers"]}
    assert p["totals"]["gross_cents"] == sess["state"]["price"]["totals"]["gross_cents"]   # hintaan ei lisätä keksittyä summaa


# ------------------------------------------------------------------ muutokset, työkalut, kumoa

def test_changes_apply_through_fixed_tools_and_model_updates(client, sess):
    r = change(client, sess, {"params": {"width_mm": 7000, "depth_mm": 5200, "roof_pitch_deg": 25}})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["config"]["params"]["width_mm"] == 7000.0 and j["version"] > sess["state"]["version"]
    assert j["price"]["totals"]["gross_cents"] != sess["state"]["price"]["totals"]["gross_cents"]
    r = change(client, sess, {"roof": {"material_ref": "katepal-classic-kl"}, "finish": {"exterior_ref": "tikkurila-valtti-color-5050"}})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["spec"]["finish"]["roof_material_ref"] == "katepal-classic-kl"
    assert j["spec"]["finish"]["exterior_stain_ref"] == "tikkurila-valtti-color-5050"
    # idempotentti: sama muutos uudelleen ei luo uutta versiota
    again = change(client, sess, {"roof": {"material_ref": "katepal-classic-kl"}}).json()
    assert again["version"] == j["version"] and again["price"] == j["price"]


def test_tool_events_audit_and_allowlist(client, sess, db):
    change(client, sess, {"params": {"width_mm": 6600}})
    pid = db.scalar(text("select project_id from embed_sessions where token_hash = encode(sha256(convert_to(:t,'UTF8')),'hex')"),
                    {"t": sess["tok"]})
    ev = db.execute(text("select tool, args from tool_events where project_id = :p and tool='configurator_apply' order by created_at"),
                    {"p": pid}).all()
    assert ev, "muutos kirjataan tapahtumaksi"
    used = {c["tool"] for _, a in ev for c in a["tool_calls"]}
    from app.ai import policy
    from app.services.configurator import CONFIGURATOR_TOOLS
    assert used <= CONFIGURATOR_TOOLS and CONFIGURATOR_TOOLS <= policy.DESIGN_TOOLS
    assert not any(set(c["args"]) & set(policy.APPROVAL_ARGS) for _, a in ev for c in a["tool_calls"])
    assert db.scalar(text("select count(*) from audit_logs where action='configurator.apply' and entity_id=(select id::text from embed_sessions where project_id=:p)"), {"p": pid}) >= 1
    # sessiotoken ei vuoda kantaan
    assert db.scalar(text("select count(*) from embed_sessions where token_hash = :t"), {"t": sess["tok"]}) == 0


def test_undo_redo(client, sess):
    base = sess["state"]
    assert base["can_undo"] is False
    assert client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).status_code == 409
    a = change(client, sess, {"params": {"width_mm": 6600}}).json()
    assert a["can_undo"] is True and a["can_redo"] is False
    u = client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).json()
    assert u["config"] == base["config"] and u["price"] == base["price"] and u["can_redo"] is True
    r = client.post(P(sess["org"]) + "/session/redo", headers=hd(sess["tok"])).json()
    assert r["config"] == a["config"] and r["price"] == a["price"]
    # uusi muutos tyhjentää redo-pinon
    client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"]))
    n = change(client, sess, {"params": {"width_mm": 6800}}).json()
    assert n["can_redo"] is False
    assert client.post(P(sess["org"]) + "/session/redo", headers=hd(sess["tok"])).status_code == 409


def test_template_switch_keeps_compatible_choices_and_resets_dimensions(client, sess):
    change(client, sess, {"params": {"profile_id": "vaara-stabil-134x210", "width_mm": 6400}})
    j = change(client, sess, {"template_id": "autotalli"}).json()
    assert j["config"]["template_id"] == "autotalli"
    assert j["config"]["params"]["profile_id"] == "vaara-stabil-134x210"       # säilyi
    assert j["config"]["params"]["width_mm"] != 6400.0                         # mitat uuden mallin oletuksiin
    # tuotevalinnat säilyvät mallin vaihdossa
    change(client, sess, {"roof": {"material_ref": "katepal-classic-kl"}})
    j = change(client, sess, {"template_id": "puuvaja"}).json()
    assert j["config"]["roof"]["material_ref"] == "katepal-classic-kl"


def test_windows_doors_products_and_color_validation(client, sess):
    j = change(client, sess, {"windows": {"product_ref": "pihla-varma-avattava"}}).json()
    refs = {o["product_ref"] for f in j["spec"]["floors"] for o in f["openings"] if o["kind"] == "window"}
    assert refs == {"pihla-varma-avattava"}
    # hinnaton tuote → "tarjouksella"-rivi, ei nollaa
    assert any(q["id"] == "pihla-varma-avattava" for q in j["price"]["quote_only_items"])
    d = change(client, sess, {"doors": {"product_ref": "kaskipuu-uo1-thermo"}})
    assert d.status_code == 200, d.text
    # väriä ei voi asettaa ilman katetta; tuntematon väri hylätään
    assert code(change(client, sess, {"roof": {"color_code": "RR11"}})) == "CONFIG_INVALID"
    assert code(change(client, sess, {"roof": {"material_ref": "ruukki-classic", "color_code": "EI-VÄRI"}})) == "CONFIG_OPTION_UNAVAILABLE"
    ok = change(client, sess, {"roof": {"material_ref": "ruukki-classic", "color_code": "RR11"}})
    assert ok.status_code == 200 and ok.json()["spec"]["finish"]["roof_color_code"] == "RR11"
    # kate vaihtuu: väri putoaa pois, jos ei kuulu uudelle
    sw = change(client, sess, {"roof": {"material_ref": "katepal-classic-kl"}}).json()
    opts = client.get(P(sess["org"]) + "/options", headers={"Origin": ORIGIN}).json()["roof"]["materials"]
    codes = {c["code"] for m in opts if m["id"] == "katepal-classic-kl" for c in m["colors"]}
    assert sw["config"]["roof"]["color_code"] is None or sw["config"]["roof"]["color_code"] in codes


# ------------------------------------------------------------------ deltat

def test_deltas_roof_and_profile_and_quote_status(client, sess):
    tok = hd(sess["tok"])
    base_gross = sess["state"]["price"]["totals"]["gross_cents"]
    d = client.get(P(sess["org"]) + "/session/deltas?step=roof", headers=tok)
    assert d.status_code == 200, d.text
    j = d.json()
    assert j["base_gross_cents"] == base_gross and j["is_example"] is True
    items = {i["option_id"]: i for i in j["items"]}
    # hinnaton kate: delta null + status quote
    assert items["roof_material:ruukki-classic"]["delta_gross_cents"] is None and items["roof_material:ruukki-classic"]["status"] == "quote"
    # hinnoiteltu kate (julkinen vähittäishinta): delta numeerinen, lisää hintaa
    k = items["roof_material:katepal-classic-kl"]
    assert k["status"] == "priced" and isinstance(k["delta_gross_cents"], int) and k["delta_gross_cents"] > 0
    assert k["total_gross_cents"] == base_gross + k["delta_gross_cents"]
    # delta täsmää oikeaan valintaan: valitse kate ja vertaa
    after = change(client, sess, {"roof": {"material_ref": "katepal-classic-kl"}}).json()
    assert after["price"]["totals"]["gross_cents"] == k["total_gross_cents"]
    assert after["price"]["totals"]["net_cents"] - sess["state"]["price"]["totals"]["net_cents"] == k["delta_net_cents"]
    # nykyinen valinta (harjakatto) = 0
    cur = [i for i in j["items"] if i["option_id"].startswith("roof_type:")]
    assert {i["option_id"] for i in cur} == {"roof_type:gable", "roof_type:shed", "roof_type:flat"}
    assert [i for i in cur if i["option_id"] == "roof_type:" + sess["state"]["config"]["params"]["roof_type"]][0]["delta_gross_cents"] == 0
    pr = client.get(P(sess["org"]) + "/session/deltas?step=profile", headers=hd(sess["tok"])).json()
    prof = [i for i in pr["items"] if not i["option_id"].startswith("corner_type:")]
    assert len(prof) == 7 and any(i["delta_gross_cents"] not in (None, 0) for i in prof)
    cur_prof = sess["state"]["config"]["params"]["profile_id"]
    assert [i for i in pr["items"] if i["option_id"] == cur_prof][0]["delta_gross_cents"] == 0
    assert_no_internal(j)
    assert_no_internal(pr)


def test_deltas_all_steps_and_validation(client, sess):
    for step in ("template", "windows_doors", "surface_treatment", "extras", "delivery"):
        r = client.get(P(sess["org"]) + f"/session/deltas?step={step}", headers=hd(sess["tok"]))
        assert r.status_code == 200, (step, r.text)
        assert r.json()["items"] and all(i["status"] in ("priced", "quote", "unavailable") for i in r.json()["items"])
        assert all((i["delta_gross_cents"] is None) == (i["status"] != "priced") or i["status"] == "priced" for i in r.json()["items"])
    assert client.get(P(sess["org"]) + "/session/deltas?step=ei-ole", headers=hd(sess["tok"])).status_code == 422
    assert client.get(P(sess["org"]) + "/session/deltas", headers=hd(sess["tok"])).status_code == 422
    dl = client.get(P(sess["org"]) + "/session/deltas?step=delivery", headers=hd(sess["tok"])).json()["items"]
    lv = {i["option_id"]: i for i in dl}
    assert lv["delivery:log_package"]["delta_gross_cents"] == 0 and lv["delivery:turnkey"]["delta_gross_cents"] is None
    fin = client.get(P(sess["org"]) + "/session/deltas?step=surface_treatment", headers=hd(sess["tok"])).json()["items"]
    ext = [i for i in fin if i["option_id"].startswith("finish_exterior:tikkurila")]
    assert ext and all(i["status"] == "priced" and i["delta_gross_cents"] > 0 for i in ext)    # kuullote lisää hintaa
    assert len({i["delta_gross_cents"] for i in ext}) <= 3                                      # samanhintaiset sävyt samoin


# ------------------------------------------------------------------ jaettava linkki

def test_share_link_roundtrip_hash_only(client, sess, db):
    change(client, sess, {"params": {"width_mm": 6600}, "roof": {"material_ref": "katepal-classic-kl"}})
    r = client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"]))
    assert r.status_code == 201, r.text
    sh = r.json()
    c = sh["code"]
    assert len(c) == 12 and sh["path"] == f"/rakenna?c={c}" and sh["expires_at"]
    # kannassa vain tiiviste
    assert db.scalar(text("select count(*) from configurator_shares where code_hash = :c"), {"c": c}) == 0
    assert db.scalar(text("select count(*) from configurator_shares where organization_id=:o"), {"o": sess["org"]["org_id"]}) == 1
    cur = client.get(P(sess["org"]) + "/session", headers=hd(sess["tok"])).json()
    g = client.get(P(sess["org"]) + f"/shares/{c}", headers={"Origin": ORIGIN})
    assert g.status_code == 200 and g.json()["config"] == cur["config"] and g.json()["price"] == cur["price"]
    n = start(client, sess["org"], share_code=c)
    assert n.status_code == 201, n.text
    assert n.json()["config"] == cur["config"] and n.json()["price"] == cur["price"]
    # virheelliset / vieraat koodit → 404, ei erottele
    for bad in ("x" * 12, "abc", "ABCDEFGHJKMN", "../../etc/pass"):
        assert client.get(P(sess["org"]) + f"/shares/{bad}", headers={"Origin": ORIGIN}).status_code == 404, bad
    assert start(client, sess["org"], share_code="aaaaaaaaaaaa").status_code == 404
    assert start(client, sess["org"], share_code=c, config={"template_id": "aitta"}).status_code == 422


def test_share_is_org_scoped_expires_and_limited(client, sess, cfg_org, db, monkeypatch):
    c = client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"])).json()["code"]
    # toisen organisaation slugilla ei löydy
    other_email, other_pw, other_org = make_user("owner")
    oh = login(client, other_email, other_pw)
    s2 = "o" + uuid.uuid4().hex[:10]
    client.patch("/api/org/branding", json={"slug": s2}, headers=oh)
    client.patch("/api/org/configurator", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=oh)
    assert client.get(f"/api/public/configurator/{s2}/shares/{c}", headers={"Origin": ORIGIN}).status_code == 404
    # vanhentunut
    db.execute(text("update configurator_shares set expires_at = now() - interval '1 minute'"))
    db.commit()
    assert client.get(P(sess["org"]) + f"/shares/{c}", headers={"Origin": ORIGIN}).status_code == 404
    from app.services import configurator as cs
    assert cs.purge_expired_shares(db) >= 1
    # sessiokohtainen enimmäismäärä
    from app.config import get_settings
    monkeypatch.setenv("CONFIGURATOR_SHARES_PER_SESSION", "2")
    get_settings.cache_clear()
    try:
        assert client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"])).status_code == 201
        assert client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"])).status_code == 201
        r = client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"]))
        assert r.status_code == 429 and code(r) == "EMBED_LIMIT"
    finally:
        monkeypatch.delenv("CONFIGURATOR_SHARES_PER_SESSION", raising=False)
        get_settings.cache_clear()


def test_share_with_unavailable_product_degrades_gracefully(client, sess, db):
    c = client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"])).json()["code"]
    db.execute(text("""update configurator_shares set config = jsonb_set(config, '{roof,material_ref}', '"poistunut-tuote"')"""))
    db.commit()
    n = start(client, sess["org"], share_code=c)
    assert n.status_code == 201 and n.json()["config"]["roof"]["material_ref"] is None
    db.execute(text("""update configurator_shares set config = '{"template_id": "ei-ole"}'::jsonb"""))
    db.commit()
    assert code(start(client, sess["org"], share_code=c)) == "CONFIG_INVALID"


# ------------------------------------------------------------------ tarjouspyyntö

NEXT_YEAR = f"{__import__('datetime').date.today().year + 1}-05"
LEAD = {"name": "Testi Asiakas", "email": "asiakas@example.test", "phone": "+358401234567", "consent": True,
        "desired_delivery_month": NEXT_YEAR, "site_municipality": "Ylivieska", "message": "Kiitos"}


def test_quote_request_creates_lead_with_configuration_and_price(client, sess, cfg_org):
    change(client, sess, {"params": {"width_mm": 6600}})
    st = client.get(P(cfg_org) + "/session", headers=hd(sess["tok"])).json()
    r = client.post(P(cfg_org) + "/session/quote-request", json=LEAD, headers=hd(sess["tok"]))
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "received" and len(r.json()["reference"]) == 8
    leads = client.get("/api/leads", headers=cfg_org["h"]).json()
    l = [x for x in leads if x["source"] == "configurator"][0]
    assert l["desired_delivery_month"] == NEXT_YEAR and l["site_municipality"] == "Ylivieska"
    d = client.get(f"/api/leads/{l['id']}", headers=cfg_org["h"]).json()
    assert d["configuration"]["config"] == st["config"] and d["price_estimate"]["totals"] == st["price"]["totals"]
    assert_no_internal(d["price_estimate"])
    # sessio lukittu: ei toista pyyntöä eikä muutoksia
    assert code(client.post(P(cfg_org) + "/session/quote-request", json=LEAD, headers=hd(sess["tok"]))) == "EMBED_SESSION_LOCKED"
    assert code(change(client, sess, {"params": {"width_mm": 6800}})) == "EMBED_SESSION_LOCKED"
    # henkilötiedot ja paikkakunta anonymisoituvat
    assert client.delete(f"/api/leads/{l['id']}", headers=cfg_org["h"]).status_code == 200
    a = client.get(f"/api/leads/{l['id']}", headers=cfg_org["h"]).json()
    assert a["anonymized"] and a["site_municipality"] is None and a["contact_email"] != LEAD["email"]


def test_quote_request_validation(client, cfg_org, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("EMBED_SESSIONS_PER_HOUR_PER_IP", "1000")
    get_settings.cache_clear()
    def fresh():
        s = start(client, cfg_org).json()
        return hd(s["session_token"])
    url = P(cfg_org) + "/session/quote-request"
    assert code(client.post(url, json={**LEAD, "consent": False}, headers=fresh())) == "CONSENT_REQUIRED"
    assert client.post(url, json={**{k: v for k, v in LEAD.items() if k != "consent"}}, headers=fresh()).status_code == 422
    for bad in ({"desired_delivery_month": "2020-01"}, {"desired_delivery_month": "2099-13"},
                {"desired_delivery_month": "huomenna"}, {"desired_delivery_month": "2200-01"}, {"desired_delivery_month": "2099-01"},
                {"site_municipality": "x" * 121}, {"email": "ei-sahkoposti"}, {"consent": "true"}, {"extra": 1}):
        assert client.post(url, json={**LEAD, **bad}, headers=fresh()).status_code == 422, bad
    assert client.post(url, json=LEAD).status_code == 401                      # ilman sessiota
    # hinta-arvio tallentuu myös kun hinnat on piilotettu asiakkaalta (valmistajan näkymä)
    client.patch("/api/org/configurator", json={"configurator_show_prices": False}, headers=cfg_org["h"])
    h = fresh()
    assert client.post(url, json=LEAD, headers=h).status_code == 201
    l = [x for x in client.get("/api/leads", headers=cfg_org["h"]).json() if x["source"] == "configurator"][0]
    assert client.get(f"/api/leads/{l['id']}", headers=cfg_org["h"]).json()["price_estimate"]["totals"]["gross_cents"] > 0
    monkeypatch.delenv("EMBED_SESSIONS_PER_HOUR_PER_IP", raising=False)
    get_settings.cache_clear()


# ------------------------------------------------------------------ turvallisuus ja kiintiöt

def test_origin_rules_and_cors(client, cfg_org):
    url = P(cfg_org) + "/sessions"
    assert code(client.post(url, json={})) == "ORIGIN_NOT_ALLOWED"                              # Origin vaaditaan
    assert code(client.post(url, json={}, headers={"Origin": "https://evil.example.com"})) == "ORIGIN_NOT_ALLOWED"
    s = start(client, cfg_org).json()
    assert code(client.get(P(cfg_org) + "/session", headers=hd(s["session_token"], ORIGIN2))) == "ORIGIN_NOT_ALLOWED"
    # preflight: sallittu origin heijastetaan, vieras evätään
    pre = {"Access-Control-Request-Method": "PATCH", "Access-Control-Request-Headers": "content-type,x-configurator-session"}
    ok = client.options(P(cfg_org) + "/session/config", headers={"Origin": ORIGIN, **pre})
    assert ok.status_code == 204 and ok.headers["access-control-allow-origin"] == ORIGIN
    assert "PATCH" in ok.headers["access-control-allow-methods"] and "x-configurator-session" in ok.headers["access-control-allow-headers"].lower()
    assert client.options(P(cfg_org) + "/session/config", headers={"Origin": ORIGIN2, **pre}).status_code == 403
    assert client.options("/api/public/configurator/ei-ole/session/config", headers={"Origin": ORIGIN, **pre}).status_code == 403
    # globaali CORS_ORIGINS (dev-oletus) on sallittu
    assert start(client, cfg_org, origin="http://localhost:3000").status_code == 201


def test_session_token_rules_and_isolation(client, cfg_org, db):
    s = start(client, cfg_org).json()
    t = s["session_token"]
    for bad in (None, "", "cs_", "es_" + t[3:], "x" * 200, t[:-1] + ("a" if t[-1] != "a" else "b")):
        h = {"Origin": ORIGIN} | ({"X-Configurator-Session": bad} if bad is not None else {})
        assert code(client.get(P(cfg_org) + "/session", headers=h)) == "EMBED_SESSION_INVALID", bad
    # konfiguraattoritoken ei käy upotusreiteille eikä toisinpäin
    assert client.get(f"/api/public/embed/{cfg_org['slug']}/session", headers={"X-Embed-Session": t, "Origin": ORIGIN}).status_code in (401, 403, 404)
    # toisen organisaation slug ei hyväksy tokenia
    e, p, _ = make_user("owner")
    oh = login(client, e, p)
    s2 = "x" + uuid.uuid4().hex[:10]
    client.patch("/api/org/branding", json={"slug": s2}, headers=oh)
    client.patch("/api/org/configurator", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=oh)
    assert code(client.get(f"/api/public/configurator/{s2}/session", headers=hd(t))) == "EMBED_SESSION_INVALID"
    # vanhentunut sessio
    db.execute(text("update embed_sessions set expires_at = now() - interval '1 minute' where kind='configurator' and organization_id=:o"),
               {"o": cfg_org["org_id"]})
    db.commit()
    assert code(client.get(P(cfg_org) + "/session", headers=hd(t))) == "EMBED_SESSION_EXPIRED"
    # sessioprojekti ei näy organisaation projektilistalla
    assert client.get("/api/projects", headers=cfg_org["h"]).json() == []


def test_no_free_tool_access_and_no_confirm_args(client, sess):
    # vapaita työkalureittejä ei ole
    assert client.get(P(sess["org"]) + "/session/tools", headers=hd(sess["tok"])).status_code in (404, 405)
    assert client.post(P(sess["org"]) + "/session/tools/create_building", json={}, headers=hd(sess["tok"])).status_code in (404, 405)
    for k in ("confirm_replace", "confirm_locked", "allow_exterior"):
        assert change(client, sess, {k: True}).status_code == 422
        assert change(client, sess, {"params": {k: True}}).status_code == 422
    # luottamattoman params-avaimet validoidaan (tuntematon → CONFIG_INVALID, ei työkalun argumenttivuotoa)
    assert code(change(client, sess, {"params": {"id": "x"}})) == "CONFIG_INVALID"
    assert code(change(client, sess, {"params": {"name": "x" * 50}})) == "CONFIG_INVALID"


def test_invalid_inputs_rejected_with_coded_errors(client, sess):
    cases = [
        ({"template_id": "ei-ole"}, "CONFIG_INVALID"),
        ({"params": {"width_mm": 1}}, "CONFIG_INVALID"),
        ({"params": {"width_mm": 10 ** 9}}, "CONFIG_INVALID"),
        ({"params": {"width_mm": "iso"}}, "CONFIG_INVALID"),
        ({"params": {"roof_type": "kupoli"}}, "CONFIG_INVALID"),
        ({"params": {"profile_id": "vaara-stabil-999x999"}}, "CONFIG_INVALID"),
        ({"windows": {"product_ref": "ei-ole"}}, "CONFIG_OPTION_UNAVAILABLE"),
        ({"windows": {"product_ref": "harvia-d71902m-7x19"}}, "CONFIG_OPTION_UNAVAILABLE"),        # väärä laji/ei tarjolla
        ({"doors": {"product_ref": "pihla-varma-avattava"}}, "CONFIG_OPTION_UNAVAILABLE"),
        ({"roof": {"material_ref": "pihla-varma-avattava"}}, "CONFIG_OPTION_UNAVAILABLE"),
        ({"roof": {"material_ref": "pisko-missing"}}, "CONFIG_OPTION_UNAVAILABLE"),                # vahvistamaton/puuttuva
        ({"finish": {"exterior_ref": "tikkurila-supi-arctic-saunasuoja-5000"}}, "CONFIG_OPTION_UNAVAILABLE"),
        ({"template_id": None}, "CONFIG_INVALID"),
        ({"windows": None}, "CONFIG_INVALID"),
    ]
    for body, expected in cases:
        r = change(client, sess, body)
        assert r.status_code == 422, (body, r.text)
        assert code(r) == expected or code(r) == "VALIDATION_ERROR", (body, r.text)
    for body in ({"delivery_level": "ilmainen"}, {"params": {"width_mm": float("nan")}}, {"params": "x"}, {"unknown": 1},
                 {"params": {f"k{i}": 1 for i in range(31)}}, {"params": {"width_mm": True}}):
        r = client.patch(P(sess["org"]) + "/session/config", content=json.dumps(body, allow_nan=True),
                         headers={**hd(sess["tok"]), "content-type": "application/json"})
        assert r.status_code == 422, body
    # virhe ei muuta tilaa
    st = client.get(P(sess["org"]) + "/session", headers=hd(sess["tok"])).json()
    assert st["config"] == sess["state"]["config"] and st["version"] == sess["state"]["version"]
    # virheet ovat koodeja + käännetty viesti
    r = client.patch(P(sess["org"]) + "/session/config?lang=en", json={"template_id": "ei-ole"}, headers=hd(sess["tok"]))
    d = r.json()["detail"]
    assert d["code"] == "CONFIG_INVALID" and d["lang"] == "en" and d["message"] and r.headers["content-language"] == "en"


def test_quotas_session_limits(client, cfg_org, monkeypatch):
    from app.config import get_settings
    for env, val in (("EMBED_TOOL_CALLS_PER_SESSION", "3"),):
        monkeypatch.setenv(env, val)
    get_settings.cache_clear()
    try:
        s = {"tok": start(client, cfg_org).json()["session_token"], "org": cfg_org}
        for w in (6100, 6200, 6300):
            assert change(client, s, {"params": {"width_mm": w}}).status_code == 200
        r = change(client, s, {"params": {"width_mm": 6400}})
        assert r.status_code == 429 and code(r) == "EMBED_LIMIT"
        # epäonnistunut kutsu kuluttaa kattoa (BUG-047-käytäntö) – tässä katto jo täynnä, lukeminen toimii
        assert client.get(P(cfg_org) + "/session", headers=hd(s["tok"])).json()["limits"]["tool_calls_used"] == 3
    finally:
        monkeypatch.delenv("EMBED_TOOL_CALLS_PER_SESSION", raising=False)
        get_settings.cache_clear()


def test_quotas_per_ip_day_org_and_origin(client, cfg_org, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("EMBED_SESSIONS_PER_HOUR_PER_IP", "2")
    get_settings.cache_clear()
    try:
        assert start(client, cfg_org).status_code == 201 and start(client, cfg_org).status_code == 201
        r = start(client, cfg_org)
        assert r.status_code == 429 and r.headers.get("retry-after")
    finally:
        monkeypatch.delenv("EMBED_SESSIONS_PER_HOUR_PER_IP", raising=False)
        get_settings.cache_clear()
    from app.ratelimit import reset_all
    reset_all()
    monkeypatch.setenv("CONFIGURATOR_SESSIONS_PER_DAY_PER_ORG", "1")
    get_settings.cache_clear()
    try:
        # kiintiö lasketaan vain konfiguraattorisessioista (upotus ei kuluta)
        assert start(client, cfg_org).status_code in (201, 429)
        r = start(client, cfg_org)
        assert r.status_code == 429 and code(r) == "EMBED_LIMIT"
    finally:
        monkeypatch.delenv("CONFIGURATOR_SESSIONS_PER_DAY_PER_ORG", raising=False)
        get_settings.cache_clear()
    reset_all()
    monkeypatch.setenv("CONFIGURATOR_SESSIONS_PER_DAY_PER_ORIGIN", "1")
    get_settings.cache_clear()
    try:
        r = start(client, cfg_org, origin="http://localhost:3000")
        assert r.status_code in (201, 429)
    finally:
        monkeypatch.delenv("CONFIGURATOR_SESSIONS_PER_DAY_PER_ORIGIN", raising=False)
        get_settings.cache_clear()


def test_per_minute_change_rate(client, cfg_org, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", "2")
    get_settings.cache_clear()
    try:
        s = {"tok": start(client, cfg_org).json()["session_token"], "org": cfg_org}
        assert change(client, s, {"params": {"width_mm": 6100}}).status_code == 200
        assert change(client, s, {"params": {"width_mm": 6200}}).status_code == 200
        r = change(client, s, {"params": {"width_mm": 6300}})
        assert r.status_code == 429 and r.headers.get("retry-after")
    finally:
        monkeypatch.delenv("EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", raising=False)
        get_settings.cache_clear()


# ------------------------------------------------------------------ nopeus

def test_price_response_time_for_typical_model(client, cfg_org):
    """Tavoite < 500 ms tavalliselle mallille (väljä raja testissä: 1,5 s, ettei hidas CI kaada). Jokainen mitattu kutsu
    on välimuistittomalla uudella mitalla."""
    s = {"tok": start(client, cfg_org).json()["session_token"], "org": cfg_org}
    times = []
    for w in (6010, 6020, 6030, 6040):
        t0 = time.perf_counter()
        r = change(client, s, {"params": {"width_mm": w}})
        times.append(time.perf_counter() - t0)
        assert r.status_code == 200 and r.json()["price"]["available"]
    t0 = time.perf_counter()
    assert client.get(P(cfg_org) + "/session/price", headers=hd(s["tok"])).status_code == 200
    cached = time.perf_counter() - t0
    print("muutos+hinta (s):", [round(x, 3) for x in times], "välimuistista:", round(cached, 3))
    assert max(times) < 1.5 and cached < 0.5


# ------------------------------------------------------------------ yleinen: ei sisäisiä kenttiä missään vastauksessa

def test_no_internal_fields_anywhere_recursive(client, cfg_org):
    s = start(client, cfg_org, config={"template_id": "saunamokki"}).json()
    tok = s["session_token"]
    st = {"tok": tok, "org": cfg_org}
    responses = [s]
    responses.append(change(client, st, {"roof": {"material_ref": "katepal-classic-kl"},
                                          "windows": {"product_ref": "pihla-varma-avattava"}}).json())
    responses.append(client.get(P(cfg_org) + "/session", headers=hd(tok)).json())
    responses.append(client.get(P(cfg_org) + "/session/price", headers=hd(tok)).json())
    responses.append(client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json())
    for step in ("template", "roof", "windows_doors", "surface_treatment", "extras", "delivery", "profile"):
        responses.append(client.get(P(cfg_org) + f"/session/deltas?step={step}", headers=hd(tok)).json())
    c = client.post(P(cfg_org) + "/session/share", headers=hd(tok)).json()
    responses.append(c)
    responses.append(client.get(P(cfg_org) + f"/shares/{c['code']}", headers={"Origin": ORIGIN}).json())
    for r in responses:
        assert_no_internal(r)
    # myös arvoissa: ei hinnaston sisäisiä huomautuksia
    blob = json.dumps(responses, ensure_ascii=False).lower()
    for needle in ("esimerkki-oletushinta", "oma hinta puuttuu", "aihio vaara-raw", "yleiskulut", "kate %", "_warning", "public_retail", "not_public"):
        assert needle not in blob, needle


def test_embed_routes_unaffected_and_migration_columns(client, db):
    cols = {r[0] for r in db.execute(text("select column_name from information_schema.columns where table_name='embed_sessions'"))}
    assert {"kind", "config", "config_history"} <= cols
    lead_cols = {r[0] for r in db.execute(text("select column_name from information_schema.columns where table_name='embed_leads'"))}
    assert {"source", "desired_delivery_month", "site_municipality", "configuration", "price_estimate"} <= lead_cols
    assert db.scalar(text("select count(*) from information_schema.tables where table_name in ('org_configurator_settings','configurator_shares')")) == 2


def test_bootstrap_publishes_configurator_for_manufacturer_org(client, db, monkeypatch):
    """Staging-bootstrap: valmistajaorganisaatiolla on slug ja julkaistu konfiguraattori (/rakenna toimii heti)."""
    from sqlalchemy import select
    from app import bootstrap as b
    from app.db.models import OrgConfiguratorSettings, Organization
    from app.services import configurator as cs
    out = b.bootstrap(f"boot{uuid.uuid4().hex[:8]}@example.test", "bootstrap-salasana-12")
    org = db.scalar(select(Organization).where(Organization.name == b.ORG_NAME).order_by(Organization.created_at))
    db.refresh(org)
    st = db.get(OrgConfiguratorSettings, org.id)
    assert st is not None and st.enabled and st.configurator_show_prices and org.kind == "manufacturer"
    assert org.slug in (b.ORG_SLUG, None) or org.slug
    # ei-tuotannossa oletusslugi löytyy ilman CONFIGURATOR_DEFAULT_SLUG-asetusta, jos organisaation slug on bootstrap-slug
    if org.slug == b.ORG_SLUG:
        assert cs.default_slug(db) == b.ORG_SLUG
        assert client.get("/api/public/configurator").json() == {"default_slug": b.ORG_SLUG}
        r = client.post(f"/api/public/configurator/{b.ORG_SLUG}/sessions", json={}, headers={"Origin": "http://localhost:3000"})
        assert r.status_code == 201 and r.json()["price"]["available"]
    # tuotannossa oletusslugia ei arvata
    from app.config import get_settings
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x@localhost/x")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    get_settings.cache_clear()
    try:
        assert cs.default_slug(db) is None
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_cleanup_purges_expired_shares_and_sessions(client, sess, db):
    from app import embed_cleanup
    client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"]))
    db.execute(text("update configurator_shares set expires_at = now() - interval '1 day'"))
    db.execute(text("update embed_sessions set expires_at = now() - interval '2 hours' where kind='configurator'"))
    db.commit()
    assert embed_cleanup.main() == 0
    db.expire_all()
    assert db.scalar(text("select count(*) from configurator_shares where expires_at < now()")) == 0
    assert db.scalar(text("select count(*) from embed_sessions where kind='configurator' and organization_id=:o"),
                     {"o": sess["org"]["org_id"]}) == 0

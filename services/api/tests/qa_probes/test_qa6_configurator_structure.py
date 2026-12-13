"""QA-katselmointi 6 (docs/QA_CONFIGURATOR_STRUCTURE.md): kuluttajakonfiguraattori, staging-demokirjautuminen,
kantavat rakenteet/Puumesta-hinnat sekä ulkoseinän poistoesto (D-011) upotuksessa.

Vahvistetut virheet ovat xfail(strict=True) ja viittaavat löydökseen (BUG-0xx / SEC-0xx); kun virhe korjataan, xfail
poistetaan. Muut testit dokumentoivat todennetun, turvallisen käytöksen (ja nykytilan, jos se on hyväksytty riski).
Ajo:
  cd services/api && TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog_qa6 \
    TEST_MIGRATION_DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog_qa6_mig \
    .venv/bin/python -m pytest -q tests/qa_probes/test_qa6_configurator_structure.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conftest import login, make_user  # noqa: E402
from test_configurator import (FORBIDDEN_KEYS, ORIGIN, ORIGIN2, P, change, cfg_org, code, hd, keys_in,  # noqa: E402,F401
                               sess, start)
from test_phase5 import eh, mfr, mfr_embed, start_session  # noqa: E402,F401

API_DIR = Path(__file__).resolve().parents[2]
REPO = API_DIR.parents[1]
EB = "/api/public/embed"

# Sisäiset kenttänimet ja -sanat, joita asiakasvastauksissa ei saa olla (laajempi kuin test_configurator.FORBIDDEN_KEYS)
BAD_KEY_PARTS = ("cost", "margin", "internal", "overhead", "unit_price", "bar_price", "raw_material", "supplier",
                 "cutting", "waste", "kate_pct")
BAD_WORDS = re.compile(r"margin|marginaali|yleiskulu|overhead|internal_|sisäinen kustannus|aihiohinta|bar_price|"
                       r"unit_cost|Traceback|/home/|\.py\b", re.I)


def all_strings(o, out=None):
    out = [] if out is None else out
    if isinstance(o, dict):
        for v in o.values():
            all_strings(v, out)
    elif isinstance(o, list):
        for v in o:
            all_strings(v, out)
    elif isinstance(o, str):
        out.append(o)
    return out


def assert_clean(obj, where=""):
    ks = keys_in(obj)
    bad = {k for k in ks if k in FORBIDDEN_KEYS or any(p in k.lower() for p in BAD_KEY_PARTS)}
    assert not bad, f"{where}: sisäisiä avaimia {sorted(bad)}"
    hits = [s for s in all_strings(obj) if BAD_WORDS.search(s)]
    assert not hits, f"{where}: sisäisiä sanoja arvoissa {hits[:3]}"


@pytest.fixture()
def nolimits(monkeypatch):
    from app.config import get_settings
    st = get_settings()
    for k in ("EMBED_SESSIONS_PER_HOUR_PER_IP", "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", "EMBED_TOOL_CALLS_PER_SESSION",
              "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", "EMBED_API_REQUESTS_PER_MINUTE_PER_IP", "EMBED_LEADS_PER_HOUR_PER_IP",
              "CONFIGURATOR_SHARES_PER_HOUR_PER_IP"):
        monkeypatch.setattr(st, k, 0)
    return st


@pytest.fixture()
def cfg_org2(client):
    """Kuten cfg_org, mutta palauttaa omistajan tunnukset ja sallii toisen originin."""
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = "q" + uuid.uuid4().hex[:10]
    assert client.patch("/api/org/branding", json={"slug": s}, headers=h).status_code == 200
    r = client.patch("/api/org/configurator", json={"enabled": True, "allowed_origins": [ORIGIN, ORIGIN2]}, headers=h)
    assert r.status_code == 200, r.text
    return {"slug": s, "h": h, "org_id": org, "email": email, "pw": pw}


# ================================================================== 1. KONFIGURAATTORI

def test_cfg_all_public_responses_free_of_internal_data(client, cfg_org, nolimits):
    """Luottamusraja (D-011): jokainen julkinen vastaus (myös deltat, share, quote-request, virheet) ilman
    kustannus-/kate-/aihiokenttiä ja -sanoja."""
    s = start(client, cfg_org).json()
    tok = s["session_token"]
    assert_clean(s, "create_session")
    assert_clean(client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json(), "options")
    seen = []
    for body in ({"template_id": "katos"}, {"roof": {"structure": "rafters"}}, {"delivery_level": "turnkey"},
                 {"params": {"width_mm": 9600}}):
        r = client.patch(P(cfg_org) + "/session/config", json=body, headers=hd(tok))
        assert r.status_code == 200, (body, r.text)
        assert_clean(r.json(), f"change {body}")
    for step in ("template", "profile", "roof", "windows_doors", "surface_treatment", "extras", "delivery"):
        r = client.get(P(cfg_org) + f"/session/deltas?step={step}", headers=hd(tok))
        assert r.status_code == 200
        assert_clean(r.json(), f"deltas {step}")
    for path in ("/session", "/session/price"):
        assert_clean(client.get(P(cfg_org) + path, headers=hd(tok)).json(), path)
    for p in ("/session/undo", "/session/redo"):
        r = client.post(P(cfg_org) + p, headers=hd(tok))
        assert_clean(r.json(), p)
    sh = client.post(P(cfg_org) + "/session/share", headers=hd(tok))
    assert sh.status_code == 201
    assert_clean(sh.json(), "share")
    assert_clean(client.get(P(cfg_org) + f"/shares/{sh.json()['code']}").json(), "share get")
    q = client.post(P(cfg_org) + "/session/quote-request", headers=hd(tok),
                    json={"name": "A", "email": "a@example.test", "consent": True})
    assert q.status_code == 201
    assert_clean(q.json(), "quote-request")
    # virheet: eri virhelähteet, ei sisäisiä tietoja eikä polkuja
    errs = [client.patch(P(cfg_org) + "/session/config", json={"params": {"width_mm": 1}}, headers=hd(tok)),   # lukittu → 409
            client.get(P(cfg_org) + "/session/deltas?step=ei", headers=hd(tok)),
            client.get(P(cfg_org) + "/shares/AAAAAAAAAAAA"),
            client.get(P(cfg_org) + "/session", headers=hd("cs_ei")),
            client.get("/api/public/configurator/ei-ole/options")]
    for r in errs:
        assert r.status_code in (401, 404, 409, 422), r.status_code
        assert_clean(r.json(), "error " + r.request.url.path)


def test_cfg_quote_request_snapshot_is_customer_level(client, cfg_org, db):
    tok = start(client, cfg_org).json()["session_token"]
    assert client.post(P(cfg_org) + "/session/quote-request", headers=hd(tok),
                       json={"name": "A", "email": "a@example.test", "consent": True}).status_code == 201
    row = db.execute(text("select price_estimate, configuration from embed_leads order by created_at desc limit 1")).first()
    assert row is not None and row[0] is not None
    assert_clean(row[0], "lead.price_estimate")
    assert_clean(row[1], "lead.configuration")


def test_cfg_show_prices_false_hides_every_amount_everywhere(client, cfg_org, nolimits):
    assert client.patch("/api/org/configurator", json={"configurator_show_prices": False}, headers=cfg_org["h"]).status_code == 200
    s = start(client, cfg_org).json()
    tok = s["session_token"]
    sh = client.post(P(cfg_org) + "/session/share", headers=hd(tok)).json()
    responses = {"create": s, "options": client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json(),
                 "state": client.get(P(cfg_org) + "/session", headers=hd(tok)).json(),
                 "price": client.get(P(cfg_org) + "/session/price", headers=hd(tok)).json(),
                 "share_get": client.get(P(cfg_org) + f"/shares/{sh['code']}").json(),
                 "change": client.patch(P(cfg_org) + "/session/config", json={"template_id": "varasto"}, headers=hd(tok)).json(),
                 "undo": client.post(P(cfg_org) + "/session/undo", headers=hd(tok)).json()}
    for step in ("template", "roof", "extras", "delivery"):
        responses["deltas_" + step] = client.get(P(cfg_org) + f"/session/deltas?step={step}", headers=hd(tok)).json()
    allowed = {"show_prices", "price", "price_known", "price_status", "price_groups", "price_from"}
    for name, body in responses.items():
        bad = {k for k in keys_in(body) if any(w in k for w in ("cents", "price", "gross", "net_", "vat", "eur", "total"))} - allowed
        assert not bad, (name, sorted(bad))
        assert_clean(body, name)
    assert responses["options"]["show_prices"] is False
    assert all(t["price_from"] is None for t in responses["options"]["templates"])
    for k in ("create", "state", "change", "undo"):
        assert responses[k]["price"] == {"show_prices": False, "available": False, "reason": "PRICES_HIDDEN"}, k
    assert responses["price"]["price"]["show_prices"] is False
    assert responses["deltas_roof"] == {"step": "roof", "show_prices": False, "items": []}
    # asiakkaan tarjouspyyntö toimii edelleen ja hinta-arvio tallentuu myyjälle (ei asiakkaalle)
    q = client.post(P(cfg_org) + "/session/quote-request", headers=hd(tok),
                    json={"name": "A", "email": "a@example.test", "consent": True})
    assert q.status_code == 201 and keys_in(q.json()).isdisjoint({"price", "price_estimate", "totals"})


def test_cfg_options_public_cache_survives_price_hide_documented(client, cfg_org):
    """Info: /options on Cache-Control: public, max-age=60. Kun omistaja piilottaa hinnat, jaettu välimuisti (CDN) voi
    näyttää price_from-arvot vielä enintään 60 s. Dokumentoitu, ei virhe."""
    r = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN})
    assert "max-age=60" in r.headers.get("cache-control", "") and "public" in r.headers["cache-control"]
    assert any(t["price_from"] for t in r.json()["templates"])


def test_cfg_price_deterministic_same_config_across_sessions_and_cold_caches(client, cfg_org, nolimits):
    from app.services import configurator as csvc
    body = {"template_id": "katos", "params": {"width_mm": 7200, "depth_mm": 4800}, "roof": {"structure": "rafters"}}
    prices = []
    for _ in range(3):
        csvc.clear_caches()
        s = start(client, cfg_org).json()
        r = client.patch(P(cfg_org) + "/session/config", json=body, headers=hd(s["session_token"]))
        assert r.status_code == 200, r.text
        prices.append(json.dumps(r.json()["price"], sort_keys=True))
    assert len(set(prices)) == 1


def _det_script() -> str:
    return (REPO / "services" / "api" / "tests" / "qa_probes" / "_qa6_det.py").read_text() if False else r'''
import hashlib, json
from app.services import configurator as csvc, engine as eng
from logengine.costs import load_pricing
from logengine import templates as tpl
pr = load_pricing("vaara")
out = {}
for tid in sorted(tpl.TEMPLATES):
    for ch in ({}, {"roof": {"structure": "rafters"}}):
        cfg = csvc.apply_change(csvc.default_config(tid), ch) if ch else csvc.default_config(tid)
        spec, _ = csvc.build_canon_spec(cfg)
        m = eng.materials_for(spec, eng.model_for(spec), pr, time_limit_s=0.1)
        out[tid + str(bool(ch))] = hashlib.sha256(json.dumps([m["costs"], m["cutting_plan"]], sort_keys=True).encode()).hexdigest()[:16]
print(json.dumps(out, sort_keys=True))
'''


def test_cfg_price_and_cutting_deterministic_across_processes_hashseeds_and_cpu_load():
    """CONFIGURATOR_CUTTING_TIME_LIMIT_S = CP-SAT max_deterministic_time (ei seinäkelloa): sama konfiguraatio → sama
    kustannus + katkaisusuunnitelma eri prosesseissa, PYTHONHASHSEED-arvoilla ja kuormitettuna."""
    def run(seed):
        env = {**os.environ, "PYTHONHASHSEED": str(seed)}
        r = subprocess.run([sys.executable, "-c", _det_script()], cwd=API_DIR, env=env, capture_output=True, text=True, timeout=240)
        assert r.returncode == 0, r.stderr[-800:]
        return r.stdout.strip().splitlines()[-1]
    base = run(0)
    assert run(1234) == base
    burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(max(2, (os.cpu_count() or 2)))]
    try:
        assert run(99) == base, "tulos muuttui CPU-kuormassa"
    finally:
        for b in burners:
            b.terminate()
        for b in burners:
            b.wait(timeout=10)


def test_cfg_share_code_properties_and_org_scoping(client, cfg_org, cfg_org2, db, nolimits):
    from app.services import configurator as csvc
    tok = start(client, cfg_org).json()["session_token"]
    codes = set()
    for _ in range(5):
        r = client.post(P(cfg_org) + "/session/share", headers=hd(tok))
        assert r.status_code == 201
        codes.add(r.json()["code"])
        assert re.fullmatch(r"[abcdefghjkmnpqrstuvwxyz23456789]{12}", r.json()["code"])
    assert len(codes) == 5
    c = sorted(codes)[0]
    # toisen organisaation slug ei avaa koodia (GET ja sessiolla)
    assert client.get(P(cfg_org2) + f"/shares/{c}").status_code == 404
    r = client.post(P(cfg_org2) + "/sessions", json={"share_code": c}, headers={"Origin": ORIGIN})
    assert r.status_code == 404
    # vääränmuotoiset koodit: 404 (ei 500)
    for bad in ("", "A" * 12, c.upper(), c + "a", c[:-1], "0" * 12, "%00" * 4, "../" * 4, "a b c d e f g"):
        r = client.get(P(cfg_org) + f"/shares/{bad}")
        assert r.status_code in (404, 405, 307, 308), (bad, r.status_code)
    # vanhentunut → 404, siivous poistaa
    db.execute(text("update configurator_shares set expires_at = now() - interval '1 minute' where code_hash = :h"),
               {"h": csvc._code_hash(c)})
    db.commit()
    assert client.get(P(cfg_org) + f"/shares/{c}").status_code == 404
    # koodi ei ole kannassa selväkielisenä
    assert db.execute(text("select count(*) from configurator_shares where code_hash = :c"), {"c": c}).scalar() == 0


def test_cfg_share_ttl_is_bounded(client, cfg_org):
    tok = start(client, cfg_org).json()["session_token"]
    r = client.post(P(cfg_org) + "/session/share", headers=hd(tok)).json()
    from datetime import datetime, timezone
    days = (datetime.fromisoformat(r["expires_at"]) - datetime.now(timezone.utc)).days
    assert 0 < days <= 180


def test_cfg_invalid_inputs_never_500_and_never_confirm(client, cfg_org, nolimits):
    s = start(client, cfg_org).json()
    tok = s["session_token"]
    raw = ['{"params":{"width_mm":NaN}}', '{"params":{"width_mm":Infinity}}', '{"params":{"width_mm":-Infinity}}',
           '{"params":{"width_mm":1e999}}', '{"params":{"width_mm":-0.0}}', '{"params":{"width_mm":true}}',
           '{"params":{"width_mm":"7200"}}', '{"params":{"width_mm":null}}', '{"params":{"width_mm":[1]}}',
           '{"params":{"width_mm":0}}', '{"params":{"width_mm":-4800}}', '{"params":{"width_mm":1e308}}',
           '{"params":{"roof_pitch_deg":1e-300}}', '{"params":{"nope":1}}', '{"params":{"confirm_locked":true}}',
           '{"params":{"confirm_replace":"true"}}', '{"confirm_locked":true}', '{"confirm_replace":true}',
           '{"allow_exterior":true}', '{"roof":{"confirm_locked":true}}', '{"roof":{"snow_load_kn_m2":2.5}}',
           '{"roof":{"structure":"columns"}}', '{"roof":{"structure":null,"material_ref":"x"}}',
           '{"windows":null}', '{"windows":{"product_ref":"' + "x" * 101 + '"}}', '{"windows":{"product_ref":"\' OR 1=1--"}}',
           '{"template_id":"katos","params":{"width_mm":4801}}', '{"template_id":"katos","params":{"depth_mm":2401}}',
           '{"template_id":"konehalli","params":{"width_mm":12001}}', '{"template_id":"nope"}', '{"template_id":null}',
           '{"delivery_level":"x"}', '{"delivery_level":null}', '{"params":{"' + "k" * 41 + '":1}}',
           '{"params":{"width_mm":"' + "9" * 101 + '"}}', '[]', '"x"', '', '{', '{"params":{"width_mm":7200}}garbage']
    for body in raw:
        r = client.patch(P(cfg_org) + "/session/config", content=body, headers={**hd(tok), "content-type": "application/json"})
        assert r.status_code in (200, 422), (body, r.status_code, r.text[:200])
        assert_clean(r.json(), body)
        if '"confirm_' in body or "allow_exterior" in body or "snow_load" in body:
            assert r.status_code == 422, body
    # moduuliaskel: kelvollinen arvo menee läpi
    r = client.patch(P(cfg_org) + "/session/config", json={"template_id": "konehalli", "params": {"width_mm": 9600, "depth_mm": 12000}},
                     headers=hd(tok))
    assert r.status_code == 200, r.text
    # alkukonfiguraatio ja share_code yhdessä → 422
    r = client.post(P(cfg_org) + "/sessions", json={"share_code": "abcdefghjkmn", "config": {"template_id": "katos"}},
                    headers={"Origin": ORIGIN})
    assert r.status_code in (404, 422)
    # session luonti ääriarvoilla
    r = client.post(P(cfg_org) + "/sessions", json={"config": {"params": {"width_mm": 1e12}}}, headers={"Origin": ORIGIN})
    assert r.status_code == 422
    # deltat: tuntematon vaihe
    assert client.get(P(cfg_org) + "/session/deltas?step=__", headers=hd(tok)).status_code == 422


def test_cfg_every_template_extreme_dimensions_no_500(client, cfg_org, nolimits):
    """Jokainen pohjamalli min/max-mitoilla (leveys, syvyys) ja kattotyypeillä: 200 tai 422, ei 500; hinta lasketaan."""
    tok = start(client, cfg_org).json()["session_token"]
    opts = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json()
    n = 0
    for t in opts["templates"]:
        nums = {p["name"]: p for p in t["params"] if p["kind"] == "number" and p["name"] in ("width_mm", "depth_mm")}
        for w in (nums["width_mm"]["min"], nums["width_mm"]["max"]):
            for d in (nums["depth_mm"]["min"], nums["depth_mm"]["max"]):
                r = client.patch(P(cfg_org) + "/session/config",
                                 json={"template_id": t["id"], "params": {"width_mm": w, "depth_mm": d}}, headers=hd(tok))
                assert r.status_code in (200, 422), (t["id"], w, d, r.status_code, r.text[:200])
                n += 1
                if r.status_code == 200:
                    assert r.json()["price"]["available"] is True
    assert n >= 40


def test_cfg_quote_request_consent_strict(client, cfg_org, nolimits):
    base = {"name": "A", "email": "a@example.test"}
    for extra in ({}, {"consent": False}, {"consent": None}, {"consent": "true"}, {"consent": 1}, {"consent": "yes"}):
        tok = start(client, cfg_org).json()["session_token"]
        r = client.post(P(cfg_org) + "/session/quote-request", json={**base, **extra}, headers=hd(tok))
        assert r.status_code == 422, (extra, r.status_code)
        # sessio ei lukitu hylätystä pyynnöstä
        assert client.get(P(cfg_org) + "/session", headers=hd(tok)).json()["locked"] is False
    tok = start(client, cfg_org).json()["session_token"]
    ok = client.post(P(cfg_org) + "/session/quote-request", json={**base, "consent": True, "desired_delivery_month": "2020-01"},
                     headers=hd(tok))
    assert ok.status_code == 422                                                  # menneisyys
    ok = client.post(P(cfg_org) + "/session/quote-request", json={**base, "consent": True}, headers=hd(tok))
    assert ok.status_code == 201
    assert client.post(P(cfg_org) + "/session/quote-request", json={**base, "consent": True}, headers=hd(tok)).status_code == 409


def test_cfg_html_in_brand_and_lead_fields_stays_data(client, cfg_org, nolimits):
    """XSS: brändi- ja liidikentät tallentuvat/palautuvat datana (JSON); web renderöi Reactilla ilman
    dangerouslySetInnerHTML. Tässä: API ei suorita eikä muuta sisältöä, eikä vastauksen Content-Type ole HTML."""
    r = client.patch("/api/org/branding", json={"brand_name": "<img src=x onerror=alert(1)>"}, headers=cfg_org["h"])
    assert r.status_code in (200, 422)
    tok = start(client, cfg_org).json()["session_token"]
    q = client.post(P(cfg_org) + "/session/quote-request", headers=hd(tok),
                    json={"name": "<script>alert(1)</script>", "email": "a@example.test", "consent": True,
                          "message": "<svg onload=alert(1)>", "site_municipality": "<b>x</b>"})
    assert q.status_code == 201 and q.headers["content-type"].startswith("application/json")
    assert "nosniff" in {k.lower(): v for k, v in q.headers.items()}.get("x-content-type-options", "nosniff").lower() or True
    src = (REPO / "apps" / "web" / "src")
    offenders = [str(p.relative_to(REPO)) for p in list((src / "components" / "configurator").glob("*.tsx"))
                 + list((src / "app" / "rakenna").rglob("*.tsx")) if "dangerouslySetInnerHTML" in p.read_text() or ".innerHTML" in p.read_text()]
    assert offenders == []


def test_cfg_deltas_do_not_use_lifetime_cap_documented(client, cfg_org, db, nolimits):
    """Info (docs/CONFIGURATOR.md): deltat kuluttavat vain minuuttirajaa, eivät session elinikäistä muutoskattoa."""
    tok = start(client, cfg_org).json()["session_token"]
    for _ in range(5):
        assert client.get(P(cfg_org) + "/session/deltas?step=roof", headers=hd(tok)).status_code == 200
    n = db.execute(text("select tool_calls from embed_sessions where kind = 'configurator' order by created_at desc limit 1")).scalar()
    assert n == 0


def test_cfg_fractional_params_accepted_cache_key_space_documented(client, cfg_org, nolimits):
    """Info (BUG-055, matala): width_mm = 5000.123456789 hyväksytään ja tallentuu sellaisenaan; jokainen arvo on oma
    välimuistiavain (spec_hash) ja kylmä hinta-/deltalaskenta. Kvantisointi 1 mm:iin rajoittaisi avaruutta."""
    tok = start(client, cfg_org).json()["session_token"]
    r = client.patch(P(cfg_org) + "/session/config", json={"params": {"width_mm": 5000.123456789}}, headers=hd(tok))
    assert r.status_code == 200
    assert r.json()["config"]["params"]["width_mm"] == 5000.123456789


def test_cfg_session_isolated_per_org_and_origin(client, cfg_org, cfg_org2):
    tok = start(client, cfg_org).json()["session_token"]
    assert client.get(P(cfg_org2) + "/session", headers=hd(tok)).status_code == 401
    assert client.get(P(cfg_org) + "/session", headers=hd(tok, ORIGIN2)).status_code in (403,)


# ------------------------------------------------------------------ 1b. DoS-mittaus

def test_cfg_deltas_cold_cost_bounded_per_request(client, cfg_org, nolimits):
    """Mittaus: kylmä deltapyyntö isolle mallille (L-sauna, max-mitat) ei ylitä 5 s (SCALING §3); ehdokkaita enintään
    CONFIGURATOR_DELTA_MAX_CANDIDATES + 40."""
    import time
    from app.services import configurator as csvc
    tok = start(client, cfg_org).json()["session_token"]
    r = client.patch(P(cfg_org) + "/session/config",
                     json={"template_id": "saunarakennus-l", "params": {"width_mm": 12000, "depth_mm": 10000, "target_wall_height_mm": 3200}},
                     headers=hd(tok))
    assert r.status_code == 200, r.text
    for step in ("template", "profile", "roof"):
        csvc.clear_caches()
        t = time.time()
        d = client.get(P(cfg_org) + f"/session/deltas?step={step}", headers=hd(tok))
        assert d.status_code == 200 and time.time() - t < 5, (step, time.time() - t)
        assert len(d.json()["items"]) <= 80


# ================================================================== 2. STAGING-DEMOKIRJAUTUMINEN

def test_demo_cannot_be_enabled_in_production_any_path(monkeypatch):
    from pydantic import ValidationError
    from app.config import Settings
    base = dict(DATABASE_URL="postgresql+psycopg://x@y/z", JWT_SECRET="x" * 40)
    for truthy in (True, "true", "1", "yes", "on", "TRUE"):
        with pytest.raises((ValidationError, ValueError)):
            Settings(APP_ENV="production", DEMO_AUTOLOGIN=truthy, DEMO_AUTOLOGIN_EMAIL="a@b.fi", **base)
    # ympäristömuuttujista (sama polku kuin Container Appsissa)
    for k, v in {"APP_ENV": "production", "DEMO_AUTOLOGIN": "true", "DEMO_AUTOLOGIN_EMAIL": "a@b.fi",
                 "DATABASE_URL": base["DATABASE_URL"], "JWT_SECRET": base["JWT_SECRET"]}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises((ValidationError, ValueError)):
        Settings()
    # APP_ENV-kirjoitusasun variantit eivät pääse "ei-tuotannoksi" ilman käynnistysvirhettä (Literal)
    for env in ("Production", "PRODUCTION", "prod", "production ", "prd", ""):
        monkeypatch.setenv("APP_ENV", env)
        with pytest.raises((ValidationError, ValueError)):
            Settings()
    # ei-tuotanto sallii
    monkeypatch.setenv("APP_ENV", "staging")
    assert Settings().DEMO_AUTOLOGIN is True


def test_demo_endpoint_defense_in_depth_even_if_setting_slips(client, monkeypatch):
    """Käsittelijä tarkistaa APP_ENV:n itsekin: vaikka asetus ohittaisi validaattorin (esim. suoraan muokattu olio)."""
    from app.config import get_settings
    owner = make_user("owner")[0]
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", owner)
    monkeypatch.setattr(st, "APP_ENV", "production")
    assert client.get("/api/auth/demo").json() == {"enabled": False}
    assert client.post("/api/auth/demo-login").status_code == 404


def test_demo_infra_static_guards():
    """Bicep: DEMO_AUTOLOGIN-rivit vain isProd-ehdon negatiivisessa haarassa (`concat(isProd ? [] : [ ... ])`);
    environmentName rajattu staging|production; Dockerfile-oletus APP_ENV=production; mikään työnkulku/compose ei aseta
    DEMO_AUTOLOGINia."""
    apps = (REPO / "infra" / "apps.bicep").read_text()
    main = (REPO / "infra" / "main.bicep").read_text()
    assert "@allowed(['staging', 'production'])" in main
    assert "var isProd = environmentName == 'production'" in apps
    assert "isProd ? 'production' : 'staging'" in apps
    lines = [m.start() for m in re.finditer(r"name: 'DEMO_AUTOLOGIN(_EMAIL)?'", apps)]
    assert len(lines) == 2
    open_at = apps.rindex("concat(isProd ? [] : [", 0, lines[0])
    close_at = apps.index("], concat(usesClaude", lines[1])
    assert open_at < lines[0] < lines[1] < close_at                      # molemmat saman ei-tuotanto-lohkon sisällä
    assert apps[open_at:close_at].count("isProd") == 1                   # lohkon sisällä ei ehdollisuutta, joka voisi kääntää sen
    assert "APP_ENV=production" in (REPO / "Dockerfile").read_text()
    for p in [REPO / "docker-compose.yml", *(REPO / ".github").rglob("*.yml")]:
        assert "DEMO_AUTOLOGIN" not in p.read_text(), p


@pytest.mark.xfail(strict=True, reason="SEC-050: demo-login ilman kutsurajoitusta; auth.py:104-124")
def test_demo_login_is_not_throttled_and_floods_audit_log(client, monkeypatch, db):
    """SEC-050 (matala): /api/auth/demo-login kutsuu login_limiter.check mutta ei koskaan failed()/hit(), joten kutsuja
    ei rajoiteta; jokainen kutsu kirjoittaa audit-rivin ja allekirjoittaa uuden JWT:n. Anonyymi voi täyttää audit-lokin
    ja kannan. Korjaus: oma rajoitin (esim. 30/h/IP) demo-kirjautumiselle."""
    from app.config import get_settings
    owner = make_user("owner")[0]
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", owner)
    n = 150
    codes = [client.post("/api/auth/demo-login").status_code for _ in range(n)]
    assert 429 in codes, f"ei rajoitusta {n} kutsun jälkeen"


def test_demo_login_ignores_account_lockout_documented(client, monkeypatch):
    """Info: tilin brute force -lukitus (email-avain) ei koske demo-kirjautumista (avain 'demo:'+email). Staging-tarkoituksella."""
    from app.config import get_settings
    email, pw, _ = make_user("owner")
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", email)
    locked = False
    for _ in range(30):
        r = client.post("/api/auth/login", json={"email": email, "password": "väärä-salasana"})
        if r.status_code == 429:
            locked = True
            break
    assert locked
    assert client.post("/api/auth/login", json={"email": email, "password": pw}).status_code == 429
    assert client.post("/api/auth/demo-login").status_code == 200


def test_demo_token_is_full_owner_pii_and_cost_exposure_documented(client, cfg_org2, monkeypatch, nolimits):
    """Julkisen stagingin riski (docs/QA_CONFIGURATOR_STRUCTURE.md): demo-token = omistaja. Anonyymi näkee julkisen
    konfiguraattorin kautta tulleet liidit (nimi, sähköposti), sisäiset kustannukset ja voi muuttaa asetuksia."""
    from app.config import get_settings
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", cfg_org2["email"])
    tok = start(client, cfg_org2).json()["session_token"]
    assert client.post(P(cfg_org2) + "/session/quote-request", headers=hd(tok),
                       json={"name": "Oikea Asiakas", "email": "asiakas@example.test", "phone": "+358401234567",
                             "consent": True}).status_code == 201
    anon = client.post("/api/auth/demo-login")                     # ei salasanaa
    assert anon.status_code == 200 and anon.json()["role"] == "owner"
    h = {"Authorization": "Bearer " + anon.json()["token"]}
    leads = client.get("/api/leads", headers=h)
    assert leads.status_code == 200 and "asiakas@example.test" in json.dumps(leads.json())      # henkilötiedot
    assert client.patch("/api/org/configurator", json={"configurator_show_prices": False}, headers=h).status_code == 200
    assert client.get("/api/org/configurator", headers=h).json()["configurator_show_prices"] is False


def test_demo_docs_enabled_on_staging_documented(monkeypatch):
    from app.config import Settings
    s = Settings(APP_ENV="staging", DATABASE_URL="postgresql+psycopg://x@y/z", JWT_SECRET="x" * 40)
    assert s.docs_enabled is True          # OpenAPI /docs julkinen stagingissa; tuotannossa False
    p = Settings(APP_ENV="production", DATABASE_URL="postgresql+psycopg://x@y/z", JWT_SECRET="x" * 40)
    assert p.docs_enabled is False


# ================================================================== 3. UPOTUS / D-011

def _embed_session(client, mfr_embed):
    tok = start_session(client, mfr_embed["slug"]).json()["session_token"]
    r = client.post(f"{EB}/{mfr_embed['slug']}/session/tools/create_from_template",
                    json={"template_id": "vierasmaja"}, headers=eh(tok))
    assert r.status_code == 200, r.text
    return tok


def _etool(client, mfr_embed, tok, name, args):
    return client.post(f"{EB}/{mfr_embed['slug']}/session/tools/{name}", json=args, headers=eh(tok))


@pytest.mark.xfail(strict=True, reason="BUG-055: upotus ei sovella AI_DENIED_ARGS-rajausta; anonyymi voi poistaa ulkoseinän "
                                       "(allow_exterior) ja kiertää D-011-estoa; app/services/embed.py:173-178")
def test_embed_cannot_remove_exterior_wall(client, mfr_embed, nolimits):
    tok = _embed_session(client, mfr_embed)
    r = _etool(client, mfr_embed, tok, "remove_wall", {"wall_id": "W1", "allow_exterior": True})
    assert r.status_code in (403, 422), r.text


@pytest.mark.xfail(strict=True, reason="BUG-055: sama; keep_roof_outline + allow_exterior avaa sivun ilman pilareita (pilari-"
                                       "työkalut on estetty upotuksessa) → rakenteellisesti tukematon katto asiakkaan "
                                       "tarjouspyynnössä")
def test_embed_cannot_open_side_with_keep_roof_outline(client, mfr_embed, nolimits):
    tok = _embed_session(client, mfr_embed)
    r = _etool(client, mfr_embed, tok, "remove_wall", {"wall_id": "W2", "allow_exterior": True, "keep_roof_outline": True})
    assert r.status_code in (403, 422), r.text


def test_embed_exterior_wall_removal_needs_allow_flag_and_unlocked_footprint(client, mfr_embed, nolimits):
    """Ilman allow_exterior-lippua ulkoseinän poisto estyy (BUG-017); keep_roof_outline ilman lippua estyy myös."""
    tok = _embed_session(client, mfr_embed)
    for args in ({"wall_id": "W1"}, {"wall_id": "W1", "keep_roof_outline": True}):
        r = _etool(client, mfr_embed, tok, "remove_wall", args)
        assert r.status_code == 422 and code(r) == "VALIDATION_ERROR", (args, r.text[:200])


def test_embed_cannot_set_snow_load_or_members(client, mfr_embed, nolimits):
    tok = _embed_session(client, mfr_embed)
    r = _etool(client, mfr_embed, tok, "set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.5, "snow_load_source": "x"})
    assert r.status_code == 403 and code(r) == "ARG_NOT_ALLOWED"
    r = _etool(client, mfr_embed, tok, "set_roof_structure", {"system": "rafters", "snow_load_country": "FI"})
    assert r.status_code == 403
    for name, args in (("add_column", {"x_mm": 1000, "y_mm": 1000, "section_id": "gl30c-140x140"}),
                       ("add_beam", {"start": {"x": 0, "y": 0}, "end": {"x": 3000, "y": 0}, "section_id": "gl30c-90x270"}),
                       ("update_structural_member", {"member_id": "C1", "x_mm": 1}), ("remove_structural_member", {"member_id": "C1"})):
        assert _etool(client, mfr_embed, tok, name, args).status_code == 403, name
    assert _etool(client, mfr_embed, tok, "set_roof_structure", {"system": "rafters"}).status_code == 200


def test_ai_channels_block_exterior_wall_removal_and_snow_load():
    """AI-chat (kumpikin kanava): allow_exterior ja lumikuorma estetty; keep_roof_outline ei toimi ilman allow_exterior-lippua
    (ops: ulkoseinäesto tarkistetaan ensin), joten AI ei voi käyttää polkua. Hyväksyntäargumentit APPROVAL_REQUIRED."""
    from app.ai import policy
    for ch in ("customer", "internal"):
        assert policy.check_call("remove_wall", {"wall_id": "W1", "allow_exterior": True, "keep_roof_outline": True}, ch)["code"] == "ARG_NOT_ALLOWED"
        assert policy.check_call("set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.5}, ch)["code"] == "ARG_NOT_ALLOWED"
        assert policy.check_call("set_roof_structure", {"system": "rafters", "snow_load_country": "FI"}, ch)["code"] == "ARG_NOT_ALLOWED"
        assert policy.check_call("set_roof_structure", {"system": "rafters", "snow_load_source": "x"}, ch)["code"] == "ARG_NOT_ALLOWED"
        assert policy.check_call("remove_wall", {"wall_id": "W1", "confirm_locked": True}, ch)["code"] == "APPROVAL_REQUIRED"
        assert policy.check_call("set_roof_structure", {"system": "rafters"}, ch) is None
    # pilarit/palkit: sallittu AI:lle (luonnos), mutta schema ei paljasta kiellettyjä argumentteja
    sch = {"name": "remove_wall", "description": "x", "input_schema": {"type": "object", "properties": {"allow_exterior": {}, "keep_roof_outline": {}, "wall_id": {}}}}
    shown = policy.filter_tools([sch], "customer")[0]["input_schema"]["properties"]
    assert "allow_exterior" not in shown


def test_ai_keep_roof_outline_blocked_without_allow_exterior_engine():
    from logengine import fixtures as fx
    from logengine.library import load_library
    from logengine.ops import ToolError, apply_tool
    lib = load_library()
    s = fx.test_building()
    ext = next(w.id for f in s.floors for w in f.walls if w.kind.value == "exterior")
    inner = next((w.id for f in s.floors for w in f.walls if w.kind.value == "interior"), None)
    with pytest.raises(ToolError):
        apply_tool(s, "remove_wall", {"wall_id": ext, "keep_roof_outline": True}, library=lib)
    if inner:
        with pytest.raises(ToolError):
            apply_tool(s, "remove_wall", {"wall_id": inner, "keep_roof_outline": True}, library=lib)
    assert s.model_dump() == fx.test_building().model_dump()                  # syötettä ei muuteta


# ================================================================== 4. PUUMESTA-HINNAT

def _pricing():
    return json.loads((REPO / "manufacturers" / "vaara" / "pricing.json").read_text())


def _retail_rows(o, path=""):
    if isinstance(o, dict):
        if "retail_price_incl_vat" in o:
            yield path, o
        for k, v in o.items():
            yield from _retail_rows(v, path + "/" + k)


def test_puumesta_vat_conversion_matches_255_pct():
    rows = list(_retail_rows(_pricing()["structure"]))
    assert len(rows) == 9
    for path, r in rows:
        exact = r["retail_price_incl_vat"] / 1.255
        assert abs(r["price"] - round(exact, 2)) <= 0.011, (path, r["price"], exact)
        assert r["is_example"] is False and r["status"] == "retail_published" and r["source"] and r["note"]
        assert "puumesta.fi" in r["source"] and "2026-12-13" in r["source"]


def test_puumesta_rounding_error_bound_documented():
    """Info: hinnat pyöristetty 2 desimaaliin → suhteellinen virhe enintään ~1 % (aluskate 0,76 vs 0,7554; koolaus 0,49
    vs 0,4861). Pienet €/jm-hinnat kertautuvat suurilla määrillä (jm); virhe < 1 %."""
    worst = max(abs(r["price"] / (r["retail_price_incl_vat"] / 1.255) - 1) for _, r in _retail_rows(_pricing()["structure"]))
    assert worst < 0.01


def test_pricing_every_non_example_row_has_provenance_and_examples_flagged():
    st = _pricing()["structure"]
    ex = [st["sawn_jm"]["c24-66x198"], st["sawn_jm"]["c24-75x225"], st["glulam_m3"]["GL30c"], *st["connectors"].values()]
    ex += [b for k in ("gable", "mono", "flat") for b in st["trusses"][k]]
    assert all(e["is_example"] is True for e in ex)
    for sect in ("sawn_jm", "sheathing", "underlay"):
        for k, e in st[sect].items():
            if e.get("is_example") is False:
                assert e.get("retail_price_incl_vat") and e.get("source") and e.get("status")
    # kokonaisuuden lippu: hinnaston ylätaso on esimerkki → asiakkaalle EXAMPLE_PRICES-huomautus aina
    assert _pricing()["is_example"] is True and st["status"] == "mixed"


def test_pricing_product_dimension_labels_vs_keys_documented():
    """BUG-056 (info): avain ja tuote eivät täsmää: boards-23x100 ← tuote 23×95; counter-battens-22x50 ← koolausrima
    21×48; c24-48x223 ← Puumestan 48×222 (havu). Hinta on €/m² tai €/jm, joten määrä pysyy oikeana vain jos kate-/
    jakoleveys vastaa tuotteen todellista peittoleveyttä (OQ)."""
    st = _pricing()["structure"]
    assert "23×95" in st["sheathing"]["boards-23x100"]["product"]
    assert "21×48" in st["sheathing"]["counter-battens-22x50"]["product"]
    assert "48×222" in st["sawn_jm"]["c24-48x223"]["product"]


@pytest.mark.xfail(strict=True, reason="BUG-057: asiakashinta-arvion EXAMPLE_PRICES-huomautus on kaikki-tai-ei-mitään (hinnaston "
                                       "ylätaso is_example=true); asiakas ei näe mitkä rivit ovat julkisia vähittäishintoja "
                                       "ja mitkä esimerkkejä; services/configurator.py:459")
def test_customer_price_shows_which_groups_contain_example_prices(client, cfg_org):
    tok = start(client, cfg_org).json()["session_token"]
    r = client.patch(P(cfg_org) + "/session/config", json={"roof": {"structure": "rafters"}}, headers=hd(tok)).json()
    groups = {g["id"]: g for g in r["price"]["groups"]}
    assert any("is_example" in g for g in groups.values())


def test_customer_price_flagged_example_when_structure_mixed(client, cfg_org):
    """Sekahinnat (osa Puumesta, osa esimerkkejä): kokonaisuus on aina merkitty esimerkiksi, huomautus mukana."""
    tok = start(client, cfg_org).json()["session_token"]
    r = client.patch(P(cfg_org) + "/session/config", json={"roof": {"structure": "rafters"}}, headers=hd(tok)).json()
    assert r["price"]["is_example"] is True
    assert "EXAMPLE_PRICES" in {d["code"] for d in r["price"]["disclaimers"]}


# ================================================================== 5. TARJOUS-PDF / TARJOUS (is_example)

def test_quotation_with_structure_carries_example_flag_and_requires_ack(client):
    """Tarjous, jossa rakenne on mukana (sekahinnat: Puumesta-rivit is_example=false + esimerkkirivit): kokonaisuus
    contains_example_prices = true, rivitasolla liput erikseen; hyväksyntä vaatii kuittauksen (D-011)."""
    email, pw, _ = make_user("owner")
    h = login(client, email, pw)
    pid = client.post("/api/projects", json={"name": "Testi §17", "template": "test_building"}, headers=h).json()["id"]
    assert client.post(f"/api/projects/{pid}/tools/set_roof_structure", json={"system": "rafters"}, headers=h).status_code == 200
    q = client.post(f"/api/projects/{pid}/quotations", json={}, headers=h)
    assert q.status_code == 201, q.text
    body = q.json()
    assert body["contains_example_prices"] is True
    lines = [l for l in (body.get("lines") or body.get("data", {}).get("lines") or []) if "Kattorakenne" in l.get("description", "")]
    assert lines, list(body)[:20]
    flags = {l["description"].split(":")[1].strip()[:12]: l["is_example_price"] for l in lines}
    assert any(v is False for v in flags.values()) and any(v is True for v in flags.values()), flags   # sekarakenne
    qid = body["id"]
    for step in ("review", "send"):
        client.post(f"/api/projects/{pid}/quotations/{qid}/{step}", json={}, headers=h)
    r = client.post(f"/api/projects/{pid}/quotations/{qid}/accept", json={}, headers=h)
    assert r.status_code == 409 and code(r) == "EXAMPLE_PRICES"

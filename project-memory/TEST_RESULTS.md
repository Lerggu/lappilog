# Testitulokset

| Päiväys | Kohde | Komento | Tulos |
|---|---|---|---|
| 2026-12-12 | engine (kaikki) | `cd engine && .venv/bin/pytest -q` | 52 passed (pääagentti ajoi) |
| 2026-12-12 | apps/web | `npm run lint && npm run build && npm test` | ok, 9 passed (frontend-agentin raportti) |

## T-008 qa-engineer – riippumainen katselmointi (2026-12-12)

Ajettu uudelleen kaikki testit mukaan lukien uudet `test_qa_*.py` (toteutuskoodia ei muutettu). xfail = tunnettu virhe (BUGS.md), strict.

| Päiväys | Kohde | Komento | Tulos |
|---|---|---|---|
| 2026-12-12 | engine (kaikki, sis. QA) | `cd engine && .venv/bin/pytest -q` | 341 passed, 19 xfailed (50 s); ennen QA:ta 74 passed |
| 2026-12-12 | API (kaikki, sis. QA) | `cd services/api && .venv/bin/pytest -q` | 170 passed, 20 xfailed (89 s); ennen QA:ta 72 passed |
| 2026-12-12 | xfail-syiden varmistus | `.venv/bin/pytest -q tests/test_qa_api.py --runxfail` | kaikki 20 xfailia epäonnistuvat tarkoitetusta syystä (500/200 vs 4xx, määrä 4≠3, jne.) |
| 2026-12-12 | determinismi | `PYTHONHASHSEED=0/1/2/777/random python /tmp/qa_det.py` + testi `test_determinism_across_processes_and_hashseeds` | sama sha256 (malli+katkaisu+kustannus) kaikilla siemenillä |
| 2026-12-12 | web | ei ajettu (UI muuttuu rinnakkain, T-008 ei kata) | – |

Löydetyt virheet: 12 (high 1, medium 6, low 5), ks. BUGS.md. Testirakennuksen §17-luvut vahvistettu: 99 hirttä, kerrat 10/11/10/11/12,
seinien yläpinta 2500/2400 mm, yläpiste 4 232 mm, tilavuus 17,675 m³, ostettu 23,410 m³ (35 aihiota, naiivi 42), tase sulkeutuu (1e-14 m³),
sisäinen 18 872,58 €, asiakashinta 22 269,64 € (alv 0 %) / 27 948,40 € (alv 25,5 %), kaikki esimerkkihintoja; yksikään hirsi ei leikkaa aukon laatikkoa.

| 2026-12-12 | engine (korjausten jälkeen) | `cd engine && .venv/bin/pytest -q` | 421 passed (pääagentti ajoi) |
| 2026-12-12 | services/api (korjausten jälkeen) | `cd services/api && .venv/bin/pytest -q` | 227 passed (pääagentti ajoi) |
| 2026-12-12 | apps/web | `npm test` | 9 passed (pääagentti ajoi); lint/typecheck/build ok (agentin raportti) |
| 2026-12-12 | e2e | `npx playwright test` | 1 passed (frontend-agentin raportti, oikea API) |
| 2026-12-12 | GitHub Actions CI | ci.yml | vihreä commitissa cb5db0c |

## 2026-12-12 vaihe 2 (commitin jälkeen)
- engine: 567 passed
- API: 376 passed (1 PyJWT-varoitus)
- web: vitest 56 passed, lint/typecheck/build OK, e2e phase2 + smoke 1+1 passed (oma kanta)

## 2026-12-13 komponentit + vaihe 3
- engine 827 passed; API 452 passed; web vitest 110, phase3 e2e 2/2, components e2e 2/2
- 2026-12-13 vaihe 4 korjausten jälkeen: engine 848, API 555, web vitest 138, e2e phase3+phase4+smoke 5/5

## Vaihe 5 ja QA-korjaukset (2026-12-13)
| Päiväys | Kohde | Tulos |
|---|---|---|
| 2026-12-13 | API (sis. qa_probes, test_qa5_fixes) | 638 passed (ennen korjauksia 608 + 10 xfailed) |
| 2026-12-13 | engine | 854 passed |
| 2026-12-13 | web vitest / tsc / eslint | 187 passed / ok / ok |
| 2026-12-13 | e2e smoke + phase3 + phase5 (käännösagentti) | 8/8 |
| 2026-12-29 | Alustava mitoitus (D-024): engine / API / web | 1570 passed + 1 xfailed / 673 passed + 2 skipped / 244 passed |

## Maisemanäkymä ja perustukset (2026-12-29)
- engine 1533 passed + 2 xfailed; API 660 kokonaisajossa (2 skipped), 1 vanhentunut odotus korjattu ja ajettu uudelleen; web vitest 255; tsc, eslint ja build ok
- e2e: scene 4/4, configurator 10/10 (pohjamallien määrä päivitetty 18 → 24), site + structure 2/2, smoke 1/1

## Perustusten hinnat verkosta (2026-12-29)
- engine 1582 passed + 1 xfailed; API hinta-, tarjous-, hankinta- ja konfiguraattoritestit läpi (koko API-ajo CI:ssä); web vitest 255, tsc ok

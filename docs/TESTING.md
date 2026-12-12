# Testaus

Omistaja: qa-engineer. Tulokset: `project-memory/TEST_RESULTS.md`, virheet: `project-memory/BUGS.md`.

## Ajaminen

```bash
# Moottori (ei tietokantaa)
cd engine && .venv/bin/pytest -q                      # ~50 s (OR-Tools)
# API (PostgreSQL 16, oletus localhost:55432, kannat lappilog_test ja lappilog_mig)
cd services/api && .venv/bin/pytest -q                # ~90 s
# Web
cd apps/web && npm run lint && npm run typecheck && npm test && npm run build
```
Postgres: katso docs/DATABASE.md ("Kehityskanta testeille"). Testit tyhjentävät `TEST_DATABASE_URL`- ja
`TEST_MIGRATION_DATABASE_URL`-kannat; älä osoita niitä kehityskantaan. Rinnakkaisajo (kaksi pytestiä samaan kantaan) ei ole tuettu.
Valinnainen: `pdftotext` (poppler) PDF-sisältötesteihin; puuttuessa ne ohitetaan.

CI (`.github/workflows/ci.yml`): jobit `engine`, `api` (Postgres-palvelukontti), `web`, `bicep`, `docker`. Sama `pytest -q` kuin yllä;
xfail-testit eivät riko CI:tä.

## Kattavuus

| Tiedosto | Kattaa |
|---|---|
| engine/tests/test_qa_building17.py | §17-testirakennus: kertamäärät, yläpinnat, hirsilistan täydellisyys (jokainen seinänpituus kerrallaan kerran, aukot pois), ulkonemat, aukkolaatikoiden leikkaamattomuus geometrialla, determinismi prosessien välillä (PYTHONHASHSEED) |
| engine/tests/test_qa_properties.py | koot × kaltevuudet × harjasuunnat × nurkkatyypit, aukot, jatkokset, mittamuutokset ja pienennykset |
| engine/tests/test_qa_cutting_costs.py | katkaisun pätevyys (kerran, terä, päätyvara), materiaalitase, säästön ja kustannusten itsenäinen uudelleenlaskenta (kate, alv 25,5 %), esimerkkihintamerkinnät, työkalujen virheelliset syötteet |
| engine/tests/test_qa_helpers.py | apufunktiot (ei testejä) |
| services/api/tests/test_qa_api.py | käyttöoikeusmatriisi (401/403/404), tunnisteiden peukalointi, virheelliset syötteet, undo/redo 10 muutoksella, lukitukset (UI, chat, executor), tuotannon esto, tilausluonnoksen sisältö, kustannukset/tarjous, simulaattorin rajaus rekisteriin, tuotantoasetukset |

Vanhemmat testit (test_generate, test_ops, test_optimize, test_costs, test_flow, test_auth_access, test_chat, test_ai_*) ovat toteuttajien omia.

## xfail-käytäntö
Oikea, kirjattu virhe: `@pytest.mark.xfail(strict=True, reason="BUG-xxx: ...")`. Kun virhe korjataan, testi muuttuu XPASS(strict) =
epäonnistuu; poista silloin merkintä ja päivitä BUGS.md. Varmista syy: `pytest --runxfail`.

## Tunnetut aukot
- Web (apps/web) ei kuulu T-008:aan; ei selain-/e2e-testejä (`e2e/` puuttuu).
- Claude-API-polku (oikea malli) testataan vain mock-asiakkaalla (test_ai_claude_loop); simulaattori fuzz-testattu.
- Ei kuormitus- eikä rinnakkaisuustestejä (esim. `_next_number`-kilpailu, ks. BUGS OBS-4).
- Todellisia Vaaran sääntöjä/nousukorkeuksia ei ole: kaikki geometria- ja kustannusodotukset ovat simulaatioarvoja (D-004) ja esimerkkihintoja.
- Rakenteellista oikeellisuutta, DXF/STEP-geometriaa, BTL-vientiä, S3/Azure-julkaisua ei testata.
- PDF-testit tarkistavat tekstisisällön (pdftotext), eivät ulkoasua/mittakaavaa.
- Vain suorakulmainen yksikerroksinen rakennus; monimutkaiset pohjat eivät kuulu MVP:hen.

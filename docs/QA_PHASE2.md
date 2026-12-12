# QA-katselmointi: kehitysvaihe 2 (commitit 8683236 ja 4af61c1)

Päiväys 2026-12-12, qa-engineer. Riippumaton katselmointi; lähdekoodia ei muutettu. Kertakäyttöiset tarkistusskriptit: `/tmp/qa2/`
(`geo.py`, `ovl.py`, `roof.py`, `bal.py`, `fuzz.py`, `lock.py`, `test_qa2.py`; API-skriptit ajettu erillistä kantaa `lappilog_qa2` vasten).

## Testisarjat (todelliset tulokset)

| Sarja | Komento | Tulos |
|---|---|---|
| engine | `cd engine && .venv/bin/pytest -q` | 542 passed, 0 failed (84 s) |
| API | `cd services/api && .venv/bin/python -m pytest -q` | 352 passed, 1 warning (PyJWT HMAC-avaimen pituus), 0 failed (136 s) |
| web | `cd apps/web && npm test` | 5 tiedostoa, 51 passed |
| web | `npm run typecheck` | läpi (next typegen + tsc, ei virheitä) |
| QA-lisätarkistukset | `/tmp/qa2/*.py`, `/tmp/qa2/test_qa2.py` (11 testiä, kertakäyttöisiä) | 11 passed (ajettu havainnointitarkoituksessa, tulokset alla) |

Playwright e2e (`apps/web/e2e/phase2.spec.ts`) EI ajettu.

## Vahvistettu kunnossa (ei virheitä)

- Geometria L/T/U (6 muotoa: L pohjoiseen, L etelään/oikea, T, T länteen+offset, U pohjoiseen, U itään): seinät sulkeutuvat, 6/8/8 seinää;
  hirsien lomitus samalla seinällä ei päällekkäisyyttä; eri seinien hirsien päällekkäisyys vain nurkkaneliöissä (202 × 202 mm, risti-/sisänurkka,
  odotettu); 0 päällekkäisyyttä nurkkaneliöiden ulkopuolella. Siipien päätykolmiot oikeilla seinillä (L: W2, W5, W6; T: W2, W5, W8; U: W2, W3, W7, W8);
  päätykolmion pohjapituus = päärungon/siiven ulkomitta (esim. 6000 / 5000 mm); W6 (L) kolmio vain päärungon osuudella (y 0…6000).
- Katon pinta-alat käsin: §17 (6 × 8, harja 30°, räystäs 500): (7 × 9) / cos30° = 72,746 m² = moottori 72,746; räystäs 0/500/2000 ja kallistus 1°/45°/59,9° täsmäävät
  (harja-, pulpetti- ja tasakatto). L (10 × 9, päärunko 6, siipi 5): vaakaprojektio 11 × 7 + 6 × 3 = 95,0 m², kalteva 109,697 m² (moottori sama);
  T 115,0 / 132,791; U 153,0 / 176,669 m². Terassi 5 × 5 m = 25,0 m²; 30 × 30 m = 900 m².
- Determinismi: sama syöte → sama malli ja sama katkaisusuunnitelma kolmella eri `PYTHONHASHSEED`-arvolla (L, T, U, U-itä; sha256 identtinen).
- Materiaalitasapaino (`material_balance`, residuaali 0,0 kaikilla): L: ostettu 33,2035 = nimellinen 24,4066 + höyläys 5,5388 + terä/päätyvarat 0,134 +
  hyödynnettävä ylijäämä 2,791 + ei-hyödynnettävä 0,3332. T, U, U-itä, T-länsi ja §17 (23,4102 = 17,6748 + 4,1496 + 0,1047 + 0,5649 + 0,9162) sulkeutuvat samoin.
- §17-testirakennus ennallaan: 99 hirttä, hash 34a560d231ab, katto 72,746 m², golden-testit läpi.
- Virheelliset syötteet (create_building, add_interior_wall, set_roof_*, add_terrace, remove_wall, update_building_dimensions): NaN, inf, negatiiviset, 1e12, 1e9, tuntematon
  muoto/suunta, siipi liian leveä/lyhyt, T-offset rajojen ulkopuolella, U ilman väliä, vinoseinä, nollapituinen seinä, X-liitos (U-pihan yli) — kaikki hylätään selkeällä suomenkielisellä
  `VALIDATION_ERROR`illa, ei 500:aa.
- Lukitus: roof (pitch/overhang/type), terraces[T1], target_wall_height_mm, seinän W1 lukitus (remove_wall estetty aukkojen kautta) estävät muutokset `LOCKED_FIELD`illä;
  AI ei voi asettaa `confirm_locked`. AI:n `set_roof_pitch` lukitulle kentälle → pyytää hyväksyntää.
- Tarjoukset: tilasiirtymät (draft → accept 409 INVALID_STATE; tuplahyväksyntä 409; reject/review/patch hyväksytylle 409), malli muuttuu → tarjous `stale`, review 409 `STALE`;
  muu organisaatio 404 kaikille reiteille (GET, PDF, review, accept, patch, supersedes); väärä projekti samassa organisaatiossa 404; designer ei voi review/send (403);
  viewer ei voi luoda/muokata/hyväksyä/`variant=internal` (403); asiakasversio ei sisällä `internal_notes`, kateprosentteja, lähdettä (`source`), kustannuksia; "(oma hinta: …)" poistuu kuvauksesta;
  asiakas-PDF ei sisällä sanaa "Kate". Rahalaskenta: rivien netto = loppusumma, ALV-erittelyn summa = ALV, ALV 0 % ja 100 %, kate 0 % ja 1000 %, kolme 0,005 €:n riviä; ei float-virheitä.
  Epäkelvot: NaN, negatiivinen yksikköhinta, 3 desimaalia ALV:ssa, valid_days 0, NUL-merkki, 5001 merkin huomautus → 422.
- AI-simulaattori: §3-esimerkkikäsky luo 6 700 × 9 000 mm (60,3 m²), 4 huonetta, terassin; L/T/U-lauseet toimivat; kate/ALV-asetus asiakaskanavassa hylätään tekstillä; lukitut kentät
  pysyvät (pitch, seinä W1, profiili). Pulpetti L-muodolle hylätään selkeästi.

## Löydökset (vakavuusjärjestyksessä)

### BUG-013 — KORKEA — Katselija näkee sisäiset kustannukset ja katteen `GET /materials`-reitin kautta
- Tiedosto: `services/api/app/routers/projects.py:111-124` (`get_materials`, `Depends(get_ctx)`, ei roolirajausta/-suodatusta); `services/api/app/services/engine.py:173-183`.
- Toisto: (1) omistaja luo projektin (§17-pohja); (2) luo viewer-roolinen käyttäjä samaan organisaatioon ja kirjaudu; (3) `GET /api/projects/{id}/materials` viewerinä.
- Odotettu: asiakasroolille vain asiakashinta (sama raja kuin `variant=customer`, D-010); sisäinen kustannus ja kate piilossa.
- Todellinen: 200; vastauksen `costs` sisältää `internal_lines` (13 riviä yksikköhintoineen), `internal_total_eur` = 26336,32, `margin_pct` = 18.0. Kiertää tarjouksen asiakasversion erottelun
  (docs/API.md "Asiakasversio ei sisällä kustannuksia, katteita"). Reitti on MVP:ltä, mutta vaiheen 2 väite asiakasversion tiiviydestä ei päde.
- Korjausehdotus: viewerille `costs` = asiakashintakooste (tai poistetaan `costs` viewerin vastauksesta); regressiotesti.

### BUG-014 — KORKEA — Katselija lukee `internal_notes`- ja `margin_pct`-arvot tapahtumalokista `GET /events`
- Tiedosto: `services/api/app/routers/projects.py:155-` (`list_events`, `Depends(get_ctx)`); tapahtuman `args` tallennetaan sellaisenaan (`services/api/app/services/projects.py`, työkalun tapahtumarivi).
- Toisto: (1) omistaja: `POST /api/projects/{id}/tools/generate_quotation {"internal_notes":"SECRETNOTE2","margin_pct":42}` → 200; (2) viewer: `GET /api/projects/{id}/events`.
- Odotettu: sisäiset huomautukset ja kate eivät näy asiakasroolille.
- Todellinen: viewerin vastauksessa on `"internal_notes":"SECRETNOTE2"` ja `"margin_pct":42` (`args`-kenttä). Muiden työkalujen `args` näkyvät myös.
- Korjausehdotus: viewerille `args` pois tai `generate_quotation`-argumentit redaktoidaan (internal_notes, margin_pct, vat_pct, terms) sekä tallennuksessa että luvussa; testi.

### BUG-015 — KESKITASO — Katselija (asiakas) näkee luonnostilaiset, tarkastamattomat tarjoukset
- Tiedosto: `services/api/app/routers/quotations.py:28-40` (`list_quotations`), `:57-64` (`get_quotation`), `:109-` (PDF) — ei tilarajausta viewerille.
- Toisto: omistaja `POST .../quotations` (draft); viewer `GET .../quotations` → lista sisältää `status: "draft"` ja hinnat; viewer voi ladata luonnoksen PDF:n.
- Odotettu: CLAUDE.md §8 ("hyväksyä tarkastetun tarjouksen"): asiakas näkee vain `reviewed`/`sent`/päätetyt tarjoukset; keskeneräisiä hintoja ei näytetä.
- Todellinen: draft näkyy ja PDF latautuu. Lisäksi viewer ei voi hyväksyä (403), joten "asiakkaan hyväksyntä" tapahtuu henkilökunnan (designer+) toimena; tämä on tulkinnanvarainen,
  kirjataan avoimeksi kysymykseksi pääagentille (kuka on "asiakas" roolimallissa).
- Korjausehdotus: viewerille suodatus status in (reviewed, sent, accepted, rejected); dokumentoi päätös D-010:een.

### BUG-016 — KESKITASO — Esimerkkihinnoilla (ei sitova) varustettu tarjous voidaan hyväksyä
- Tiedosto: `services/api/app/services/quotations.py:33-34, 258-270` (`TRANSITIONS`, `transition`).
- Toisto: §17-projekti → luo tarjous → `review` (owner) → `accept` (owner/designer) → 200, `status: "accepted"`, `contains_example_prices: true`.
- Odotettu: tarjous, jonka rivit ovat "ESIMERKKIHINTA – EI SITOVA" (D-010; §7 "Testihinnat selvästi esimerkeiksi"), ei pitäisi päätyä hyväksytyksi ilman varoitusta tai estoa
  (tai vähintään vaatia erillinen vahvistus/`acknowledge_example_prices`).
- Todellinen: hyväksyntä onnistuu ja status on sitova-näköinen. Myös `accept` suoraan `reviewed`-tilasta ilman `send`-vaihetta sallitaan (dokumentoitu, ei virhe).
- Korjausehdotus: estä accept kun `contains_example_prices`, tai pakota nimenomainen kuittaus; kirjaa audit-tapahtumaan.

### BUG-017 — KESKITASO — Ulkoseinän poisto (`remove_wall`) jättää rakennuksen rikkinäiseksi ilman virhettä; suorakaiteella katto katoaa hiljaa
- Tiedosto: `engine/logengine/ops.py:899-911` (`_t_remove_wall`); AI sallii työkalun (`services/api/app/ai/policy.py:14-18`) ja simulaattori suorittaa "poista seinä W1" ilman vahvistusta.
- Toisto: (a) §17-rakennus, `remove_wall {"wall_id":"W1"}` (oletusarvoilla; seinän aukot poistuvat mukana) → "Poistettiin ulkoseinä W1 ja sen aukot D1, O1"; `generate_model` → `model.roof is None`,
  issue-koodit vain OPENING_NEAR_JOINT / T_JOINT_COURSE_MISMATCH; ei virhettä. (b) L-rakennus `remove_wall W1` → vain 2 × FREE_WALL_END (info), `footprint.wall_ids` viittaa poistettuun seinään,
  katto lasketaan edelleen siipineen; lukittu `footprint` ei estä. (c) chat "poista seinä W1" tekee saman.
- Odotettu: ulkokehän katkaisu → `error`-issue (esim. OPEN_PERIMETER) ja/tai vahvistus; katto ei katoa hiljaa (suorakaiteen katto → None → kustannuksista puuttuu katto, tarjous näyttää halvemmalta).
- Todellinen: kuten yllä. Vain työkalun viestissä on huomautus. Vaikuttaa tarjouksen hintaan (katto-rivi poistuu §17-rakennuksesta).
- Korjausehdotus: ulkoseinän poisto vaatii `confirm_exterior: true` (ihmisen hyväksyntä, ei AI:lle) tai tuottaa `error`-issuen; katto-None → warning.

### BUG-018 — MATALA/KESKITASO — Huoneen ja terassin sijaintia ei validoida rakennukseen nähden; huonemonikulmio voi olla itse itseään leikkaava
- Tiedosto: `engine/logengine/ops.py:788-805` (`_t_create_room`, `_t_update_room`), `:1110-1157` (`_terrace_polygon`, `_t_add_terrace`).
- Toisto: L-rakennus: (a) `create_room` monikulmio (0,0),(5000,5000),(5000,0),(0,5000) (rusetti) → hyväksytään, `area_m2` = 0,0; (b) monikulmio (-9000,-9000),(90000,0),(0,9000) → hyväksytään, huone-ala 850,5 m²
  vaikka rakennus on 74 m²; (c) `add_terrace x=0 y=0 5000×5000` rakennuksen sisälle → hyväksytään ilman varoitusta, terassi 25 m² lisää kustannuksia; (d) kolmen kollineaarisen pisteen huone (pinta-ala 0) hyväksytään.
- Odotettu: huone sisäpinnan sisällä (tai vähintään warning/error, ala > 0, ei itseleikkausta); terassi ei limity rakennuksen kanssa (warning).
- Todellinen: ei issueita (virheitä 0). Huonealat (§17) voivat siis olla mielivaltaisia.
- Huom: terassin `add_terrace` hylkää nollapinta-alan, mutta ei epäsymmetristä rusettia, jonka merkitty ala on > 0 (ei erikseen testattu).

### BUG-019 — MATALA — Simuloitu AI toteuttaa pyydetyn terassialan epätarkasti (20 m² → 20,4 m²; 25 m² → 24,79 m²)
- Tiedosto: `services/api/app/ai/simulator.py:557-587` (`terrace_step`).
- Toisto: tyhjä projekti, chat §3-esimerkkikäsky → terassi T1 = 24,79 m² (leveys = rakennuksen leveys 6700 × syvyys 3700); chat "lisää 20 m² terassi" → 20,4 m².
- Odotettu: ala tarkasti pyydetty tai selvä ilmoitus poikkeamasta (yhteenveto kyllä kertoo todellisen alan, mutta ei että se poikkeaa pyydetystä).
- Todellinen: poikkeama 0,8–2 %, ei merkitty poikkeamaksi.

### BUG-020 — MATALA — Tarjous muuttuu `stale`ksi vaikka suunnitelma on palautettu identtiseksi (versio-, ei hash-vertailu)
- Tiedosto: `services/api/app/services/quotations.py:77-90` (`_ensure_current`, `q.version != cur.version or ...`).
- Toisto: tee tarjous; `set_roof_pitch 35`; `set_roof_pitch 30` (spec_hash palautuu); tarjous on `stale` ja siirtymät 409 STALE, vaikka uuden tarjouksen `spec_hash` = vanhan `spec_hash`.
- Odotettu/todellinen: tulkinnanvarainen; docs/API.md sanoo "sidottu versioon + spec_hashiin". Ehdotus: vertaa vain hashia, tai dokumentoi.

### BUG-021 — MATALA — Liian suuri käsinrivin summa (`quantity` 1 000 000 × `unit_cost_eur` 100 000 000) → tietokantavirhe, palautuu geneeriseen 422:een
- Tiedosto: `services/api/app/quotation_schemas.py:17-20` (rajat sallivat 1e14 €), sarakkeet `total_*_eur`.
- Toisto: `POST .../quotations {"manual_lines":[{"category":"other","description":"x","quantity":"1000000","unit":"kpl","unit_cost_eur":"100000000"}]}`.
- Odotettu: skeemavalidointi (rivin summarajoitus) ja selkeä virheviesti.
- Todellinen: 422 "Virheellinen arvo (tietokanta hylkäsi sen)", lokissa `NumericValueOutOfRange`. Ei kaadu, ei vuoda.

### BUG-022 — MATALA — Väliseinä voidaan lisätä U-muodon ulkopihalle siipien väliin
- Tiedosto: `engine/logengine/ops.py:862-896` (`_t_add_interior_wall`).
- Toisto: U (14 × 10 m, runko 6, siipi 5): `add_interior_wall (5101,8000)→(8899,8000)` (pihan poikki siipien sisäpintojen välillä) → hyväksytään (110 × 210 väliseinänä, ei ulkoseinänä), vain T_JOINT_COURSE_MISMATCH-varoitukset.
- Odotettu: seinä ulkotilassa pihan sulkemiseksi pitäisi olla ulkoseinä tai hylättävä. Matala, koska geometrisesti kelvollinen.

### Havaintoja (ei kirjattu virheeksi)

- OBS-8: `set_lock {"target":"field","path":"footprint"}` ei suojaa pohjan muotoa: `remove_wall` ja `update_building_dimensions target_wall_height_mm` ohittavat sen (muutettu kenttä ei ole `footprint` itse). Liittyy BUG-017:ään ja OBS-2:een (nurkkatyyppi ohittaa seinälukon).
- OBS-9: `set_roof_pitch` lukitun seinän vieressä muuttaa lukitun seinän päätykolmiohirsiä (lukko koskee seinägeometriaa, ei johdettuja hirsiä). Tarkoitettu, mutta ei dokumentoitu.
- OBS-10: simulaattori ei tulkitse "lukitse katto ja muuta kaltevuus 40°": lukitusosa ohitetaan ja kaltevuus muuttuu (set_lock kuuluu käyttöliittymälle, D-009/D-010). Ei virhe, mutta käyttäjälle ei kerrota ohituksesta.
- OBS-11: nimellinen tilavuus L/T/U:ssa laskee päätykolmiohirret suorakulmiona vai viistettynä? Ei tarkistettu (nimellinen 24,4066 m³ L:lle = Σ hirsien `volume_m3`; päätykolmiohirsien viistoleikkauksen vaikutus tilavuuteen ei erikseen varmennettu).

## Mitä en ehtinyt/voinut tarkistaa

- Playwright e2e (`phase2.spec.ts`) ja selaimessa renderöinti: View3D, Plan2D, Section, Quotations, PhaseTwoPanels luettu vain `quotations.ts`/Quotations.tsx-tasolla ja vitest/typecheck ajettu; visuaalista tai kosketuskäyttöä ei testattu.
- Hirsien aukkoleikkaukset L/T/U:n sisänurkissa tarkasti (vain: ikkunat W3/W4/W6/W2 offsetteina, aukot hylätään/hyväksytään oikein); sisänurkan todellisia salvoksia ei voi verifioida (simuloitu, LOG_RULES_SIMULATED).
- X-liitoksen ja pulpettikaton geometrian käsinlaskenta (vain pulpetin pinta-ala ja gable_wall_ids tarkistettu §17-rakennuksella).
- Tarjouksen rinnakkaisuus (kaksi samanaikaista accept-kutsua) ja OBS-4 (numerointi); migraatio 0003 ylös/alas (repon testi kattaa downgrade-kartoituksen, ei ajettu erikseen).
- Terassien/katon kustannusrivit vain L + 5 × 5 m terassi: terassi 25,0 m² × 120 €/m² = 3 000 €, katto 109,697 m² × 95 €/m² = 10 421,22 €, yleiskulut 8 % = 2 691,59 € (täsmäävät käsin); muita rakenteita ei.
- Itseään leikkaavat terassimonikulmiot (epäsymmetrinen rusetti) ja moni-kerros-/lattia-ID-tapaukset.
- Real-LLM-polku (Anthropic API): vain simulaattori ja policy-koodin luku (`check_call`: `margin_pct/vat_pct/internal_notes` estetty asiakaskanavassa; `manual_lines/line_margins/supersedes_id` estetty kaikilta).

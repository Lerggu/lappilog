# QA-katselmointi 6: konfiguraattori, staging-demo, kantavat rakenteet ja hinnat

Päivämäärä 2026-12-13. Riippumaton katselmointi (qa-engineer); toteutuskoodia ei muutettu. Numerointi jatkuu
docs/QA_PHASE5.md:stä (BUG-054, SEC-049) → BUG-055…, SEC-050….
Probe-testit: `services/api/tests/qa_probes/test_qa6_configurator_structure.py` (36 testiä: 32 läpäisee, 4 xfail strict),
`engine/tests/test_qa6_structure.py` (40 testiä, 1 xfail strict).

## Yhteenveto vakavuusjärjestyksessä

| Tunniste | Vakavuus | Aihe |
|---|---|---|
| BUG-055 | keskitaso | Upotus (anonyymi) ohittaa D-011:n: `remove_wall` + `allow_exterior` (+ `keep_roof_outline`) sallittu |
| SEC-050 | matala (staging: keskitaso) | `demo-login` ilman kutsurajoitusta; audit-loki/JWT-tulva |
| SEC-051 | info/riski | Julkinen staging + demo-omistaja: anonyymi näkee liidien henkilötiedot, voi poistaa dataa, polttaa AI-kiintiön |
| BUG-057 | matala | EXAMPLE_PRICES-merkintä kaikki-tai-ei-mitään; asiakas ei näe mitkä rivit ovat julkisia hintoja |
| BUG-058 | matala | Järjetön palkki (30 m, rakennuksen ulkopuolella) ei saa mitään uskottavuusvaroitusta |
| BUG-056 | info | Puumesta-avainten ja tuotteiden mitat eivät täsmää (23×95 ↔ `boards-23x100` jne.) |
| BUG-059 | info | Fraktiomitat (5000,123456789 mm) hyväksytään → rajaton välimuistiavaruus / kylmä laskenta |

Ei löytynyt: sisäisten kustannusten vuotoa, show_prices-ohitusta, epädeterminismiä, arvattavaa jakolinkkiä,
demo-kirjautumisen aktivoitumista tuotannossa, 500-virheitä ääriarvoilla, §17-testirakennuksen muutosta.

---

## Löydökset

### BUG-055 (keskitaso) Upotus kiertää ulkoseinän poistoeston (D-011) ja pilarityökalujen eston
- Tiedosto: `services/api/app/services/embed.py:170-178` (`run_tool`).
- Toisto (probe `test_embed_cannot_remove_exterior_wall`, `..._keep_roof_outline`, molemmat xfail):
  anonyymi upotussessio → `create_from_template vierasmaja` → `POST /api/public/embed/{slug}/session/tools/remove_wall`
  `{"wall_id":"W1","allow_exterior":true}` → **200**, "Poistettiin ulkoseinä W1 … ulkokehä on nyt avoin".
  Ilman lippua 422 (BUG-017 ok). Upotuksen argumenttitarkistus kattaa vain `APPROVAL_ARGS` (confirm_*) ja
  `EMBED_ARG_ALLOWLIST`-työkalut (vain set_roof_structure); `policy.AI_DENIED_ARGS` (allow_exterior, lumikuorma) koskee
  vain AI-chattia (`policy.check_call`).
- `keep_roof_outline`: AI-chatissa polku on kiinni, koska ops tarkistaa `allow_exterior`-eston ensin ja AI ei voi
  asettaa lippua (ARG_NOT_ALLOWED, probe `test_ai_channels_block_...` läpäisee). Upotuksessa sekä `allow_exterior`
  että `keep_roof_outline` ovat sallittuja → suorakulmaisen rakennuksen yksi sivu voidaan avata katto säilyttäen, mutta
  pilari-/palkkityökalut on estetty upotuksessa, joten avoin sivu jää tukematta ja asiakas voi lähettää tarjouspyynnön
  (liidi) rakenteellisesti mahdottomasta mallista. Tuotanto ei vapaudu (production_blocked pysyy; probe ok), joten
  vaikutus on lähinnä liidin laatu ja D-011-linjauksen epäjohdonmukaisuus.
- Korjaus: sovella upotuksessa samaa `AI_DENIED_ARGS`-estoa (`policy.denied_args(name, "customer")`) kuin chatissa tai
  lisää `allow_exterior`/`keep_roof_outline` upotuksen sallittujen työkaluargumenttien poissulkulistaan.

### SEC-050 (matala; stagingissa keskitaso) demo-login ilman rajoitinta
- Tiedosto: `services/api/app/routers/auth.py:104-124`. `login_limiter.check("demo:"+email, ip)` vain tarkistaa;
  `failed()`/`hit()` ei koskaan kutsuta, joten rajoitus ei koskaan lauea (probe
  `test_demo_login_is_not_throttled_and_floods_audit_log`, xfail: 150 peräkkäistä kutsua → 150 × 200).
- Vaikutus: jokainen kutsu = kantakirjoitus (audit `auth.demo_login`, commit) + uusi omistajan JWT. Anonyymi voi täyttää
  audit-lokin ja kuormittaa kantaa (audit-taulu on vain-lisättävä, ei siivota).
- Korjaus: oma ikkunarajoitin demo-kirjautumiselle (esim. 30/h/IP); älä kirjoita audit-riviä jokaisesta kutsusta
  (tai tiivistä: yksi rivi/IP/min).

### SEC-051 (riski, dokumentoitava) Julkinen staging omistajana: mitä anonyymi voi tehdä
Probe `test_demo_token_is_full_owner_pii_and_cost_exposure_documented` (läpäisee = riski olemassa): demo-token on
täysi `owner` valmistajaorganisaatiossa (`omistaja@lappilog.local`). Kuka tahansa, joka tietää web-osoitteen:
1. **Henkilötiedot**: lukee `GET /api/leads` ja `/api/leads/{id}` (nimi, sähköposti, puhelin, tonttikunta) kaikista
   julkisen konfiguraattorin kautta saapuneista tarjouspyynnöistä; staging on julkinen ja `/rakenna` on käytössä
   oletusvalmistajalle, joten oikeat kävijät voivat jättää oikeita tietoja. Poistaminen: `DELETE /api/leads/{id}`.
2. **Sisäiset kustannukset ja katteet**: omistajana `can_see_internal` → hinnasto, tarjousten kate ja kustannukset.
3. **Datan muokkaus/poisto**: projektit (DELETE), hinnasto, brändäys, logo, upotus- ja konfiguraattoriasetukset
   (esim. `configurator_show_prices=false`, `allowed_origins`), tarjousten tilat, tilaukset.
4. **AI-chat-kustannus**: `AI_DAILY_MESSAGES_PER_ORG` 200/vrk, 10/min/käyttäjä, `AI_MAX_TOOL_ROUNDS` 8, `max_tokens`
   16 000 → enintään noin 1 600 Claude-kutsua/vrk kunnes kiintiö täyttyy (kaikilta yhteensä; palvelunesto oikeille
   testaajille). Staging käyttää oikeaa `ANTHROPIC_API_KEY`:tä (Key Vault) jos `usesClaude`.
5. **Kutsut/käyttäjät**: kutsujen luonti (`INVITATIONS_PER_HOUR_PER_ORG`-raja). Sähköpostilähetystä ei ole
   toteutettu (kutsu tuottaa vain tunnisteen), joten ulospäin lähtevää postia ei synny.
6. **Tuotantovapautus**: tuotantotyön luonti ja vapautus ovat omistajan oikeuksia, mutta `production_blocked` /
   validointiestot (puuttuvat valmistajatiedot, STRUCTURE_SIZING_REQUIRED) pysyvät voimassa; staging ei ole kytketty
   koneisiin (CLAUDE.md §9). Riski on datan saastuminen, ei fyysinen valmistus.
7. Lisäksi: OpenAPI `/docs` on julkinen stagingissa (`docs_enabled` = APP_ENV != production), demo-login ohittaa
   tilin brute force -lukituksen (avain `demo:`+email; tarkoituksellinen), ei sähköpostivahvistusta (ei vaadita
   salasanakirjautumisessakaan).
- Suositukset: (a) pidä stagingin tietokanta ilman oikeita henkilötietoja ja merkitse konfiguraattori
  "testiympäristö" -bannerilla, jotta kävijä ei jätä oikeaa yhteystietoa; (b) estä demo-omistajalta vähintään
  liidien luku/poisto ja AI-kutsut (erillinen `demo`-rooli tai `DEMO_READONLY`), tai suojaa staging
  (IP-allowlist / Azure Front Door / helppo jaettu linkki-salasana) omistajan valinnan mukaan; (c) rajoitin (SEC-050);
  (d) AI-kiintiö stagingille erikseen (esim. 30/vrk).

#### Tuotantoon pääsyn estot (todettu, kunnossa)
- `config.py:126`: `DEMO_AUTOLOGIN and APP_ENV == "production"` → ValidationError käynnistyksessä; kaikki totuusarvot
  (True/"true"/"1"/"yes"/"on"/"TRUE") ja ympäristömuuttujapolku testattu.
- `APP_ENV` on `Literal[dev,test,staging,production]`: "Production", "PRODUCTION", "prod", "production " tai tyhjä →
  käynnistysvirhe (ei hiljaa ei-tuotanto). Dockerfile-oletus `APP_ENV=production`; docker-compose = dev ilman
  DEMO_AUTOLOGINia; mikään `.github`-työnkulku ei aseta DEMO_AUTOLOGINia.
- `auth.py`: käsittelijä tarkistaa `APP_ENV == production` itsekin (puolustus syvyydessä, probe ok); `/demo` palauttaa
  `enabled:false`.
- `infra/apps.bicep`: molemmat DEMO-rivit ovat `concat(isProd ? [] : [ … ])` -lohkossa; `main.bicep`
  `@allowed(['staging','production'])` estää kolmannen arvon (esim. "prod" → isProd=false). Rajoitus: Bicep-mallia voi
  ajaa myös käsin; staging-parametrilla ajettu malli tuotanto-RG:hen aktivoisi demon **ja** APP_ENV=staging. Suositus:
  `_deploy.yml`:ään tarkistus, että RG-nimi vastaa `environmentName`-parametria, ja tuotanto-RG:hen Azure Policy.

### BUG-057 (matala) Esimerkkimerkintä kaikki-tai-ei-mitään
- Tiedosto: `services/api/app/services/configurator.py:459`; `engine/logengine/costs/calc.py:414`. Hinnaston ylätaso
  `is_example: true` → jokaisen asiakashinta-arvion `is_example` on aina true (ja yleiskulurivi on aina esimerkki).
  Merkintä on siis konservatiivinen ja **oikein** myös sekahinnoilla (Puumesta-rivit `is_example:false` + liimapuu,
  ristikot, kiinnikkeet, "Katto ilman kantavaa rakennetta" 57 €/m² -esimerkki): kokonaisuus on esimerkki, kun yksikin
  rivi on. Tarjous (`quotations.py:171`) kantaa liput rivitasolla (`is_example_price`), `contains_example_prices` = any,
  hyväksyntä vaatii kuittauksen (probe `test_quotation_with_structure_...` läpäisee: 409 EXAMPLE_PRICES).
- Puute: asiakas ei näe, mitkä ryhmät/rivit ovat julkisia vähittäishintoja ja mitkä esimerkkejä (probe
  `test_customer_price_shows_which_groups_contain_example_prices`, xfail). Kun Vaaran hinnasto vahvistuu ja ylätaso
  kääntyy false:ksi, huomautus riippuu kokonaan rivilippujen oikeellisuudesta: tällöin yksittäinen
  oletushintarivi (`EXAMPLE_ITEM_DEFAULTS`, `EXAMPLE_ROOF_EXCL_STRUCTURE`, `fallback`) pitää lipun true;
  `_component_line` hinnaton rivi → `is_example_price=False` mutta summa 0 (näytetään "tarjouksella", ok).
- Korjaus: palauta `groups[].is_example` (any rivi) ja näytä UI:ssa; lisää testi, joka varmistaa
  `contains_example_prices=true` aina kun jokin rivi tulee fallback/esimerkkiosiosta.

### BUG-058 (matala) Ei uskottavuusvaroitusta palkin jänteelle/sijainnille
- Tiedosto: `engine/logengine/structure.py` (palkkien validointi). `add_beam` 30 m, gl30c-90×270, alkaen rakennuksen
  sisältä ja päättyen 24 m rakennuksen ulkopuolelle, tuottaa täsmälleen samat huomautukset kuin 6 m palkki
  (`STRUCTURE_SUPPORT_MISSING`, `STRUCTURE_SIZING_REQUIRED`). Sama `top_z_mm=1500`-palkille (kulkukorkeus). Tuotanto estyy
  joka tapauksessa (SIZING_REQUIRED), joten turvallisuusvaikutus on pieni; asiakashinta ja tarjous kuitenkin
  hinnoittelevat 30 m liimapuun (esimerkkihinta) ilman huomautusta (xfail
  `test_absurd_beam_span_has_plausibility_warning`).
- Korjaus: varoitus (STRUCTURE_BEAM_SPAN_UNUSUAL / BEAM_OUTSIDE_BUILDING) kun pituus > pienin sallittu
  jänne-kirjastoarvo tai pää > X mm ulkomitoista; kun kirjastoon tulee `max_length_mm`, käytä sitä.

### BUG-056 (info) Puumesta-hintojen nimet vs. tuotteet
- `pricing.json structure`: avain `boards-23x100` ← tuote "Raakaponttilauta 23×95", `counter-battens-22x50` ← "Koolausrima
  21×48", `c24-48x223` ← "48×222, havu" (kirjasto 48×223, kuusi). Arvot €/m² ja €/jm: määrä on oikein vain jos
  laudoituksen peittoleveys ja jakoväli vastaavat tuotteen oikeaa mittaa (95 mm vs 100 mm; ponttilaudalla peittoleveys on
  yleensä pienempi kuin nimellisleveys → mahdollinen aliarvio muutaman %). Kirjaa OPEN_QUESTIONS (OQ-ST-xxx).
- ALV-muunnos tarkistettu laskemalla (`vähittäishinta / 1,255`, 9 riviä): kaikki täsmäävät 2 desimaaliin (virhe ≤ 0,011 €);
  pyöristysvirhe enintään 0,8 % (koolaus 0,49 vs 0,4861; aluskate 0,76 vs 0,7554 = rulla 56,90 €/60 m²). Probe läpäisee.
  Oletus "verkkokaupan hinta sisältää ALV 25,5 %" on kirjattu mutta vahvistamatta (kuluttajahinta; Puumesta voi ilmoittaa
  ammattilaishintoja alv 0 %); liput `retail_published`/`is_example:false` tarkoittavat vain "julkinen hinta", eivät
  sopimushintaa – siksi hinnaston yläotsikko ja tarjouksen EXAMPLE_PRICES-huomautus on pidettävä, kunnes toimittaja
  vahvistaa.

### BUG-059 (info) Fraktiomitat konfiguraattorissa
- `PATCH /session/config {"params":{"width_mm":5000.123456789}}` → 200 ja tallentuu sellaisenaan (probe
  `test_cfg_fractional_params_...`). Jokainen arvo on oma spec_hash ja kylmä hinta/delta-laskenta. Kylmät kustannukset
  mitattu (L-sauna 12 000 × 10 000 × 3 200): muutos 0,26 s, delta-vaihe "profile" 1,44 s, "template" 0,58 s; 2 samanaikaista
  CP-SAT-paikkaa (`HEAVY_COMPUTE_CONCURRENCY`), odotus 20 s → 503 BUSY. Deltat eivät kuluta session elinikäistä kattoa
  (vain 60/min), joten yksi sessio voi pitää kaksi laskentapaikkaa varattuna; 10 sessiota/h/IP. Rajattu mutta
  merkittävä: ehdotus pyöristää mitat 1 mm:iin (`round`) ja laskea deltoihin globaali (org-kohtainen) laskentabudjetti.

## Kunnossa todettu

### Kuluttajakonfiguraattori
- **Luottamusraja** (probe `test_cfg_all_public_responses_free_of_internal_data`, `..._quote_request_snapshot_...`): options,
  session create, state, change (4 muutosta), undo/redo, price, deltat (kaikki 7 vaihetta), share create/get, quote-request
  sekä virhevastaukset (401/404/409/422) skannattu rekursiivisesti avaimista (cost, margin, internal, overhead,
  unit_price, bar_price, raw_material, supplier, cutting, waste, FORBIDDEN_KEYS) ja merkkijonoarvoista
  (margin, yleiskulu, aihiohinta, Traceback, polut). Ei osumia. Liidille tallentuva `price_estimate`/`configuration`
  asiakastasoa. Aihiohintaa ei johdettavissa suoraan: ryhmäsummat sisältävät katteen ja yleiskulu jaetaan ryhmille.
- **show_prices=false**: kaikissa 11 pinnassa (options, create, state, change, undo, price, share GET, deltat) ei
  yhtään summa-avainta; `price = {show_prices:false, available:false, reason:PRICES_HIDDEN}`, deltat `items: []`,
  `price_from` null; tarjouspyyntö toimii ja liidi saa hinta-arvion vain myyjälle. Info: `/options` on `Cache-Control:
  public, max-age=60` → hintojen piilotuksen jälkeen jaettu välimuisti voi näyttää `price_from` enintään 60 s.
- **Determinismi**: sama konfiguraatio kolmessa sessiossa kylmin välimuistein → identtinen hinta-JSON; kaksi erillistä
  prosessia eri `PYTHONHASHSEED`-arvoilla (0, 1234) ja CPU-kuormassa (yksi hukkasilmukka/ydin) → identtinen kustannus +
  katkaisusuunnitelma kaikille 12 pohjamallille ± rafters. `CONFIGURATOR_CUTTING_TIME_LIMIT_S` menee CP-SAT:n
  `max_deterministic_time`-parametriksi (yksi säie, siemen 1); seinäkelloturvaraja 60 s ei normaalisti lauea.
  Hintavälimuistin avain sisältää aikarajan.
- **Jaettu linkki**: 12 merkkiä × 31 merkistöä ≈ 2^59, `secrets.choice`, kannassa vain SHA-256; organisaatiorajattu
  (toisen org:n slug → 404, myös `POST /sessions share_code`), 180 vrk TTL, vanhentunut → 404, väärän muotoiset
  koodit → 404 (ei 500), 10/sessio, 20/h/IP, 2000/vrk/org. Info: tiiviste on suolaamaton (`cfg-share:`+koodi); 2^59
  riittää verkkohyökkäystä vastaan (100 pyyntöä/min), mutta kannan vuodon jälkeen offline-arvaus on mahdollinen
  GPU-klusterilla; HMAC palvelimen salaisuudella poistaisi tämän (matala, ei toimenpidettä pakko).
- **Syötevalidointi** (38 raakarunkoa mukaan lukien NaN, ±Infinity, 1e999, -0.0, bool, merkkijono, null, lista, 0, negatiivinen,
  1e308, tuntematon parametri, liian pitkä avain/arvo/ref, SQL-merkkijono, `confirm_*`/`allow_exterior`/`snow_load_*`
  kaikissa tasoissa, moduuliaskelen rikkominen katos/konehalli): kaikki 200 tai 422, ei 500; `confirm_*` aina 422
  (`In` kieltää lisäkentät). Jokainen pohjamalli min/max-mitoilla: ei 500, hinta saatavilla.
- **Tarjouspyynnön suostumus**: `consent` StrictBool: puuttuu, false, null, "true", 1, "yes" → 422 eikä sessio lukitu;
  menneisyyden toimituskuukausi 422; toinen pyyntö samasta sessiosta 409.
- **XSS**: ei `dangerouslySetInnerHTML`/`innerHTML` konfiguraattorikomponenteissa eikä /rakenna-sivuilla; brändi ja
  tuotenimet renderöidään Reactin tekstinä; `style={{background: hex}}` vain kirjaston heksoista; JSON-vastaukset
  `application/json`.
- **Kiintiöt/DoS**: sessiot (IP/h, org/vrk, origin/vrk), muutoskatto 300 + 60/min, deltat 60/min, ehdokasraja 80,
  kylmä delta ≤ 1,5 s mitatuilla suurilla malleilla (ks. BUG-059). Istunto- ja origin-eristys (toisen org:n slug 401,
  toinen origin 403).
- **Web**: `proxy.ts` — slug-regex, `encodeURIComponent`, fail closed `frame-ancestors 'none'`; `/rakenna` (ilman slugia)
  ei ole upotettavissa.

### Kantavat rakenteet ja hinnat
- **§17-testirakennus ennallaan**: spec_hash `34a560d231ab…` = golden; 4 ulkoseinää + 1 väliseinä, 1 ovi + 4 ikkunaa, harja 30°;
  ei `structure`-/`columns`-/`beams`-avaimia kanonisessa JSONissa → vanhat hashit eivät muutu (spec_hash-yhteensopivuus).
  Info: `set_roof_structure rafters → none` ei palauta alkuperäistä hashia (`roof.structure={system:none,…}` jää);
  deterministinen mutta kaksi esitystä "ei rakennetta".
- **Determinismi**: rakennemalli (3 järjestelmää + pilari + palkki) identtinen 3 prosessissa eri hash-siemenillä; sama
  syöte → sama hash/malli; jäsenjärjestys = syöttöjärjestys (id:t).
- **Ääriarvot**: 60 pilaria ja 60 palkkia sallittu, 61. hylätään; nolla/negatiivinen korkeus, NaN, Inf, ±1e9/1e12,
  tuntematon/väärä poikkileikkaus, tyhjä/liian pitkä id, 50 mm palkki, 11 tukea → VALIDATION_ERROR; 60 pilarin hinta
  laskettavissa (rivit ≥ 0). 2304 mallikombinaatiota (12 mallia × min/max-mitat × kattotyypit × 4 järjestelmää) ilman
  poikkeusta; hylkäykset laillisia (orret tasakatolle, L-sauna ei pulpettia).
- **§14**: kaikki rakennetyökalut (set_roof_structure, add_column, add_beam, update/remove_structural_member) laskevat
  statuksen (structural_approved, manufacturing_approved, customer_approved, released_to_production) → draft ja
  kirjaavat "Hyväksynnät mitätöity"; `production_blocked` aina (STRUCTURE_SIZING_REQUIRED, TRUSS_DESIGN_BY_MANUFACTURER);
  lumikuorma ilman käyttäjän syöttöä `missing`, vain FI-joukon arvot (2, 2,5, 2,75, 3, 3,5) + pakollinen lähde; AI-chat
  (molemmat kanavat) ja upotus eivät voi asettaa lumikuormaa (`ARG_NOT_ALLOWED`); pilarit/palkit eivät kuulu upotukseen
  (403 FORBIDDEN) eikä konfiguraattoriin.
- **Puumesta-hinnat**: 9 riviä, ALV-muunnos oikein (ks. BUG-056), lähde+pvm+huomautus jokaisella; esimerkkirivit
  (66×198, 75×225, GL30c, ristikot, kiinnikkeet) `is_example:true`.
- **Uudet pohjamallit**: katos/varasto/konehalli 2,4 m askel: väärä askel hylätään (moottori ja API), kelvollinen läpi;
  remove_wall `keep_roof_outline` vaatii `allow_exterior`in ja ulkoseinän; AI-chat ei voi käyttää polkua; avoin
  ulkokehä pysyy `production_blocked`ina. (Upotus: BUG-055.)

## Testitulokset (2026-12-13)

Ajot (Postgres 55432, kannat `lappilog_qa6`, `lappilog_qa6_mig`):

| Komento | Tulos |
|---|---|
| `cd services/api && … .venv/bin/python -m pytest -q tests/qa_probes/test_qa6_configurator_structure.py` | 32 passed, 4 xfailed (40 s) |
| `cd engine && .venv/bin/python -m pytest -q tests/test_qa6_structure.py` | 39 passed, 1 xfailed |
| `cd engine && .venv/bin/python -m pytest -q` (koko sarja) | 1061 passed, 1 xfailed (138,6 s) |
| `cd services/api && … .venv/bin/python -m pytest -q` (koko sarja) | 738 passed, 4 xfailed (515 s); lähtötaso 693 + 32 + 4 + toisen agentin lisäykset; ei vieraita rikkoutuneita testejä |

## Korjausehdotukset (priorisoituna)
1. BUG-055: upotuksen argumenttiestoon `AI_DENIED_ARGS` (allow_exterior, lumikuorma-kentät) tai poistetaan lippu
   upotuksen skeemasta (`_embed_schema`); käännä probet normaaleiksi.
2. SEC-050/051: demo-loginin rajoitin; stagingin tietosuoja (ei oikeita liidejä, banneri), demo-omistajan oikeuksien
   rajaus tai pääsynrajaus; AI-kiintiö stagingille; `_deploy.yml`-tarkistus RG ↔ environmentName.
3. BUG-057/058/059/056: ryhmäkohtainen esimerkkilippu; palkin uskottavuusvaroitus; mittojen pyöristys/laskentabudjetti;
   Puumesta-tuotteiden mitat OPEN_QUESTIONSiin (peittoleveys, alv-oletus).

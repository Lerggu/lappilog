# QA- ja tietoturvakatselmointi: komponenttikirjastot ja vaihe 3 (commitit 250c489, e954133)

Päiväys 2026-12-13 · katselmoija qa-engineer (riippumaton) · lähdekoodia ei muokattu.
Numerointi jatkaa: BUG-023… ja SEC-035… (edellinen: BUG-022, SEC-034).
Tarkastetut: `engine/logengine/{components,fittings,finishes,templates,ops}.py`, `services/api/app/{auth.py,ratelimit.py,services/portal.py,services/sales.py,routers/portal.py,routers/sales.py,routers/components.py,ai/sim_components.py}`, migraatio 0004, `manufacturers/components/*.json`.
Toistoskriptit: `e2e/test_qa3_phase3.py` (dokumentoi nykytilan; ajo-ohje tiedoston alussa), käsinlaskentaskriptit `/tmp/qa3/*.py` (tulokset alla).

## Testitulokset (todelliset luvut)

| Komento | Tulos |
|---|---|
| `cd engine && .venv/bin/pytest -q` | **822 passed** (103,8 s) |
| `cd services/api && TEST_DATABASE_URL=…/lappilog_qa3 TEST_MIGRATION_DATABASE_URL=…/lappilog_qa3_mig .venv/bin/pytest -q` | **438 passed, 1 warning** (199 s) |
| `PYTHONPATH=tests .venv/bin/pytest -p conftest ../../e2e/test_qa3_phase3.py -q` (oma kanta) | **11 passed** (QA-löydöksiä dokumentoivat testit; ne läpäisevät, koska assertoivat nykyisen käytöksen) |

Käsinlasketut tarkistukset (kaikki täsmäsivät koodiin):
- Kiukaan mitoitustilavuus (harvia-legend-150, väli 6–13 m³): huone 2×2 m, katto 2 200 mm → brutto 8,80 m³; ilman ikkunaa 8,80×1,5 = 13,2 > 13 → HEATER_ROOM_VOLUME; katto 2 166 mm → 12,996 → ei varoitusta; 2 167 mm → 13,0005 → varoitus (raja oikein). Ikkuna 1,2×1,2 m huoneessa: 13,2 + 1,44×1,2 = 14,928 → 14,93 (täsmää).
- Suojaetäisyydet: kiuas 530×530, keskipiste (700, 700), sisäpinta 202 → etäisyys 233 mm: etupuoli (vaatimus 500) ja rotaatio 180° takapuoli (250) varoittavat, sivu (200) ei; rajatapaus 200,00 mm ei varoita, 199,9 mm varoittaa (EPS 0,05); kattovara 740+1 000: 1 740 mm ok, 1 739,9 mm varoittaa. Rotaatiot (front=−y, 180° → +y) ja viestien sivut oikein.
- Savupiippu: harja 4 232,1 mm (seinän yläpinta 2 500 + 1 732), piippu x=1 200, harjaan 1 800 mm → lape 2,0785 m → yläpää 4 232,1 + 800 + 207,8 = 5 239,9 mm (täsmää, ero < 0,05 mm); annettu korkeus 0,2 mm alle säännön → CHIMNEY_HEIGHT_LOW.
- Kuullote (§17-rakennus, Valtti 5050, riittoisuus alaraja 8 m²/l, 2 kerrosta): ulkopinta 28 m × 2,5 m + 2 päätykolmiota 2×5,196 m² = 80,39 m², aukot 4×1,44 + 2,1 = 7,86 m² → 72,53 m² × 2 / 8 = 18,13 l (täsmää); pakkaus 2×9 l + 0,225 l ≥ 18,13 l oikein.
- Kate: lappeet 72,746 m² × 1,10 = 80,02 m² (täsmää). Kaltevuusvaroitus ROOF_PITCH_MATERIAL: 6,2° varoittaa, 6,3° ei (kynnys min_pitch_deg 6,3; ks. BUG-028).
- Provisio (`commission_cents`): 1001 × 12,5 % = 125; 1005 × 12,5 % = 126 (125,625); 3 × 50 % = 2; 10 000 × 33,33 % = 3 333; 999 999 999 999 × 100 % täsmällinen; 199 × 0,5 % = 1; 100 × 0,49 % = 0. Jäädytys: sopimuksen muutos 12,5 → 50 % ei muuttanut olemassa olevaa tilausta. Prosenttisyöte 100,01 / −1 / 12,345 / "abc" → 422.
- Pohjamallit: 9 mallia × (oletus, kunkin parametrin min ja max) generoituvat ilman virheitä (engine-error-issueita ei ole), min−1 ja max+1 hylätään siististi (ToolError), generointi deterministinen (sama spec_hash, sama JSON-tuloste). §17-golden ennallaan (testisarjat vihreät). AI ei voi asettaa `confirm_replace` (policy + executor), `create_from_template` ei-tyhjään → 409 CONFIRM_REQUIRED; viewer 403. Simulaattorin sim_components.py ei sisällä kovakoodattuja tuote-id:itä; keksitty/väärän kategorian `product_ref` hylätään jo `add_fixture`-kutsussa.
- Syötteiden rajat: kommentti 2 000/2 001 merkkiä (201/422), `limit` 0/201/abc ja `offset` −1/100001 → 422, `/api/components` kategoria/NaN/inf/liian pitkät → 422, 401 ilman tunnistautumista; `/api/components` 6–10 ms (201 riviä, 132 kB limit=200).
- Ei vuotoja: customer-, viewer- ja jälleenmyyjänäkymistä (portal/*, orders, quote-requests, components, templates, events, versions, model, materials, purchase-orders) ei löytynyt `cost_cents`, `unit_cost_eur`, `margin_*`, `internal_notes`-kenttiä eikä sisäistä huomautusta. R1/R2-jälleenmyyjien IDOR-yritykset (pyyntö, peruutus, projekti, tilaus, raportti, sopimus) → 404/403. Kutsutoken 43 merkkiä (256 bittiä), kannassa SHA-256, kertakäyttö kilpailutilanteessa (6 rinnakkaista → 1×201, 5×410). PRODUCTION_BLOCKED ei ohitettavissa (ack, ylimääräiset kentät → 409/422; start-work, mark-delivered, complete → 409).

---

## Löydökset vakavuusjärjestyksessä

### BUG-023 · keskitaso (luottamusraja, ehdollinen) · Sama projekti jaettuna usealle asiakasorganisaatiolle: asiakkaat näkevät toistensa tiedot ja voivat päättää toistensa tarjouksen
**Toisto** (`e2e/test_qa3_phase3.py::test_shared_project_two_customers_cross_visibility`, `::test_extra_probes`): valmistaja kutsuu asiakkaat A ja B (`project_id` sama) → A kommentoi → tarjous lähetetään → tilaus luodaan (`customer_name`, `delivery_address`, `notes`) ja vahvistetaan.
**Odotus:** B ei näe A:n kommentteja, tilausta, toimitusosoitetta eikä voi hyväksyä/hylätä A:lle osoitettua tarjousta (PHASE3 luottamusraja 3: kaikki portaalikyselyt rajataan `customer_org_id`:llä; asiakas näkee "omat tilaukset/toimitukset").
**Todellinen:** B näkee A:n kommentit (`author_name` + organisaatio), A:n tilauksen osoitteineen (`{'katu': 'A-tie 1', 'kaupunki': 'Oulu'}`), nimineen ja huomautuksineen (`GET /api/orders`), ja `POST /api/portal/projects/{id}/quotations/{qid}/accept` palauttaa 200 B:lle.
**Missä:** `services/api/app/services/sales.py:591-608` (`list_orders` asiakashaara: `Order.project_id IN shared` – ei rajaa tilauksen omistavaan asiakkaaseen; orderilla ei ole `customer_org_id`-saraketta), `sales.py:610-625` (`load_order_for_viewer`), `routers/portal.py:118-146` (`_load_visible`/`portal_quotations`: kaikki lähetetyt tarjoukset projektilla), `services/portal.py:366-376` (`list_comments`: ei rajausta kirjoittajaorganisaatioon).
**Korjaus:** (a) tilaukselle ja tarjouspyynnölle `customer_org_id` (tarjouspyynnön `requester_org_id` → tilaus) ja asiakashaarat rajataan siihen; (b) tarjous sidotaan asiakasorganisaatioon (`quotations.customer_org_id`) tai estetään samaan projektiin useampi aktiivinen jako (`ProjectShare` 1 aktiivinen/projekti); (c) kommentit: `visible_to_org_id`/kirjoittajasuodatus. Vähintään dokumentoi rajoite ("yksi asiakas per jaettu projekti") ja estä toinen jako `_upsert_share`:ssa.

### SEC-035 · keskitaso · Kutsun `EMAIL_IN_USE` paljastaa tilien olemassaolon ja kutsuja voi esirekisteröidä tilin osoitteelle, jota ei omista
**Toisto** (`test_inviter_can_enumerate_and_preregister_accounts`): valmistajan designer/owner luo kutsun osoitteelle X ja hyväksyy sen itse (token tulee luontivastauksessa).
**Odotus:** kutsun sähköposti on varmennettu vastaanottajalle toimitetulla linkillä; kutsun tekijä ei voi päätellä muiden tilejä.
**Todellinen:** (1) Olemassa oleva osoite → 409 `EMAIL_IN_USE`, uusi → 201: kuka tahansa kutsuja (30 kutsua/h/org, orgeja voi olla useita) luetteloi järjestelmän käyttäjät. (2) Tuoreelle osoitteelle kutsuja valitsee salasanan ja saa kirjautumisen (`/auth/login` 200) → tili osoitteelle, jonka haltijaa ei ole varmennettu (tilin kaappaus etukäteen; oikea haltija saa myöhemmin `EMAIL_IN_USE`). Salasanan palautusta ei ole.
**Missä:** `services/api/app/services/portal.py:206` (EMAIL_IN_USE), `routers/portal.py:55-70`, `services/portal.py:~120-170` (create_invitation) (token palautetaan kutsujalle, ei lähetetä vastaanottajalle).
**Korjaus:** ennen tuotantoa sähköpostivarmennus/linkin toimitus vain vastaanottajalle (PHASE3 rajaus "ei sähköpostia" estää tämän); väliaikaisesti: yhtenäinen vastaus (ei erillistä `EMAIL_IN_USE`-koodia, pelkkä "kutsua ei voi hyväksyä"), hyväksyntä vaatii kertakäyttöisen vahvistuskoodin, jonka kutsuja ei näe, ja kutsujan hyväksymäyritykset omalla tokenillaan estetään (`accepted_by != invited_by`-tarkistus ei riitä, mutta nostaa kynnystä). Kirjaa OPEN_QUESTIONS.md:hen (ulkoiset käyttöoikeudet, §22).

### BUG-024 · matala–keskitaso · Tilauksen `notes` näkyy asiakkaalle; sisäiselle huomautukselle ei ole kenttää
**Toisto** (`test_order_notes_visible_to_customer`): `POST …/order {"notes": "SISAINEN: …"}` → vahvistuksen jälkeen `GET /api/orders/{id}` asiakkaana palauttaa `notes`. Samoin `order_events.note` (vahvistus-/peruutushuomautukset) ja `shipment.tracking_note`.
**Odotus:** tilauksella eriteltävä asiakkaalle näkyvä ja sisäinen huomautus (kuten tarjouksella `notes`/`internal_notes`, D-011); PHASE3: "asiakkaalle näkyvä historia".
**Todellinen:** yksi `notes`-kenttä, jonka `order_json` palauttaa kaikille variantille (`base`). Henkilökunta ei voi tietää, että teksti on asiakkaan nähtävissä (API.md rivi 333 ei kerro).
**Missä:** `services/api/app/services/sales.py:533-550` (`order_json` base), `routers/sales.py` (`OrderIn.notes`).
**Korjaus:** nimeä `customer_notes` (näkyy) ja `internal_notes` (vain `internal`-variantti), tai poista `notes` customer/reseller-variantista; dokumentoi kenttä `OrderActionIn.note`-historiassa.

### SEC-036 · matala (tunnettu, SECURITY.md:64) · X-Forwarded-For-huijaus ohittaa kutsun hyväksynnän IP-rajan
**Toisto** (`test_invite_accept_rate_limit_bypass_with_xff`): raja asetettu 3:een; 8 virheellistä yritystä eri `X-Forwarded-For`-arvoilla → kaikki 404, ei yhtään 429.
**Odotus:** 20/15 min/IP → 429 (PHASE3).
**Todellinen:** `_client_ip` ottaa otsakkeen ensimmäisen arvon (`routers/auth.py:30-35`); asiakas kontrolloi sitä. Token on 256-bittinen, joten käytännön riski on pieni, mutta sama heikkous koskee kirjautumisen IP-rajaa (sähköpostikohtainen lukitus toimii).
**Korjaus:** käytä ingressin lisäämää viimeistä luotettua osoitetta (oikeanpuoleisin / luotettavien proxyjen määrä konfiguroitavaksi), tai rajoita myös tokenittomasti (koko järjestelmän globaali virhekynnys).

### BUG-025 · matala · Tarjouspyynnön duplikaattitarkistus ei ole atominen
**Toisto** (`test_extra_probes`, "QR dup race"): 5 rinnakkaista `POST /api/quote-requests` samasta omasta projektista samalle valmistajalle → viisi 201-vastausta, valmistajan jonossa 5 pyyntöä ja 5 projektikopiota (ALREADY_REQUESTED ohitetaan).
**Odotus:** 1×201, loput 409 `ALREADY_REQUESTED`. **Missä:** `sales.py:81-160, 162` (`_open_duplicate` ennen lisäystä, ei lukitusta eikä uniikkiindeksiä). Rajoitin 10/h/käyttäjä rajaa vahingon.
**Korjaus:** lukitse lähdeprojekti (`SELECT … FOR UPDATE`) tai osittainen uniikkiindeksi `(requester_org_id, organization_id, source_project_id) WHERE status <> 'closed'`.

### BUG-026 · matala · Rinnakkainen kutsun hyväksyntä samalle sähköpostille eri organisaatioiden kutsuilla → IntegrityError (500)
**Toisto** (`test_accept_race_same_email_two_orgs`): kaksi valmistajaa kutsuu saman sähköpostin, 4 rinnakkaista hyväksyntää → vastaukset 201, 409, 410 ja käsittelemätön `IntegrityError` (users.email unique).
**Odotus:** 409 `EMAIL_IN_USE`. **Missä:** `services/portal.py:~206-215` (tarkistus ja INSERT eri hetkinä; vain kutsurivi lukitaan). **Korjaus:** nappaa `IntegrityError` → 409 (rollback), tai `pg_advisory_xact_lock(hash(email))`.

### BUG-027 · matala · Kommenteilla ei nopeusrajaa; 1 000 kommentin kattoa voi käyttää viestikanavan tukkimiseen
**Toisto** (`test_extra_probes`): asiakas lähettää 30 kommenttia peräkkäin → 30 × 201. Raja `MAX_COMMENTS_PER_PROJECT = 1000` on yhteinen henkilökunnalle ja asiakkaille → yksi asiakas täyttää ketjun, jonka jälkeen myös henkilökunnan kommentit palauttavat 409 LIMIT (SCALING §3: ei rajaa per käyttäjä).
**Korjaus:** nopeusraja per käyttäjä (esim. 30/h) ja per-kirjoittajaluokan kiintiö (asiakas ≤ 200); henkilökunnan vastaukset eivät saa kuulua asiakkaiden kattoon. **Missä:** `services/portal.py:349-364`, `routers/portal.py:219`.

### BUG-028 · matala (data) · Katteiden `min_pitch_deg` pyöristetty alaspäin (epäkonservatiivinen)
15/34 katetuotteella `min_pitch_deg` < atan(suhde): esim. ruukki-classic 1:9 = 6,34°, tallennettu 6,3; ruukki-trendic 1:7 = 8,13° vs 8,1; tiilikainen 1:4 = 14,04° vs 14,0; kerabit-10-plus 1:10 = 5,71° vs 5,7. Seurauksena kaltevuus, joka on hieman alle valmistajan minimin, ei laukaise `ROOF_PITCH_MATERIAL`-varoitusta (6,3° ei varoita, vaikka 1:9 vaatii 6,34°). Lista: `manufacturers/components/roofing.json`, kentät `min_pitch_ratio`/`min_pitch_deg` (skripti: laske `atan(a/b)` ja vertaa). **Korjaus:** pyöristä ylöspäin 2 desimaaliin (6,34; 8,13; 14,04; 11,31; 5,71) tai johda arvo suhteesta koodissa.

### BUG-029 · matala · Pohjamalli `heater_type=electric` palauttaa hiljaa puukiukaan ja savupiipun
`create_from_template {"template_id": "saunamokki", "heater_type": "electric"}` → kiuas harvia-legend-240-sl + savupiippu (huomautus vain yhteenvedossa "kokeillaan puukiuasta"); speksin parametri jää "electric". Syy: `select_heater` vaatii kaikki suojaetäisyydet tiedossa → vain kolme sähkökiuasta kelpaa (≤10 m³), mallien mitoitustilavuus 10–17 m³. **Missä:** `engine/logengine/templates.py:285-289`. **Korjaus:** palauta virhe/varoitus-issue (`TEMPLATE_HEATER_FALLBACK`, severity warning) tai älä korvaa hiljaa; käyttöliittymän näytettävä huomautus.

### BUG-030 · matala · Perusindeksi puuttuu: `quote_requests.quotation_id`
`on_quotation_event` (accept/reject) ja `create_order` hakevat `QuoteRequest.quotation_id = :id`; migraatio 0004 ei luo indeksiä (vain organization/project/requester ja jono). SCALING §3: jokaiselle listakyselylle indeksi. **Korjaus:** uusi migraatio `ix_quote_requests_quotation_id` (+ RLS-testi ei tarvita; vain indeksi).

### BUG-031 · info (data) · Tuotestatus `verified_from_source` vaikka turva-/mittatietoja puuttuu
10 kiuasta (huum-*, helo-himalaya-*) ja 3 savupiippua (schiedel-permeter-130/150/200) ovat `verified_from_source`, mutta suojaetäisyydet/mitat ovat `null`. Moottori raportoi puutteet (COMPONENT_DATA_MISSING), mikä on oikein, mutta `status` antaa harhaanjohtavan vahvistuksen UI:ssa (vihreä merkki). **Korjaus:** status `partial_from_source` tai UI näyttää `missing`-kentät statuksen vieressä. Samassa: roofing `pisko-missing`, `kattoassa-areco-missing` on tarkoituksella `missing` (ok).

### BUG-032 · info · Pohjamallin työkaluskeema ja todelliset parametrirajat ristiriidassa
`create_from_template`-työkalun JSON Schema sallii `width_mm` 1 000–30 000, mutta malli (rantasauna) hyväksyy 4 200–6 500; ero tulee vasta ajonaikaisena VALIDATION_ERRORina. Ei virhe, mutta AI saa harhaanjohtavan skeeman. **Korjaus:** `list_templates`-vastauksen `params`-rajat mainittava työkalun kuvauksessa tai skeema mallikohtaiseksi.

### SEC-037 · info · Vapaatekstikentät tallennetaan sellaisenaan
Kommentin `body`, kutsun `name`, tarjouspyynnön `message`, tilauksen `notes`, toimituksen `tracking_note` hyväksyvät `<script>alert(1)</script>` (201, palautetaan sellaisenaan). API on JSON, joten palvelin ei ole haavoittuva, mutta `apps/web`-käyttöliittymän on renderöitävä ne tekstinä (ei `dangerouslySetInnerHTML`) ja PDF-viennin on pysyttävä escapetettuna. **Toimenpide:** frontend-agentille tarkistuslista.

---

## Tarkastetut ja kunnossa olevat alueet (ei löydöksiä)
- Kutsutoken: `secrets.token_urlsafe(32)`, vain SHA-256-tiiviste kannassa, 404/410-erottelu vain token-haltijalle, vanheneminen ja peruutus, aiemman avoimen kutsun mitätöinti, org-rajaus (`DELETE /api/invitations/{id}` toisen orgin kutsuun → 404), `expires_days` 1–30, listan sivutus ja `X-Total-Count`. Kutsun luontiraja 30/h/org (palauttaa 429 + Retry-After).
- Tilakoneet: tilaus (draft→confirmed→in_production→delivered→completed; cancel vaatii syyn ja owner-roolin; kielletyt siirrot 409), toimitus (luonti vain confirmed/in_production; peruttu tilaus → toimitukset perutaan), tarjouspyyntö (new→in_progress→quoted→closed; tuplasulku 409), tarjouksen päätös portaalissa (vain customer/owner, viewer 403, STALE/EXAMPLE_PRICES), PRODUCTION_BLOCKED (confirm ja start-work; lokiin `order.confirm.refused`), hankintaluonnoksen mark-sent (owner, approved → sent, STALE, 404 toisen orgin PO; ei ulkoista lähetystä — koodissa ei ole lähetyskutsua).
- Provisio: Decimal + ROUND_HALF_UP, jäädytetty luontihetkellä, epäaktiivinen sopimus → 0 %, jälleenmyyjä ei näe valmistajan raporttia (403), toisen jälleenmyyjän tilaus 404, `commission_pct` 0–100 / 2 desimaalia (DB-check + Pydantic).
- Tilaus ei sisällä kustannuksia (vain net/vat/gross + provisio), variantit customer / reseller / internal erilliset; viewer (valmistaja) saa customer-variantin ilman provisiota.
- Syötteiden rajat: kommentit 2 000 merkkiä, viesti 2 000, listat max 200 / offset ≤ 100 000, toimituksia ≤ 50/tilaus, `planned_date` 2020…+3 v, osoitevalidointi `check_address`.
- Komponenttireitit: vain kirjautuneille (401 muuten), `limit` ≤ 200, kaikki suodattimet rajatut, 404 tuntemattomalle id:lle, hinnat vain julkisina `price_eur`/`price_status`.
- Komponenttikirjaston lataus: 201 riviä, `load_issues` 0, ei toistuvia id:itä; rikkinäiset rivit ohitetaan lenient-latauksessa (testattu engine-testeissä).

## Ehdotetut jatkotoimet (prioriteetti)
1. BUG-023: päätä "yksi asiakas per jaettu projekti" tai lisää `customer_org_id` tilaukselle/tarjoukselle/kommentille (migraatio + RLS/rajaustesti).
2. SEC-035: päätä kutsun toimitus (sähköpostivarmennus) ennen julkista käyttöä; yhtenäistä virhevastaus.
3. BUG-024 ja BUG-025/026: pieniä korjauksia (kenttäjako, lukitus/uniikki, IntegrityError → 409).
4. BUG-028/029/030/031: data- ja migraatiokorjaukset; päivitä BUGS.md ja TEST_RESULTS.md pääagentin toimesta.
5. Lisää korjausten jälkeen regressiotestit (e2e/test_qa3_phase3.py:n QA-A/B/C/E2 -assertiot käännetään).

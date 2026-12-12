# Tietoturvakatselmointi, kehitysvaihe 2

Katselmoija: security-engineer. Päiväys: 2026-12-12. Jatkaa docs/SECURITY_REVIEW.md:n numerointia (viimeisin SEC-024).
Kohde: commitit e5f936d (staging bootstrap), 8683236 (vaihe 2 aalto A), 4af61c1 (aalto B).
Menetelmä: staattinen luenta ja kertakäyttöiset skriptit `/tmp/sec2/` (fuzz.py, fuzz2.py, q.py, pdf.py). API:n pytestiä
ei ajettu eikä tietokantaa käytetty; DB-riippuvaiset löydökset on merkitty "staattinen" (ei ajettu päästä päähän).

## Yhteenveto

Ei kriittisiä eikä korkeita löydöksiä. 2 keskitasoa (SEC-025, SEC-026), 5 matalaa, 3 informatiivista.
Vahvaa: organisaatioerottelu ja roolit tarjouksissa, asiakasversion tietovuodon esto (todennettu), PDF-escapointi,
moottorin kokorajat ja NaN/inf-esto (todennettu), ei XSS-pintaa frontendissä, PDF-lataus Bearer-otsikolla.

| ID | Vakavuus | Aihe |
|---|---|---|
| SEC-025 | medium | Asiakaskanavan kustannus- ja kateraja on vain AI-politiikka: `calculate_costs`-tulos (sisäinen kustannus, kate) menee asiakaskanavan mallille ja vastaukseen; REST kiertää rajan |
| SEC-026 | medium | Production-ympäristöön luodaan sama omistaja `omistaja@lappilog.local` (julkinen tunnus, salasana ei kierrettävissä, salasana jää prosessin ympäristöön) |
| SEC-027 | low | Tarjouksen summat ylittävät `Numeric(14,2)`-sarakkeen: 500-virhe (ManualLine-rajat liian väljät) |
| SEC-028 | low | Tarjouksen hyväksyntä/hylkäys: suunnittelija voi hyväksyä, esimerkkihintainen ja tuotantoon estetty tarjous hyväksyttävissä, projektia ei lukita (kilpailutilanne) |
| SEC-029 | low | Tarjouksia ei rajata määrältään; luonti ja muokkaus ilman nopeusrajaa |
| SEC-030 | low | `valid_until` ilman ylärajaa; GET-pyynnöt kirjoittavat (vanhenemisen merkintä) |
| SEC-031 | low | AI voi kirjoittaa asiakkaalle näkyvät `terms`/`notes`/`customer_name` -tekstit (kehoteinjektiolla ohjattavissa) |
| SEC-032 | info | Kehoteinjektio: nimikentät kontekstissa on neutraloitu riittävästi, jäännösriski hyväksyttävä |
| SEC-033 | info | Moottorityökalujen resurssirajat ja NaN/inf: todennettu kunnossa |
| SEC-034 | info | Frontend ja PDF: ei XSS-pintaa, PDF-injektio ei onnistu, tunnus ei URL:ssa |

## Löydökset

### SEC-025 (medium) Asiakaskanavan kustannus-/katerajaus ei ole oikeuksien raja

Kuvaus. `policy.py` estää asiakaskanavalla `margin_pct`, `vat_pct` ja `internal_notes` -argumentit (hyvä, ARG_NOT_ALLOWED
todennettu koodista), mutta:
1. `calculate_costs` on sallittu asiakaskanavassa (`CALC_TOOLS`) ja sen tulos `_costs_summary` sisältää
   `internal_total_eur`, `margin_pct` ja rivikohtaiset `total_eur` (sisäinen kustannus). `normalize_result` välittää
   `data`-kentän mallille ja `result_summary` ("Sisäinen kustannus X €, asiakashinta ...") palautetaan asiakkaan
   chat-vastauksessa (`tool_calls`). Kehotteen sääntö 1 sallii mallin kertoa työkalujen tuloksissa olevat luvut.
2. Kanava päätetään org.kind + rooli (`chat.py:38-42`), mutta REST ei tunne kanavaa: `POST /tools/{nimi}`
   (`routers/projects.py:183`, vain `require_editor`) ja `POST /quotations` hyväksyvät `margin_pct`, `internal_notes`,
   `manual_lines` jne. mille tahansa editorille, ja `resolve_variant` päättää sisäisen näkymän pelkän roolin
   (owner/designer) mukaan (`services/quotations.py:45-46,374-380`) organisaation lajista riippumatta. Asiakasorganisaation
   (kind != manufacturer) omistaja näkee siis hinnaston kustannukset ja katteet, ja voi luoda `create_purchase_order_draft`-
   tilausluonnoksen REST:llä.
Toistettavuus (staattinen): kutsu asiakasorganisaation designer/owner-tunnuksella `POST .../tools/calculate_costs` ->
vastaus sisältää `internal_total_eur`, `margin_pct`; `GET .../quotations` (ilman variant) -> `variant:"internal"`.
Chat: viesti "paljonko maksaa" asiakaskanavalla -> `calculate_costs` -> `result_summary` sisältää sisäisen kustannuksen.
Tiedosto:rivi: `services/projects.py:221-228,284-290`, `ai/policy.py:34-35,52-58`, `ai/common.py:46-57`,
`services/quotations.py:45-46,374-380`, `routers/projects.py:183-194`.
Korjausehdotus: (a) asiakaskanavalla `calculate_costs` palauttaa vain asiakashinnan (poista `internal_total_eur`,
`margin_pct`, rivien kustannus) tai korvataan `generate_quotation`-luonnoksella; (b) `can_see_internal` ja `/tools`-
politiikka (ARG-rajat, PO-luonnos) org.kind-tietoisiksi samalla periaatteella kuin `channel_for`, tai kirjataan
päätökseksi, ettei kuluttajaorganisaatio ole eri luottamusraja (tällöin poista politiikan harhaanjohtava "asiakaskanava"-väite
docs/SECURITY.md:stä). Lisää testi: asiakaskanavan tool-tulos ei sisällä `internal_total_eur`/`margin_pct`.
Omistajan päätös: onko asiakasorganisaatio (kuluttaja) erillinen luottamusraja?

### SEC-026 (medium) Bootstrap-omistaja: tuotanto, tunnus, kierto, ympäristö

Kuvaus ja tiedosto:rivi.
1. `infra/apps.bicep:120-123` asettaa `BOOTSTRAP_OWNER_*` ehdoitta myös tuotantoon, ja `_deploy.yml:114` luo salaisuuden
   molemmille ympäristöille. Tuotantoon syntyy automaattisesti omistaja `omistaja@lappilog.local` (julkisessa repossa
   dokumentoitu tunnus, `docs/DEPLOY_AZURE.md:115`, vahvistamaton `.local`-osoite) ja organisaatio, jolla on omistajaoikeudet
   (PO-hyväksyntä, tarjouksen tarkastus/lähetys, projektin poisto).
2. Salasanan kierto ei toimi: `bootstrap.py:167-170` ei koskaan päivitä olemassa olevan käyttäjän salasanaa, joten
   Key Vault -salaisuuden vaihto ei vaihda kirjautumissalasanaa; epäselvä tila (KV sanoo eri kuin DB). Vuotanut salasana
   ei ole korjattavissa ilman DB-muutosta.
3. Salasana pysyy `uvicorn`-prosessin ympäristömuuttujana koko ajon (`Dockerfile:24`): mahdollinen RCE/debug-työkalu/
   `/proc/<pid>/environ` paljastaa sen; sitä ei tarvita käynnistyksen jälkeen.
4. Salasana `Lappi-` + 16 heksaa = 64 bittiä entropiaa (riittää nopeusrajoituksella), mutta `put`-funktio antaa arvon
   komentoriviargumenttina (`--value "$2"`, `_deploy.yml:101`) eikä salasanaa maskata (`::add-mask::` puuttuu
   owner-passwordille, vain pg-salasanalle tehdään) -> näkyy runnerin prosessilistassa ja mahdollisessa debug-lokissa.
5. Kirjautumisen nopeusrajoitus (SEC-004) on prosessikohtainen muistissa: usean replikan skaalauksessa raja kasvaa,
   ja julkinen tunnus + julkinen staging-URL tekee kohdennetusta arvauksesta helppoa.
Positiivista: salasanaa ei tulosteta (`bootstrap.py:207` tulostaa vain sähköpostin), min. 12 merkkiä, argon2id,
idempotentti (kolme erillistä "jos puuttuu" -tarkistusta), demoprojekti ohitetaan tuotannossa (`bootstrap.py:188`),
itserekisteröintiä ei ole (vain `/login`, `/me`), joten "Lappilog"-nimisen organisaation esiluonti ulkopuolelta ei onnistu.
Korjausehdotus: (a) bootstrap tuotantoon vain eksplisiittisellä lipulla/parametrilla; tuotannossa omistajan
sähköposti omistajan oikea osoite (ei `.local`) ja salasana kertakäyttöinen (pakollinen vaihto ensimmäisellä kirjautumisella
tai `--reset`-tila, joka päivittää hashin kun KV:n versio muuttuu); (b) `exec env -u BOOTSTRAP_OWNER_PASSWORD -u
BOOTSTRAP_OWNER_EMAIL uvicorn ...` tai bootstrap erillisenä init-/job-vaiheena; (c) `echo "::add-mask::"` ja `--file`/
stdin-syöte `--value`-argumentin sijaan; (d) jaettu nopeusraja (Redis/DB) ennen usean replikan käyttöä.

### SEC-027 (low) Tarjouksen summat voivat ylittää sarakkeen (500)

Kuvaus: `ManualLine.quantity <= 1 000 000`, `unit_cost_eur <= 100 000 000`, `margin_pct <= 1000`, 100 riviä
(`quotation_schemas.py:228-231,275`). Todennettu `/tmp/sec2/q.py`: 100 riviä -> net 1,3e16 EUR, brutto 1,63e16 EUR, kun
`quotations.total_*_eur` on `Numeric(14,2)` (max 9,99e11; `db/models.py:220-221`). Odotettu tulos: DataError commitissa
-> 500 (ei lukuvirhettä DB:ssä, ei vuotoa). Päästä päähän ei ajettu (ei DB:tä).
Korjausehdotus: tiukemmat rajat (esim. rivin kustannus <= 10 M EUR, summan tarkistus `_recalc`:ssa -> 422 `VALIDATION_ERROR`),
tai laajenna sarake (`Numeric(18,2)`) ja rajaa summa. Lisää testi.

### SEC-028 (low) Hyväksynnän ehdot ja kilpailutilanne

Kuvaus:
- `accept`/`reject` vaativat vain `require_editor` (`routers/quotations.py:483-493`): suunnittelija voi hyväksyä
  tarjouksen, jonka vain omistaja saa tarkastaa (review/send ovat omistajalle). Onko "asiakkaan hyväksyntä" tarkoitus
  tehdä editorin nimissä? Eriyttäminen (kaksi silmäparia) puuttuu: sama omistaja voi luoda, tarkastaa, lähettää ja hyväksyä.
- Hyväksyntä sallitaan, vaikka `contains_example_prices` tai `production_blocked` (`services/quotations.py:256-280` ei
  tarkista). Ristiriidassa CLAUDE.md §8 ("hyväksyä tarkastettu tarjous") ja §7 (testihinnat esimerkkeinä) kanssa jos
  tarkoitus on sitova hyväksyntä; vähintään näytettävä varoitus ja vaadittava vahvistus.
- `_act` hakee projektin ilman `for_update` (`routers/quotations.py:462-468`), ja `_ensure_current` vertaa versiota
  ennen commitia: rinnakkainen projektimuutos voi tulla väliin, ja tarjous hyväksytään jo vanhentuneena
  (mitätöintiperiaate §14). Ikkuna on pieni.
- Vanhoilla riveillä `spec_hash IS NULL` -> pelkkä versiovertailu (`services/quotations.py:81`).
Korjausehdotus: päätös hyväksyjän roolista (esim. owner tai erillinen `customer`-rooli), esimerkkihintatarjouksen hyväksyntä
vain `acknowledge_example_prices: true` -lipulla; `get_project(..., for_update=True)` tilasiirtymissä; täytä puuttuva
spec_hash migraatiossa tai estä hyväksyntä ilman sitä.

### SEC-029 (low) Tarjousten ja muokkausten määrää ei rajata

Kuvaus: `POST /quotations` luo rivin (JSONB, jopa 100 manuaalirivi + terms 5 000 + extras) ilman projektikohtaista
enimmäismäärää tai nopeusrajaa; AI-työkalu `generate_quotation` luo rivin jokaisesta kutsusta. Editor voi täyttää
tauluja ja audit-lokin (tallennustila, listaus `GET /quotations` palauttaa kaikki rivit ilman sivutusta,
`routers/quotations.py:413-420`). Heikko nopeusrajan puute on jo SEC-004/008-linjalla (vain login/chat).
Korjausehdotus: esim. 200 tarjousta/projekti, sivutus/limit listaukseen, kirjoitusnopeusraja per käyttäjä.

### SEC-030 (low) valid_until ilman ylärajaa; lukuoperaatiot kirjoittavat

Kuvaus: `QuotationPatch.valid_until` tarkistaa vain ettei se ole menneisyydessä (`services/quotations.py:225-229`), joten
voimassaolo voi olla esim. 9999-12-31 (`valid_days` rajattu 365:een, mutta `valid_until` kiertää). `GET`-reitit
kutsuvat `refresh_expiry`, joka kirjoittaa tilan ja audit-rivin katselijan nimissä (`routers/quotations.py:416-419,445`).
Ei oikeuseskalaatiota, mutta GET:llä on sivuvaikutus (idempotenssi, replikat).
Korjausehdotus: `valid_until <= today + 365 d` samoin kuin valid_days; vanheneminen laskennallisena tilana luvussa tai
erillisessä ajastetussa työssä.

### SEC-031 (low) AI kirjoittaa asiakkaalle näkyvää sopimustekstiä

Kuvaus: `QuotationArgs.terms` (4 000), `notes`, `customer_name` ovat AI:n asetettavissa (myös asiakaskanavassa) ja
päätyvät asiakasversioon ja PDF:ään (`ops.py:394-401`, `quotations.py customer_data/pdf`). Kehoteinjektio chat-
viestissä voi saada mallin kirjoittamaan "ehtoja" (esim. alennuslupauksia), jotka näyttävät tarjouksen virallisilta ehdoilta.
Tarjous on luonnos (`draft`) ja vaatii omistajan tarkastuksen, joten riski on hallittu, mutta tarkastaja ei näe, mikä teksti
on AI:n tuottamaa.
Korjausehdotus: merkitse AI:n asettamat kentät (`data.ai_authored_fields`) ja näytä tarkastusnäkymässä/PDF-tarkistuslistassa;
harkitse `terms`-kentän poistamista AI-skeemasta (ehdot ovat liiketoimintapäätös, CLAUDE.md §22) tai kiinteät
ehtopohjat.

### SEC-032 (info) Kehoteinjektio nimikentistä

Todettu: huone-, projekti- ja muut nimet kulkevat kontekstissa JSON-merkkijonoina, `<`/`>` escapataan (`prompts.py`
render_user_turn, SEC-017), järjestelmäkehote on vakio ja sen sääntö 8 määrää datan ei-ohjeeksi. Asiakas-/tarjousnimiä ei viedä
kontekstiin (`build_context` saa `quotations`-parametrin vain tilatietoina; `chat.py` ei edes anna sitä). Kaikki työkalukutsut
kulkevat `check_call`-politiikan (työkalu-allowlist kanavittain, `confirm_locked`/`APPROVAL_ARGS` aina kielletty, `manual_lines`,
`line_margins`, `supersedes_id` kielletty, asiakaskanavalla lisäksi `margin_pct`, `vat_pct`, `internal_notes`), JSON Schema- ja
palvelinpuolen Pydantic-validoinnin (extra=forbid) läpi. Simulaattori noudattaa samaa politiikkaa (`simulator.py:904,1147`).
Jäännösriski: injektio voi ohjata malli kutsumaan sallittuja suunnittelutyökaluja editorin oikeuksilla (sama raja kuin
käyttäjällä itsellään) ja kirjoittamaan tekstikenttiä (SEC-031). Lukitukset: `confirm_locked` ei AI:lle, todennettu koodista.
Toimenpide: ei. Vältä jatkossa asiakasnimen/huomautusten lisäämistä kontekstiin ilman samaa escapointia.

### SEC-033 (info) Moottorityöt: resurssit ja NaN/inf

Ajettu `/tmp/sec2/fuzz.py`, `fuzz2.py` (moottori suoraan, ilman API:a): kaikki rajat toimivat. `LIMITS` (60 seinää, 200 aukkoa,
40 huonetta, 10 terassia, 30 m seinä, 40 m ulottuma) hylkäävät ylitykset (todettu 41. huone, 61. seinä, ulottumaa
ylittävät terassit); terassin/huoneen monikulmio max 64 pistettä; bowtie-monikulmio -> pinta-ala 0 -> hylätään; `allow_inf_nan=False`
kaikissa argumenteissa (NaN/inf/1e308 -> VALIDATION_ERROR), Pydanticin JSON NaN myös hylätty; äärimmäiset L/T/U-muodot
hylätään. Pahin tapaus: 60 x 30 m ulkoseinää -> 5 081 hirttä, 215 huomiota, 0,26 s. Ei DoS-huolta.
Huomio: `_check_limits` hylkää vain kasvattavan muutoksen (suunnittelu: vanhaa ylisuurta speksiä voi pienentää), joten
jo rajan ylittävä tallennettu data (ennen SEC-001-korjausta) ei estä lukemista; hyväksyttävä.

### SEC-034 (info) Frontend ja PDF

- Ei `dangerouslySetInnerHTML`/`innerHTML`/`eval`; SVG-tekstit (Section, Elevations, drawing) ovat React-lapsia ja numeroita tai
  kiinteitä merkkijonoja, käyttäjätekstit (asiakas, huomautukset, ehdot) renderöidään tekstinä (`Quotations.tsx:202`). CSP:ssä
  skripteille `'unsafe-inline'` (tunnettu, SEC-013), joten tulevaa XSS:ää vastaan CSP ei suojaa; token pysyy `localStorage`ssa
  (SEC-013 avoin).
- PDF-lataus: `downloadExport` hakee Bearer-otsikolla (`api.ts:127-142`), tunnus ei ole URL:ssa eikä lokeissa; blob-URL
  peruutetaan 5 s kuluttua; tiedostonimi tulee palvelimen numerosta. `Cache-Control: no-store`.
- PDF-injektio: `P()` escapaa `& < >`, taulukkosolut ovat tavallisia merkkijonoja (ei markupia). Ajettu
  `/tmp/sec2/pdf.py`: `<font size=9999>`, `<img src=file://...>`, `<a href>`, `<seq/>`, CDATA, 5 000 merkin sana, kaksoispiste-Unicode,
  RTL-merkit -> kelvolliset PDF:t (49 kB), PDF:ssä ei `/URI`, `/JavaScript`, `/Launch`. Rakenteellisesti sisältöä rajaa
  `Short` 200 / `Text` 5 000 / 50 kohtaa x 300 merkkiä / 100 riviä.
- Asiakasversion vuototesti (`/tmp/sec2/pdf.py`, `view_json(q,"customer")` ja asiakas-PDF): ei `internal_notes`, `costs`, `cost_cents`,
  `margin`, `source`, `created_by`/`sent_by`/`decided_by`, `decision_note`. Sisäinen variantti sisältää ne (odotettu, vaatii
  owner/designer). Viewer saa asiakasversion ja sisäisen pyytäessään 403.
- Tarjousten autorisointi: `load` suodattaa `organization_id` + `project_id`, projekti `get_project` organisaatiolla, `supersedes_id`
  tarkistetaan organisaatioon ja projektiin; virheellinen UUID -> 404; `review`/`send` vain owner; `accept`/`reject`/`patch`/`create` editor;
  katselija 403. Audit: create, update, review, send, accept, reject, supersede, stale, expire, pdf (kerran per sisältö). Migraatio 0003
  lisää vain sarakkeita ja FK `ON DELETE SET NULL`; ei RLS:ää (tietokantatason eristys edelleen SEC-009).
  Auditoimatta: sisäisen version luku, hylätyt (403/409) yritykset (SEC-016).
- Audit-lokiin menee `note` (<= 1 000 merkkiä) vapaana tekstinä; ei henkilötietokenttiä, mutta huomaa jos käyttäjät kirjoittavat niitä.

## Korjausjärjestys

1. SEC-025 (päätös luottamusrajasta + `calculate_costs`-tuloksen siivous asiakaskanavalla).
2. SEC-026 (tuotanto-bootstrap pois tai kovennettu, ympäristömuuttuja pois käynnistyksen jälkeen, kierto).
3. SEC-027 ja SEC-028 (rajat ja hyväksynnän ehdot).
4. SEC-029 – SEC-031 (kovennukset).

## Omistajan päätettäväksi

- Onko asiakasorganisaatio (kuluttaja, `kind != manufacturer`) erillinen luottamusraja (saako nähdä sisäiset kustannukset/kate/tilausluonnokset)? (SEC-025)
- Luodaanko tuotantoon automaattisesti omistajakäyttäjä, ja mikä on sen oikea sähköposti ja salasanakäytäntö? (SEC-026; ulkoiset käyttöoikeudet, CLAUDE.md §22)
- Kuka saa hyväksyä tarjouksen (owner vs. designer vs. oma asiakasrooli) ja saako esimerkkihintainen tarjous olla hyväksyttävissä? (SEC-028)
- Saako AI kirjoittaa tarjousehdot (`terms`)? (SEC-031)

## Ehdotetut muutokset docs/SECURITY.md:hen (ei tehty; muokkausalue kattaa, mutta katselmointi ensin hyväksyttävä)

Lisää viittaus tähän dokumenttiin ja avoimet riskit SEC-025 ja SEC-026.

# QA- ja tietoturvakatselmointi: vaihe 4 (commit 2e7faec, teollinen valmistus)

Päiväys 2026-12-13 · katselmoija qa-engineer (riippumaton) · lähdekoodia ei muokattu.
Numerointi jatkaa: BUG-033… ja SEC-038… (edellinen: BUG-032, SEC-037).
Tarkastetut: `engine/logengine/production/*`, `optimize/stock.py`, `services/api/app/services/{production,inventory,quality,logistics,claims}.py`,
`routers/{production,production_ops,claims}.py`, `exports/production_{pdf,csv}.py`, migraatio 0006, `auth.py`-muutokset, `portal.py` (production-kutsu),
`routers/exports.py` (roolit), docs/PRODUCTION.md, docs/API.md "Vaihe 4", D-011…D-014, CLAUDE.md §9 ja §14.
Probe-testit: `services/api/tests/qa_probes/test_qa4_phase4.py` (44 testiä). Vahvistetut, korjaamattomat virheet ovat `xfail(strict=True)`:
testi kuvaa ODOTETUN käytöksen ja muuttuu virheeksi (XPASS), kun korjaus tulee. Silloin poistetaan xfail-merkintä.

## Testitulokset (todelliset luvut)

| Komento | Tulos |
|---|---|
| `cd engine && .venv/bin/pytest -q` | **844 passed** (106 s) |
| `cd services/api && TEST_DATABASE_URL=…/lappilog_qa4 TEST_MIGRATION_DATABASE_URL=…/lappilog_qa4_mig .venv/bin/pytest -q tests` (lähtötaso, ennen probeja) | **482 passed, 1 warning** (249 s) |
| `… pytest -q tests/qa_probes/test_qa4_phase4.py -rxX` | **29 passed, 15 xfailed** (86 s); `--runxfail`: 13 epäonnistumista, jokainen oikeasta syystä (assert-viestit alla) |
| `… pytest -q tests` (koko sarja probeineen) | ks. "Lopullinen ajo" tiedoston lopussa |

## Yhteenveto

Vapautusportti (§14, D-014) on suunnitelmassa ehjä: **suoraa ohitusta ei löytynyt** (suora tilasiirto, skannaus/vaiheet vapauttamattomalle työlle,
`manufacturing-files`, hold→release, cancel→release, undo/redo/restore, ylimääräiset kentät, AI-työkalut: kaikki estyvät). Löytyi kuitenkin kolme
aukkoa, joissa portti tai tilakone voi ohittua **ajon aikana** (BUG-044 kilpailutilanne, BUG-034 peruttu hyväksyntä, BUG-033 koneen muutos), yksi
luottamusrajan vuoto (SEC-038: `report.pdf` näyttää sisäisen kustannuksen ja katteen myös `production`-roolille) ja yksi varastotaseen virhe (BUG-038:
valmiin profiilin ylijäämä palautuu raaka-aihiona). Roolit, IDOR (työt, koneet, varasto, tarrat, skannaus, reklamaatiot, hyväksynnät), QR-token,
varaston rinnakkaisuus (ei negatiivista saldoa), skannauksen idempotenssi, reklamaatioiden asiakasrajaus, PDF-escapointi ja viennin leimat ovat kunnossa.

| Tunniste | Vakavuus | Aihe |
|---|---|---|
| BUG-044 | Korkea | `_job_act`: vanhentunut status lukituksen jälkeen -> peruttu työ herää henkiin / tuplavapautus / `complete` pysäytetylle työlle |
| SEC-038 | Korkea | `report.pdf` vuotaa sisäisen kustannuksen ja katteen `production`- ja `viewer`-roolille |
| BUG-034 | Keskitaso | Hyväksynnän peruutus vapautuksen jälkeen ei pysäytä työtä |
| BUG-033 | Keskitaso | Portti ei huomaa, että validoinnissa käytetty kone on vahvistamaton / sen rajat muuttuneet |
| BUG-038 | Keskitaso | Valmiin profiilin ylijäämä palautuu varastoon raaka-aihiona (materiaalitase) |
| BUG-040 | Keskitaso | Varastosaldo ilman ylärajaa -> katkaisusuunnitelman laskenta O(saldo × hirret) (DoS) |
| SEC-040 | Keskitaso | `labels.pdf` 5 000 tarralla ~17 s CPU + 10 MB, ei `heavy_compute`-porttia (DoS) |
| BUG-036 | Keskitaso | Sama `idempotency_key` eri sisällöllä palauttaa hiljaa vanhan erän (vastaanotto katoaa) |
| BUG-042 | Matala | `link-shipments` ei tarkista työn tilaa (luonnos/peruttu/pysäytetty luo asiakkaalle näkyvän toimituksen) |
| BUG-035 | Matala | Validointi läpäisee minkä tahansa konelajin (esim. pakkauspöytä) |
| BUG-037 | Matala | Rinnakkainen ensivastaanotto luo kaksoiseriä ja tyhjiä rivejä |
| BUG-041 | Matala | Nippu voi ylittää tilavuusrajan ilman huomautusta |
| BUG-043 | Matala | Reklamaation `log_number` ei validoidu |
| BUG-045 | Matala | `start_step` sallii myöhemmän vaiheen aloituksen |
| BUG-039 | Info | `species=null`-työ käyttää kaikkia puulajeja (ei varoitusta) |
| SEC-039 | Info | Laatuvaihe läpäistään tarkastuksella `tolerance_missing` (mitattu arvo ei vaikuta) |
| SEC-041 | Matala | Vain lisättäviksi väitetyt taulut eivät ole DB-tasolla suojattuja; tarkastus-/poikkeama-/vastaanottorivien määrälle ei ylärajaa |

---

## Löydökset vakavuusjärjestyksessä

### BUG-044 · Korkea · `_job_act` lukitsee työn uudelleenlatauksella, mutta ORM:n identiteettikartta säilyttää vanhan tilan
- **Missä:** `services/api/app/routers/production.py:233-239` (`_job_act`: `load_job(…)` ilman lukkoa, `get_project(for_update=True)`, sitten `load_job(…, lock=True)`),
  `services/api/app/services/production.py:387-395` (`load_job`). Sama kaava: `routers/production.py:208-216` (`create_job`: `load_order` kahdesti, vanha `order.status`).
- **Toisto (deterministinen, `test_release_after_concurrent_cancel_is_refused`):** (1) työ `draft`, hyväksynnät kunnossa; (2) toinen istunto pitää projektirivin
  `FOR UPDATE`-lukossa; (3) `POST /jobs/{id}/release` lataa työn (status `draft`) ja jää odottamaan projektilukkoa; (4) toinen istunto asettaa työn `cancelled` ja commitoi;
  (5) lukko vapautuu, release jatkaa. Rinnakkaisversio: 4 samanaikaista `release`-kutsua -> `[200, 200, 200, 200]` (`test_concurrent_double_release_single_effect`).
- **Odotettu:** toisen pyynnön jälkeen 409 `INVALID_STATE`; peruttu työ pysyy peruttuna; yksi `production_job.release`-audit-rivi.
- **Todellinen:** `(200, 'released')` – peruttu työ on vapautettu uudelleen (portti kyllä arvioidaan, mutta `cancelled -> released` on tilakoneen vastainen).
  `SELECT … FOR UPDATE` ei päivitä jo ladattua ORM-oliota (ei `populate_existing`), joten `job.status` on edelleen ensimmäisen latauksen arvo. Sama koskee kaikkia `_job_act`-toimintoja:
  esim. `complete` voi onnistua työlle, jonka `on_spec_changed` ehti juuri pysäyttää (`on_hold`), koska `complete` ei tarkista porttia eikä pysäytystä uudelleen;
  release tuplana kirjoittaa `release_snapshot`, `released_by` ja `released_at` yli ja luo kaksi audit-/tapahtumariviä.
- **Korjausehdotus:** `load_job(lock=True)` käyttää `execution_options(populate_existing=True)` (tai `db.refresh(j, with_for_update=True)` / ensimmäinen lataus suoraan lukolla ja projektilukko ensin); sama `load_order(lock=True)`-polulle (`create_job`, `link_shipments`).
  Lisäksi `complete` ja `start_step/finish_step` kutsuvat `_require_active`-tarkistusta. Regressiotesti = nämä kaksi xfail-testiä.

### SEC-038 · Korkea · `report.pdf` paljastaa sisäisen kustannuksen ja katteen `production`- ja `viewer`-roolille
- **Missä:** `services/api/app/routers/exports.py:37-38` (`export`: `Depends(get_ctx)`, ei `can_see_internal`-rajausta), `services/api/app/exports/pdf.py:389-410` (`internal_lines`, "Sisäinen kustannus yhteensä", "kate …").
- **Toisto (`test_report_pdf_for_production_role_has_no_internal_costs`):** (1) omistaja luo projektin (§17-pohja); (2) kutsu `purpose: "production"` tai luo `viewer`; (3) `GET /api/projects/{id}/export/report.pdf` kyseisellä käyttäjällä.
- **Odotettu:** docs/PRODUCTION.md ("rooli … näkee tilaukset ja tarjoukset asiakasnäkymänä, ei kustannuksia, ei provisiota") ja D-011: ei sisäistä kustannusta eikä katetta (`GET …/materials` jo suodattaa saman).
- **Todellinen:** 200; PDF:n teksti sisältää `Sisäinen kustannus yhteensä 7 575,31`, `Asiakashinta alv 0 % (kate 18,0 %)` sekä sisäiset rivit. Vaiheen 2 viewer-korjaukset (D-011) koskivat vain `materials`-, `events`- ja tarjousnäkymiä; `report.pdf` jäi suodattamatta (toistuu myös `viewer`-roolilla, mutta `production` on uusi rooli ja dokumentoitu rajatuksi).
- **Korjausehdotus:** `report_pdf(..., internal=ctx.can_see_internal)`: ilman oikeutta vain asiakashintakooste (`_costs_summary(..., internal=False)`); testi kaikille rooleille (viewer, production, customer-kutsu ei pääse projektiin). Tarkista samalla `purchase-order-draft.pdf`.

### BUG-034 · Keskitaso · Hyväksynnän peruutus vapautuksen jälkeen ei pysäytä työtä
- **Missä:** `services/api/app/services/production.py:216-225` (`revoke_approval`), `:615-621` (`_require_active` tarkistaa vain tilan ja `spec_hash`in), portti vain `:334-366` (`release_reasons`, kutsutaan vain release/manufacturing-files).
- **Toisto (`test_revoking_approval_after_release_stops_production`):** vapautettu työ -> `POST /api/production/approvals/{id}/revoke` (structural) -> `POST /scan` kaikissa vaiheissa.
- **Odotettu:** §14 "muutokset mitätöivät hyväksynnät" ja D-014: ilman voimassa olevaa rakenne- ja valmistusteknistä hyväksyntää työ ei etene; peruutus pysäyttää (`on_hold`, `auto_hold`) kuten suunnitelman muutos.
- **Todellinen:** 200, skannaus onnistuu; työ pysyy `released/in_progress` ilman voimassa olevaa rakennesuunnittelijan hyväksyntää.
- **Korjausehdotus:** `revoke_approval` kutsuu samaa pysäytystä kuin `on_spec_changed` (työt `released|in_progress` -> `on_hold`, tapahtuma `auto_hold`), tai `_require_active` tarkistaa `valid_approval` molemmille lajeille (+ `valid_validation`) jokaisella skannauksella.

### BUG-033 · Keskitaso · Portti ei huomaa koneprofiilin muuttumista validoinnin jälkeen
- **Missä:** `services/api/app/services/production.py:135-171` (`update_machine` asettaa `unverified`, ei kosketa validointeja), `:325-329` (`valid_validation` ei katso konetta), `:334-366`.
- **Toisto (`test_release_refused_after_machine_limits_changed`):** koneprofiili vahvistetaan -> validointi (kone mukana) ajetaan ja hyväksytään -> hyväksynnät kirjataan -> `PATCH /machines/{id} {"max_length_mm": 100}` (kone -> `unverified`) -> `POST /jobs/{id}/release`.
- **Odotettu:** 409 (validointi tehty koneen rajoilla, jotka eivät enää päde; "koneen rajat" on §9-validoinnin ydin).
- **Todellinen:** 200, työ vapautuu; validoinnin `machine_profile_id` viittaa koneeseen, jonka rajat ovat nyt 100 mm ja tila `unverified`.
- **Korjausehdotus:** `update_machine` (tekninen muutos / `unverified` / `active=false`) mitätöi koneeseen sidotut validoinnit (`invalidated_at`) ja pysäyttää vapautetut työt; vaihtoehtoisesti portti lisää syyn `VALIDATION_MACHINE_CHANGED` (kone verified, `verified_at` ≤ validoinnin hyväksyntä).

### BUG-038 · Keskitaso · Valmiin profiilin (kind=profile) ylijäämä palautuu varastoon raaka-aihiona
- **Missä:** `services/api/app/services/inventory.py:304-332` (rivi 325: `_find_or_create(db, ctx, "raw", raw_id, None, …)`); ylijäämälista `engine/logengine/optimize/stock.py:111-120` kuljettaa vain `raw_material_id` + pituus, ei `profile_id`/lähdeerän lajia.
- **Toisto (`test_returned_offcut_of_profile_stock_keeps_profile`):** vastaanota `kind=profile` (esim. `vaara-stabil-202x260`, 4 000 mm × 2) -> `stock/reserve {"min_reusable_offcut_mm": 1}` (varastopätkien ylijäämä on hyödynnettävä) -> skannaa katkaisu, `stock/issue`, kaikki hirret -> `stock/return-offcuts`.
- **Odotettu:** profiilipätkän ylijäämä on edelleen profiilia (`kind=profile`, `profile_id` sama): jo höylätystä 202×260-pätkästä ei saa tulla 210×288-aihiota.
- **Todellinen:** palautetut erät ovat `('raw', None)`; seuraava suunnitelma saa käyttää niitä minkä tahansa saman raaka-aihion profiilin hirsille (esim. 240×260), vaikka materiaalia on jo poistettu. Ostettu = valmis + hukka + ylijäämä -tase vääristyy (varastosaldo yliarvioi käyttökelpoista).
- **Korjausehdotus:** `reusable_offcuts` sisältää lähdeerän `kind` ja `profile_id`; `return_offcuts` palauttaa saman lajin ja profiilin; testi molemmille lajeille. (Raaka-aihion ylijäämä `kind=raw` on oikein; tase- ja determinismi-ominaisuustesti `test_stock_optimizer_balance_placement_and_determinism` menee läpi.)

### BUG-040 · Keskitaso · Varastosaldolle ei ylärajaa, suunnitelman laskenta O(saldo × hirret)
- **Missä:** `engine/logengine/optimize/stock.py:73-90` (instanssilista `for n in range(1, it.quantity + 1)`; sisäsilmukka `for lg in list(remaining)` koko jäljellä olevalle listalle jokaiselle liian lyhyelle pätkälle), `services/api/app/services/inventory.py:109-135` (`receive` kasvattaa saldoa rajatta, vain per kutsu `quantity ≤ 10 000`; sarake Integer).
- **Toisto (`test_inventory_quantity_accumulation_does_not_blow_up_plan`):** 100 × `POST /inventory/receive` (500 mm, 10 000 kpl, sama erä) = miljoona pätkää; `GET /jobs/{id}/cutting-plan` (§17-pohjainen pieni työ, 48 hirttä).
- **Odotettu:** laskenta rajattu hirsien määrään (saldo ei ole laskennan koko); pyyntö < 8 s.
- **Todellinen:** 12,4 s (300 000 pätkällä 3,7 s) ja kasvaa lineaarisesti saldon mukaan; täysi 12 200 mm -rakennus ja satoja hirsiä kertoo moninkertaisesti. `production`-roolikin voi vastaanottaa. `heavy_compute` rajaa vain samanaikaisuutta.
- **Korjausehdotus:** moottorissa käsittele erä (pituus, määrä) ilman instanssien luontia (käytä enintään `len(remaining)` kappaletta per erä; ohita erä, jos pituus < pienin hirsi + varat); aseta `quantity_on_hand`-katto (esim. 100 000) ja `receive`-rajat; `MAX_ITEMS_FOR_PLAN` lajittelu `length_mm`-nousevasti jättää pitkät erät pois 2 000 rivin jälkeen: lajittele sen sijaan pienin riittävä pituus ensin tai ilmoita katkaisusta (`issues`).

### SEC-040 · Keskitaso · `labels.pdf` 5 000 tarralla on raskas synkroninen pyyntö ilman `heavy_compute`-porttia
- **Missä:** `services/api/app/routers/production_ops.py:319-335` (ei `heavy_compute()`), `exports/production_pdf.py:31-39` (segno-matriisi + `c.rect` per moduuli), `services/production.py:54` (`MAX_LABELS_PER_JOB = 5000`).
- **Toisto (`test_labels_pdf_worst_case_cost_5000_labels`):** `labels_pdf` 5 000 tarralle suoraan: **17,4 s** ja **10,4 MB**; reitti on synkroninen (blokkaa säikeen/CPU:n), eikä tuotantoreiteillä ole erillistä nopeusrajaa.
- **Odotettu:** raskas PDF kulkee `heavy_compute()`-portin kautta (SEC-001, 503 BUSY ruuhkassa) ja rajaa koon (sivutus/`limit`, esim. 500 tarraa/pyyntö) tai käyttää vektoripolkua (yksi `Path` per QR, ei `rect`/moduuli).
- **Todellinen:** ei porttia, ei sivutusta; kuka tahansa tuotantokäyttäjä voi pyytää toistuvasti 10 MB / 17 s -latauksia. (PDF-rakenne ja escapointi ovat kunnossa: vihamielinen projektinimi `<b>`, `<img src=file://…>` ei tuota kuvaa/linkkiä.)
- **Korjausehdotus:** `with heavy_compute():` + `offset/limit` (oletus 240 = 10 A4-sivua) + piirrä QR yhtenä polkuna; kirjaa audit vain kerran per sisältö (kuten SEC-015).

### BUG-036 · Keskitaso · Sama `idempotency_key` eri sisällöllä palauttaa hiljaa vanhan erän
- **Missä:** `services/api/app/services/inventory.py:109-117` (haku `(org, idempotency_key)`, ei vertaa runkoa), `:126-132`.
- **Toisto (`test_receive_idempotency_key_reuse_with_different_payload_is_rejected`):** `receive {length 6000, qty 5, key "LAHETE-1"}` -> `receive {length 9000, qty 7, key "LAHETE-1"}`.
- **Odotettu:** 409 `IDEMPOTENCY_KEY_REUSED` (sama avain, eri sisältö) tai vähintään vertailu `(kind, raw/profile, species, length, qty, location, batch)`.
- **Todellinen:** 200 `duplicate: true`, vanha erä; toinen vastaanotto (7 kpl 9 000 mm) **ei kirjaudu mihinkään**, vaikka vastaus ei kerro eroa. Lähetenumeron uudelleenkäyttö (tai toisen käyttäjän "polttama" avain) pudottaa oikean vastaanoton hiljaa. (Rinnakkainen sama sisältö on kunnossa: 6 säiettä -> 1 kirjaus, 5 duplicate.)
- **Korjausehdotus:** talleta pyynnön sormenjälki (hash) movementiin ja palauta 409, jos ero.

### BUG-042 · Matala · `link-shipments` ei tarkista työn tilaa
- **Missä:** `services/api/app/services/logistics.py:97-114` (ei `job.status`-tarkistusta; vain tilauksen tila `create_shipment`issa), `routers/production_ops.py:294-304`.
- **Toisto (`test_link_shipments_requires_active_job`):** luonnostyö (ei vapautettu) -> `POST /load-plan` -> `POST /load-plan/link-shipments`.
- **Odotettu:** 409 (työ vapautettu/käynnissä tai valmis; ei peruttu/luonnos/pysäytetty), koska toimitukset näkyvät asiakkaalle ("Kuorma n/N").
- **Todellinen:** 201, tilaukselle syntyy asiakkaalle näkyviä `planned`-toimituksia luonnos-, peruttu- tai pysäytetylle työlle. Ei lähetä mitään (§22 ok), mutta näyttää asiakkaalle suunnitelman, jota ei ole vapautettu.
- **Korjausehdotus:** sama `_require_active`-tyyppinen tilatarkistus (`released|in_progress|completed`) + `STALE`-tarkistus.

### BUG-035 · Matala · Validointi hyväksyy minkä tahansa konelajin
- **Missä:** `services/api/app/services/production.py:273-298` (`run_validation` ei tarkista `machine.kind`), `engine/logengine/production/validation.py:85-115`.
- **Toisto (`test_validation_with_packing_machine_cannot_open_gate`):** koneprofiili `kind: "packing"` vahvistetaan -> `POST /projects/{id}/validations {"machine_profile_id": …}`.
- **Odotettu:** työstövalidointi vaatii `joinery_cnc` (tai ainakin katkaisu/höyläys-koneelle omat tarkistukset); pakkauspöytä ei kelpaa.
- **Todellinen:** `status: "passed"` (pakkauspöydän rajat riittävät); portti voi aueta ilman, että yksikään työstökone on tarkistettu.
- **Korjausehdotus:** `MACHINE_KIND`-tarkistus: vaadi vähintään yksi kone, jonka laji ∈ {`joinery_cnc`, `other`} työstöllisille malleille.

### BUG-037 · Matala · Rinnakkainen ensivastaanotto luo kaksoiseriä ja tyhjiä rivejä
- **Missä:** `services/api/app/services/inventory.py:89-106` (`_find_or_create` ilman uniikkirajoitetta), `migrations/versions/0006…py:57` (`ix_inventory_items_lookup` ei-uniikki; erän tunniste = kind, raw, profile, species, length, location, batch, source).
- **Toisto (`test_concurrent_first_receive_creates_no_duplicate_items`):** 6 rinnakkaista `receive` samalle uudelle erälle (eri avaimet) -> `GET /inventory/items`: 6 riviä × 2 kpl (odotettu 1 × 12). Samalla avaimella: yksi kirjaus, mutta jäljelle jää tyhjiä kaksoisrivejä (`quantity_on_hand = 0`).
- **Todellinen:** saldo jakautuu usealle riville; ei virheellistä kokonaissaldoa, mutta erien yhdistäminen ja `available_only`/varausjako vääristyvät.
- **Korjausehdotus:** uniikki indeksi (`coalesce`-lausekkeilla) tai `pg_advisory_xact_lock(hash(org, lot))` ennen `_find_or_create`a; poista tyhjä rivi epäonnistuneen idempotenssihaaran jälkeen.

### BUG-041 · Matala · Nippu voi ylittää tilavuusrajan ilman huomautusta
- **Missä:** `engine/logengine/production/packing.py:55-68` (rajatarkistus tehdään vain kun `cur` ei ole tyhjä; yksittäinen hirsi, joka ylittää rajan, muodostaa oman nipun ilman lippua tai `notes`-riviä); `plan_loads` sen sijaan merkitsee `over_limit`.
- **Toisto (`test_bundle_volume_limit_flags_single_log_over_limit`):** `POST /packing-plan {"max_logs_per_bundle": 5, "max_bundle_volume_m3": 0.0001}` -> kaikki 48 nippua ylittävät rajan.
- **Odotettu:** huomautus ("nippu ylittää rajan yksinäänkin") ja/tai `over_limit` nipulle, kuten kuormille. **Todellinen:** hiljaa; `notes` tyhjä.
- **Korjausehdotus:** lisää `Bundle.over_limit` ja huomio; ota kuormajaossa huomioon.

### BUG-043 · Matala · Reklamaation `log_number` ei validoidu
- **Missä:** `services/api/app/services/claims.py:47-50` (`_validate_refs` tarkistaa vain `shipment_id`; `log_number` jää käyttämättä).
- **Toisto (`test_claim_log_number_must_exist_on_order`):** toimitettu tilaus + tuotantotyö -> asiakas `POST /api/portal/orders/{id}/claims {"log_number": 987654}`.
- **Odotettu:** 404/422, kun tilauksen työssä ei ole hirttä `987654` (tai selvä dokumentaatio, että numero on vapaa teksti). **Todellinen:** 201.
- **Korjausehdotus:** validoi `production_labels.number` tilauksen aktiivisesta/viimeisimmästä työstä, jos työ on olemassa.

### BUG-045 · Matala · `start_step` sallii myöhemmän vaiheen aloituksen
- **Missä:** `services/api/app/services/production.py:633-644` (`prev and all(p.status == "pending")` -> vain jos KAIKKI aiemmat ovat odottavia).
- **Toisto (`test_step_start_out_of_order_is_rejected`):** `cutting/start` -> `loading/start` -> 200.
- **Odotettu:** 409 `PREVIOUS_STEP_MISSING` (aiemman vaiheen on oltava `done|skipped|in_progress` ja kaikki sitä edeltävät valmiita). **Todellinen:** `loading` on `in_progress` ilman skannauksia. Hirsikohtainen skannausjärjestys estää silti tuotannon etenemisen (siksi Matala).
- **Korjausehdotus:** vaadi, että välittömästi edeltävä ei-ohitettu vaihe on vähintään `in_progress` ja kaikki sitä edeltävät `done|skipped`.

### BUG-039 · Info · `species = null` -työ käyttää kaikkia puulajeja
- **Missä:** `services/api/app/services/inventory.py:194-208` (`species IS NULL OR species = job.species`; kun `job.species` on null, ehtoa ei lisätä).
- **Toisto:** `POST /jobs` ilman `species`; vastaanota `species: "pine"` -profiilierä -> `cutting-plan`: `inventory_bars_used: 1` (probe `test_stock_reserve_requires_released_job_and_species_filter` tulostaa).
- **Huomio:** avoin kysymys, ei virhe: pintapuun valinta (mänty/kuusi) on tilauksen ominaisuus (CLAUDE.md §2). Ehdotus: vaadi puulaji vapautukseen tai varoita `issues`-listalla, kun varaus ylittää puulajirajan.

### SEC-039 · Info · Laatuvaihe läpäistään `tolerance_missing`-tarkastuksella
- **Missä:** `engine/logengine/production/qc.py:76-108` (`evaluate_inspection`), `services/api/app/services/production.py:809-816` (vain `failed|incomplete` estää).
- **Toisto (`test_quality_tolerance_missing_passes_quality_scan_documented`):** toleranssit null -> `LENGTH expected 1000, measured 5000` -> `tolerance_missing` -> `scan quality` 200 (lippu vain tapahtumalokissa).
- **Huomio:** dokumentoitu käytös (toleranssia ei keksitä, OQ-V-006), mutta niin kauan kuin toleranssit puuttuvat, mittaus ei käytännössä estä mitään; `check`-kohdat ovat omaa ilmoitusta (`ok: true`). Ehdotus: näytä "laatu ei varmennettu" -lippu `completed`-työssä ja tuotteen tilassa; vaadi `confirm_unverified`-kuittaus `complete`-vaiheessa.

### SEC-041 · Matala · Lisättävät taulut eivät ole DB-tasolla suojattuja; määrille ei ylärajaa
- **Missä:** `migrations/versions/0006…py` (`inventory_movements`, `production_events`, `production_scans`, `quality_*`, `claim_events`: ei triggeriä/oikeuksien rajausta UPDATE/DELETE-estoon; sama linja kuin aiemmat taulut), `routers/production_ops.py:201-226` (tarkastukset/poikkeamat ilman ylärajaa työtä kohden), `ReceiveIn` (rivien määrä/org ilman katto).
- **Huomio:** docs/PRODUCTION.md väittää "vain lisättävä tapahtumaloki"; se pitää vain sovelluskoodin tasolla. `production`-rooli voi luoda rajattomasti tarkastus- ja poikkeamarivejä, ja jokainen avoin poikkeama estää hirren skannauksen ja työn valmistumisen (`production` ei voi ratkaista; vain owner/designer). Ehdotus: `REVOKE UPDATE, DELETE` sovelluskäyttäjältä movement/event-tauluissa (tai BEFORE UPDATE/DELETE -trigger), ylärajat (esim. 500 poikkeamaa/työ, 5 000 tarkastusta/työ) ja nopeusrajoitus.

---

## Kunnossa (testattu, ei löydöksiä)

- **Vapautusportti:** release ilman hyväksyntöjä/validointia -> 409 `RELEASE_BLOCKED` + syykoodit; `PRODUCTION_BLOCKED` pääkoodina, kun malli estetty; kaikki kiellot auditoitu. Ei ohituskenttää (`extra=forbid`, 422). `manufacturing-files` käyttää samaa porttia ja palauttaa vihreälläkin portilla 501 (ei koskaan tiedostoa; kaikki 5 formaattia). `PATCH/PUT /jobs/{id}` ei ole olemassa. Skannaus/aloitus/lopetus/complete/reserve/issue vapauttamattomalle työlle -> 409 (`JOB_NOT_ACTIVE`). Cancel -> release -> `INVALID_STATE`; hold -> release tarkistaa portin uudestaan (peruttu hyväksyntä estää). Undo/redo/restore mitätöinnin jälkeen ei palauta hyväksyntöjä (STALE tai APPROVAL_MISSING). AI-työkalut `export_manufacturing_data` ja `generate_production_plan` ovat `blocked`; työkalurekisterissä ei ole hyväksyntä-/vapautus-/varastotyökaluja. Hyväksyntä ei voi kohdistua vanhalle hashille (aina nykyinen versio). Projektilukko (`get_project(for_update)`) sarjallistaa vapautuksen ja muokkauksen, joten release-vs-edit-kilpailua ei synny (BUG-044 koskee vain työn tilan uudelleenlatausta).
- **Roolit:** `production` saa kirjoittaa vain `scan`, `inventory/receive`, `inspections`, `deviations`, `steps/start|finish`; kaikki muut POST/PATCH-reitit (kaikkiaan `_routes`-läpikäynti) -> 403. Asiakas- ja jälleenmyyjä-kutsutut: kaikki `/api/production/*` -> 403. Reklamaatiot: `production` ei voi käsitellä.
- **IDOR (toinen valmistaja, kelvolliset rungot):** 44 reittiyhdistelmää (työ, tarrat, skannaus, konetyö, koneprofiili, hyväksyntä, validointi, varastoerä, hylky, varaus/otto/palautus, tarkastus, poikkeama, pakkaus, kuorma, vienti, PDF:t) -> kaikki 404; listat tyhjiä; ristiin organisaatioiden koneet (`assign`, `validations`) -> 404.
- **QR-token:** `secrets.token_urlsafe(9)` (72 bittiä), uniikki (DB `UNIQUE(token)`), vastaus ei sisällä henkilötietoja; tuntematon ja toisen organisaation tunniste -> sama 404 (ei oraakkelia); skannaus vaatii kirjautumisen ja organisaatiorajan.
- **Varasto:** 6 rinnakkaista hylkyä (saldo 10, 3 kpl) -> 3×200, 3×409, saldo 1, tapahtumasumma täsmää; kaksi työtä varaa samaa erää rinnakkain -> `0 ≤ reserved ≤ on_hand`; peruutus vapauttaa varaukset; ylijäämä palautuu kerran (409 `ALREADY_RETURNED`) ja palautettu pituus < aihion pituus. Ominaisuustesti (8 satunnaista varastoa × §17-hirret): jokainen hirsi tasan kerran, varastoa ei ylikäytetä, `käytetty + hukka + ylijäämä = aihion pituus` (±1e-6), päätyvara/terä-välit ok, tulos deterministinen, tyhjä varasto = `optimize_cutting`.
- **Skannaus:** 6 rinnakkaista samaa skannausta -> 1 uusi + 5 `duplicate`; hirsikohtainen vaihejärjestys, ohitettu vaihe, avoin poikkeama, laatuvaihe vaatii tarkastuksen; `resolve` ei ohita uutta tarkastusvaatimusta (`INSPECTION_REQUIRED`); `quality/packing/loading/cutting` ei ohitettavissa.
- **Pakkaus/kuormat/kokoonpano (§17-rakennus):** jokainen hirsi tasan yhdessä nipussa, nippujen asennusjärjestysvälit eivät mene limittäin, ≤ 20 hirttä/nippu, kuormien hirsisumma = kaikki hirret, tiukoilla rajoilla joko rajan sisällä tai `over_limit`; `link-shipments` estetty `LOAD_OVER_LIMIT` ja idempotentti; uudelleensuunnittelu `LOADS_LINKED`; kokoonpanojärjestys kerta kerralta kasvava, jokainen hirsi kerran.
- **PDF/viennit:** tarrat (a4/roll) ja kokoonpano-ohje rakentuvat vihamielisellä projektinimellä (`<b>`, `<img src=file://…>`, `&`); ei `/URI`- eikä kuvaobjekteja; CSV jokaisella rivillä `LUONNOS – ei valmistukseen`, JSON `stamp` + `draft: true`; tuntematon vientimuoto/`..%2f` -> 404.
- **Reklamaatiot:** B-asiakas samassa projektissa ei näe/luo/käsittele A:n reklamaatiota (404/403), jälleenmyyjä ja toinen valmistaja 404, asiakas ei näe `internal_notes`/`customer_org_id`/`filed_via`, `NOT_DELIVERED`-ehto, tilakone (kaksoisratkaisu 409), viewer/valmistaja ei voi tehdä portaalikutsua.
- **DoS-rajat:** kaikilla listoilla `limit` 1…200 (labels 500), `offset` ≤ 100 000, ulkopuoliset arvot -> 422; työn hirsimäärä ≤ 5 000, reklamaatioita ≤ 50/tilaus, koneprofiileja ≤ 200.

## Muut huomiot (ei numeroituja)

- docs/PRODUCTION.md/docs/API.md: kuormasuunnitelman `limits_source` voi olla myös `"mixed"` (osa rajoista pyynnöstä) – dokumentoitu vain `request|default_example`. `generate_production_plan`-työkalun kuvaus sanoo vielä "ei käytössä MVP:ssä".
- `production`-rooli voi vastaanottaa varastoa ja luoda poikkeamia (tarkoituksellinen, mutta luottamusoletus: ks. SEC-041).
- Rajattu `MAX_ITEMS_FOR_PLAN = 2 000` lajittelee pituuden mukaan nousevasti: yli 2 000 erän varastossa pisimmät erät jäävät huomiotta (hiljainen heikennys; sisältyy BUG-040:n korjausehdotukseen).

## Lopullinen ajo
`cd services/api && TEST_DATABASE_URL=…/lappilog_qa4 TEST_MIGRATION_DATABASE_URL=…/lappilog_qa4_mig .venv/bin/pytest -q tests` (koko sarja probeineen): **511 passed, 15 xfailed, 1 warning** (317 s) = 482 lähtötasoa + 29 uutta probea; 15 xfailia vastaavat löydöksiä BUG-033…038, 040…045, SEC-038, SEC-040 (BUG-044 kahdella testillä; BUG-039, SEC-039 ja SEC-041 ovat dokumentoivia/ei xfail-testiä).

## Korjausajo 2026-12-13 (backend-developer)

Kaikki löydökset BUG-033…045 ja SEC-038…041 on korjattu; xfail-merkinnät on poistettu `qa_probes/test_qa4_phase4.py`:stä (46 testiä, kaikki
vihreitä) ja uudet regressiotestit ovat `tests/test_qa4_fixes.py`:ssä, `tests/test_migrations_seed.py`:ssä (0007) ja moottorin
`tests/test_production.py`:ssä. Päätökset ja rajapintamuutokset: docs/PRODUCTION.md ja docs/API.md "Vaihe 4".

| Tunniste | Korjaus |
|---|---|
| BUG-044 | Kaikki lukitsevat lataukset `with_for_update().execution_options(populate_existing=True)` (työt, tilaukset, toimitukset, reklamaatiot, poikkeamat, projektit, jne.): tila luetaan lukituksen jälkeen |
| SEC-038 | `report.pdf` `internal=ctx.can_see_internal`; muille vain asiakashinta (ei kustannusrivejä, katetta, säästöä); `model.json` ilman `cost_eur` |
| BUG-034 | `revoke_approval` lukitsee projektin ja pysäyttää samalle hashille vapautetut työt (`auto_hold`) |
| BUG-033 | `update_machine` mitätöi koneeseen sidotut validoinnit + pysäyttää työt; portti `VALIDATION_MACHINE_CHANGED` |
| BUG-035 | Validoinnin `MACHINE_KIND`-tarkistus (vain `joinery_cnc`/`other`) |
| BUG-038 | `reusable_offcuts` kuljettaa `kind`+`profile_id`; `return-offcuts` palauttaa saman lajin |
| BUG-040/SEC-040 | Konfiguroitavat rajat (per vastaanotto, per org, erärivit), moottorin `max_pieces`, `inventory_truncated`; `labels.pdf` heavy_compute + 2 000 tarraa/pyyntö + sivutus + vektori-QR |
| BUG-036 | 409 `IDEMPOTENCY_MISMATCH` |
| BUG-037 | Uniikki erä-indeksi (0007) + IntegrityError → yhdistä; tyhjä rivi peruuntuu savepointilla |
| BUG-042 | `link-shipments` vain released/in_progress/completed (+ STALE) |
| BUG-041 | `Bundle.over_limit` + huomautus |
| BUG-043 | `log_number` validoidaan työn tarroja / tilatun version mallia vasten (422) |
| BUG-045 | `start_step`: aiempien ei-ohitettujen vaiheiden oltava vähintään `in_progress` (tai `done`) |
| SEC-041 | Migraatio 0007: append-only-triggerit (6 taulua), enimmäismäärät tarkastuksille (5 000) ja poikkeamille (500) / työ |
| BUG-039 | Portti `SPECIES_MISSING`; `species` ∈ pine/spruce/any |
| SEC-039 | `complete` vaatii `acknowledge_missing_tolerances=true`, kun toleranssit puuttuvat (409 `TOLERANCES_UNACKNOWLEDGED`); kuittaus auditoidaan |

# BUGS

Kirjaaja: qa-engineer (T-008, 2026-12-12). Kaikki löydökset on toistettu ajamalla koodi (ei vain lukemalla).
Jokaisella testillä, joka vielä epäonnistuu oikean virheen takia, on `@pytest.mark.xfail(strict=True, reason="BUG-xxx")`;
kun virhe korjataan, strict-xfail alkaa epäonnistua ("XPASS(strict)") ja muistuttaa poistamaan merkinnän.
Testit: `engine/tests/test_qa_*.py`, `services/api/tests/test_qa_*.py`. Toteutuskoodia ei muutettu.

## Yhteenveto

| Vakavuus | Kpl | Tunnisteet |
|---|---|---|
| critical | 0 | – |
| high | 1 | BUG-002 |
| medium | 6 | BUG-001, BUG-003, BUG-004, BUG-005, BUG-008, BUG-009 |
| low | 5 | BUG-006, BUG-007, BUG-010, BUG-011, BUG-012 |

Yhteensä 12 virhettä.

| ID | Vakavuus | Komponentti | Otsikko | Testi |
|---|---|---|---|---|
| BUG-001 | medium | engine/ops | Työkalut hyväksyvät muutoksen, joka tekee aukosta virheellisen; aukko katoaa mallista | `test_qa_properties.py::test_shrink_must_not_silently_invalidate_openings`, `test_qa_cutting_costs.py::test_tools_should_not_accept_openings_that_become_error_issues` |
| BUG-002 | high | engine/generate + optimize | Hirsi 12 156–12 160 mm ei jatku eikä mahdu aihioon terän kanssa → putoaa katkaisusuunnitelmasta | `test_qa_cutting_costs.py::test_every_log_fits_default_cutting_plan_for_any_width`, `test_qa_api.py::test_purchase_order_covers_every_log_for_widths_near_stock_limit` |
| BUG-003 | medium | engine/ops + API | add_terrace: NaN/Infinity → 500, 1e308 → tallentuu ("nan m²") | `test_qa_cutting_costs.py::test_add_terrace_rejects_absurd_coordinates`, `test_qa_api.py::test_terrace_nonfinite_coordinates_are_rejected_with_4xx` |
| BUG-004 | medium | engine/ops | calculate_costs.extras: negatiivinen ja valtava määrä hyväksytään | `test_calculate_costs_extras_must_be_sane`, `test_cost_extras_negative_or_absurd_rejected` |
| BUG-005 | medium | engine/validate | Päällekkäinen (kollineaarinen) seinä ei tuota issueta; hirret kaksinkertaistuvat | `test_coincident_duplicate_wall_is_flagged` |
| BUG-006 | low | API (kaikki tekstikentät) | NUL-merkki (`\u0000`) → 500 (myös /auth/login) | `test_qa_api.py::test_nul_byte_in_text_fields_is_4xx_not_500` |
| BUG-007 | low | API/projects | Versionumero > int32 polussa → 500 | `test_huge_version_number_is_4xx` |
| BUG-008 | medium | API/purchase-orders | Vanhentunut tilausluonnos voidaan hyväksyä suunnitelman muututtua | `test_stale_purchase_order_cannot_be_approved` |
| BUG-009 | medium | API/services/engine + purchasing | Kustannus laskee aukon, jonka moottori pudotti mallista | `test_cost_counts_only_openings_that_exist_in_the_model` |
| BUG-010 | low | AI simulaattori | Miinusmerkki pudotetaan: "-5 astetta" → 5°, "-6 x 8 m" → 6 x 8 m | `test_simulator_does_not_silently_drop_minus_sign` |
| BUG-011 | low | engine/validate | Tyhjä malli (ei seiniä): `production_blocked = false`, "Tuotanto sallittu" | `test_empty_model_must_not_report_production_allowed` |
| BUG-012 | low | engine/ops | Surkastunut terassi (ala 0) ja olematon lukituspolku (`a.b.c`) hyväksytään | `test_degenerate_terrace_polygon_rejected`, `test_lock_path_must_refer_to_existing_property` |

---

## BUG-001 · medium · engine/ops (update_building_dimensions, move_opening, add_window, update_opening)
**Työkalut hyväksyvät muutoksen, joka tekee aukosta virheellisen; aukko katoaa hirsiluettelosta.**
- Toisto (mittamuutos, CLAUDE.md §17): `apply_tool(test_building(), "update_building_dimensions", {"width_mm": 3000}, library=lib)`.
  Tulos: onnistuu; yhteenveto "aukon D1 paikka rajattu 2 400 → 1 798 mm; aukon O3 … 1 598 mm". Rajaus asettaa aukon
  täsmälleen seinän päähän (offset = L − leveys), joten se osuu nurkkaliitokseen. `generate_model` antaa
  `OPENING_AT_JOINT` (error) D1:lle ja O3:lle, mallista pudotetaan aukko (seinä generoituu umpinaisena), `production_blocked`.
  Sama kaikilla testatuilla pienennyksillä: (3000,8000), (2400,8000), (2200,8000), (4000,5000), (6000,3000), (2000,2000).
- Toisto (muut työkalut): `move_opening O1 offset_mm=0` → 200, `OPENING_AT_JOINT`; `add_window W2 offset 2000` toisen
  ikkunan päälle → 200, `OPENING_OVERLAP`; `update_opening D1 height 3000, sill 1000` → 200, `OPENING_ABOVE_WALL_TOP`.
- Odotus: työkalu hylkää (422 VALIDATION_ERROR) tai säätää aukon kelvolliseen paikkaan (vähintään liitosalueen ulkopuolelle)
  tai kieltäytyy ilman vahvistusta. API.md lupaa 422:n "aukko ei mahdu seinälle tms."
- Todellisuus: vain "mahtuu keskilinjan pituuteen" tarkistetaan (`_check_opening_fits`); loput jää issueiksi, jotka
  käyttöliittymän pitää huomata. Aukko puuttuu hirsiluettelosta, vaikka speksissä se on (ks. BUG-009).
- Testi: engine `test_qa_properties.py::test_shrink_must_not_silently_invalidate_openings[6 parametria]`,
  `test_qa_cutting_costs.py::test_tools_should_not_accept_openings_that_become_error_issues`.
  Nykykäyttäytymisen dokumentoiva testi (ei xfail): `test_shrink_outcome_is_at_least_reported_in_summary_and_issues`.

## BUG-002 · high · engine/logs/builder (jatkokset) + optimize/cutting
**Hirsi, jonka pituus on 12 155,0…12 160 mm, ei jatku (≤ 12 160 mm) mutta ei mahdu aihioon terän kanssa; se pudotetaan
katkaisusuunnitelmasta, ja tilausluonnos sekä kustannus aliarvioivat materiaalin.**
- Toisto: `create_building(width_mm=11658, depth_mm=5000)` (kaikki ristinurkkaiset ulkoseinät pitenevät +500 mm → hirsi 12 158 mm);
  `optimize_cutting(model.logs, lib, CuttingParams())` → 20 × `PIECE_TOO_LONG` (error), `placed` = 50 / 70 hirttä.
  Leveydet 11 656, 11 658, 11 660 epäonnistuvat; 11 655 ja 11 661 toimivat. Sama ilmiö isommilla rakennuksilla
  (esim. 25 000 × 30 000 oletusparametrein ei, mutta käyttäjän `end_allowance_mm=500` API-rajaan asti kyllä).
- Syy: jatkoslogiikka käyttää pituusrajana `12 200 − 2 × 20 = 12 160` (R-09) eikä huomioi terää (`kerf_mm = 5` → kappale + terä ≤ 12 160)
  eikä käyttäjän antamaa `end_allowance_mm`-arvoa (`GET /materials?end_allowance_mm=…`, enintään 500) → ylävirran jatkos ja
  alavirran katkaisu ovat eri mieltä "mahtuu".
- Odotus: jokainen hirsi on suunnitelmassa täsmälleen kerran, tai moottori jatkaa sen.
- Todellisuus: `plan.issues` sisältää virheen, mutta `calculate_materials` / `create_purchase_order_draft` / `calculate_costs`
  eivät mainitse puuttuvia hirsiä: yhteenveto "Aihioita N kpl …", PO ja kustannus lasketaan vajaasta suunnitelmasta (materiaali ostetaan liian vähän).
- Ehdotus: käytä jatkosrajana `usable − kerf` (ja välitä CuttingParams generointiin) TAI estä PO/kustannus/tarjous, jos
  `plan.issues` sisältää virheen.
- Testi: engine `test_every_log_fits_default_cutting_plan_for_any_width[11656|11658|11660]`; API `test_purchase_order_covers_every_log_for_widths_near_stock_limit`.

## BUG-003 · medium · engine/ops AddTerraceArgs + API
**`add_terrace`: x_mm / y_mm / width/depth-yhdistelmä ei rajaa koordinaatteja; NaN ja Infinity → 500, 1e308 → tallentuu.**
- Toisto: `POST /api/projects/{id}/tools/add_terrace` rungolla `{"x_mm": NaN, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}`
  (tai `Infinity`) → 500 Internal Server Error (JSONB ei hyväksy NaN/Infinity). `x_mm = 1e308` → 200, yhteenveto
  "Lisättiin terassi T1 (nan m²)", spekkiin tallentuu 1e308-koordinaatit.
- Odotus: 422 (kuten `P2`-pisteillä, joilla on `ge/le ±100 000`).
- Testi: engine `test_add_terrace_rejects_absurd_coordinates[1e308|1e12|-1e12]`, API `test_terrace_nonfinite_coordinates_are_rejected_with_4xx[3]`.

## BUG-004 · medium · engine/ops CostArgs
**`calculate_costs.extras` hyväksyy negatiivisen ja mielivaltaisen suuren määrän.**
- Toisto: `calculate_costs {"extras": {"labour": -100}}` → 200, negatiivinen työrivi pienentää hintaa;
  `{"labour": 1e15}` → "Sisäinen kustannus 56160000000018872 €".
- Odotus: `0 ≤ määrä ≤ järkevä yläraja` (422). Vaikuttaa tarjoukseen vain jos extras viedään jatkossa tarjoukseen, mutta tulos näytetään käyttäjälle.
- Testi: engine `test_calculate_costs_extras_must_be_sane[3]`, API `test_cost_extras_negative_or_absurd_rejected[2]`.

## BUG-005 · medium · engine/validate (topologia)
**Päällekkäinen (kollineaarinen) seinä ei tuota omaa issueta; hirret kaksinkertaistuvat.**
- Toisto: `add_wall {"start": {"x":101,"y":101}, "end": {"x":5899,"y":101}, "kind":"exterior"}` (täsmälleen W1:n päälle):
  hirsiä 99 → 116; issueina vain `MULTIPLE_WALLS_AT_NODE` (warning) nurkissa, ei "WALL_OVERLAP". Sama `update_wall W5` siirrettynä W4:n päälle.
- Odotus: error/warning, jonka koodi kertoo päällekkäisyydestä (esim. `WALL_OVERLAP`); materiaalit ja kustannus voivat muuten kaksinkertaistua huomaamatta.
- Testi: engine `test_coincident_duplicate_wall_is_flagged`.

## BUG-006 · low · API (kaikki tekstikentät)
**NUL-merkki (`\u0000`) mihin tahansa tekstikenttään → 500.**
- Toisto: `POST /api/projects {"name": "a\u0000b"}` → 500 (`psycopg.DataError: PostgreSQL text fields cannot contain NUL`).
  Sama: `PATCH` projekti, `POST /api/customers`, `generate_quotation.customer_name`, `create_purchase_order_draft.delivery_address`,
  `add_window.product_ref`, `create_room.name`, `set_lock.path` (JSONB), `POST /api/auth/login` sähköposti.
  (Chat-viesti on turvallinen: `clip()` poistaa NUL.) Lisäksi: pelkistä välilyönneistä koostuva projektin nimi (`"   "`) hyväksytään.
- Odotus: 422. Ei tietovuotoa (500-runko on geneerinen), mutta hallitsematon poikkeus ja lokimelu.
- Ehdotus: yhteinen validaattori (Pydantic `field_validator` / middleware) joka hylkää `\x00`, ja `strip()` + `min_length` nimille.
- Testi: API `test_nul_byte_in_text_fields_is_4xx_not_500[8 parametria]`.

## BUG-007 · low · API/projects
**`GET /api/projects/{id}/versions/99999999999999999999` → 500 (kokonaislukuylivuoto).**
- Odotus: 404/422. Korjaus: `version: int = Path(ge=1, le=2**31-1)`.
- Testi: API `test_huge_version_number_is_4xx`.

## BUG-008 · medium · API/purchase-orders/approve
**Vanhentunut tilausluonnos voidaan hyväksyä suunnitelman muututtua.**
- Toisto: `create_purchase_order_draft` → `update_building_dimensions {"width_mm": 9000}` →
  `POST /api/purchase-orders/{po}/approve` → 200 `status: approved` (PO:n `data.spec_hash`/`version` ≠ nykyinen).
- Odotus: CLAUDE.md §14 "muutokset mitätöivät niihin liittyvät hyväksynnät" ja §7 "hyväksyntä ennen lähettämistä":
  hyväksyntä vaatii, että PO vastaa projektin nykyistä versiota/spec_hashia (muuten 409), ja muutos merkitsee PO:n vanhentuneeksi.
- Testi: API `test_stale_purchase_order_cannot_be_approved`.

## BUG-009 · medium · API/services/engine.openings_count + services/purchasing
**Kustannus laskee ikkunat ja ovet speksistä, vaikka moottori on pudottanut virheelliset aukot mallista.**
- Toisto: `move_opening O1 offset_mm=0` → `OPENING_AT_JOINT` (O1 ei ole hirsiluettelossa; seinä umpinainen) mutta
  `GET /materials` → kustannusrivi "Aukko window" määrä 4 (kelvollisia 3).
- Seuraus: tarjous/kustannus sisältää tuotteen, jolle ei ole aukkoa; hirsiluettelo sisältää hirret aukon kohdalla (ks. BUG-001).
- Odotus: laske vain mallissa olevat aukot, tai estä tarjous/PO, kun malli sisältää error-issuen.
- Testi: API `test_cost_counts_only_openings_that_exist_in_the_model`.

## BUG-010 · low · AI simulaattori (app/ai/simulator.py)
**Miinusmerkki pudotetaan lukuarvosta.** `muuta katon kaltevuudeksi -5 astetta` → `set_roof_pitch(5)` onnistuu;
`suunnittele -6 x 8 m mökki` → `create_building(6000 × 8000)`. Odotus: kieltäytyminen/kysymys, ei hiljaista etumerkin muutosta.
Testi: API `test_simulator_does_not_silently_drop_minus_sign[2]`. (Työkalujen oma validointi toimii; vika on säännöissä: `NUM`-regex ei sisällä etumerkkiä.)

## BUG-011 · low · engine/validate
**Tyhjä malli (ei seiniä) on `production_blocked = false`; `validate_design`: "Tuotanto sallittu".** Syy: `LOG_RULES_SIMULATED` ja
profiili-issuet lisätään vain, jos seiniä on. Tuotantotyökalut kieltäytyvät silti (NOT_IN_MVP), mutta viesti on harhaanjohtava ja
tyhjästä projektista voi luoda 0 € tarjouksen ja 0 m³ tilausluonnoksen. Odotus: `production_blocked = true` (tai erillinen "ei sisältöä" -tila).
Testi: API `test_empty_model_must_not_report_production_allowed`.

## BUG-012 · low · engine/ops
**Validoinnin aukkoja:** (a) `add_terrace` hyväksyy surkastuneen monikulmion (pinta-ala 0,0 m²); (b) `set_lock {"target":"field","path":"a.b.c"}`
hyväksyy olemattoman polun ja tallentaa sen `locked_fields`-listaan (turha, mutta antaa väärän turvallisuudentunteen kirjoitusvirheessä, esim. `roof.pitch`).
Testi: engine `test_degenerate_terrace_polygon_rejected`, `test_lock_path_must_refer_to_existing_property`.

---

## Havainnot ilman virhekirjausta (suunnittelupäätöksiä tai kapeita riskejä)

- **OBS-1 hukka ≠ ostettu − valmis.** `waste_volume_m3` (1,021 m³) sisältää vain terän, päätyvarat ja ei-hyödynnettävät jäännökset;
  höyläyshukka (4,150 m³ = aihion ja valmiin profiilin ero) raportoidaan erikseen `material_balance.planing_loss_m3`:ssa.
  Tase sulkeutuu (residuaali ~1e-14) ja kenttä on dokumentoitu, mutta käyttäjälle näytettävä "hukka" voi vaikuttaa pieneltä
  (ostettu 23,41 m³ vs valmis 17,67 m³). Suositus: näytä UI:ssa molemmat tai "kokonaishukka".
- **OBS-2 set_corner_type** muuttaa lukittujen seinien hirsigeometriaa (ulkonema), koska nurkkatyyppi on rakennustason asetus
  eikä seinäkohtainen; `wall.locked` ei estä sitä. Harkitse `corner_type`-polun lisäämistä lukitusmalliin tai varoitusta.
- **OBS-3 Kierto: validointi ennen oikeustarkistusta.** `POST /tools/{nimi}` virheellisellä rungolla vieraan organisaation projektille
  palauttaa 422 eikä 404. Ei paljasta projektin olemassaoloa, mutta järjestys poikkeaa muista reiteistä.
- **OBS-4 `_next_number`** (TAR-/TIL-numerointi: count+1) on kilpailutilanteessa altis uniikkirikolle (rinnakkaiset pyynnöt → 500).
  Koodikatselmointi, ei toistettu. Korjaus: sekvenssi tai uudelleenyritys.
- **OBS-5 Jatkoksen parametrit eivät kulje optimointiin.** Ks. BUG-002; sama syy tekee `GET /materials?end_allowance_mm=500` -kyselystä
  käyttökelvottoman pitkillä seinillä (hirret putoavat). Dokumentoitu rajaus ("jatkos ylävirrassa"), mutta käyttäjälle ei kerrota.
- **OBS-6 Löyhä tyyppikoodaus.** `offset_mm: true` → 1, `"1500"` → 1500 (Pydantic lax mode). JSON Schema sanoo `number`.
  Ei vaaraa, mutta ristiriidassa skeeman kanssa; `strict=True` -kentät tai `StrictFloat` tiukentaisivat.
- **OBS-7 Tuotantoesto toimii:** mikä tahansa ei-tyhjä malli on `production_blocked = true` (EFFECTIVE_HEIGHT_SIMULATED, PROFILE_DATA_UNVERIFIED,
  LOG_RULES_SIMULATED). Ei viennin endpointtia valmistustiedostoille (btlx/dxf/step/ifc → 404), työkalut → 409 + audit.


## Korjaustila 2026-12-12
Kaikki BUG-001…BUG-012 korjattu ja niiden QA-testit läpäisevät ilman xfail-merkintää (engine 421 passed, API 227 passed).
- Moottori: BUG-002 (yhteinen kapasiteettisääntö optimize/capacity.py, suurin hirsi 12 155 mm), BUG-005 (WALL_OVERLAP), BUG-011 (EMPTY_MODEL), BUG-009 (moottoripuoli).
- API/ops: BUG-001 (aukkoja rikkovat muutokset 422, update_building_dimensions opening_policy), BUG-003, 004, 006, 007, 008 (STALE-tilaukset), 009, 010, 012; OBS-3, OBS-4.

## Vaihe 2 (2026-12-12, docs/QA_PHASE2.md)
- BUG-013…BUG-022: kaikki korjattu (viewerin sisäiset kustannukset ja tapahtumien argumentit redaktoitu, viewer ei näe luonnoksia, esimerkkihintatarjouksen kuittaus, ulkoseinän poisto vain allow_exterior + vahvistus, huone/terassi/väliseinä-sijaintitarkistukset, terassiala ±1 %, stale vain spec_hashin muuttuessa, käsirivien rajat 422). Regressiotestit: engine/tests/test_geometry_qa_phase2.py, services/api/tests/test_phase2_review_fixes.py.

## Komponentit ja vaihe 3 (2026-12-13, docs/QA_COMPONENTS_PHASE3.md)
- BUG-023…032 ja SEC-035…037 korjattu (asiakasorganisaatiokohtainen rajaus customer_org_id, yhtenäinen kutsuvastaus + email_verified, customer/internal_notes, TRUSTED_PROXY_HOPS, atomiset tarjouspyynnöt ja hyväksynnät, kommenttien nopeusrajat, katteiden min-kaltevuus ylöspäin, sähkökiuas-virhe, indeksit, fields_missing). Migraatio 0005. Regressiot: services/api/tests/qa_probes/.

## Vaihe 5 (2026-12-13, docs/QA_PHASE5.md)
Löydökset BUG-046…054 ja SEC-042…049 (keskitaso: SEC-045, SEC-042, SEC-046, BUG-051). Kaikki korjattu paitsi: SEC-047 (julkiset hinnat embedissä, omistajan päätös OQ-I-007), DNS TXT -haku (OQ-I-006), CAPTCHA (OQ-I-008), INTERNAL_API_TOKEN/EMBED_IP_HASH_SALT Key Vaultiin (OQ-I-009), rajoittimet prosessikohtaisia (Redis usealle replikalle). Probe-testit services/api/tests/qa_probes/test_qa5_phase5.py ilman xfailia.

## Konfiguraattori, rakenteet ja demo (2026-12-13, docs/QA_CONFIGURATOR_STRUCTURE.md)
BUG-055 (upotus ohitti AI_DENIED_ARGS, ulkoseinän poisto) ja SEC-050 (demo-login ilman rajoitinta, nyt 30/h/IP) korjattu. Auki: SEC-051 julkinen staging demo-omistajana (riskit raportissa), BUG-057 esimerkkimerkintä ryhmätasolle, BUG-058 palkin uskottavuusvaroitus, BUG-056 Puumesta-mittavastaavuudet/peittoleveys, BUG-059 fraktiomitat.

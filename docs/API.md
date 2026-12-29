# API-sopimus (v1, MVP)

Omistaja: system-architect (toteutus T-005: backend-developer). Toteutus: `services/api` (FastAPI).
Tietotyypit: `engine/logengine/model.py` (Pydantic; JSON Schema: `GET /api/schema/{BuildingSpec|GeneratedModel|CuttingPlan|CostBreakdown|Library}`).
Kaikki mitat mm. Kaikki vastaukset JSONia (paitsi viennit), virheet muodossa
`{"detail": {"code": "...", "message": "suomeksi", ("errors" | "details"): ...}}`.
OpenAPI: `GET /api/openapi.json`, selain: `/api/docs` – ei käytössä, kun `APP_ENV=production` (ohitus `API_DOCS=1/0`).

## Virhekoodit

| HTTP | code | Milloin |
|---|---|---|
| 401 | `UNAUTHORIZED` | puuttuva/virheellinen/vanhentunut tunnus, väärä salasana |
| 403 | `FORBIDDEN` | rooli ei riitä (katselija muuttaa, ei-omistaja poistaa/hyväksyy) |
| 404 | `NOT_FOUND` | ei löydy **tai kuuluu toiseen organisaatioon** |
| 404 | `UNKNOWN_TOOL` | tuntematon työkalun nimi |
| 409 | `LOCKED_FIELD` | lukitun ominaisuuden muutos ilman `confirm_locked: true` (`details.locked` = polut) |
| 409 | `PRODUCTION_BLOCKED` | tuotanto-/valmistustyökalu, kun `production_blocked = true` |
| 409 | `NOTHING_TO_UNDO`, `NOTHING_TO_REDO`, `INVALID_STATE` | |
| 409 | `STALE` | tilausluonnos ei vastaa projektin nykyistä versiota/spec_hashia (suunnitelma muuttunut) → luo uusi luonnos |
| 413 | `PAYLOAD_TOO_LARGE` | pyynnön runko yli `MAX_BODY_BYTES` (oletus 1 MB) |
| 422 | `VALIDATION_ERROR` | virheelliset argumentit (`errors` = virhelista `[{loc, msg, type}]`, ei syötearvoja), NaN/Infinity, ohjausmerkit (NUL ym.), tyhjä/välilyönti-nimi, rakennekatto ylittyy, tai muutos tekisi aukosta virheellisen (ks. alla) |
| 429 | `LOGIN_LOCKED` | liian monta epäonnistunutta kirjautumista (tili tai IP); `Retry-After`-otsake |
| 429 | `RATE_LIMITED` | AI-chat: käyttäjän minuuttiraja; `Retry-After` |
| 429 | `AI_QUOTA_EXCEEDED` | AI-chat: organisaation päiväkiintiö käytetty (`detail.limit`) |
| 501 | `NOT_IN_MVP` | toiminto ei ole MVP:ssä |
| 502 | `AI_ERROR` | AI-palvelu epäonnistui; chatin muutokset peruttu |
| 503 | `AI_UNAVAILABLE`, `DB_UNAVAILABLE` | |
| 503 | `BUSY` | raskaan laskennan (katkaisuoptimointi, PDF) samanaikaisuusraja täynnä; `Retry-After: 5` |

Kaikki 429/503-vastaukset kannattaa käyttöliittymässä näyttää käyttäjälle ja yrittää uudelleen `Retry-After`-ajan jälkeen.

### Syötteiden rajat (T-010)
- Kaikki liukuluvut äärellisiä; koordinaatit (myös terassin `x_mm`, `y_mm` ja suorakaiteen kulmat) ±100 000 mm.
- Tekstikentät: C0-ohjausmerkit (paitsi tab/LF/CR) ja DEL hylätään kaikissa rungoissa, myös `/auth/login`.
  Projektin ja asiakkaan nimi trimmataan, tyhjä → 422. Asiakkaan `address`: litteä objekti, ≤ 20 kenttää, arvot
  teksti ≤ 300 / luku / null.
- Versiopolku `/versions/{n}`: int32 (yli → 422, olematon → 404).
- Rakennekatot per speksi (`logengine.ops.LIMITS`): seiniä 60, aukkoja 200, huoneita 40, terasseja 10, seinän pituus
  30 000 mm, seinien + terassien ulottuma 40 000 mm. Vain kattoa kasvattava muutos hylätään.
- Terassin pinta-ala ≥ 0,01 m². `set_lock` (target `field`) vaatii olemassa olevan polun.
- `calculate_costs.extras`: vain luetellut avaimet, määrä 0–100 000.
- Katkaisuparametrit kvantisoidaan (välimuisti, SEC-007): `kerf_mm` 0,5 mm, `end_allowance_mm` 1 mm,
  `min_reusable_offcut_mm` 50 mm, `stock_length_mm` 100 mm askelin; käytetyt arvot `cutting_plan.params`-kentässä.

## Autentikointi ja roolit
`POST /api/auth/login {email, password}` → `{token, token_type, user, organization, role}`. Epäonnistumiset rajoitetaan:
`LOGIN_MAX_FAILURES` (5) / `LOGIN_WINDOW_S` (15 min) per sähköposti → tili lukittu `LOGIN_LOCKOUT_S` (15 min),
`LOGIN_IP_MAX_FAILURES` (50) per IP → 429 `LOGIN_LOCKED` + `Retry-After`; epäonnistumiset audit-lokiin
(`auth.login_failed`, sähköposti SHA-256-tiivisteenä + IP). Pyynnöissä
`Authorization: Bearer <token>` (JWT HS256, voimassa `JWT_TTL_MINUTES`, oletus 12 h). `GET /api/auth/me`.
Rooli luetaan jäsenyydestä jokaisella pyynnöllä: `owner` (kaikki), `designer` (muokkaus), `viewer` (vain luku ja viennit).
Jokainen resurssi kuuluu organisaatioon (`organization_id`); toisen organisaation resurssi palauttaa 404.
Kehitystilassa (`APP_ENV=dev`, `python -m app.seed`) on käyttäjä `demo@lappilog.local` / `demo` (owner).

## Projektit
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/projects | kaikki | `Project[]` (`{id, name, manufacturer, status, current_version, customer_id, created_at, updated_at}`) |
| POST | /api/projects | designer+ | `{name, template?: "test_building"\|"empty", from_template?: <pohjamallin id>, template_params?: {…}, customer_id?}` → 201 Project. `from_template` luo tyhjän projektin ja ajaa `create_from_template`-työkalun samassa transaktiossa (versio 2, tapahtuma `create_from_template`); `template_params` = työkalun valinnaiset argumentit (`width_mm`, `depth_mm`, `roof_pitch_deg`, `heater_type` …; ks. `GET /api/templates` → `params`). Virhe → 422, projektia ei synny. `from_template` ei yhdisty `template: "test_building"`-arvoon. |
| GET | /api/projects/{id} | kaikki | `{project, spec: BuildingSpec, version, role, can_undo, can_redo}` |
| PATCH | /api/projects/{id} | designer+ | `{name?, customer_id?}` → kuten GET |
| DELETE | /api/projects/{id} | owner | 204 |
| GET | /api/projects/{id}/model | kaikki | GeneratedModel (johdettu aina nykyisestä speksistä; välimuisti spec_hashilla) |
| GET | /api/projects/{id}/materials | kaikki | `{cutting_plan: CuttingPlan, costs: CostBreakdown\|null, material_balance, cost_error, pricing: {version, is_example, warning}, spec_hash, version}`; kyselyparametrit `kerf_mm`, `end_allowance_mm`, `stock_length_mm` |
| GET | /api/projects/{id}/versions | kaikki | `[{version, event_id, tool, kind, source, summary, undone, status, spec_hash, created_by, created_at, current}]` uusin ensin |
| GET | /api/projects/{id}/versions/{n} | kaikki | `{version, spec, spec_hash, status, created_at}` |
| POST | /api/projects/{id}/versions/{n}/restore | designer+ | palauttaa version n sisällön uutena versiona (kumottavissa) → ToolResult |
| GET | /api/projects/{id}/events | kaikki | tapahtumaloki (uusin ensin), `?limit=` |
| POST | /api/projects/{id}/undo, /redo | designer+ | → ToolResult; ei mitään → 409 `NOTHING_TO_UNDO`/`NOTHING_TO_REDO` |
| GET | /api/projects/{id}/quotations | kaikki | tarjoukset, ks. luku "Tarjoukset" |
| GET | /api/projects/{id}/purchase-orders | kaikki | tilausluonnokset (`status` draft\|stale\|approved, `sent` aina `false`) |
| POST | /api/purchase-orders/{po_id}/approve | owner | sisäinen hyväksyntä; **ei lähetä** tilausta; vanhentunut → 409 `STALE` |
| GET/POST | /api/customers | kaikki / designer+ | asiakkaat `{name, email?, phone?, address?}` |

`material_balance` = `logengine.optimize.material_balance`: `purchased_m3 = pieces_raw_m3 + kerf_and_allowances_m3 +
reusable_offcuts_m3 + non_reusable_offcuts_m3` (`balance_residual_m3` ≈ 0), lisäksi `nominal_m3`, `planing_loss_m3`.

### Undo/redo-semantiikka
Jokainen muutos luo uuden `ProjectVersion`in ja `ToolEvent`in. Undo kumoaa uusimman kumoamattoman muutoksen luomalla
uuden version, jonka sisältö = kumotun muutoksen `version_before`; redo luo uuden version = `version_after`.
Undo/redo-tapahtuma osoittaa kohteeseen (`target_event_id`). Uusi muutos tyhjentää redo-pinon. Versiohistoria ei
koskaan muutu (vain lisätään).

## Tarjoukset (vaihe 2)
Tarjous sidotaan projektin versioon (`version`) ja `spec_hash`iin; mallin muutos → `stale`. Raha on kokonaislukusentteinä
(`*_cents`, `Decimal`-laskenta, ROUND_HALF_UP riveittäin; summat = rivien summat); prosentit ja määrät ovat merkkijonoja
(`"25.50"`). Esimerkkihinnoilla tarjous kantaa merkinnän **`ESIMERKKIHINTA – EI SITOVA`** (`example_price_notice`, rivillä
`is_example_price`, PDF-leima). Mitään ei lähetetä: `send` on pelkkä tilamerkintä.

| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/projects/{id}/quotations | designer+ | luo tarjouksen nykyisestä versiosta (201, sisäinen näkymä) |
| GET | /api/projects/{id}/quotations | kaikki | lista (uusin ensin), sivutettu `?limit=` (oletus 50, 1–200) `&offset=`; kokonaismäärä otsikossa `X-Total-Count`; `?variant=customer\|internal` |
| GET | /api/projects/{id}/quotations/{qid} | kaikki | yksi tarjous; `?variant=` |
| PATCH | /api/projects/{id}/quotations/{qid} | designer+ | muokkaus, vain `draft` (muuten 409 `INVALID_STATE`) |
| POST | .../{qid}/review | owner | draft → reviewed (sisäinen tarkastus) |
| POST | .../{qid}/send | owner | reviewed → sent (vain tila). Body (valinnainen) `{customer_org_id?}`: vastaanottaja; oletus projektin ainoa aktiivinen jako, usean jaon projektilla ilman valintaa 422 `CUSTOMER_REQUIRED` (BUG-023). Portaali näyttää tarjouksen vain vastaanottajalle |
| POST | .../{qid}/accept | owner | reviewed/sent → accepted; body `{note?, acknowledge_example_prices?}`; esimerkkihintainen tarjous vaatii `acknowledge_example_prices: true`, muuten 409 `EXAMPLE_PRICES` |
| POST | .../{qid}/reject | owner | reviewed/sent → rejected; body `{note?}` |
| GET | .../{qid}/pdf | kaikki | PDF; `?variant=customer\|internal` (liite) |

`variant`: oletus `internal` owner/designer-roolille ja `customer` viewer-roolille; viewerin `variant=internal` → 403.
Asiakasversio ei sisällä kustannuksia, katteita, sisäisiä huomautuksia, moottorin CostBreakdownia eikä käyttäjätunnisteita
(erillinen serialisointi `customer_data`; asiakas-PDF muodostetaan siitä). Muut organisaatiot: 404.

**Luottamusraja ja katselmoinnin korjaukset (vaihe 2, pääagentin päätökset P1–P8).**
- P1 (BUG-013/014, SEC-025): sisäinen näkymä (kustannus, kate, sisäiset huomautukset) vain, kun organisaatio on
  `manufacturer` ja rooli `owner`/`designer` (`Ctx.can_see_internal`). Viewer ja asiakasorganisaation (kind≠manufacturer)
  käyttäjät saavat: `GET /materials` → `costs` vain `{vat_pct, customer_total_excl_vat_eur, customer_total_incl_vat_eur,
  contains_example_prices}` (ei `internal_lines`, `internal_total_eur`, `margin_pct`); `GET /events` ja `/versions` →
  `args`-kentästä poistetaan `internal_notes, margin_pct, vat_pct, manual_lines, line_margins` ja
  `calculate_costs`/`generate_quotation`-tapahtumien `summary` korvataan neutraalilla tekstillä; työkalu
  `calculate_costs` palauttaa vain asiakashinnan (myös AI:n asiakaskanavassa); tarjouksen variantti on aina `customer`
  (`variant=internal` → 403, myös luonti/PATCH/siirtymien vastaukset). REST: `margin_pct`, `internal_notes`,
  `manual_lines`, `line_margins` (POST/PATCH/`generate_quotation`-työkalu) vain näille rooleille, muuten 403.
- P2 (BUG-015): viewer näkee vain tilat `reviewed, sent, accepted, rejected, expired`; muut → listasta pois, yksittäinen
  haku ja PDF → 404.
- P3 (BUG-016, SEC-028): `accept`/`reject` vain `owner`; `accept` + esimerkkihinnat → `acknowledge_example_prices: true`
  (kuittaus kirjataan auditiin) tai 409 `EXAMPLE_PRICES`. Tilasiirrot ja PATCH lukitsevat projektirivin (`SELECT … FOR UPDATE`).
- P4 (BUG-020): `stale` vain jos `spec_hash` muuttuu (versionumero ei riitä); tila lasketaan luettaessa lennossa ja
  tallennetaan, kun kirjoittava pyyntö (siirtymä/PATCH) kohtaa muuttuneen mallin.
- P5 (BUG-021, SEC-027): `manual_lines` ≤ 50 riviä, `quantity` ≤ 100 000, `unit_cost_eur` ≤ 10 000 000, rivin
  `margin_pct` ≤ 300; tarjouksen loppusumma ≤ 999 999 999 999 € → muuten 422 `VALIDATION_ERROR` ennen tietokantaa.
- P6 (SEC-029/030): enintään 200 tarjousta/projekti (409 `LIMIT`); `valid_until` ≤ tänään + 365 pv; GET-pyynnöt eivät kirjoita
  (`expired` ja `stale` lasketaan vastaukseen, kantaan vasta kirjoittavassa pyynnössä).
- P8 (SEC-031): AI:n asettamat asiakkaalle näkyvät tekstit (`customer_name`, `notes`, `terms`) merkitään kenttään
  `data.ai_authored_fields` (vain sisäinen näkymä) ja varoitukseen `AI_AUTHORED_TEXT` ("AI:n kirjoittama teksti –
  tarkasta"); ihmisen PATCH poistaa merkinnän kyseiseltä kentältä. Asiakaskanavassa AI ei saa asettaa `terms` (ARG_NOT_ALLOWED).

Tilat: `draft`, `reviewed`, `sent`, `accepted`, `rejected`, `expired` (voimassaolo päättynyt; lasketaan lukiessa, tallennetaan
tilasiirtymä- ja muokkauspyynnöissä), `stale` (malli muuttui), `superseded` (korvattu uudella revisiolla). Virheet: 409 `INVALID_STATE`,
`STALE`, `EXPIRED`; 403 rooli; 422 `VALIDATION_ERROR`. Jokainen siirtymä kirjataan `audit_logs`iin
(`quotation.create|update|review|send|accept|reject|expire|stale|supersede|pdf`).

**POST-body** (`QuotationCreate`, kaikki valinnaisia): `customer_name`, `notes` (asiakkaalle), `internal_notes`, `customer_org_id` (vastaanottaja, oltava projektin aktiivinen jako; oletus ainoa jako), `valid_days`
(1–365, oletus 30), `terms` (ehdot), `delivery_scope {code, label, description?, includes[], excludes[]}` (vapaa, ei
oletettua valikoimaa; ehdotetut koodit `log_package`, `weathertight`, `turnkey`), `vat_pct` (0–100; oletus hinnaston ALV,
esimerkkihinnastossa 25,5), `margin_pct` (yleinen kate; oletus hinnaston kate), `extras` (kuten `calculate_costs.extras`),
`manual_lines[{category, description, quantity, unit, unit_cost_eur, margin_pct?, vat_pct?, is_example_price?}]`,
`supersedes_id` (uusi revisio; vanha → `superseded`). **PATCH-body**: `customer_name, notes, internal_notes, terms,
delivery_scope, valid_until | valid_days, vat_pct, margin_pct, line_margins {rivi-id: pct|null}, manual_lines[]` (korvaa
kaikki käsinrivit). Kategoriat: `raw_material, planing, cross_cutting, cnc, openings, windows, doors, roof, floor,
foundation, insulation, accessories, hvac_electrical, labour, packaging, transport, terrace, overhead, other`.
Moottorin rivit luetaan `CostBreakdown.internal_lines`ista kategorian mukaan; tuntematon kategoria → `other`.

**Vastaus (`QuotationView`)**: `{id, project_id, number, version, revision, supersedes_id, status, status_label, variant,
valid_until, spec_hash, total_excl_vat_eur, total_incl_vat_eur, contains_example_prices, example_price_notice, created_at,
updated_at, sent_at, decided_at, data}`; internal lisäksi `reviewed_at, reviewed_by, sent_by, decided_by, decision_note,
created_by`. `data` (customer): `{customer_name, notes, terms, delivery_scope, valid_until, vat_pct, currency,
lines[{id, category, category_label, description, quantity, unit, net_cents, vat_pct, is_example_price}],
category_totals[{category, label, net_cents}], totals{net_cents, vat_cents, gross_cents, vat_breakdown[{vat_pct,
net_cents, vat_cents, gross_cents}]}, project_version, design_status, production_blocked, contains_example_prices,
example_price_notice, disclaimer, disclaimers[]}`. `data` (internal) lisäksi: rivillä `source` (`engine`|`manual`),
`unit_cost_eur`, `cost_cents`, `margin_pct`, `margin_overridden`; `totals.cost_cents`, `totals.margin_cents`,
`general_margin_pct`, `internal_notes`, `warnings[]` (`EXAMPLE_PRICES, PRODUCTION_BLOCKED, NO_TERMS, NO_DELIVERY_SCOPE,
NO_CUSTOMER_NAME`), `pricing`, `costs` (moottorin CostBreakdown, vain sisäinen). Rivi-id: `E<n>` moottoririvi, `M<n>` käsinrivi.
Työkalu `generate_quotation` luo saman rakenteen (draft) ja palauttaa kuten ennen.

## Komponenttikirjasto (kaikki kirjautuneet roolit, myös viewer)
Tuotetiedot ovat julkista lähdetietoa (`manufacturers/components/*.json`, docs/COMPONENTS.md). Kirjaston `version`
ja jokaisen tuotteen `status`/`source`/`checked` palautetaan sellaisenaan; puuttuva tieto on `null` (ei täydennetä).
`price_eur` on lähteen julkinen vähittäishinta (`price_status` kertoo lähteen), ei tarjoushinta eikä sisäinen hinnasto;
sisäisiä hinnastoja ei palauteta tässä rajapinnassa.

| Metodi | Polku | Kuvaus |
|---|---|---|
| GET | /api/components | `?category=` (windows\|doors\|trims\|chimneys\|sauna_heaters\|sauna_benches\|finishes\|roofing; puuttuessa kaikki), `type`, `manufacturer`, `status`, `use`, `min_power_kw`, `max_power_kw`, `room_volume_m3`, `width_mm`, `height_mm` (suodatus engine-paketin `list_components`-haulla), `limit` 1–200 (oletus 50), `offset` ≥ 0 → `{library, total, limit, offset, items}` |
| GET | /api/components/{id} | `{library, library_category, item}`; tuntematon id → 404 `NOT_FOUND` |

`library` = `{manufacturer, version, digest, catalogs: [{category, catalog, catalog_version, checked, item_count}], load_issues}`.
Jokaisella `items`-rivillä on lisäksi `library_category` (monikko, sama kuin `category`-suodatin) tuotteen oman
`category`-kentän (yksikkö, esim. `window`) rinnalla. Virheellinen suodatin → 422 `VALIDATION_ERROR`; ei kirjautumista → 401.
Sama haku on AI:lle ja käyttöliittymälle työkaluna `list_components` (compute; ei uutta versiota). Lisäsuodattimet:
`subcategory` (finishes: wall_stain\|interior_stain; kategoria voi olla myös suoraan `wall_stain`/`interior_stain`),
`pitch_deg` (roofing: sallii kattokaltevuuden), `color` (väri: koodi tai nimi, osamerkkijono).

### Pohjamallit
| Metodi | Polku | Kuvaus |
|---|---|---|
| GET | /api/templates | `?category=` (sauna\|outbuilding\|cottage\|garage\|storage\|office) → `{total, items: [{id, name, description, category, defaults, params: [{name, label, kind, default, min, max, unit, step? \| choices}], preview: {area_m2, area_basis, rooms, width_mm, depth_mm, shape, features, terrace_m2}, reference?, variants?: [{id, width_mm, depth_mm, area_m2, reference_model, reference_area_m2, depth_source, status: "preliminary"}]}], unsupported: [{id, name, reason}]}`; kaikki kirjautuneet (myös viewer) |

Moduulimitoitetut mallit `katos`, `varasto` ja `konehalli`: `width_mm`/`depth_mm` `step: 2400` (arvo = min + k · 2 400;
muu → 422 `VALIDATION_ERROR` "ei ole moduulijaon mukainen"). `konehalli` lisäksi `door_height_mm`. Katos: hirsinen
takaseinä, avoin etusivu pilareilla ja palkilla (docs/GEOMETRY_ENGINE.md "Pohjamallit").

Vertailumalleja kokoluokaltaan vastaavat omat mallit (2026-12-13): `saunamokki-kylpytupa`, `saunamokki-oma-sisaankaynti`,
`saunamokki-monitoimi`, `pihasauna-kuisti`, `pihasauna-pukuhuone`, `aitta-makuuhuone`. `reference` kertoo vertailumallin ja
lähteen; kokoluokka `size` (choice) asettaa johdetut mitat (`variants[]`, status `preliminary`).

Uusi projekti pohjamallista: `POST /api/projects {name, from_template, template_params?}`. Olemassa olevan suunnitelman
korvaus: työkalu `create_from_template` (mutate) hylätään 409 `CONFIRM_REQUIRED`, jos suunnitelmassa on jo seiniä, aukkoja,
huoneita, kalusteita tai terasseja, ellei bodyssa ole `"confirm_replace": true` (vain käyttöliittymä; AI:n kutsuista se
hylätään `APPROVAL_REQUIRED`-virheellä). Korvaus luo uuden version ja on kumottavissa.

## Työkalut (sama rajapinta käyttöliittymälle ja AI:lle)
`GET /api/tools` → `[{name, description, input_schema, kind: "mutate"|"compute"|"blocked"}]` (ei vaadi kirjautumista).
`GET /api/schema/{tool_name}` → työkalun JSON Schema.

`POST /api/projects/{id}/tools/{tool_name}` (designer+), body = työkalun argumentit (JSON-objekti; `additionalProperties: false`).
Vastaus (**ToolResult**): `{event_id, version, spec, model: GeneratedModel, issues, summary, changed_paths, can_undo, can_redo, result?}`.
- `mutate`: uusi versio, jos jokin muuttui (`changed_paths` id-pohjaisina polkuina, esim. `floors[F0].openings[O1].offset_mm`).
  Muutos palauttaa suunnitelman tilaan `draft`, jos se oli pidemmällä (hyväksynnät mitätöityvät, CLAUDE.md §14).
- `compute`: ei uutta versiota; tulos kentässä `result`; tapahtuma kirjataan.
- `blocked`: 409 `PRODUCTION_BLOCKED` (kun malli on tuotantoestetty, MVP:ssä aina) tai 501 `NOT_IN_MVP`; yritys kirjataan audit-lokiin.

Aukkojen kelpoisuus (BUG-001): mikä tahansa muokkaava työkalu, joka tekisi aukosta virheellisen moottorin
säännöillä (`OPENING_AT_JOINT`, `OPENING_OVERLAP`, `OPENING_OUTSIDE_WALL`, `OPENING_ABOVE_WALL_TOP` …), hylätään:
422 `VALIDATION_ERROR`, `errors = [{loc: ["openings", id], opening_id, code, msg, type}]`. Jo ennestään virheelliset
aukot (vanha data) eivät estä muita muutoksia. Lukitustarkistus (409) tehdään ennen kelpoisuustarkistusta.

Luonnosten vanheneminen (BUG-008): jokainen uusi versio (muutos, undo, redo, palautus) merkitsee projektin vanhemmista
versioista tehdyt `draft`-tilaiset tilausluonnokset ja avoimet (`draft`/`reviewed`/`sent`) tarjoukset tilaan `stale`. `POST /purchase-orders/{id}/approve`
vaatii, että luonnoksen `version` ja `data.spec_hash` vastaavat nykyistä versiota; muuten 409 `STALE`.
Kustannusten ikkuna-/ovirivit lasketaan vain mallissa olevista (kelvollisista) aukoista (BUG-009).

Lukitukset: `Wall.locked`, `Opening.locked`, `Roof.locked` tai `BuildingSpec.locked_fields` (polut, esim. `roof.pitch_deg`,
`target_wall_height_mm`, `floors[F0].walls[W5]`; polku lukitsee myös alipolkunsa). Aukon muutos lukitulla seinällä on lukittu.
Muutos → 409 `LOCKED_FIELD`, ellei bodyssa ole `"confirm_locked": true` (vain käyttöliittymä; AI:n kutsuista se poistetaan aina).

| Työkalu | Laji | Argumentit (mm, astetta) |
|---|---|---|
| create_building | mutate | `width_mm, depth_mm` (2000–30000, ulkomitat), `target_wall_height_mm?`=2600, `exterior_profile_id?`, `corner_type?` cross\|short\|miter\|dovetail\|city (ristinurkka, lyhytnurkka, jiirinurkka, lohenpyrstönurkka, citynurkka; docs/LOG_RULES.md), `roof_pitch_deg?`=30, `ridge_axis?` x\|y, `name?` – korvaa kerrokset/terassit |
| update_building_dimensions | mutate | `width_mm?, depth_mm?, target_wall_height_mm?` (vähintään yksi), `opening_policy?` = `reject` \| `relocate` \| `remove`; vain suorakulmainen rakennus; väliseinät skaalataan, aukkojen `offset_mm` rajataan seinälle; jos aukko jäisi virheelliseksi: `reject` (oletus) → 422, `relocate` → siirto samalla seinällä lähimpään kelvolliseen kohtaan 50 mm askelin (ensisijaisesti ilman `OPENING_NEAR_JOINT`-varoitusta; ellei löydy → 422), `remove` → aukko poistetaan; siirrot/poistot summaryssä |
| create_room | mutate | `name, function?, polygon: [{x,y}]≥3, floor_id?, id?` |
| update_room | mutate | `room_id, name?, function?, polygon?` |
| add_wall | mutate | `start{x,y}, end{x,y}` (akselinsuuntainen), `kind?`=interior, `profile_id?`, `floor_id?, id?` |
| update_wall | mutate | `wall_id, start?, end?, kind?, profile_id?` |
| set_log_profile | mutate | `wall_id` (id tai `all_exterior`/`all_interior`), `profile_id`; suorakaiteen ulkomitat säilytetään |
| add_window | mutate | `wall_id, offset_mm, width_mm?`=1200, `height_mm?`=1200, `sill_mm?`=900, `product_ref?, id?` |
| add_door | mutate | `wall_id, offset_mm, width_mm?`=1000, `height_mm?`=2100, `sill_mm?`=0, `product_ref?, id?` |
| remove_wall | mutate | `wall_id`, `remove_openings?`=true, `allow_exterior?`=false (ulkoseinä vain käyttäjän vahvistuksella; AI:lta hylätään), `keep_roof_outline?`=false (avoin sivu, esim. katos: suorakaiteen ulkoääriviiva tallennetaan katon siiveksi `A`, joten katto säilyy; vaatii `allow_exterior` ja suorakulmaisen rungon) |
| move_opening | mutate | `opening_id, offset_mm, wall_id?` |
| update_opening | mutate | `opening_id, width_mm?, height_mm?, sill_mm?, offset_mm?, product_ref?` |
| remove_opening | mutate | `opening_id` |
| set_roof_type | mutate | `type` gable\|shed\|flat, `ridge_axis?, overhang_mm?, shed_high_side?, gable_logs?` (false = päädyt eivät ole hirttä, esim. avoin katos; null = ennallaan) |
| set_roof_pitch | mutate | `pitch_deg` (0 < x < 60) |
| add_terrace | mutate | `polygon` **tai** `x_mm, y_mm, width_mm, depth_mm`; `level_mm?, id?` |
| set_corner_type | mutate | `corner_type` (cross\|short\|miter\|dovetail\|city), `corner_overhang_mm?` (vain cross) |
| set_opening_product | mutate | `opening_id, product_ref` (ikkuna/ovi komponenttikirjastosta; null poistaa), `resize?`=false |
| set_opening_trim | mutate | `opening_id, exterior_ref?, interior_ref?` (trims; null poistaa, puuttuva = ei muutosta) |
| add_fixture | mutate | `kind` chimney\|sauna_heater\|sauna_bench, `product_ref?` (pakollinen piipulle ja kiukaalle), `x_mm, y_mm` (keskipiste), `rotation_deg?` 0\|90\|180\|270, `room_id?, params?` (laude: `length_mm, depth_mm, tiers, …`), `floor_id?, id?` |
| update_fixture | mutate | `fixture_id, product_ref?, x_mm?, y_mm?, rotation_deg?, room_id?, params?` |
| remove_fixture | mutate | `fixture_id` |
| set_sauna_bench | mutate | `room_id`, `shape` straight\|l_shape\|u_shape\|stepped, `tiers?` 1–3, `wall?` n\|e\|s\|w, `wing_side?` left\|right, `wing_length_mm?`, `product_ref?` (oletus kirjaston `generic-<shape>`), `floor_id?` – korvaa huoneen lauteen (id säilyy); ei mahdu kiukaan suojaetäisyyksineen → 422 `VALIDATION_ERROR` syineen (docs/GEOMETRY_ENGINE.md "Saunan lauteet ja ikkunat"). Konfiguraattorissa vain `room_id, shape, tiers` |
| place_window | mutate | `wall_id` (ulkoseinä), `room_id?`, `width_mm?`=900, `height_mm?`=900, `sill_mm?`, `bench_window?`=false (laudeikkuna: 1000 × 400, alareuna ylin laude + 200 mm), `product_ref?`, `id?` – sijainti seinän vapaaseen kohtaan automaattisesti; ei paikkaa → 422 `VALIDATION_ERROR` (`details[0].type: no_free_position`). Konfiguraattorissa vain `id, wall_id, bench_window, width_mm, height_mm` |
| set_wall_finish | mutate | `exterior_stain_ref?, interior_stain_ref?` (finishes; null poistaa) |
| set_roof_material | mutate | `roof_material_ref` (roofing; null poistaa), `color_code?` |
| set_roof_structure | mutate | `system` trusses\|rafters\|purlins\|none (schema 1.4; docs/GEOMETRY_ENGINE.md "Kantavat rakenteet"), `spacing_mm?` 300–2400 (k-jako; null = kirjaston luonnosoletus), `member_section?, ridge_section?, purlin_section?` (rakennekirjaston id, `uses`-tarkistus → 422), `sheathing?` boards\|battens\|none, `underlay?` membrane\|none, `snow_load_kn_m2?` = maan ominaislumikuorma s_k (0–10, vaatii `snow_load_source`; status `user_entered`), `snow_load_country?` (ISO-2; oletus projektin maa, muuten organisaation maa). Jos maaprofiilissa on kansallinen arvojoukko (FI: 2,0 / 2,5 / 2,75 / 3,0 / 3,5 kN/m², YM 6/16), muu arvo → 422 `VALIDATION_ERROR` (`details[0].allowed`); maa ilman arvojoukkoa → hyväksytään tarkistamattomana (info). **AI:n kutsu lumikenttiin hylätään** `ARG_NOT_ALLOWED` (skeemasta piilotettu). Orret vain harja-/pulpettikatolla (tasakatto → 422). Upotuksessa ja konfiguraattorissa vain `system` |
| add_column | mutate | `x_mm, y_mm, section_id` (uses: column), `base_z_mm?`=0, `height_mm?` (null = automaattinen: tuettavan palkin alapinta / kattolinja / seinän yläpinta), `purpose?` terrace_canopy\|open_space\|ridge_support\|other, `id?` – ei upotuksessa/konfiguraattorissa |
| add_beam | mutate | `start{x,y}, end{x,y}, section_id` (uses: beam), `top_z_mm?` (null = ulkoseinien yläpinta), `support_ids?` (pilarit/seinät, ≤ 10; tuntematon id → 422), `purpose?, id?` – ei upotuksessa/konfiguraattorissa |
| update_structural_member | mutate | `member_id` (C…/B…) + pilarille `x_mm?, y_mm?, base_z_mm?, height_mm?` tai palkille `start?, end?, top_z_mm?, support_ids?`; `section_id?, purpose?`; lukitus `columns[C1]`/`beams[B1]` → 409 |
| remove_structural_member | mutate | `member_id`; poistettu pilari poistetaan myös palkkien `support_ids`-listoista |
| create_from_template | mutate | `template_id`, `name?`, mitat ja mallikohtaiset parametrit (ks. `GET /api/templates`; myös `size?` kokoluokka ja `own_entrance?` no\|yes); vaatii tyhjän suunnitelman tai `confirm_replace: true` |
| list_components | compute | `category` (windows\|doors\|trims\|chimneys\|sauna_heaters\|sauna_benches\|finishes\|roofing\|wall_stain\|interior_stain) + suodattimet kuten `GET /api/components`, `limit?`=50 (≤ 200) → `result: {category, catalog, total, items, truncated}` |
| list_templates | compute | `category?` → `result` kuten `GET /api/templates` |
| set_lock | mutate | `target` wall\|opening\|roof\|field, `id?`, `path?`, `locked?`=true; avaus vaatii `confirm_locked` |
| regenerate_geometry, generate_logs, validate_design, generate_drawings | compute | – |
| calculate_materials, optimize_raw_material | compute | `kerf_mm?, end_allowance_mm?, min_reusable_offcut_mm?, stock_length_mm?` |
| calculate_costs | compute | `extras?: {roof, floor, foundation, insulation, accessories, hvac_electrical, labour, packaging, transport: määrä}` |
| generate_quotation | compute | `customer_name?, notes?, valid_days?`=30 → tallentaa tarjousluonnoksen (draft) |
| create_purchase_order_draft | compute | `delivery_address?, requested_delivery_date?, notes?` → tallentaa tilausluonnoksen (draft, `sent: false`) |
| generate_production_plan | blocked | – |
| export_manufacturing_data | blocked | `format?` json\|csv\|btlx\|dxf\|step\|ifc |

Automaattiset tunnisteet: seinä `W<n>`, ikkuna `O<n>`, ovi `D<n>`, huone `R<n>`, terassi `T<n>`, pilari `C<n>`, palkki `B<n>` (seuraava vapaa).
Kantavat rakenteet (schema 1.4): pilareita ja palkkeja enintään 60 kpl kumpaakin (`LIMIT_EXCEEDED`); `create_building` tyhjentää ne. Moottori ei mitoita: sallittu jänneväli vain julkisesta, nimetystä taulukosta, muuten `null` + `STRUCTURE_SIZING_REQUIRED` (estää tuotannon); lumikuorma `null` → `SNOW_LOAD_UNKNOWN`, annettuna `model.structure.roof_snow_load` + varoitus `ROOF_SNOW_LOAD_PRELIMINARY`; NR-ristikkosäännöt → `NR_TRUSS_*`-varoitukset (ei estoa); ristikot mitoittaa ristikkovalmistaja. Tulokset `model.structure` (muoto: docs/GEOMETRY_ENGINE.md). Tilausluonnoksen `data` sisältää rakenteiden ollessa mallissa lisäksi `structural_lines[]` (`key, group, category, ref, description, quantity, unit, count, volume_m3, pieces, status`), `truss_order[]` (`wing_id, truss_type, type_name_fi, count, span_mm, pitch_deg, spacing_mm, overhang_mm, top_chord_length_mm, height_mm, two_part, min_thickness_mm, min_chord_height_mm, min_web_height_mm, ground_snow_load_kn_m2, roof_snow_load_kn_m2, status`; NR-vähimmäismitat Rakennustiedon NR-ohjeesta 2024, lumikuorma ristikkovalmistajaa varten), `snow_load` (`ground_kn_m2, ground_status` user_entered\|missing`, ground_source, country, roof_kn_m2, mu1, ce, ct, roof_status` preliminary\|missing`, note`; katon s = μ1·Ce·Ct·s_k on alustava, ei mitoitus) ja `structural_note` – ne tilataan erikseen, ei Vaaran hirsitoimituksena.
`create_project` (§12) on `POST /api/projects`.

## Tontti ja sijoittelu (schema 1.5, docs/GEOMETRY_ENGINE.md "Tontti")

Työkalut kulkevat samaa putkea (`POST /api/projects/{id}/tools/{name}`, designer+; viewer → 403; versio, tapahtumaloki,
kumoa/palauta). Malli: `model.site` ja SITE_*-issuet. **Ei määräystenmukaisuustarkastusta.**

| Työkalu | Laji | Argumentit (mm, astetta) |
|---|---|---|
| set_site_boundary | mutate | `points[{x,y}]` (≥ 3, yksinkertainen monikulmio, ≤ 200; `[]` poistaa), `source?` – ei AI:lle |
| set_north | mutate | `north_deg` 0 ≤ x < 360 (todellinen pohjoinen myötäpäivään tontin +y:stä), `latitude_deg?`, `longitude_deg?` (null poistaa, puuttuva = ennallaan) – ei AI:lle |
| set_building_area | mutate | `areas[{id?, polygon, label?}]` (korvaa kaikki, ≤ 10; `[]` poistaa) – ei AI:lle |
| set_site_rules | mutate | `building_rights_m2?` (k-m²), `building_rights_source?`, `min_boundary_distance_mm?`, `min_building_distance_mm?`, `fire_distance_mm?`, `max_floors?`, `max_height_mm?`, `notes?`, `source?`; puuttuva = ennallaan, null poistaa; status `user_entered` – ei AI:lle |
| set_terrain | mutate | `points?[{x,y,z_mm}]`, `slope_pct?` + `slope_direction_deg?` (molemmat), `source?`, `clear?` – ei AI:lle |
| place_building | mutate | `building_id?`=main (tai SB…), `x_mm?`, `y_mm?`, `rotation_deg?` (vastapäivään, normalisoidaan 0–360) |
| add_site_building | mutate | `name, kind?` residential\|sauna\|garage\|storage\|other, `width_mm + depth_mm` **tai** `outline` **tai** `linked_project_id` (saman organisaation projekti; palvelin kopioi ääriviivan ja korkeuden tilannekuvana; muu organisaatio → 404, oma projekti → 422; AI:lta `ARG_NOT_ALLOWED`), `x_mm, y_mm, rotation_deg?, height_mm?, floors?`=1, `id?` (oletus SB<n>) |
| update_site_building | mutate | `building_id, name?, kind?, width_mm?, depth_mm?` (vain suorakaide), `height_mm?, floors?` |
| remove_site_building | mutate | `building_id` |

AI-politiikka: `place_building` ja `*_site_building` ovat suunnittelutyökaluja (AI saa ehdottaa sijoittelua); tontin lähtötiedot
(`policy.SITE_USER_TOOLS`) → `TOOL_NOT_ALLOWED` ja ne piilotetaan mallilta. Upotus ja konfiguraattori: ei tonttityökaluja (403).

Viennit (kaikki roolit, vain kun tontti on; muuten 404): `site-plan.svg` (`image/svg+xml`, deterministinen samalle päivälle)
ja `site-plan.pdf`; `report.pdf` saa asemapiirrososion. Kieli `lang`/käyttäjän kieli.

## Chat
`POST /api/projects/{id}/chat {message}` (designer+, 1–4000 merkkiä; kiintiöt: 429 `AI_QUOTA_EXCEEDED` / `RATE_LIMITED`;
AI-kanava päätetään roolista ja organisaation lajista, docs/AI_AGENTS.md) →
`{reply, tool_calls: [{name, args, ok, result_summary}], mode, pending_approvals, version, spec, model, issues, can_undo, can_redo}`.
`GET /api/projects/{id}/chat` → `{messages}` (käyttäjäkohtainen keskustelu).
AI kutsuu vain yllä olevia työkaluja saman putken kautta (versio + tapahtuma `source = "ai"`, kumottavissa).
Ilman `ANTHROPIC_API_KEY`-muuttujaa käytetään sääntöpohjaista simulaattoria (`services/api/app/ai`).
Jos AI-kutsu kaatuu, kaikki saman viestin muutokset perutaan (502 `AI_ERROR`).

## Viennit (kaikki roolit)
`GET /api/projects/{id}/export/{kind}`, `kind` ∈ `logs.csv` (hirsilista), `cutting.csv` (katkaisusuunnitelma, rivi per kappale),
`model.json` (GeneratedModel), `report.pdf` (pohjapiirustus mitoin ja mittakaavalla, seinät, aukot, hirsiluettelo,
katkaisusuunnitelma ja materiaalitase, kustannukset ESIMERKKIHINTA-merkinnöin, huomiot; nimiö: projekti, versio, päiväys,
status, "LUONNOS – ei tuotantoon"), `purchase-order-draft.pdf` (Vaara-tilausluonnos: aihiot, profiilit, puulaji, pituudet,
määrät, m³; "LUONNOS – ei lähetetty"). CSV: pilkkuerotin, desimaalipiste, UTF-8. Vastauksessa
`Content-Disposition: attachment` ja `X-Project-Version`. Vienti kirjataan `documents`-tauluun ja audit-lokiin
kerran per käyttäjä + versio + muoto + sisältö (toistuvat lataukset eivät kirjoita kantaan, SEC-015).
`report.pdf` ja katkaisuoptimointi kulkevat raskaan laskennan samanaikaisuusrajan kautta (503 `BUSY`).
Luottamusraja (SEC-038, D-011): `report.pdf` näyttää sisäisen kustannuksen, kustannusrivit, katteen ja säästön euroina vain valmistajan
owner/designer-roolille; muille (viewer, production) vain asiakashinnan (alv 0 % ja sis. alv). `model.json` jättää pois `cost_eur`.

### Suunnitteluviennit: `model.ifc`, `permit-drawings.pdf`, `wall-drawings.pdf` ja `materials.xlsx` (CLAUDE.md §5/§10, docs/DOCUMENTS.md)
Samat reitti- ja oikeussäännöt kuin muilla viennillä (`GET /api/projects/{id}/export/{kind}`, JWT-kirjautuminen, projektin
organisaation jäsen, muu organisaatio 404, kirjaus `documents`/audit kerran, `Cache-Control: no-store`). Upotus- ja
konfiguraattorisessiot eivät ole JWT-kirjautumisia eivätkä pääse reiteille (401); julkisia vientireittejä ei ole.
Nämä ovat **suunnitteluvientejä, eivät §9-valmistustiedostoja**: ne eivät vaadi tuotantovapautusta, eivät sisällä hintoja tai
sisäisiä kustannuksia (sama sisältö kaikille rooleille; poikkeus `materials.xlsx`, ks. alla) ja on leimattu luonnokseksi.
| kind | Content-Type | Sisältö |
|---|---|---|
| `model.ifc` | `application/x-step` | IFC4 (SPF, mm): IfcProject → IfcSite (jos tontti) → IfcBuilding → IfcBuildingStorey; IfcWall (+ IfcOpeningElement, IfcWindow/IfcDoor), IfcSpace (huoneet, NetFloorArea), IfcRoof + IfcSlab ROOF, IfcColumn/IfcBeam/IfcMember (kantavat rakenteet), IfcSlab (terassit), kiintokalusteiden osat (IfcBuildingElementProxy), muut tontin rakennukset massamalleina. Pset_Lappilog*: hirsiprofiili/tuotetunnus/status/lähde, `SpecHash`, `Version`, `DesignStatus`, `ProductionBlocked`. Otsikossa ja IfcProjectin kuvauksessa huomautus "LUONNOS – ei valmistustiedosto, ei rakennesuunnitelma". Query `detail=walls` (oletus; seinä = yksi kappale, päätykolmio hirsikerroksittain) tai `detail=logs` (yksittäiset hirret IfcMember-osina) |
| `permit-drawings.pdf` | `application/pdf` | Monisivuinen A3-vaaka-PDF: kansilehti + tunnusluvut, asemapiirros (vain kun tontti), pohjapiirros kerroksittain, julkisivut (4), leikkaus A–A; nimiö ja leima "ALUSTAVA – EI RAKENNUSLUPA-ASIAKIRJA" jokaisella sivulla. `lang` fi/en/sv/de |
| `wall-drawings.pdf` | `application/pdf` | Seinäpiirustukset/hirsikaaviot, A3 vaaka: jokaiselle seinälle sivu (tai useampi): julkisivu hirsikerroksineen, hirsinumerot (= `logs.csv`), aukot, liitokset/nurkat, työstömerkinnät, mittaketjut, kerroskorkeudet, mittakaava ja seinäkohtainen hirsiluettelo; nimiö (projekti, rakennus, seinä, mittakaava, päiväys, versio + spec_hash, tarkastusstatus, sivu x/y); leima "LUONNOS – ei valmistuspiirustus" kun tuotanto estetty/arvot simuloituja. `lang` fi/en/sv/de |
| `materials.xlsx` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | Excel: Tiedot, Hirsiluettelo (1 rivi / hirsi), Katkaisusuunnitelma, Materiaalit, Rakenteet, Aukot, Kustannukset. Simuloidut/esimerkkiarvot merkitty. **Luottamusraja (D-011):** sisäiset kustannukset, kate, hirsikohtainen kustannus ja säästö € vain valmistajaorganisaation owner/designer (`can_see_internal`); muille Kustannukset-välilehdellä vain asiakashinta. `lang` fi/en/sv/de |
Tiedostonimi `<projekti>_v<versio>_model.ifc` / `_permit-drawings.pdf` / `_wall-drawings.pdf` / `_materials.xlsx`. IFC on deterministinen samalle päivälle (GlobalId:t johdetaan
`spec_hash`ista); ilman `ifcopenshell`-kirjastoa `model.ifc` palauttaa 501.

## Kirjasto ja muut
`GET /api/library/{manufacturer}` (kirjautunut) → `{manufacturer, version, profiles, raw_materials, _meta}` (profiileissa
`_meta`/`_sources`-lähdetiedot). `GET /healthz` → `{status, version, db}` (503 jos kanta ei vastaa).


## Vaihe 3 – portaali, tarjouspyynnöt, tilaukset, jälleenmyyjät
Suunnitelma ja luottamusrajat: `docs/PHASE3.md`. Kaikki listat: `?limit=` (oletus 50, 1–200) `&offset=`, kokonaismäärä otsikossa
`X-Total-Count`. Raha kokonaislukusentteinä (`*_cents`). Virheet kuten muuallakin (`{detail: {code, message, details?}}`).
Uudet roolit/lajit: organisaation `kind` ∈ `manufacturer | customer | reseller`; jäsenyysrooli `customer` (portaalikäyttäjä).
`GET /api/org` → `{id, name, kind, accepts_quote_requests, role}`; `POST /api/auth/login` ja `GET /api/auth/me` palauttavat `role: "customer"` portaalikäyttäjille
(frontend ohjaa: `customer`/`customer`-kind → portaali, `reseller` → jälleenmyyjänäkymä, `manufacturer` → työpöytä).

### Kutsut (valmistaja/jälleenmyyjä; owner/designer, reseller-kutsu vain valmistajan owner)
| Metodi | Polku | Kuvaus |
|---|---|---|
| POST | /api/invitations | body `{email, name?, purpose?: "customer"\|"reseller", kind?: "individual"\|"organization", organization_name?, project_id?, customer_id?, target_org_id?, commission_pct? (vain reseller, 0–100), expires_days? (1–30, oletus 7)}` → 201 `Invitation` + **`token` ja `link` vain tässä vastauksessa** (`{PUBLIC_BASE_URL}/invite/{token}`); sähköpostia ei lähetetä. `project_id`: projekti jaetaan hyväksynnässä. `target_org_id`: lisää käyttäjä aiemmin kutsutun asiakasorganisaation jäseneksi. Uusi kutsu samalle sähköpostille mitätöi aiemman avoimen. 429 `RATE_LIMITED` (30/h/org) |
| GET | /api/invitations | lista (`?status=pending\|accepted\|expired\|revoked`) |
| DELETE | /api/invitations/{id} | peruuta (vain pending, muuten 409 `INVALID_STATE`) |
| GET | /api/invite/{token} | julkinen esikatselu `{purpose, kind, email, name, organization_name, invited_by_organization, expires_at}` |
| POST | /api/invite/{token}/accept | julkinen; body `{password (≥10), display_name?}` → 201 kuten login (`{token, token_type, user, organization, role}`). Luo käyttäjän + jäsenyyden (`customer`; jälleenmyyjä `owner`) + asiakas-/jälleenmyyjäorganisaation (+ jako/sopimus). Virheet: 404 `INVITATION_NOT_FOUND`, 410 `INVITATION_USED\|INVITATION_EXPIRED\|INVITATION_REVOKED`, 429 `INVITE_LOCKED` (20 virhettä/15 min/IP; IP = `X-Forwarded-For`-ketjun luotettu osa, `TRUSTED_PROXY_HOPS`). **SEC-035:** uusi osoite → uusi tili (`user.email_verified=false`). Jos osoitteella on jo tili, `password` on tilin oma salasana: väärä → 401 `INVITATION_CANNOT_ACCEPT` (yleinen, kuluttaa kirjautumisrajoitinta); oikea mutta tili jo organisaatiossa → 409 `ACCOUNT_IN_ORGANIZATION` (kutsu ei kulu). Rinnakkaiset hyväksynnät samalle osoitteelle sarjoitetaan; uniikkirikko → 409 `ACCEPT_CONFLICT` (ei 500). Kutsun luonti on aina yhtenäinen (ei `EMAIL_IN_USE`-paljastusta) |

`Invitation`: `{id, purpose, kind, email, name, organization_name, project_id, customer_id, target_org_id, commission_pct, status, expires_at, created_at, accepted_at, created_org_id}`.
`created_org_id` (hyväksytyn kutsun asiakasorganisaatio) on `customer_org_id`, jota käytetään jaossa.
Hyväksytyillä kutsuilla lisäksi `account_email_verified` (bool) ja `email_unverified_notice` ("Sähköpostia ei vahvistettu", kun tili on luotu kutsulla). Sama merkintä: jakolistan `customer_email_verified`/`customer_email_unverified_notice`, valmistajan tarjouspyyntöjonon `requester_email_verified`/`requester_email_unverified_notice` ja tilauksen internal-variantin `customer_email_verified`/`customer_email_unverified_notice`. `GET /api/auth/me`/login: `user.email_verified`.

### Jako ja kommentit
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/projects/{id}/shares | designer+ | `{customer_org_id}` → 201 `{id, project_id, customer_org_id, customer_organization, role: "customer", created_at, revoked_at}`; kohde oltava oma, kutsulla luotu asiakasorganisaatio (muuten 404) |
| GET | /api/projects/{id}/shares | designer+ | voimassa olevat jaot |
| DELETE | /api/projects/{id}/shares/{share_id} | designer+ | peruuta jako |
| GET/POST | /api/projects/{id}/comments | kaikki / designer+ | POST `{body ≤2000, customer_org_id?}` → `Comment {id, project_id, author_kind: "staff"\|"customer", customer_org_id, author_name, author_organization, body, created_at}`. **Ketju = projekti + asiakasorganisaatio** (BUG-023): asiakas näkee vain oman ketjunsa; henkilökunta kirjoittaa ketjuun `customer_org_id` (oletus projektin ainoa jako; usea jako → 422 `CUSTOMER_REQUIRED`) ja GET näyttää kaikki ketjut tai `?customer_org_id=`-suodatuksen. Nopeusrajat (BUG-027): 20/min/käyttäjä ja 60/min/ketju → 429 `RATE_LIMITED`; kiintiö per ketju: asiakkaan kommentteja ≤ 200, henkilökunnan ≤ 1000 (erikseen) → 409 `LIMIT` |

### Asiakasportaali (`/api/portal`, kirjautunut; rooli customer/owner/designer/viewer organisaatiossa, jolle projekti on jaettu; muuten 404)
| Metodi | Polku | Kuvaus |
|---|---|---|
| GET | /api/portal/projects | `[{id, name, status, current_version, owner_organization, shared_at, updated_at, quotations_count}]` |
| GET | /api/portal/projects/{id} | `{project, spec, version, role, access: "customer"}` |
| GET | /api/portal/projects/{id}/model | GeneratedModel |
| GET | /api/portal/projects/{id}/quotations | vain **lähetetyt** (sent_at asetettu) tarjoukset, aina `variant: "customer"` (`QuotationView`, ks. Tarjoukset) |
| GET | .../quotations/{qid}, .../quotations/{qid}/pdf | asiakasversio; `?variant=` ohitetaan (sisäistä ei ole saatavilla) |
| POST | .../quotations/{qid}/accept | `{note?, acknowledge_example_prices?}`; rooli `customer` tai `owner` (muuten 403); vain `sent`; esimerkkihinnat → 409 `EXAMPLE_PRICES`; vanhentunut → 409 `STALE`/`EXPIRED`; vastauksessa `decided_via: "customer"` (jälleenmyyjä: `"reseller"`) |
| POST | .../quotations/{qid}/reject | `{note?}` |
| GET/POST | /api/portal/projects/{id}/comments | POST vaatii roolin customer/owner/designer (viewer 403) |

### Tarjouspyynnöt
`QuoteRequest` (valmistajan jono, `variant: internal`): `{id, number (TPY-vvvv-nnnn), status, status_label, project_id, project_name, version, message, customer_name, closed_reason, created_at, updated_at, closed_at, spec_hash, quotation_id, requester_organization, reseller: {id, name}|null, assigned_to}`.
Pyytäjän näkymä (`variant: requester`): sama perus + `manufacturer: {id, name}`, `quotation: {id, number, status, total_*_eur, contains_example_prices, valid_until}|null` (vain lähetetty).
Tilat: `new → in_progress → quoted → closed`; `closed_reason`: `accepted | rejected | declined | withdrawn | other`.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/quote-requests | customer-kind (owner/designer/customer) tai reseller | `{project_id, manufacturer_org_id?, message?, customer_id?}` → 201. (A) oma projekti: kopioidaan valmistajalle (tilannevedos) ja kopio jaetaan pyytäjälle; `manufacturer_org_id` pakollinen; kuluttajalle valmistajan oltava `accepts_quote_requests` (muuten 404); jälleenmyyjälle voimassa oleva sopimus (muuten 403 `NO_AGREEMENT`), `customer_id` = jälleenmyyjän asiakas. (B) jaettu projekti: pyyntö samalle projektille. 409 `ALREADY_REQUESTED` (avoin pyyntö jo), 409 `NOT_SUPPORTED`, 429 (10/h/käyttäjä). `project_id` vastauksessa = projekti, jonka portaalinäkymästä tarjous haetaan |
| GET | /api/quote-requests?status= | kaikki | valmistajalle jono, muille omat pyynnöt |
| GET | /api/quote-requests/{id} | kaikki | |
| POST | /api/quote-requests/{id}/start | valmistaja designer+ | new → in_progress |
| POST | /api/quote-requests/{id}/close | valmistaja designer+ | `{reason?: "declined"\|"other", note?}` → closed |
| POST | /api/quote-requests/{id}/withdraw | pyytäjä | peruu (closed, `withdrawn`) |
| GET | /api/manufacturers | customer/reseller | `[{id, name}]` valmistajat, joille voi lähettää pyynnön |
| PATCH | /api/org/settings | valmistaja owner | `{accepts_quote_requests}` |
Tarjouksen `send` (valmistaja) siirtää projektin avoimet pyynnöt tilaan `quoted` ja linkittää tarjouksen; `accept`/`reject` sulkee pyynnön.

### Tilaukset
`Order`: `{id, number (TLK-vvvv-nnnn), status, status_label, project_id, quotation_id, quotation_number, version, currency, net_cents, vat_cents, gross_cents, contains_example_prices, example_price_notice, customer_name, delivery_address, customer_notes, notes (vanhentunut alias = customer_notes), created_at, updated_at, confirmed_at, cancel_reason, shipments?[], events?[]}`. **Näkyvyys (BUG-024):** `customer_notes`, `OrderActionIn.note` (tilaustapahtuman historia ja `cancel_reason`), `tracking_note` ja toimitusten `note` NÄKYVÄT asiakkaalle; `internal_notes` vain internal-variantissa (owner/designer). Asiakas näkee vain omalle organisaatiolleen (`customer_org_id`) kuuluvat tilaukset (BUG-023).
Variantit: `customer` (yllä), `reseller` (+ `commission_pct`, `commission_cents`), `internal` (+ `internal_notes, customer_org_id, customer_email_verified, spec_hash, quote_request_id, purchase_order_id, reseller: {id,name}|null, commission_*, created_by, confirmed_by` ja detaljissa `production_blocked`, `production_blockers[{code, severity, message, entity_id}]`). Tilauksella ei ole kustannus- tai katetietoja missään variantissa.
Tilat: `draft → confirmed → in_production → delivered → completed`; `draft|confirmed|in_production → cancelled`.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/projects/{id}/quotations/{qid}/order | valmistaja designer+ | `{delivery_address?, customer_name?, customer_notes? (näkyy asiakkaalle), internal_notes? (vain sisäinen), notes? (vanhentunut alias → customer_notes)}` → 201 `draft` (internal); tilaus kuuluu tarjouksen vastaanottajalle (`customer_org_id`). Tarjouksen oltava `accepted` (muuten 409 `INVALID_STATE`); 409 `ORDER_EXISTS` |
| GET | /api/orders?status= | kaikki | valmistaja: kaikki (internal; viewer: customer); jälleenmyyjä: oma myynti (reseller, ei luonnoksia); asiakas: jaettujen projektien tilaukset (customer, ei luonnoksia) |
| GET | /api/orders/{id} | kaikki | edellä; muu → 404 |
| POST | /api/orders/{id}/confirm | valmistaja owner | `{note?, acknowledge_example_prices?}`. **409 `PRODUCTION_BLOCKED`** + `details.reasons[]`, jos mallissa `production_blocked` (§14); 409 `STALE`, jos suunnitelma muuttui tarjouksen jälkeen; 409 `EXAMPLE_PRICES` ilman kuittausta |
| POST | /api/orders/{id}/start-work | owner | confirmed → in_production (sama PRODUCTION_BLOCKED/STALE-tarkistus; ei vie mitään koneille) |
| POST | /api/orders/{id}/mark-delivered, /complete | owner | in_production → delivered → completed |
| POST | /api/orders/{id}/cancel | owner | `{note}` pakollinen (≥3 merkkiä); avoimet toimitukset perutaan |
| POST | /api/orders/{id}/purchase-order-draft | valmistaja designer+ | `{delivery_address?: str, requested_delivery_date?, notes?}` → 201 `{order_id, purchase_order_id, number, status: "draft", sent: false}` (työkalu `create_purchase_order_draft`); 409 `PURCHASE_ORDER_EXISTS`/`STALE` |
| POST | /api/purchase-orders/{id}/mark-sent | valmistaja owner | `approved → sent`; **pelkkä tilamerkintä, mitään ei lähetetä**; vastaus kuten tilausluonnos (`sent: true`, `sent_at`). Ennen: `approve` (owner) |
Tilausluonnoksen (`/api/projects/{id}/purchase-orders`) `status`: `draft | stale | approved | sent`; `sent` = `status == "sent"`.
Projektia ei voi poistaa, kun sillä on tilauksia (409 `PROJECT_HAS_ORDERS`).

### Toimitukset (`Shipment`: `{id, order_id, status, status_label, planned_date, delivery_address, tracking_note, dispatched_at, delivered_at, created_at, events[]}`; `events[{id, kind, shipment_id, from_status, to_status, note, created_at}]` — huomautus näkyy asiakkaalle)
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/orders/{id}/shipments | kaikki (näkyvyys kuten tilaus) | |
| POST | /api/orders/{id}/shipments | valmistaja designer+ | `{planned_date?, delivery_address?, tracking_note?}` → 201; vain tilauksen ollessa `confirmed|in_production`; osoite oletuksena tilauksen |
| PATCH | /api/orders/{id}/shipments/{sid} | designer+ | muokkaus tiloissa planned/dispatched |
| POST | .../{sid}/dispatch, /deliver, /cancel | designer+ | `{note?}`; `planned → dispatched → delivered`; `planned|dispatched → cancelled` |

### Jälleenmyyjät
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/resellers | valmistaja / jälleenmyyjä (designer+) | sopimukset `{id, manufacturer: {id,name}, reseller: {id,name}, commission_pct ("12.50"), active, created_at, updated_at}`; jälleenmyyjä näkee vain omansa |
| PATCH | /api/resellers/{id} | valmistaja owner | `{commission_pct?, active?}`; koskee vain uusia tilauksia (olemassa olevien provisio jäädytetty tilaukselle) |
| GET | /api/resellers/summary?from=&to= | jälleenmyyjä | `{orders, net_cents, commission_cents, currency}` omasta vahvistetusta myynnistä |
| GET | /api/reports/reseller-sales?from=&to= | valmistaja designer+ | `{from, to, currency, resellers[{reseller_org_id, reseller, commission_pct, active, orders, net_cents, commission_cents}], direct: {orders, net_cents}, totals}`; vahvistetut tilaukset (confirmed…completed) `confirmed_at`-päivän mukaan; sivutettu jälleenmyyjärivit |
Jälleenmyyjä luo asiakkaat (`/api/customers`) ja projektit (`/api/projects`) omassa organisaatiossaan (ei sisäisiä kustannuksia, D-011), pyytää tarjouksen
`POST /api/quote-requests` (`customer_id`) ja hyväksyy tarjouksen asiakkaan puolesta portaalireitillä (`decided_via: "reseller"`).
Provisio = sopimus-% × tilauksen `net_cents`, pyöristys ROUND_HALF_UP (COMMISSION_ROUND_HALF_UP).


## Vaihe 4 – teollinen valmistus (tuotanto, varasto, QR, laatu, logistiikka, reklamaatiot)
Suunnitelma, tilakoneet ja luottamusrajat: `docs/PRODUCTION.md`. Taulut: `docs/DATABASE.md` (migraatio 0006). Kaikki listat: `?limit=` (oletus 50,
1–200) `&offset=`, kokonaismäärä `X-Total-Count`. Virheet kuten muuallakin (`{detail: {code, message, details?}}`). Mitään ei lähetetä ulkoisiin
järjestelmiin; kaikki kirjoitukset auditoidaan (`audit_logs`) ja tuotantotöillä lisäksi `production_events`.
**Roolit** (kaikki vaativat valmistajaorganisaation): `S` = owner/designer/**production** (luku, skannaus, tarkastus, vastaanotto), `E` = owner/designer,
`O` = vain owner. Uusi jäsenyysrooli `production` (kutsu `POST /api/invitations {purpose: "production"}`, vain valmistajan owner; kutsuun ei liity
projektia/provisiota; `/auth/login` ja `/auth/me` palauttavat `role: "production"` → frontend ohjaa tuotantonäkymään). Muut organisaatiolajit ja
`viewer` → 403 `FORBIDDEN`; toisen organisaation resurssi → 404.
Leima luonnoksille: **"LUONNOS – ei valmistukseen"** (`stamp`).

### Koneprofiilit (ei konekohtaisia adaptereita)
`MachineProfile`: `{id, name, kind: saw|planer|joinery_cnc|packing|other, max_length_mm|null, max_width_mm|null, max_height_mm|null, supported_operations[] (MachiningKind), status: unverified|verified, verification_source, verified_at, active, adapter: null, created_at, updated_at}`.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/production/machines?active= | S | lista |
| POST | /api/production/machines | E | `{name, kind, max_length_mm?, max_width_mm?, max_height_mm?, supported_operations?}` → 201, aina `unverified`; 409 `MACHINE_EXISTS` |
| GET/PATCH | /api/production/machines/{id} | S / E | PATCH samat kentät + `active`; tekninen muutos palauttaa `unverified`; `status: "verified"` vaatii **owner** + `verification_source` (≥ 3 merkkiä) |

### Hyväksynnät ja validointi (§14)
`DesignApproval`: `{id, project_id, version, spec_hash, kind: structural|manufacturing, approver_name, qualification, note, approved_at, invalidated_at, invalidated_reason, valid}`. `valid` = ei mitätöity **ja** `spec_hash` = projektin nykyinen.
`ProductionValidation`: `{id, project_id, version, spec_hash, machine_profile_id, status: passed|incomplete|failed, checks[{code, status: ok|failed|unverified|manual, message, details}], manual_checks[], created_at, approved_at, manual_confirmed, invalidated_at, valid, approved}`.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/production/projects/{pid}/approvals | O | `{kind, approver_name, qualification? (pakollinen structural), note?}` → 201; korvaa saman lajin aiemman voimassa olevan |
| GET | /api/production/projects/{pid}/approvals | S | kaikki (myös mitätöidyt), `valid`-lippu |
| POST | /api/production/approvals/{id}/revoke | O | `{reason?}`; jo mitätöity → 409 `INVALID_STATE`. Pysäyttää (`on_hold`, tapahtuma `auto_hold`) samalle `spec_hash`ille vapautetut/käynnissä olevat työt (BUG-034) |
| POST | /api/production/projects/{pid}/validations | E | `{machine_profile_id?}` → 201; ajaa engine-validoinnin nykyiselle versiolle (ei hyväksy) |
| GET | /api/production/projects/{pid}/validations | S | |
| POST | /api/production/validations/{id}/approve | O | `{confirm_manual_checks?}`; 409 `VALIDATION_NOT_PASSED` (status ≠ passed), 409 `STALE`, 422 `MANUAL_CHECKS_REQUIRED` |
Suunnitelman muutos (mikä tahansa uusi versio, undo/redo/palautus) mitätöi hyväksynnät ja validoinnit ja asettaa vapautetut työt tilaan `on_hold` (`hold_reason`).
Sama koskee validoinnissa käytetyn koneen muutosta (`PATCH /machines/{id}`: tekninen muutos, `status: unverified`, `active: false` → koneeseen sidotut validoinnit mitätöidään, vapautetut työt `on_hold`; BUG-033). Validointi vaatii työstökoneen: `kind` ∈ `joinery_cnc | other`, muuten tarkistus `MACHINE_KIND` = failed (BUG-035).

### Tuotantotyöt
`ProductionJob`: `{id, number (TYO-vvvv-nnnn), status: draft|released|in_progress|on_hold|completed|cancelled, status_label, order_id, order_number, project_id, version, spec_hash, stale, note, planned_start, species: pine|spruce|any|null, released_at, hold_reason, cancel_reason, completed_at, created_at, updated_at}`; listassa lisäksi `current_step`;
yksityiskohdassa lisäksi `steps[]`, `labels_total`, `stock {cutting_plan_saved, issued_at, offcuts_returned_at}`, `packing_plan_saved`, `open_deviations` sekä (tiloissa draft/on_hold) `release_check {ready, reasons[{code, message, details?}]}`.
`Step`: `{id, kind: cutting|planing|machining|quality|packing|loading, label, seq, status: pending|in_progress|done|skipped, status_label, machine_profile_id, machine_name, queue_position, estimated_minutes, estimate_basis: "simulated", progress {done, total}, started_at, finished_at, skip_reason}`.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/production/jobs | E | `{order_id, note?, planned_start?, species? (pine\|spruce\|any)}` → 201 `draft` + 6 vaihetta + QR-tarrat; sallittu myös vahvistamattomalle tilaukselle; 409 `JOB_EXISTS` (aktiivinen työ jo) / `INVALID_STATE` (tilaus peruttu) |
| GET | /api/production/jobs?status=&order_id= | S | lista |
| GET | /api/production/jobs/{id} | S | yksityiskohta |
| POST | /api/production/jobs/{id}/release | O | `{note?, species? (pine\|spruce\|any)}`; draft/on_hold → released. **Portti:** 409 `PRODUCTION_BLOCKED` (malli estää) tai `RELEASE_BLOCKED`, `details.reasons[]` koodeineen: `ORDER_NOT_CONFIRMED, STALE, PRODUCTION_BLOCKED, VALIDATION_NOT_APPROVED, VALIDATION_MACHINE_CHANGED, APPROVAL_MISSING_STRUCTURAL, APPROVAL_MISSING_MANUFACTURING, CUSTOMER_APPROVAL_MISSING, SPECIES_MISSING`. `species` asettaa puulajin ennen porttia (`any` = mikä tahansa). Ei ohituskenttää. Rinnakkaiset kutsut: 1 × 200, muut 409 `INVALID_STATE` (BUG-044) |
| POST | /api/production/jobs/{id}/hold, /cancel | O | `{note}` pakollinen (≥ 3 merkkiä); cancel purkaa varaukset |
| POST | /api/production/jobs/{id}/complete | O | `{note?, acknowledge_missing_tolerances?: bool=false}`; in_progress → completed; 409 `INCOMPLETE` (`details.open_steps`), `OPEN_DEVIATIONS`, `STOCK_NOT_ISSUED`, `TOLERANCES_UNACKNOWLEDGED` (toleranssit puuttuvat/vahvistamatta tai tarkastus `tolerance_missing`, eikä `acknowledge_missing_tolerances=true`; kuittaus kirjataan auditiin, SEC-039) |
| GET | /api/production/jobs/{id}/events | S | tapahtumaloki `[{id, kind: job|step|scan|stock|quality|logistics, action, from_status, to_status, step, note, data, user_id, created_at}]` |
| POST | /api/production/jobs/{id}/manufacturing-files | O | `{format: btlx|dxf|step|ifc|cnc}` → **aina virhe**: 409 `PRODUCTION_BLOCKED`/`RELEASE_BLOCKED` (portti kiinni, `JOB_NOT_RELEASED` jos työ ei vapautettu) tai 501 `NOT_IMPLEMENTED` (portti auki, adapteria ei ole, `details.adapters: []`) |
Tilauksen peruutus (`POST /api/orders/{id}/cancel`) peruu sen aktiiviset tuotantotyöt.

### Vaiheet ja konejonot
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/production/jobs/{id}/steps/{kind}/start | S | pending → in_progress; 409 `JOB_NOT_ACTIVE`, `STALE`, `PREVIOUS_STEP_MISSING` (kaikkien aiempien ei-ohitettujen vaiheiden oltava vähintään `in_progress`/`done`, BUG-045) |
| POST | .../steps/{kind}/finish | S | vaatii kaikki hirret skannattu, muuten 409 `INCOMPLETE {done,total}` |
| POST | .../steps/{kind}/skip | E | `{note}`; vain planing/machining (muuten 409 `NOT_SKIPPABLE`) |
| POST | .../steps/{kind}/assign | E | `{machine_profile_id: uuid\|null, position?}` → asettaa/siirtää/poistaa jonosta; konelajin oltava vaiheelle sopiva (422) |
| GET | /api/production/queues?machine_id= | S | `{items[{machine{id,name,kind,status}, position, job_id, job_number, job_status, step, step_label, step_status, estimated_minutes, estimate_basis}], estimated_minutes_by_machine{machine_id: min}, estimate_basis: "simulated", note}`; vain avoimet vaiheet vapautetuista/käynnissä/pysäytetyistä töistä |
Vastaus kaikissa vaihetoiminnoissa = `ProductionJob`-yksityiskohta. Kestot ovat luonnossääntöjä (`estimate_basis: simulated`).

### QR-tarrat ja skannaus
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/production/jobs/{id}/labels?limit(≤500)&offset | S | `[{id, log_id, number, floor_id, wall_id, course, assembly_order, profile_id, length_mm, token, qr_url}]` asennusjärjestyksessä; `qr_url = {PUBLIC_BASE_URL}/q/{token}` (12 merkin satunnainen token; ei henkilötietoja) |
| GET | /api/production/jobs/{id}/labels.pdf?layout=a4\|roll&offset=&limit=(≤2000) | S | `heavy_compute`-portin takana (503 `BUSY`); enintään 2 000 tarraa / pyyntö (`LABELS_PDF_MAX_PER_REQUEST`), sivutus `offset`/`limit`; otsakkeet `X-Total-Count`, `X-Labels-Offset`, `X-Labels-Count` (SEC-040). PDF: a4 = 3×8 tarraa/sivu, roll = 60×35 mm/tarra; QR + hirsinumero, seinä, kerros, kerta, asennusjärjestys, projekti+versio; leima luonnostilassa |
| POST | /api/production/scan | S | `{code (URL tai token), step, note?}` → `{duplicate, label{…ilman tokenia}, step, step_status, progress{done,total}, job{id,number,status}}`. Idempotentti. Virheet: 404 (tuntematon), 409 `JOB_NOT_ACTIVE, STALE, PREVIOUS_STEP_MISSING (details.missing_steps), OPEN_DEVIATION, INSPECTION_REQUIRED (quality-vaihe), STEP_SKIPPED` |
Frontend: QR-URL osoittaa `/q/{token}`-sivuun (tuotantokäyttäjän skannaussivu, jatkotyö) joka kutsuu `POST /scan` valitulla vaiheella.

### Varasto
`InventoryItem`: `{id, kind: raw|profile, raw_material_id, profile_id, species: pine|spruce|null, length_mm, quantity_on_hand, quantity_reserved, quantity_available, location, batch, source: purchase|offcut|adjustment, created_at, updated_at}`.
`Movement`: `{id, item_id, kind: receipt|reserve|unreserve|issue|scrap|return_offcut, kind_label, quantity, job_id, reason, on_hand_after, reserved_after, created_at}` (vain lisäys).
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/production/inventory/items?raw_material_id=&profile_id=&species=&location=&min_length_mm=&available_only= | S | |
| POST | /api/production/inventory/receive | S | `{kind, raw_material_id\|profile_id, species?, length_mm (100–30000), quantity (1–10000), location?, batch?, note?, idempotency_key?}` → 201 (200 + `duplicate: true`, kun avain on jo käytetty samalla sisällöllä); yhdistyy samaan erään; tuntematon tunniste → 422; sama avain eri sisällöllä → 409 `IDEMPOTENCY_MISMATCH` (BUG-036); organisaation raja ylittyy (`INVENTORY_MAX_PIECES_PER_ORG` / `_ITEMS_PER_ORG`, määrä > `INVENTORY_MAX_QTY_PER_RECEIPT`) → 409 `LIMIT` (BUG-040) |
| GET | /api/production/inventory/items/{id}, /inventory/movements?item_id=&job_id= | S | |
| POST | /api/production/inventory/items/{id}/scrap | E | `{quantity, reason}`; vain vapaata saldoa → muuten 409 `INSUFFICIENT_STOCK` |
| GET | /api/production/jobs/{id}/cutting-plan?use_inventory=true&kerf_mm=&end_allowance_mm=&min_reusable_offcut_mm=&stock_length_mm= | S | Luonnos, ei varaa. `{use_inventory, params, inventory_bars[{id, inventory_item_id, raw_material_id, profile_id, stock_length_mm, pieces[{log_id,length_mm,offset_mm}], waste_mm, offcut_mm, offcut_reusable}], new_bars[StockBar], summary{logs, new_bars, inventory_bars_used, pieces_from_inventory, inventory_used{item_id: kpl}, to_purchase[{raw_material_id,length_mm,quantity,volume_m3}], purchased_volume_m3, nominal_volume_m3, reusable_offcuts[{source: inventory\|new, bar_id, raw_material_id, length_mm}]}, issues[], spec_hash, draft, stamp}`. Deterministinen |
| GET | /api/production/jobs/{id}/stock | S | `{reservations[{item_id, quantity, status: reserved\|issued\|released}], plan, issued_at, offcuts_returned_at}` |
| POST | .../stock/reserve | E | body = valinnaiset leikkuuparametrit; laskee suunnitelman varastolla ja varaa; vain released/in_progress; 409 `ALREADY_RESERVED`, `INSUFFICIENT_STOCK`; vastauksen `summary.reusable_offcuts[]` sisältää `kind`, `profile_id`; `summary.inventory_truncated`, `summary.inventory_max_pieces` (BUG-038/040) |
| POST | .../stock/release-reservation | E | → `{released_items}` |
| POST | .../stock/issue | E | otto; 409 `CUTTING_NOT_STARTED`, `NO_RESERVATION` → `{issued_items}` |
| POST | .../stock/return-offcuts | E | hyödynnettävä ylijäämä uusina eriksi (`source=offcut`, batch = työn numero) → `{returned[{item_id, kind: raw\|profile, raw_material_id, profile_id\|null, length_mm, quantity}]}` (profiilipätkän ylijäämä pysyy profiilina, BUG-038); 409 `CUTTING_NOT_DONE`, `ALREADY_RETURNED` |

### Laadunvalvonta
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| GET | /api/production/checklists | S | `[{step, label, items[{code, label, type: measure\|check, tolerance_field?}]}]` |
| POST | /api/production/jobs/{id}/inspections | S | `{step, log_number?, items[{code, expected_mm?, measured_mm?, ok?, note?}], note?}` → 201 `{id, step, log_number, status: passed\|failed\|tolerance_missing\|incomplete, items[{code,label,type,result: pass\|fail\|tolerance_missing\|not_measured, expected_mm, measured_mm, tolerance_mm, deviation_mm, message}], tolerance_missing, deviation\|null}`. Toleranssi on null kunnes valmistaja vahvistaa → mittaus-item `tolerance_missing` ("toleranssi puuttuu"); `failed` avaa poikkeaman; enintään 5 000 tarkastusta / työ (409 `LIMIT`, SEC-041) |
| GET | /api/production/jobs/{id}/inspections?step= | S | |
| POST/GET | /api/production/jobs/{id}/deviations | S | POST `{step, log_number?, description, severity: minor\|major\|critical}` (enintään 500 poikkeamaa / työ, 409 `LIMIT`); GET `?status=open\|rework\|rejected\|resolved` |
| POST | /api/production/deviations/{id}/disposition | E | `{action: rework\|reject\|resolve, note}` (perustelu pakollinen); `Deviation`: `{id, job_id, step, log_number, inspection_id, description, severity, status, status_label, disposition_note, resolution_note, created_at, updated_at}` |

### Pakkaus, kuormat, kokoonpano, luonnosviennit
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST/GET | /api/production/jobs/{id}/packing-plan | E / S | POST `{max_logs_per_bundle?=20, max_bundle_volume_m3?, max_bundle_weight_kg?}` → `{bundles[{number, floor_id, log_ids[], log_numbers[], assembly_from, assembly_to, max_length_mm, volume_m3, weight_kg\|null, over_limit}], logs_total, volume_m3, weight_kg\|null, draft, notes[], params, stamp, weight_note}`; `over_limit: true` = yksittäinen hirsi ylittää nipun tilavuus-/painorajan (+ huomautus `notes`issa, BUG-041); paino null (tiheys puuttuu) → `draft: true` |
| POST/GET | /api/production/jobs/{id}/load-plan | E / S | POST `{max_length_mm?, max_weight_kg?, max_volume_m3?}` (puuttuva → asetukset `LOAD_MAX_*`, **esimerkkiarvoja**) → `{loads[{id, load_no, bundle_numbers[], logs_count, max_length_mm, volume_m3, weight_kg\|null, over_limit, shipment_id\|null}], limits, limits_source: request\|mixed\|default_example, draft, stamp, notes[]}` |
| POST | /api/production/jobs/{id}/load-plan/link-shipments | E | luo kustakin kuormasta vaiheen 3 toimituksen (`planned`, `tracking_note` "Kuorma n/N", näkyy asiakkaalle) → 201 `{loads[]}`; idempotentti; 409 `NO_LOAD_PLAN`, `LOAD_OVER_LIMIT`, `INVALID_STATE` (tilaus ei vahvistettu tai työ ei ole released/in_progress/completed, BUG-042), `STALE`; linkityksen jälkeen 409 `LOADS_LINKED` |
| GET | /api/production/jobs/{id}/assembly | S | `{stamp, job_number, version, sequence[{floor_id, courses[{course, walls[{wall_id, logs[{number, log_id, assembly_order, length_mm, segment}]}]}]}]}` |
| GET | /api/production/jobs/{id}/assembly-instructions.pdf | S | kokoonpano-ohje (kerrokset, hirsikerrat, hirsinumerot); leima |
| GET | /api/production/jobs/{id}/export/{kind} | S | `kind` ∈ `cutting.csv, machining.csv, packing.csv, cutting.json, machining.json` – **luonnos**: CSV:ssä `stamp`-sarake joka rivillä, JSON:ssa `stamp` + `draft: true`; ei BTLx/DXF/STEP/IFC (404). Leikkuusuunnitelma = tallennettu varaus tai ilman varastoa laskettu |
Kaikki lataukset: `Content-Disposition: attachment`, `X-Project-Version`, `Cache-Control: no-store`.

### Reklamaatiot
`Claim`: `{id, number (REK-vvvv-nnnn), order_id, order_number, shipment_id, log_number, description, status: open|in_progress|resolved|rejected, status_label, resolution, created_at, updated_at, resolved_at, events?[{id, from_status, to_status, note, created_at}]}`; valmistajan (owner/designer) näkymässä lisäksi `internal_notes`, `customer_org_id`, `filed_via` (staff|customer). Asiakas ei koskaan näe sisäisiä kenttiä.
| Metodi | Polku | Rooli | Kuvaus |
|---|---|---|---|
| POST | /api/portal/orders/{order_id}/claims | asiakasorganisaation customer/owner/designer | `{description (3–2000), shipment_id?, log_number?}` → 201 (`log_number` validoidaan tilauksen tuotantotyön tarroja / tilatun version mallia vasten, muuten 422 `VALIDATION_ERROR`, BUG-043). Vain **omalle** tilaukselle (`customer_org_id`, jaettu projekti; muuten 404); tilauksen oltava toimitettu tai jokin toimitus lähetetty/toimitettu (409 `NOT_DELIVERED`); viewer/valmistaja/jälleenmyyjä 403; enintään 50/tilaus |
| POST | /api/claims | E | valmistaja kirjaa (`{order_id, description, shipment_id?, log_number?, internal_notes?}`); ei vaadi toimitusta; ei luonnos/peruttu-tilaukselle (409) |
| GET | /api/claims?status=&order_id= | kaikki | valmistaja: kaikki; asiakas: oman organisaationsa (customer-näkymä); jälleenmyyjä: tyhjä |
| GET | /api/claims/{id} | kaikki | yksityiskohta + `events[]`; ei omaa → 404 |
| POST | /api/claims/{id}/start | E | open → in_progress (`{internal_notes?}`) |
| POST | /api/claims/{id}/resolve, /reject | E | `{note (pakollinen, näkyy asiakkaalle), internal_notes?}`; open\|in_progress → resolved/rejected |

## Vaihe 5 – kielet, maat, white label, markkinapaikka
Yleiset: kielikoodit `fi|sv|en|de`. Kieli: `?lang=` > `user.language` > `Accept-Language` > `org.language` > `fi`. Virheet: `detail.message` käännettynä,
`detail.lang`, otsake `Content-Language`. PDF-reiteille (`report`, tarjous, tarrat, kokoonpano) `?lang=`. Uudet virhekoodit: `COUNTRY_NOT_SUPPORTED`,
`LANGUAGE_NOT_SUPPORTED`, `COUNTRY_NOT_SERVED`, `FX_RATE_REQUIRED`, `ORIGIN_NOT_ALLOWED`, `EMBED_SESSION_INVALID`, `EMBED_SESSION_EXPIRED`, `EMBED_SESSION_LOCKED`, `EMBED_LIMIT`,
`CONSENT_REQUIRED`, `SLUG_TAKEN`, `DOMAIN_TAKEN`, `LOGO_INVALID`, `ARG_NOT_ALLOWED`, `DOMAIN_VERIFICATION_UNAVAILABLE`, `DNS_LOOKUP_FAILED`. `EMBED_DISABLED` ei enää palaudu julkisilta reiteiltä (SEC-044: käyttöön ottamaton upotus = 404 NOT_FOUND, sama kuin tuntematon tunnus). Käännökset ovat luonnoksia (`draft_translation`).

Kirjautuminen: `PATCH /api/auth/me {language?, name?}`; `GET /api/auth/me` sisältää `user.language`, `organization.{country,language,kind}`, `lang`.
Projekti: `country` (ProjectIn/Patch, JSON-vastaus). Tarjous: `display_currency?`, `fx_rate?`, `fx_source?`; `data.{country,vat_source,vat_status,fx,language}`, `display`.

Omistaja/suunnittelija (autentikoitu):
| Reitti | Kuvaus |
|---|---|
| `GET/PATCH /api/org/locale` | `{language,country,display_currency}` |
| `GET/PATCH /api/org/branding` | `{slug,brand_name,primary_color,secondary_color,accent_color,custom_domain,custom_domain_verified,email_signature,published}`; vastaus lisäksi `domain_verification` (`{status:"pending",record_type:"TXT",record_name,record_value}` tai `{status:"verified"}`). `slug` ei saa olla varattu sana (422) eikä toisen karenssissa oleva (409 `SLUG_TAKEN`, 90 vrk, `SLUG_QUARANTINE_DAYS`). `brand_name` ilman ohjaus-/bidi-/näkymättömiä merkkejä. `logo_url`: ulkoista osoitetta ei tueta (422; vain `null` sallittu), käytä logon latausta |
| `POST /api/org/branding/domain/verify` | DNS TXT -vahvistus (owner): `{verified, domain_verification}`; 501 `DOMAIN_VERIFICATION_UNAVAILABLE` kunnes DNS-haku on kytketty (OQ-I-006). `custom_domain` on uniikki vain vahvistetuille |
| `POST/DELETE /api/org/branding/logo` | JSON `{content_type, data_base64}`; max 200 000 t |
| `GET/PATCH /api/org/embed` | `{enabled,allowed_origins}` → `{slug,enabled,allowed_origins,csp_frame_ancestors,cors_allowed_origins}` |
| `GET/PATCH /api/org/marketplace-profile` | `{listed,description,website,ships_to_countries,languages}` |
| `GET /api/org/referrals` | kirjatut ohjaukset (`commission_pct` null) |
| `GET /api/leads`, `GET/PATCH /api/leads/{id}` | embed-liidit (tila; `anonymized`) |
| `DELETE /api/leads/{id}` | owner: anonymisoi liidin henkilötiedot (idempotentti, audit `lead.anonymize`); liidit anonymisoidaan automaattisesti `LEAD_RETENTION_MONTHS` (oletus 24, esimerkkiarvo) jälkeen |
| `GET /api/manufacturers?country=XX` | valmistajat: `id,name,country,slug,ships_to_countries,languages` |

Julkiset (ei kirjautumista, IP-rajoitettu, CORS `*` GET):
| Reitti | Vastaus |
|---|---|
| `GET /api/i18n` | `{default,languages:[{code,name,translation_status}]}` |
| `GET /api/countries[/{code}]` | `Vary: Accept-Language`, `Content-Language`; `{internal_currency:"EUR",countries:[…]}`; ALV `status/checked_on/source`, lumi/tuuli null + huomautus |
| `GET /api/branding?domain=\|slug=` ja `GET /api/public/orgs/{slug}/branding` | `{slug,name,logo_url,colors{primary,secondary,accent},language,country,embed_enabled}` (vain julkaistu) |
| `GET /api/public/orgs/{slug}/logo`, `…/embed` | logo (vain ladattu); embed-konfiguraatio (`csp_frame_ancestors`). `…/embed` ohittaa julkisen IP-rajan, kun pyyntö kantaa otsakkeen `X-Internal-Token` = `INTERNAL_API_TOKEN` (Next-proxyn sisäinen haku; ilman muuttujaa ei reittiä) |
| `GET /api/public/manufacturers[/{slug}]` | hakemisto; `X-Total-Count`; `country,language,q,accepts_quote_requests,limit≤100,offset` |
| `POST /api/public/embed/{slug}/sessions` | `{session_token,header:"X-Embed-Session",language,version,spec,model,issues,limits}`; Origin oltava sallittu; kiintiöt: IP/h, IP+org/vrk, origin/vrk, org/vrk (`EMBED_*`, `config.py`) |
| `GET …/session`, `GET …/session/tools`, `POST …/session/tools/{name}` | tila / sallitut työkalut / työkalukutsu (otsake `X-Embed-Session`). Oma IP-ämpäri `EMBED_API_REQUESTS_PER_MINUTE_PER_IP` (600/min), ei kuluta julkista rajaa. `confirm_locked`/`confirm_replace` → 403 `ARG_NOT_ALLOWED`; epäonnistuneet kutsut kuluttavat session kutsukattoa |
| `POST …/session/quote-request` | `{name,email,phone?,message?,consent:true}` (`consent` tiukka boolean) → liidi; sessio lukitaan; ei sisäisiä kustannuksia |
Relatiivinen `logo_url` vaatii API-base-etuliitteen frontendissä. Yksityiskohdat: `docs/PHASE5.md`.

## Kuluttajakonfiguraattori (docs/CONFIGURATOR.md)
Täysi sopimus esimerkkeineen: **`docs/CONFIGURATOR.md`**. Uudet virhekoodit: `CONFIG_INVALID` (422; `loc`, `tool_code`, `details`), `CONFIG_OPTION_UNAVAILABLE` (422; `loc`). Muut koodit ovat upotuksen kanssa yhteisiä
(`EMBED_SESSION_INVALID|EXPIRED|LOCKED`, `EMBED_LIMIT`, `ORIGIN_NOT_ALLOWED`, `CONSENT_REQUIRED`, `NOTHING_TO_UNDO|REDO`). Sessiotoken `cs_…` otsakkeessa `X-Configurator-Session`.

Julkiset (ei kirjautumista; CORS: org:n `allowed_origins` + `CORS_ORIGINS`, GET/POST/PATCH):
| Reitti | Vastaus |
|---|---|
| `GET /api/public/configurator` | `{default_slug}` (`CONFIGURATOR_DEFAULT_SLUG`; ei-tuotannossa bootstrap-tunnus `lappilog`); muuten 404 |
| `GET /api/public/configurator/{slug}/options` | vaiheet, 18 pohjamallia (`params` min/max/step, `price_from`, `has_sauna`, `reference?`, `variants?`), `window_edit`, `sauna` (laudemuodot, tasot), profiilit, kate-/ikkuna-/ovi-/kuullotevalinnat, toimitustasot, vastuuvapaudet |
| `POST …/{slug}/sessions` | body `{language?, share_code?, config?}` → `201 {session_token, header, language, config, config_hash, version, spec, model, issues, can_undo, can_redo, locked, price, limits}`; Origin vaaditaan |
| `GET …/{slug}/session` | sama tila ilman tokenia/kieltä |
| `PATCH …/{slug}/session/config` | osittainen muutos `{template_id?, params?, windows?` (`product_ref?, added?[{wall_id, bench_window, product_ref}], removed?[id]`)`, sauna?` (`bench_shape?, bench_tiers?`)`, doors?, roof?` (myös `roof.structure` trusses\|rafters\|purlins\|null)`, finish?, delivery_level?}` → koko tila |
| `POST …/{slug}/session/undo`, `…/redo` | koko tila |
| `GET …/{slug}/session/price` | `{price, config_hash}` |
| `GET …/{slug}/session/deltas?step=template\|profile\|roof\|windows_doors\|sauna\|surface_treatment\|extras\|delivery` | `{step, base_gross_cents, base_net_cents, is_example, items:[{option_id, delta_net_cents, delta_gross_cents, total_gross_cents, status: priced\|quote\|unavailable}]}` |
| `POST …/{slug}/session/share` | `201 {code, path, expires_at}` (kannassa vain tiiviste) |
| `GET …/{slug}/shares/{code}` | `{config, price, created_at, expires_at}` |
| `POST …/{slug}/session/quote-request` | `{name,email,phone?,message?,country?,language?,consent:true,desired_delivery_month?:"YYYY-MM",site_municipality?}` → `201 {status,reference,created_at}`; sessio lukitaan |

`price`-ryhmissä on rakenteen ollessa mallissa `roof_structure` ("Kattorakenne"); roof-vaiheen deltat sisältävät `roof_structure:<id>`.
`price`: `{show_prices, available, currency, is_example, totals{net_cents(alv 0 %), vat_cents, gross_cents, vat_pct, vat_source, vat_status}, groups[{id,label,net_cents,gross_cents,price_status}], quote_only_items[], partial, delivery_level, disclaimers[]}`; puuttuva hinta `null` + `quote`; ei sisäisiä kustannuksia (D-011).

Omistaja/suunnittelija (autentikoitu): `GET /api/org/configurator` (owner/designer), `PATCH /api/org/configurator` (owner) `{enabled?, configurator_show_prices?, allowed_origins?}` → `{slug, enabled, configurator_show_prices, allowed_origins}`.
Liidit: `GET /api/leads` ja `GET /api/leads/{id}` sisältävät lisäksi `source` (`embed|configurator`), `desired_delivery_month`, `site_municipality`; yksityiskohtanäkymässä `configuration` ja `price_estimate` (asiakastaso).

### Alustava mitoitus (2026-12-29)
- `set_roof_structure`: uusi `wind_terrain?` (`0 | I | II | III`). AI ei voi asettaa sitä (kuten lumikuormaa).
- Vienti `structural-brief.pdf` (docs/DOCUMENTS.md). Konfiguraattorin `config.site`, `options.site` ja `state.structural`: docs/CONFIGURATOR.md.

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
| GET | /api/templates | `?category=` (sauna\|outbuilding\|cottage\|garage\|storage\|office) → `{total, items: [{id, name, description, category, defaults, params: [{name, label, kind, default, min, max, unit \| choices}], preview: {area_m2, area_basis, rooms, width_mm, depth_mm, shape, features, terrace_m2}}], unsupported: [{id, name, reason}]}`; kaikki kirjautuneet (myös viewer) |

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
| move_opening | mutate | `opening_id, offset_mm, wall_id?` |
| update_opening | mutate | `opening_id, width_mm?, height_mm?, sill_mm?, offset_mm?, product_ref?` |
| remove_opening | mutate | `opening_id` |
| set_roof_type | mutate | `type` gable\|shed\|flat, `ridge_axis?, overhang_mm?` |
| set_roof_pitch | mutate | `pitch_deg` (0 < x < 60) |
| add_terrace | mutate | `polygon` **tai** `x_mm, y_mm, width_mm, depth_mm`; `level_mm?, id?` |
| set_corner_type | mutate | `corner_type` (cross\|short\|miter\|dovetail\|city), `corner_overhang_mm?` (vain cross) |
| set_opening_product | mutate | `opening_id, product_ref` (ikkuna/ovi komponenttikirjastosta; null poistaa), `resize?`=false |
| set_opening_trim | mutate | `opening_id, exterior_ref?, interior_ref?` (trims; null poistaa, puuttuva = ei muutosta) |
| add_fixture | mutate | `kind` chimney\|sauna_heater\|sauna_bench, `product_ref?` (pakollinen piipulle ja kiukaalle), `x_mm, y_mm` (keskipiste), `rotation_deg?` 0\|90\|180\|270, `room_id?, params?` (laude: `length_mm, depth_mm, tiers, …`), `floor_id?, id?` |
| update_fixture | mutate | `fixture_id, product_ref?, x_mm?, y_mm?, rotation_deg?, room_id?, params?` |
| remove_fixture | mutate | `fixture_id` |
| set_wall_finish | mutate | `exterior_stain_ref?, interior_stain_ref?` (finishes; null poistaa) |
| set_roof_material | mutate | `roof_material_ref` (roofing; null poistaa), `color_code?` |
| create_from_template | mutate | `template_id`, `name?`, mitat ja mallikohtaiset parametrit (ks. `GET /api/templates`); vaatii tyhjän suunnitelman tai `confirm_replace: true` |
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

Automaattiset tunnisteet: seinä `W<n>`, ikkuna `O<n>`, ovi `D<n>`, huone `R<n>`, terassi `T<n>` (seuraava vapaa).
`create_project` (§12) on `POST /api/projects`.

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

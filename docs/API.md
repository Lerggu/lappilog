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
| POST | /api/projects | designer+ | `{name, template?: "test_building"\|"empty", customer_id?}` → 201 Project |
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
| GET | /api/projects/{id}/quotations | kaikki | tarjousluonnokset |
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
versioista tehdyt `draft`-tilaiset tilaus- ja tarjousluonnokset tilaan `stale`. `POST /purchase-orders/{id}/approve`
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

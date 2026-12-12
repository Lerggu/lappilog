# API-sopimus (v1, MVP)

Omistaja: system-architect. Tietotyypit: `engine/logengine/model.py` (Pydantic; JSON Schema: `GET /api/schema/{BuildingSpec|GeneratedModel|CuttingPlan|CostBreakdown}`).
Kaikki mitat mm. Kaikki vastaukset JSONia, virheet muodossa `{"detail": {"code": "...", "message": "suomeksi"}}`.

## Autentikointi
MVP: `POST /api/auth/login {email, password}` → `{token}`; pyynnöissä `Authorization: Bearer <token>`.
Jokainen resurssi kuuluu organisaatioon (`organization_id`); toisen organisaation resurssi palauttaa 404.
Kehitystilassa (`APP_ENV=dev`) on valmiiksi luotu käyttäjä `demo@lappilog.local` / `demo`.

## Projektit
| Metodi | Polku | Kuvaus |
|---|---|---|
| GET | /api/projects | omat projektit |
| POST | /api/projects | `{name, template?: "test_building"\|"empty"}` → Project |
| GET | /api/projects/{id} | `{project, spec: BuildingSpec, version}` |
| GET | /api/projects/{id}/model | GeneratedModel (johdettu aina speksistä) |
| GET | /api/projects/{id}/materials | `{cutting_plan: CuttingPlan, costs: CostBreakdown}` |
| GET | /api/projects/{id}/versions | versiohistoria |
| POST | /api/projects/{id}/undo, /redo | peruutus tapahtumalokin kautta |

## Työkalut (sama rajapinta käyttöliittymälle ja AI:lle)
`POST /api/projects/{id}/tools/{tool_name}` body = työkalun argumentit (JSON Schema: `GET /api/tools`).
Vastaus: `{event_id, spec, model: GeneratedModel, issues}`. Lukitun ominaisuuden muutos palauttaa 409
`LOCKED_FIELD`, ellei mukana ole `"confirm_locked": true`.
Työkalut: create_building, update_building_dimensions, create_room, update_room, add_wall, update_wall,
set_log_profile, add_window, add_door, move_opening, update_opening, remove_opening, set_roof_type, set_roof_pitch,
add_terrace, regenerate_geometry, generate_logs, calculate_materials, optimize_raw_material, calculate_costs,
generate_quotation, generate_drawings, validate_design, create_purchase_order_draft, generate_production_plan,
export_manufacturing_data. MVP:ssä viimeiset (tuotanto, CNC) palauttavat `NOT_IN_MVP` tai estetyn tilan.

## Chat
`POST /api/projects/{id}/chat {message}` → `{reply, tool_calls: [{name, args, result_summary}], spec, model}`.
AI kutsuu vain yllä olevia työkaluja. Ilman `ANTHROPIC_API_KEY`-muuttujaa käytetään sääntöpohjaista simulaattoria.

## Viennit
`GET /api/projects/{id}/export/logs.csv` (hirsilista), `/cutting.csv` (katkaisusuunnitelma), `/report.pdf`
(pohja, hirsilista, materiaalit, kustannukset; leima: päiväys, versio, status, "LUONNOS – ei tuotantoon"),
`/model.json`, `/purchase-order-draft.pdf` (tilausluonnos Vaaralle, ei lähetetä).

## Kirjasto
`GET /api/library/{manufacturer}` → Library + lähdemeta.

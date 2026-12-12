# Tuotannon AI-agentit (T-006)

Omistaja: ai-engineer. Koodi: `services/api/app/ai/`. Testit: `services/api/tests/test_ai*.py`.
Liittyy: CLAUDE.md §3, §4, §11, §12, §14, §22; docs/API.md (työkalut ja chat-rajapinta).

## 1. Periaate

AI ei tuota geometriaa, hirsimittoja, hintoja eikä valmistajatietoja. Se muuntaa käyttäjän pyynnön
**validoitujen työkalujen** kutsuiksi (sama rekisteri kuin `POST /api/projects/{id}/tools/{name}`,
`engine/logengine/ops.py`) ja raportoi työkalujen tulokset. Laskenta tehdään ohjelmakoodilla.

Kaksi toimintatilaa, sama rajapinta ja sama executor:

| Tila | Milloin | Toteutus |
|---|---|---|
| `claude` | `ANTHROPIC_API_KEY` asetettu (tai `AI_MODE=claude`) | Claude Messages API + tool use, `claude_agent.py` |
| `simulator` | avain puuttuu tai `AI_MODE=simulator` | sääntöpohjainen suomen kielen tulkinta, `simulator.py` |

## 2. Rajapinta backendille

```python
from app.ai import run_chat, build_context, ToolExecutor

ctx = build_context(spec.model_dump(mode="json"), generated_model.model_dump(mode="json"))
out = run_chat(message, history, ctx, executor)            # settings=None → ympäristömuuttujat
```

`ToolExecutor` (Protocol):
- `list_tools() -> [{name, description, input_schema}]` – koko rekisteri (AI suodattaa itse, ks. §4).
- `call(name, args) -> {"ok", "summary", "issues", "error": {"code","message"} | None, "data"}` –
  executor validoi, soveltaa muutoksen, kirjaa tapahtumalokin (undo/redo) ja palauttaa `LOCKED_FIELD`,
  jos muutos koskee lukittua kohdetta. AI ei koskaan lähetä `confirm_locked`-argumenttia.

`run_chat` palauttaa:

| Kenttä | Sisältö |
|---|---|
| `reply` | vastaus suomeksi |
| `tool_calls` | `[{name, args, ok, result_summary}]` |
| `messages` | tallennettava historia (pelkkää tekstiä; assistentin viestissä `tool_calls: [{name, ok}]`) – annetaan seuraavalla vuorolla `history`-parametrina |
| `mode` | `claude` / `simulator` |
| `pending_approvals` | `[{name, args, reason}]` – lukitut muutokset, jotka odottavat käyttäjän hyväksyntää |
| `usage` | (claude) tokenit: input, output, cache_read, cache_creation |
| `error` | (vain virheessä) `{code, message}`, esim. `AI_CONNECTION`, `AI_RATE_LIMIT`, `AI_AUTH` |

`build_context` tuottaa tiiviin kontekstin: mitat (ulkomitat, ala), seinät (id, tyyppi, profiili,
keskilinja, pituus, `orientation` north/east/south/west, `offset_right_sign`, locked), aukot, huoneet,
terassit (ala), katto, `locked_fields`, `locked_items`, status sekä GeneratedModelista enintään 15
tärkeintä issueta (virheet ensin), `issues_total`, `production_blocked`, `log_count`.

## 3. Arkkitehtuuri: pääagentti ja roolit

CLAUDE.md §11:n agentit ovat MVP:ssä **saman pääagentin kehoterooleja** saman työkalurekisterin päällä
(yksi mallikutsu-silmukka, ei erillisiä aliagentteja). Pääagentti valitsee tarvittavat roolit pyynnön
mukaan. Erilliset aliagentit (esim. kevyempi malli optimointiraportteihin) ovat myöhempi vaihe.

| Rooli | Työkalut (policy.py `ROLE_TOOLS`) | Chatissa (MVP) |
|---|---|---|
| asiakaspalvelu | laskenta, tarjousluonnos | kyllä |
| arkkitehti | rakennus, mitat, huoneet, seinät, aukot, katto, terassi, nurkkatyyppi, tarkistus | kyllä |
| hirsisuunnittelu | set_log_profile, generate_logs, regenerate_geometry, validate_design | kyllä |
| optimointi | calculate_materials, optimize_raw_material | kyllä |
| tarjous | calculate_costs, generate_quotation (ei lähetetä) | kyllä |
| hankinta | create_purchase_order_draft (vain luonnos) | vain `internal`-kanava |
| tarkastus | validate_design | kyllä |
| tuotanto | generate_production_plan, export_manufacturing_data | **ei** |
| logistiikka | – | ei |

### Työkalujen käyttöoikeudet kanavittain

- `customer` (oletus, asiakkaan chat): suunnittelu-, laskenta- ja tarjoustyökalut.
- `internal` (yrityksen käyttäjä): edellisten lisäksi tilausluonnos (`create_purchase_order_draft`).
- Ei missään kanavassa: tuotanto/CNC-työkalut, `set_lock` (lukitseminen ja avaaminen ovat käyttäjän toimia).
- Tuntematon uusi työkalu ei ole sallittu ennen kuin se lisätään johonkin ryhmään (`policy.py`).
  Testi `test_ai_tool_list_excludes_lock_and_production_tools` varoittaa luokittelemattomista työkaluista.

Mallille näytetään vain sallitut työkalut; lisäksi jokainen kutsu tarkistetaan palvelimella ennen
executoria (`policy.check_call` + JSON Schema -validointi `jsonschema`-kirjastolla).

**Kanavan valinta (SEC-005, `services/chat.py: channel_for`).** Palvelin päättää kanavan jokaisella viestillä
käyttäjän jäsenyysroolista ja organisaation lajista (`organizations.kind`), ei koskaan viestistä eikä
ympäristömuuttujasta: `owner` tai `designer` organisaatiossa, jonka `kind = 'manufacturer'` → `internal`;
kaikki muut (asiakasorganisaatio `kind = 'customer'`, joka on oletus uusille organisaatioille) → `customer`.
`viewer` ei voi käyttää chattia lainkaan (403). Kehityksen demo-organisaatio on `manufacturer`. Organisaation laji
asetetaan tietokannassa (ei vielä hallintakäyttöliittymää). Testit: `tests/test_hardening.py::test_ai_channel_*`.

**Kehotteen tagit (SEC-017).** `render_user_turn` escapaa kontekstin JSONin `<`/`>`-merkit (`\u003c`/`\u003e`)
ja korvaa käyttäjän viestistä `<suunnitelman_tila`/`<käyttäjän_viesti`-tagien alut merkillä `‹`, joten projekti-
tai huoneen nimi tai viesti ei voi sulkea datalohkoa.

## 4. Hyväksyntäsäännöt

1. **Lukitut ominaisuudet**: `confirm_locked` poistetaan työkalujen skeemoista ennen mallille antamista, ja
   kutsu, jossa se on, hylätään (`APPROVAL_REQUIRED`). Kun executor palauttaa `LOCKED_FIELD`, AI ei yritä
   uudelleen vaan kysyy käyttäjältä hyväksyntää; muutos lisätään `pending_approvals`-listaan.
   Käyttöliittymä näyttää hyväksyntäpainikkeen ja kutsuu työkalua suoraan `confirm_locked: true` -arvolla
   (käyttäjän oma toimi, kirjataan tapahtumalokiin).
2. **Tilaukset ja tuotanto**: AI ei lähetä tilauksia, ei tee sitovia sitoumuksia eikä vapauta tuotantoon.
   Tilausluonnos (vain `internal`) on aina luonnos; lähetys on ihmisen erillinen hyväksytty toimi.
3. **Rakenteellinen turvallisuus**: kysymyksiin kantavuudesta, kuormista, jäykistyksestä, palosta tai
   Eurokoodeista AI vastaa, ettei se korvaa pätevää rakennesuunnittelijaa (CLAUDE.md §14).
4. **Esimerkkihinnat**: AI kertoo, jos työkalu ilmoittaa hinnat esimerkeiksi.
5. Muutokset mitätöivät hyväksynnät – tämän hoitaa työkalukerros (`ops.apply_tool` palauttaa tilan luonnokseksi).

## 5. Claude-tila

- Virallinen `anthropic`-SDK, Messages API, oma (manuaalinen) työkalusilmukka – tarvitaan politiikka-
  tarkistusten, hyväksyntöjen ja tapahtumalokin vuoksi.
- Malli `ANTHROPIC_MODEL` (oletus `claude-sonnet-5-5`), API-avain vain `ANTHROPIC_API_KEY`-ympäristö-
  muuttujasta (SDK lukee sen; ei koskaan koodissa, lokeissa eikä tietokannassa).
- Ajattelu: adaptiivinen (parametri jätetään pois), `output_config.effort` = `AI_EFFORT` (oletus `medium`).
- Kieltäytyminen: palvelinpuolen varamalli (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`);
  pois päältä `AI_FALLBACKS=0` (silloin käytetään tavallista `messages.create`-kutsua).
  `stop_reason == "refusal"` → kohtelias suomenkielinen vastaus.
- Silmukka: kunnes vastauksessa ei ole `tool_use`-lohkoja, enintään `AI_MAX_TOOL_ROUNDS` (oletus 8)
  kierrosta. Rajalla viimeinen pyyntö tehdään `tool_choice: none` -asetuksella ja ohjeella koota vastaus.
  Rinnakkaiset työkalukutsut palautetaan yhtenä käyttäjäviestinä. Epäonnistuneet kutsut palautetaan
  `tool_result`-lohkoina `is_error: true` (myös politiikka-, skeema- ja executor-poikkeukset).
- Välimuisti: järjestelmäkehote on vakio (`prompts.py`) ja merkitty `cache_control`-merkinnällä
  (välimuistiin tulevat työkalut + järjestelmäkehote); lisäksi pyynnön tason automaattinen välimuisti
  kasvavalle viestihistorialle. Työkalut lajitellaan nimen mukaan (deterministinen etuliite).
  Projektin tila annetaan **käyttäjäviestissä** `<suunnitelman_tila>`-lohkona, ei järjestelmäkehotteessa.
- Historia: aiemmat vuorot annetaan pelkkänä tekstinä (käyttäjä/assistentti vuorotellen, työkalukutsujen
  nimet lyhyenä merkintänä). Yhden vuoron sisällä viestejä vain lisätään loppuun ja vastauslohkot
  (myös ajattelulohkot) palautetaan muuttumattomina, jolloin ajattelulohkojen sidonta säilyy.
- Virheet: SDK:n tyypitetyt poikkeukset → suomenkielinen vastaus + `error.code`
  (`AI_AUTH`, `AI_RATE_LIMIT`, `AI_BAD_REQUEST`, `AI_API_ERROR`, `AI_CONNECTION`). SDK uusii itse (2 kertaa).

## 6. Simulaattoritila

Deterministinen, ei verkkoa. Vastaus alkaa merkinnällä "Simulaattoritila". Jokainen kutsu validoidaan
executorin `list_tools()`-skeemaa vasten; tuntemattomat valinnaiset argumentit pudotetaan, ja jos työkalua
tai pakollista argumenttia ei ole, simulaattori vastaa rehellisesti "Tätä en osaa vielä tehdä".

| Komento (esimerkki) | Työkalukutsut |
|---|---|
| suunnittele 6 x 8 m mökki | `create_building {width_mm: 6000, depth_mm: 8000}` |
| suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260 | `create_building {6700, 9000, exterior_profile_id: vaara-stabil-202x260}`, huoneet (ks. alla), `add_terrace` |
| muuta katon kaltevuudeksi 25 astetta | `set_roof_pitch {pitch_deg: 25}` |
| lisää ikkuna 1200 x 1200 itäseinään / lisää ovi länsiseinään | `add_window` / `add_door` |
| siirrä ikkunaa O1 300 mm oikealle | `move_opening {opening_id, offset_mm: nykyinen ± 300}` |
| vaihda ulkoseinien profiiliksi 240 × 260 | `set_log_profile {wall_id: all_exterior, profile_id: vaara-stabil-240x260}` |
| laske materiaalit / optimoi katkaisu / paljonko maksaa / tee tarjous / tarkista | `calculate_materials` / `optimize_raw_material` / `calculate_costs` / `generate_quotation` / `validate_design` |
| kestääkö katto lumikuorman? | ei työkaluja; vastaus: AI ei korvaa rakennesuunnittelijaa |
| lähetä tilaus | ei työkaluja; kieltäytyy |
| muu | ohje ja esimerkkikomennot |

Dokumentoidut oletukset (kerrotaan vastauksessa):
- Pinta-alasta johdetaan suorakaide sivusuhteella noin 3:4, ulkomitat 100 mm tarkkuudella
  (`w = round100(√(A·0,75))`, `d = round100(A/w)`; 60 m² → 6 700 × 9 000 mm = 60,3 m²).
- Luvut < 100 tulkitaan metreiksi, muuten millimetreiksi (yksikkö `m`/`cm`/`mm` voittaa).
  Pari `L × K`, jossa L ∈ {110, 134, 202, 240, 270} ja K ∈ {210, 260} ja edellä "VAARA"/"profiili"
  tai yksikkö mm, on profiili `vaara-stabil-LxK`.
- Huoneet luodaan vain, jos `create_room` ei vaadi monikulmiota; nykyinen rekisteri vaatii, joten
  simulaattori ei sijoittele huoneita vaan pyytää lisäämään ne pohjakuvaan.
- Terassi eteläsivulle koko rakennuksen leveydeltä: syvyys = round100(A / leveys); rekisterin muodosta
  riippuen `x_mm, y_mm, width_mm, depth_mm` (y = −syvyys), `width_mm, depth_mm, side` tai `polygon`.
- Seinä ilmansuunnasta: ulkoseinän keskipisteen suunta ulkoseinien keskipisteestä (x itään, y pohjoiseen).
- Uusi aukko: keskelle seinää, tai lähimpään vapaaseen kohtaan (100 mm askel), reunavara 500 mm ja
  väli muihin aukkoihin 300 mm; ikkunan alareuna 900 mm, ovi oletuksena 1 000 × 2 100 mm, ikkuna
  1 200 × 1 200 mm. Moottori validoi lopullisen sijainnin.
- "Oikealle/vasemmalle" = seinää ulkopuolelta katsottuna; `offset_right_sign` kertoo offsetin suunnan.

## 7. Konfiguraatio

| Muuttuja | Oletus | Kuvaus |
|---|---|---|
| `ANTHROPIC_API_KEY` | – | avain (Key Vault → Container Apps -salaisuus); puuttuu → simulaattori |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | malli |
| `AI_MODE` | `auto` | `auto` / `claude` / `simulator` |
| `AI_EFFORT` | `medium` | `low`…`max` |
| `AI_MAX_TOOL_ROUNDS` | 8 | työkalukierroksia per vuoro (1–20) |
| `AI_MAX_TOKENS` | 16000 | vastauskohtainen tokenkatto |
| `AI_FALLBACKS` | 1 | palvelinpuolen varamalli |
| `AI_DAILY_MESSAGES_PER_ORG` | 200 | AI-chat-viestejä per organisaatio per UTC-vuorokausi (0 = ei rajaa); ylitys → 429 `AI_QUOTA_EXCEEDED` |
| `AI_MESSAGES_PER_MINUTE_PER_USER` | 10 | AI-chat per käyttäjä per minuutti, prosessikohtainen (0 = ei rajaa); ylitys → 429 `RATE_LIMITED` |

`AI_CHANNEL`-muuttuja on poistettu (SEC-005): kanava päätetään aina roolista, ks. §3.

`run_chat(..., settings={...})` ohittaa arvot (avaimet kuten `AISettings`-luokassa, lisäksi `client`
testejä varten).

## 8. Kustannusten hallinta

- Organisaatiokohtainen päiväkiintiö (`AI_DAILY_MESSAGES_PER_ORG`, laskuri = `audit_logs.action = 'ai.chat'`,
  yhteinen kaikille replikoille) ja käyttäjäkohtainen minuuttiraja (SEC-008). Audit-rivi sisältää kanavan ja
  Claude-tilassa tokenkäytön (`usage`).
- Kierrosraja (8) ja `max_tokens` per vastaus; viimeinen kierros ilman työkaluja.
- Historia: enintään 20 viestiä ja 24 000 merkkiä; yksittäinen viesti enintään 4 000 merkkiä.
- Työkalutulokset tiivistetään: enintään 20 issueta ja `data` enintään 4 000 merkkiä.
- Konteksti: enintään 15 issueta; hirsiä ei lähetetä mallille (vain `log_count`).
- Prompt-välimuisti (vakio järjestelmäkehote + lajitellut työkalut). `usage` palautetaan, jotta backend
  voi kirjata kulutuksen (AIConversations / audit).
- Oletusmalli on kevyempi Sonnet-luokka (CLAUDE.md §22); raskaampi malli valitaan `ANTHROPIC_MODEL`-muuttujalla.

## 9. Tietoturva ja yksityisyys

- Käyttäjän viestejä ei kirjata info-tasolla; lokiin menevät vain työkalujen nimet, ok-tila,
  kierrosmäärä ja tokenit. Debug-tasolla vain pituudet.
- Executorin poikkeusten tekstiä ei välitetä mallille (vain poikkeuksen tyyppi).
- `<suunnitelman_tila>`-lohko ja työkalutulokset on merkitty mallille dataksi, ei ohjeiksi; historiasta
  hylätään `system`-roolin viestit.
- Organisaatioerottelu ja käyttöoikeudet ovat executorin/backendin vastuulla: AI käyttää vain sille
  annettua executoria, joka on sidottu yhteen projektiin.

## 10. Testit

```
PYTHONPATH=services/api services/api/.venv/bin/pytest -q services/api/tests/test_ai*.py
```
- `test_ai_simulator.py` – komentojen tulkinta, skeemasovitus, lukitus, rehelliset "en osaa vielä" -vastaukset.
- `test_ai_claude_loop.py` – mockattu anthropic-asiakas: reititys executorille, `is_error`, lukitus,
  politiikka, kierrosraja, virheet, historia; sekä oikea SDK MockTransportilla (sarjallistus, ajattelulohkot).
- `test_ai_ops_integration.py` – simulaattori oikeaa `engine/logengine/ops.py`-rekisteriä vasten.

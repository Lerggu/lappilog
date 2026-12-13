# Tuotannon AI-agentit (T-006, vaihe 2)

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

`build_context(spec, model=None, *, max_issues=15, max_items=40, quotations=None)` tuottaa tiiviin kontekstin
(kaikki luvut speksistä tai GeneratedModelista; konteksti ei laske uutta geometriaa):
- `footprint` (vaihe 2): `{shape}` tai L/T/U:lle `shape, width_mm, depth_mm, main_depth_mm, wing_width_mm,
  wing_direction, wing_position, wing_offset_mm`.
- `dimensions`: ulkomitat, `area_m2_exterior` (L/T/U: pohjamonikulmion ala), `outer_min`, `outer_max`.
- `walls`: id, tyyppi, profiili, keskilinja, pituus, `orientation` north/east/south/west (akselinsuuntaisilla
  ulkoseinillä ulkonormaali säteenheitolla, toimii myös L/T/U:n sisänurkissa), `offset_right_sign`, locked.
- `openings`; `rooms` (`id, name, function, area_m2` = moottorin `GeneratedModel.rooms[].area_m2`, `bbox`) ja
  `rooms_total_m2`; `terraces` (`id, area_m2, level_mm, bbox, rect, side` = minkä sivun vieressä).
- `roof`: `type, pitch_deg, ridge_axis, overhang_mm, (shed_high_side), (wings = siipien määrä), locked` +
  moottorilta `area_m2, plan_area_m2, eave_z_mm, ridge_z_mm, geometry_status` (simuloitu); `geometry: null`, jos
  moottori ei muodostanut kattoa.
- `quotations` (valinnainen, backend antaa): enintään 5 × `number, status, revision, valid_until,
  total_incl_vat_eur, contains_example_prices` – ei rivejä eikä sisäisiä kustannuksia.
- `locked_fields`, `locked_items`, status sekä GeneratedModelista enintään 15 tärkeintä issueta (virheet ensin),
  `issues_total`, `production_blocked`, `log_count`.
- Listat rajataan `max_items`-määrään (`*_truncated` kertoo ylityksen). §3-esimerkin rakennus ≈ 6 000 merkkiä JSONina.

## 3. Arkkitehtuuri: pääagentti ja roolit

CLAUDE.md §11:n agentit ovat MVP:ssä **saman pääagentin kehoterooleja** saman työkalurekisterin päällä
(yksi mallikutsu-silmukka, ei erillisiä aliagentteja). Pääagentti valitsee tarvittavat roolit pyynnön
mukaan. Erilliset aliagentit (esim. kevyempi malli optimointiraportteihin) ovat myöhempi vaihe.

| Rooli | Työkalut (policy.py `ROLE_TOOLS`) | Chatissa (MVP) |
|---|---|---|
| asiakaspalvelu | laskenta, tarjousluonnos | kyllä |
| arkkitehti | rakennus, mitat, huoneet, seinät, aukot, katto, terassi, nurkkatyyppi, komponentit (aukkotuotteet, vuorilaudat, kalusteet), pintakäsittely, katemateriaali, pohjamallit, tarkistus | kyllä |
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
- Komponentti-, pintakäsittely-, kate- ja pohjamallityökalut (`set_opening_product`, `set_opening_trim`, `add_fixture`,
  `update_fixture`, `remove_fixture`, `set_wall_finish`, `set_roof_material`, `create_from_template`) kuuluvat `DESIGN_TOOLS`-joukkoon;
  hakutyökalut `list_components` ja `list_templates` ovat laskentatyökaluja (`CALC_TOOLS`, ei uutta versiota).
- Ei missään kanavassa: tuotanto/CNC-työkalut, `set_lock` (lukitseminen ja avaaminen ovat käyttäjän toimia).
- Tuntematon uusi työkalu ei ole sallittu ennen kuin se lisätään johonkin ryhmään (`policy.py`).
  Testi `test_ai_tool_list_excludes_lock_and_production_tools` varoittaa luokittelemattomista työkaluista.

Mallille näytetään vain sallitut työkalut; lisäksi jokainen kutsu tarkistetaan palvelimella ennen
executoria (`policy.check_call` + JSON Schema -validointi `jsonschema`-kirjastolla).

**Argumenttitason rajaukset (D-010, `policy.AI_DENIED_ARGS`, `CHANNEL_DENIED_ARGS`).** Kielletyt argumentit
poistetaan mallille näytettävästä skeemasta, ja kutsu, jossa niitä on, hylätään (`ARG_NOT_ALLOWED`):
- kaikissa kanavissa `generate_quotation`: `manual_lines` (sisältävät yksikköhintoja – AI ei keksi hintoja),
  `line_margins`, `supersedes_id` (käyttöliittymän toimia);
- `customer`-kanavassa lisäksi `generate_quotation`: `margin_pct`, `vat_pct`, `internal_notes` (myyjän päätöksiä).
Rajaukset ovat valmiina, vaikka nykyinen rekisteri (`QuotationArgs`) ei vielä tarjoa näitä kenttiä (ks. §11).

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

6. **Pohjamalli ei ylikirjoita suunnitelmaa** (`create_from_template`): työkalu korvaa koko suunnitelman, joten palvelin
   hylkää kutsun (`CONFIRM_REQUIRED`, 409), jos suunnitelmassa on jo rakennus, kalusteita tai terasseja. Vahvistus
   `confirm_replace: true` on kuten `confirm_locked` vain käyttöliittymän oma toimi: se poistetaan skeemasta, kutsu
   hylätään (`APPROVAL_REQUIRED`) ja executor poistaa sen. Turvallinen tapa: tyhjään suunnitelmaan chatissa, muuten
   käyttäjä luo uuden projektin pohjamallista (`POST /api/projects {from_template}`) tai vahvistaa korvauksen UI:ssa
   (kumottavissa). Simulaattori ei edes yritä korvausta vaan kertoo tämän.
7. **Tuotevalinta vain haulla**: tuotteen id kopioidaan `list_components`-tuloksesta; AI ei keksi id:itä, malleja, tehoja
   eikä hintoja. Mallille menevä hakutulos on tiivistetty (enintään 12 tuotetta, valintakentät, värit ≤ 12/tuote);
   `price_eur` on lähteen julkinen vähittäishinta, ei tarjoushinta. Puuttuva arvo (null) kerrotaan, ei täydennetä.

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
| suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260 | `create_building {6700, 9000, exterior_profile_id: vaara-stabil-202x260}`, 3 × `add_interior_wall`, 4 × `create_room` (huonejako, ks. alla), `add_terrace`; vastauksessa yhteenveto pinta-aloista |
| tee L-mallinen 10 × 8 m talo, siipi 4 m | `create_building {10000, 8000, shape: L, main_depth_mm: 4000, wing_width_mm: 4000}` |
| tee T-mallinen 12 x 9 m talo / tee U-muotoinen 14 x 10 m talo, siivet etelään | `create_building {shape: T/U, main_depth_mm, wing_width_mm, (wing_direction)}` |
| …päärungon syvyys 5 m, siiven leveys 3500 mm, siipi oikealla, siiven etäisyys 2 m | `main_depth_mm`, `wing_width_mm`, `wing_position` (L), `wing_offset_mm` (T) |
| lisää väliseinä x=4000 kohdalle pohjois–eteläsuunnassa / y=2500 itä–länsisuunnassa | `add_interior_wall {start: {x: 4000, y: ulkoseinän keskilinja}, end: {…}}` |
| lisää väliseinä 2 m päähän länsiseinästä (profiili 134 x 210) | `add_interior_wall` (etäisyys ulkopinnasta keskilinjaan), `profile_id` |
| poista seinä W7 / poista väliseinä / poista ikkuna O2 / poista terassi T1 | `remove_wall` / `remove_opening` / `remove_terrace` |
| räystäs 600 mm / räystään ulottuma 0,8 m | `set_roof_overhang {overhang_mm}` |
| pulpettikatto (korkea reuna pohjoisessa) / harjakatto / tasakatto | `set_roof_type {type, (shed_high_side, ridge_axis)}`; aumakatto → ei tueta |
| terassi 4 × 6 m etelään / 24 m² terassi itäpuolelle | `add_terrace {x_mm, y_mm, width_mm, depth_mm}` |
| laajenna terassia 2 m / levennä terassia T1 1 m / pienennä terassia 50 cm | `update_terrace {terrace_id, x_mm, y_mm, width_mm, depth_mm}` |
| pinta-alat / yhteenveto | ei työkaluja; rakennus, huoneet, terassit ja katto kontekstista (moottorin laskemat) |
| tee tarjous (asiakkaalle Matti Virtanen, voimassa 60 päivää) | `generate_quotation {customer_name?, valid_days?}` |
| tee tarjous katteella 20 % | `customer`: ei kutsua (kate on myyjän päätös); `internal`: `margin_pct` vain, jos rekisteri tukee – muuten rehellinen vastaus, ei luonnosta eri arvolla |
| lähetä / hyväksy / hylkää / tarkasta tarjous | ei työkaluja; vastaus kertoo tilakoneen (draft → reviewed → sent → accepted/rejected; stale, expired, superseded) |
| muuta katon kaltevuudeksi 25 astetta | `set_roof_pitch {pitch_deg: 25}` |
| lisää ikkuna 1200 x 1200 itäseinään / lisää ovi länsiseinään | `add_window` / `add_door` |
| siirrä ikkunaa O1 300 mm oikealle | `move_opening {opening_id, offset_mm: nykyinen ± 300}` |
| vaihda ulkoseinien profiiliksi 240 × 260 | `set_log_profile {wall_id: all_exterior, profile_id: vaara-stabil-240x260}` |
| lisää puukiuas saunaan / valitse kiuas 10 m³ saunaan | `list_components {category: sauna_heaters, type?, room_volume_m3, min_power_kw?}` → `add_fixture {kind: sauna_heater, product_ref, room_id, x_mm, y_mm}` (olemassa olevan kiukaan vaihto: `update_fixture`); tilavuus lauseesta tai huoneen arviosta (pinta-ala × seinäkorkeus); sijoitus huoneen koillisnurkkaan 200 mm seinistä, luukku etelään |
| lisää savupiippu kiukaan viereen | `list_components {category: chimneys}` → `add_fixture {kind: chimney}` 700 mm kiukaan sivulle; ilman kiuasta ei arvata |
| lisää lauteet saunaan kaksi tasoa | `add_fixture {kind: sauna_bench, params: {length_mm, depth_mm: 600, tiers}}` länsiseinää vasten (parametrinen, ei tuotetta); olemassa olevat lauteet: `update_fixture {params: {tiers}}` |
| vaihda ikkuna O1 Pihlan 12x12 | `list_components {category: windows, manufacturer: pihla, width_mm: 1200, height_mm: 1200}` → `set_opening_product {opening_id, product_ref, resize: true}` (12x12 = moduulimitta dm; ilman valmistajaa tai kokoa käytetään aukon nykyistä kokoa) |
| vuorilaudat ikkunoihin (ulko-/sisä-, väri) | `list_components {category: trims, use}` → `set_opening_trim` jokaiselle ikkunalle (ovet: "oviin", kaikki: "aukkoihin") |
| poista kiuas / savupiippu / lauteet | `remove_fixture` |
| maalaa seinät Valtti Color Mesi | `list_components {category: finishes, subcategory: wall_stain, color}` → `set_wall_finish {exterior_stain_ref}` (sisäseinät/Supi: `interior_stain_ref`); sävyä ei arvata |
| peltikatto mustana / tiilikatto / huopakatto | `list_components {category: roofing, type: metal\|tile\|felt\|shingle, color?, pitch_deg}` → `set_roof_material {roof_material_ref, color_code?}` |
| näytä saunamallit | `list_templates {category?}` |
| aloita rantasauna-mallista / tee aitta (3 x 3,5 m) | `list_templates` → `create_from_template {template_id, width_mm?, depth_mm?, heater_type?}`; vain tyhjään suunnitelmaan (muuten ohje) |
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
- **Huonejako** (`layout.py`, vain suorakaide, luonnosoletus – ei suunnittelusääntö): huoneet (makuuhuoneet,
  sauna, pesuhuone, WC, eteinen, varasto, työhuone) sijoitetaan pitkän sivun viereiseen huonekaistaan
  (pitkä sivu y → itäsivu, x → pohjoissivu). Kaistan syvyys keskilinjoin `round100(clamp(0,45 × lyhyt ulkomitta,
  2 400, 3 600))`, kavennetaan (≥ 2 000) jos oleskelutilalle jäisi < 2 400 mm. Kaista jaetaan tasan (10 mm), huone
  ≥ 2 000 mm keskilinjoin; ylimääräiset vastakkaiseen kaistaan, jos väliin jää ≥ 2 400 mm, muuten jako hylätään ja
  vain rakennus luodaan. Loppu on oleskelutila (olohuone/keittiö/tupa nimellä, jos pyydetty). Väliseinät
  `vaara-stabil-110x210` (CLAUDE.md §17) T-liitoksin; huoneen monikulmio = sisäpinnat. Yhteenvedon alat
  lasketaan lähetetyistä monikulmioista (samat kuin moottorin `rooms[].area_m2`). 60 m² → huoneet 7,9 + 8,0 + 7,9 m²
  ja oleskelutila 28,7 m² (yhteensä 52,5 m²). Ilman `add_interior_wall`ia vanha polku (huoneet ilman monikulmiota
  tai kehotus lisätä pohjakuvaan).
- **L/T/U-oletukset**: päärungon syvyys = max(round100(kokonaismitta siipien suunnassa / 2), siiven leveys),
  enintään kokonaismitta − 1 000; siiven leveys L 40 %, T 1/3, U 1/4 päärungon pituudesta (≥ 1 500, ≤ päärungon
  syvyys); siivet pohjoiseen. Ilman mittoja käytetään nykyisiä ulkomittoja, jos rakennus on olemassa.
- Terassi luonnin yhteydessä eteläsivulle koko rakennuksen leveydeltä: syvyys = round100(A / leveys).
  Erillinen terassi: "L × S m <suunta>" = L sivun suuntaan, S ulospäin, sivun keskelle (10 mm); pelkkä ala →
  koko sivun levyinen. Ilman suuntaa etelä. Rekisterin muodosta riippuen `x_mm, y_mm, width_mm, depth_mm`,
  `width_mm, depth_mm, side` tai `polygon`.
- Terassin muutos: laajenna/suurenna/syvennä = ulospäin (tai annettuun suuntaan), levennä/kavenna = sivun
  suunnassa tasan molempiin päihin, pienennä = ulospäin pienemmäksi. Vain akselinsuuntaiselle suorakaiteelle.
- Väliseinä: `x=`/`y=` on keskilinjan absoluuttinen koordinaatti; "N m päähän länsiseinästä" mitataan
  ulkopinnasta keskilinjaan. Päät = linjan leikkaamien ulkoseinien keskilinjat (äärimmäiset); moottori kiinnittää
  (snap) ja validoi. Luvut < 50 ilman yksikköä metrejä.
- Pulpettikaton korkea reuna: pohjoinen/itä = `max`, etelä/länsi = `min`; tarvittaessa `ridge_axis` vaihdetaan
  (korkea reuna on harjaa vastaan kohtisuoralla akselilla).
- Seinä ilmansuunnasta: akselinsuuntaisilla ulkoseinillä ulkonormaali (säteenheitto), muuten keskipisteen
  suunta ulkoseinien keskipisteestä (x itään, y pohjoiseen). Ilmansuuntasanat tunnistetaan vain sanan alusta
  ("mitä" ei ole "itä").
- Virheet: `VALIDATION_ERROR` → "epäonnistui: <moottorin viesti> Suunnitelmaa ei muutettu tältä osin." + työkalukohtainen
  vihje; skeemaa rikkova arvo (esim. räystäs 3 000 mm) → `VALIDATION_ERROR` ennen executoria; puuttuva pakollinen
  argumentti → "Tätä en osaa vielä tehdä". Monivaiheinen komento pysähtyy ensimmäiseen virheeseen ja kertoo, että
  aiemmat vaiheet tehtiin (kumottavissa) ja montako jäi tekemättä; onnistumiseen liittyvät huomiot ja yhteenveto
  jätetään pois. `LOCKED_FIELD` → `pending_approvals` ja hyväksyntäkysymys, ei uusintaa.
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
- `test_ai_phase2.py` – vaihe 2 (FakeExecutor): §3-esimerkkikäsky (tarkat kutsut, yhteenveto, determinismi,
  pysähtyminen virheeseen), huonejaon geometria (sisällä, ei päällekkäin, vastapäivään), L/T/U, väliseinät,
  poistot, katto, terassit, tarjoukset ja kanavarajaukset, konteksti (L-muodon ilmansuunnat, katto, terassit,
  tarjoukset, rajaus), järjestelmäkehote.
- `test_ai_phase2_engine.py` – vaihe 2 oikeaa moottoria vasten (ei error-issueita, huonealat = moottorin alat,
  T-liitokset, L/T/U-ilmansuunnat pohjamonikulmiosta, lukittu katto) sekä chat-API tietokantaa vasten: jokainen
  AI:n työkalukutsu kirjautuu tapahtumalokiin `source = "ai"`, muutos on kumottavissa, kate-pyyntö asiakkaan
  kanavassa ei luo tarjousta, "lähetä tarjous" ei muuta tilaa.

- `services/api/tests/test_components_api.py` – komponenttikirjaston REST (`/api/components`, `/api/templates`,
  `POST /api/projects {from_template}`), politiikan luokittelu, `confirm_replace`-suoja, simulaattorilauseet oikeaa
  rekisteriä vasten (kiuas, piippu, lauteet, ikkunatuote, vuorilaudat, kuullote, kate, pohjamallit) sekä chat-API
  tapahtumalokiin.

## 11. Avoimet kohdat (vaihe 2)

- `generate_quotation`-työkalun argumentit (`engine/logengine/ops.py: QuotationArgs`) ovat yhä `customer_name,
  notes, valid_days`, ja `services/projects.py` välittää vain ne `quotations.create_quotation`-funktiolle. Uuden
  rakenteen (`margin_pct, vat_pct, terms, delivery_scope, internal_notes, extras`) tuki vaatii muutoksen molempiin
  (ei ai-engineerin muokkausalue). AI-puoli on valmis: politiikka rajaa kentät kanavittain ja simulaattori käyttää
  `margin_pct`/`vat_pct`-kenttiä heti, kun skeema tarjoaa ne.
- `build_context(..., quotations=…)` on valmis, mutta `services/chat.py` ei vielä anna tarjouksia kontekstiin.
- Komponenttilauseet käyttävät hakutuloksen ensimmäistä (varmennetut ensin) tuotetta ja kertovat vaihtoehdot; sijoitukset ovat
  ehdotuksia, joiden etäisyydet moottori tarkistaa. Jos sopivaa ei löydy, simulaattori sanoo sen eikä kutsu muokkaustyökalua.
- Huonejako on vain suorakaiteelle; L/T/U-huoneet lisätään väliseinäkomennoilla tai pohjakuvassa.

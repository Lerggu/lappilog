# Kuluttajakonfiguraattori – rajapintasopimus

Tila: taustapalvelu toteutettu ja testattu (`services/api/tests/test_configurator.py`, 34 testiä). Käyttöliittymä (`/rakenna`) toteutetaan
tämän sopimuksen pohjalta (frontend-agentti). Toteutus: `services/api/app/services/configurator.py`, `routers/configurator.py`.
Päätökset: D-011 (luottamusraja), D-012 (komponentit, pohjamallit), D-015/D-016 (upotus, ALV, kiintiöt); OQ-I-007 ratkaistu
konfiguraattorin osalta (hinnat näytetään, organisaatiokohtainen asetus `configurator_show_prices`, oletus `true`).

Idea (Teslan/IKEAn tapaan): asiakas rakentaa hirsirakennuksen vaiheittain (pohjamalli → mitat → profiili → katto → ikkunat ja ovet →
pintakäsittely → lisävarusteet → toimitussisältö), hinta näkyy koko ajan ja jokaisen vaihtoehdon vieressä on hintavaikutus
("+1 240 €"). Lopuksi valinnat voi jakaa linkillä tai lähettää tarjouspyyntönä. **Ei tilausta eikä maksua.**

## 1. Periaatteet
- **Valinnat → kiinteä työkalujono.** Palvelin muuttaa konfiguraation (`config`) neljäksi validoiduksi moottorityökaluksi:
  `create_from_template`, `set_roof_material`, `set_wall_finish`, `set_opening_product` (`logengine.ops.apply_tool`). Ei vapaita työkalukutsuja
  asiakkaalle, ei geometriaa ohi moottorin, ei `confirm_*`-argumentteja (pyyntörungot hylkäävät tuntemattomat kentät; 422). Lukittuja
  ominaisuuksia ei ole eikä `set_lock`-työkalua ole käytössä. Jokainen muutos kirjataan tapahtumaksi (`tool_events`, tool `configurator_apply`,
  argumentteina konfiguraatio + työkalukutsut), uudeksi projektiversioksi ja audit-riviksi (`configurator.apply`) yhdessä transaktiossa.
  Peruutus: `undo`/`redo` (enintään 20 askelta).
- **Sama syöte → sama malli → sama hinta.** Spesifikaatio rakennetaan kanonisella tunnuksella; välimuistit (spec_hash, hinnaston tiiviste) ovat jaettuja
  sessioiden kesken.
- **Hinta = asiakashinta** (CLAUDE.md §7): moottorin kustannuslaskenta + tarjouksen laskenta (`quotation_calc`: kate, ALV, senttipyöristys). Vastaus sisältää
  vain ryhmäsummat. **Ei** sisäisiä kustannuksia, katteita, aihiohintoja, yleiskulurivejä, hinnaston tilaa/lähdettä eikä sisäisiä huomautuksia (D-011);
  testi `test_no_internal_fields_anywhere_recursive` tarkistaa kaikki vastaukset rekursiivisesti.
- **Rahat ovat kokonaislukusentteinä** (`*_cents`, valuutta `EUR`). Puuttuva hinta on `null` + tila `quote` ("tarjouksella"), **ei koskaan nolla**.
- **Esimerkkihinnasto.** Hinnasto on toistaiseksi esimerkkihinnasto: `price.is_example = true` → UI näyttää "esimerkkihinta"-merkinnän. Komponenttien (kiuas,
  piippu, useimmat ikkuna-/ovituotteet, katteet) hinnat puuttuvat kirjastosta → ne ovat `quote_only_items`.
- **Vastuuvapaus** tulee API:sta (`price.disclaimers[]`, koodi + teksti): ei sitova tarjous, ei rakennesuunnittelijan hyväksyntä, esimerkkihinnat, tarjouksella
  hinnoiteltavat osat, alustava ALV. Näytä ne hinnan yhteydessä.

## 2. Yleiset säännöt
- Perusosoite `/api/public/configurator/{slug}/…`. `slug` = valmistajaorganisaation tunnus. Tuntematon ja käyttöön ottamaton = sama `404 NOT_FOUND`.
- Pääsivun oletusvalmistaja: `GET /api/public/configurator` → `{"default_slug": "lappilog"}` (asetus `CONFIGURATOR_DEFAULT_SLUG`; ei-tuotannossa
  bootstrap-organisaation tunnus `lappilog`, jos sen konfiguraattori on käytössä). Ei oletusta → 404.
- **Origin.** Selain lähettää `Origin`-otsakkeen. Sen on oltava organisaation `allowed_origins`-listalla tai globaalissa `CORS_ORIGINS`-asetuksessa
  (muuten 403 `ORIGIN_NOT_ALLOWED`). Session aloitus vaatii Originin; sessio sitoutuu siihen. CORS: sallittu origin heijastetaan, sallitut menetelmät
  GET/POST/PATCH, otsakkeet `Accept-Language`, `Content-Type`, `X-Configurator-Session`.
- **Sessio.** `POST …/sessions` palauttaa `session_token` (`cs_…`) vain kerran; kannassa on vain SHA-256-tiiviste. Lähetä se otsakkeessa
  `X-Configurator-Session` kaikissa `…/session…`-reiteissä. Tallenna token muistiin/`sessionStorage`en (ei evästettä). Voimassaolo `EMBED_SESSION_TTL_MINUTES`
  (oletus 240 min) → `401 EMBED_SESSION_EXPIRED` → aloita uusi sessio ja palauta valinnat `config`-kentällä tai jaetulla linkillä. Upotus- (`es_…`) ja
  konfiguraattoritokenit eivät käy toistensa reiteille.
- Kieli: `?lang=fi|sv|en|de` tai `Accept-Language`. Virheissä `detail.code` on vakaa, `detail.message` käännetty (`detail.lang`). Vaihtoehtojen otsikot ja
  vastuuvapaudet: fi (en kun `lang` ≠ fi); UI käyttää omia käännöksiään vaihtoehtojen `id`-arvoille.
- Kaikki mitat millimetreinä, kulmat asteina.

## 3. Reitit
| Reitti | Kuvaus |
|---|---|
| `GET /api/public/configurator` | oletusvalmistajan tunnus |
| `GET …/{slug}/options` | vaiheet, valinnat ja rajat (ei sessiota; välimuistiotsake 60 s) |
| `POST …/{slug}/sessions` | aloittaa session; body `{language?, share_code? , config?}` → `201` + tila |
| `GET …/{slug}/session` | nykyinen tila |
| `PATCH …/{slug}/session/config` | muuttaa valintoja (osittainen, idempotentti) → koko tila |
| `POST …/{slug}/session/undo`, `…/redo` | kumoa / palauta → koko tila (`409 NOTHING_TO_UNDO/REDO` kun ei ole) |
| `GET …/{slug}/session/price` | pelkkä hinta-arvio `{price, config_hash}` |
| `GET …/{slug}/session/deltas?step=…` | vaiheen vaihtoehtojen hintavaikutukset |
| `POST …/{slug}/session/share` | luo jaettavan linkin `201 {code, path, expires_at}` |
| `GET …/{slug}/shares/{code}` | jaetun konfiguraation sisältö + hinta (ei sessiota) |
| `POST …/{slug}/session/quote-request` | tarjouspyyntö (liidi) `201` |
| `GET/PATCH /api/org/configurator` | valmistajan asetukset (kirjautunut; GET owner/designer, PATCH owner) |

Nopeusrajat: sivulatausreitit (`options`, `sessions`, `shares`, oletus) IP:n `PUBLIC_REQUESTS_PER_MINUTE_PER_IP` (120/min); sessioreitit omalla ämpärillään
`EMBED_API_REQUESTS_PER_MINUTE_PER_IP` (600/min).

## 4. Konfiguraatio (`config`)
```json
{
 "template_id": "saunamokki",
 "params": {"width_mm": 7000.0, "depth_mm": 5000.0, "wet_width_mm": 2200.0, "sauna_depth_mm": 2100.0, "terrace_depth_mm": 2000.0,
            "target_wall_height_mm": 2600.0, "roof_pitch_deg": 30.0, "roof_type": "gable",
            "profile_id": "vaara-stabil-202x260", "heater_type": "wood"},
 "windows": {"product_ref": null, "added": [], "removed": []},
 "doors": {"product_ref": null},
 "roof": {"material_ref": null, "color_code": null, "structure": null},
 "finish": {"exterior_ref": null, "interior_ref": null},
 "sauna": {"bench_shape": null, "bench_tiers": null},
 "corner_type": "cross",
 "delivery_level": "log_package"
}
```
- `params`: pohjamallin parametrit (`options.templates[].params`); kanoninen muoto täyttää oletukset ja muuttaa luvut liukuluvuiksi. Eri malleilla eri parametrijoukko.
- `windows.product_ref`: ikkunatuote **kaikille** ikkunoille (aukon koko säilyy, rajataan tuotteen mittasarjaan); `null` = vakioikkuna (esimerkkihinta €/kpl).
- `windows.added[]` (enintään 6): `{"wall_id": "W2", "bench_window": false, "product_ref": null}` – lisätty ikkuna ulkoseinälle; palvelin hakee sijainnin (`place_window`, seinän vapaa kohta, ks. docs/GEOMETRY_ENGINE.md "Saunan lauteet ja ikkunat"). Tunnisteet `OX1…OXn` järjestyksessä. Koko 900 × 900, laudeikkuna (`bench_window`, vain löylyhuoneen seinällä) 1000 × 400 alareuna ylimmän lauteen yläpuolella. `product_ref` = ikkunakohtainen tuote, `null` = sama kuin `windows.product_ref`. Seinä ilman vapaata paikkaa → 422 `CONFIG_INVALID` (`no_free_position`). `wall_id`-muoto `W<n>`.
- `windows.removed[]` (enintään 20): pohjamallin ikkunoiden tunnisteet (esim. `"O2"`), jotka poistetaan (`remove_opening`). Vain ikkunat: ovi → 422 `CONFIG_INVALID` (`loc: windows.removed`); seiniä ei voi poistaa. Tuntematon tunniste → 422.
- `sauna` (vain malleilla, joilla `templates[].has_sauna`): `bench_shape` `straight | l_shape | u_shape | stepped | null` (null = pohjamallin laude), `bench_tiers` `1 | 2 | 3 | null` (null = automaattinen). Palvelin kutsuu `set_sauna_bench`; muoto, joka ei mahdu kiukaan suojaetäisyyksineen → 422 `CONFIG_INVALID` (viesti kertoo syyn). Lauteilla ei ole hintaa kirjastossa → muodon vaihto ei muuta hintaa ("tarjouksella"; ei keksitä).
- `corner_type`: hirsinurkan tyyppi `cross | short | miter | dovetail | city` (oletus `cross` = ristinurkka; D-007). Palvelin kutsuu `set_corner_type` (vain argumentti `corner_type`, ei ulkonemaa). Tuntematon arvo → 422. Valinta kuuluu "Hirsiprofiili"-vaiheeseen (`options.corner_types`, `templates[].has_log_corners`; mallit ilman hirsinurkkia: vain `cross`/oletus hyväksytään) ja sen hintavaikutus haetaan `deltas?step=profile` (`option_id` `corner_type:<id>`). Säilyy pohjamallin vaihdossa, jaetussa linkissä ja tarjouspyynnössä. Salvosmitat ovat simuloituja (OQ-V-009).
- `doors.product_ref`: ulko-ovituote **ulkoseinien ovet** (sisäovet eivät muutu); `null` = vakio-ovi.
- `roof`: katemateriaali ja väri (`colors[].code`); `null` = ei valittua katetta (kattorakenne hinnoitellaan silti).
- `roof.structure`: kantava kattorakenne `trusses` (NR-ristikot) | `rafters` (kattoparret + harjapalkki; tasakatossa vasat) | `purlins` (orret päätykolmioiden varassa) | `null` = pohjamallin oletus (`options.templates[].roof_structure_default`). Asiakas valitsee vain järjestelmän; k-jako, poikkileikkaukset ja laudoitus tulevat rakennekirjaston luonnosoletuksista (`manufacturers/structural/structural.json`). Pilareita/palkkeja ei voi lisätä konfiguraattorissa. Malli ei mitoita rakenteita (ks. docs/GEOMETRY_ENGINE.md "Kantavat rakenteet").
- `finish.exterior_ref` / `interior_ref`: Tikkurila-kuullote (ulko-/sisäpinta); `null` = ei pintakäsittelyä hinnassa.
- `delivery_level`: `log_package` | `shell` | `turnkey`.

### PATCH `…/session/config`
Osittainen muutos; vain annetut kentät muuttuvat, `null` tyhjentää tuotevalinnan. Tuntemattomat kentät → 422.
```json
{"params": {"terrace_depth_mm": 2400}, "roof": {"material_ref": "katepal-classic-kl"}}
```
```json
{"template_id": "autotalli"}
```
```json
{"roof": {"structure": "trusses"}}
```
- `template_id` vaihtaa pohjamallin: vain parametrit `profile_id`, `roof_type`, `roof_pitch_deg`, `target_wall_height_mm`, `heater_type` ja `size`
  siirtyvät (jos uusi malli tuntee ne ja arvo kelpaa; `CARRY_PARAMS`), muut palaavat uuden mallin oletuksiin (2026-12-13 alkaen: aiemmin kaikki yhteensopivat
  parametrit siirtyivät, mikä teki esim. pesuhuoneen leveydestä uudessa mallissa kelvottoman). Tuotevalinnat säilyvät; `windows.added`/`removed` tyhjenevät ja
  `sauna` nollautuu (myös jos uudessa mallissa ei ole saunaa).
- `params.size` (kokoluokka, mm. `saunamokki-kylpytupa`, `aitta-makuuhuone`): asettaa `width_mm`/`depth_mm` kokoluokan johdettuihin mittoihin
  (`templates[].variants[]`, status `preliminary`); kokoluokan vaihto pudottaa aiemmin säädetyt leveyden ja syvyyden.
- `roof.material_ref` vaihdettaessa vanha väri putoaa, jos se ei kuulu uudelle katteelle. Väriä ei voi asettaa ilman katetta.
- `roof.structure`: tuntematon arvo → 422 `CONFIG_OPTION_UNAVAILABLE` (`loc: roof.structure`). `purlins` + tasakatto suoraan valittuna → 422 `CONFIG_INVALID`; jos taas kattotyyppi vaihdetaan tasakatoksi orsivalinnan ollessa voimassa, valinta palautuu `null`iin (pohjamallin oletus). Pohjamallin vaihto säilyttää valinnan, jos se sopii uuden mallin kattoon.
- Kattokaltevuus katteen sallitun alueen ulkopuolella ei estä muutosta; moottori tuottaa varoituksen (`issues[]`, `ROOF_PITCH_MATERIAL`) – näytä se.
- Sama muutos kahdesti ei luo uutta versiota (`version` ei kasva).
- Jokainen onnistunut muutos kuluttaa session muutoskattoa (`limits.tool_calls_max`, oletus 300) ja minuuttirajaa (60/min).

### POST `…/sessions`
```json
{"language": "fi", "config": {"template_id": "saunamokki", "params": {"width_mm": 7200}}}
```
tai `{"share_code": "aysapquwcgcq"}` (jaettu linkki). `config` ja `share_code` yhtä aikaa → 422. Alkumalli saa oman oletuksensa (ei vierasmajan). Ilman bodya
alkaa oletusmallilla (`options.default_template_id`). Jaetun linkin tuote, jota ei enää tarjota, pudotetaan pois; tuntematon pohjamalli → 422 `CONFIG_INVALID`.

### Perustus `foundation`
`{system: "slab"|"strip"|"crawl_space"|"piers"|"screw_piles"|null, height_mm: 100…1500|null}`. Vaihe `foundation` on koon jälkeen, deltat `foundation:none` ja `foundation:<system>`, hintaryhmä `foundation` vain kun perustus on valittu. Valinnat: `options.foundation`. Katso docs/SCENE.md.

## 5. Vastausmuodot

### 5.1 Tila (session aloitus, `GET session`, `PATCH config`, `undo`, `redo`)
```json
{
 "session_token": "cs_…",            // vain POST …/sessions
 "header": "X-Configurator-Session", // vain POST …/sessions
 "language": "fi",                   // vain POST …/sessions
 "config": { … },                    // §4
 "config_hash": "7f5c43607331350faf7d831c35960201",
 "version": 2,                       // projektiversio (kasvaa vain kun malli muuttuu)
 "spec": { … }, "model": { … }, "issues": [ {"code":"…","severity":"info|warning|error","message":"…","entity_id":"W1"} ],
 "can_undo": true, "can_redo": false, "locked": false,
 "price": { … },                     // §5.3
 "limits": {"expires_at":"…", "locked":false, "tool_calls_used":3, "tool_calls_max":300, "tool_calls_per_minute":60}
}
```
`spec` ja `model` ovat samat rakenteet kuin projektirajapinnassa ja upotuksessa (3D/2D-esitys: `model.logs`, `walls`, `roof`, `terraces`, `fixtures`, `finish.render_colors`).
`model`-kentästä on poistettu kustannuskentät. `issues[]` sisältää myös info-tason huomiot; näytä vähintään `warning` ja `error`.

### 5.2 `GET …/options`
```json
{
 "manufacturer": "vaara", "currency": "EUR", "show_prices": true, "default_template_id": "vierasmaja",
 "steps": [{"id":"template","label":"Pohjamalli"}, {"id":"site","label":"Rakennuspaikka"}, {"id":"size","label":"Mitat"}, {"id":"layout","label":"Tilat"}, {"id":"profile","label":"Hirsiprofiili"},
           {"id":"roof","label":"Katto"}, {"id":"windows_doors","label":"Ikkunat ja ovet"}, {"id":"surface_treatment","label":"Pintakäsittely"},
           {"id":"extras","label":"Lisävarusteet"}, {"id":"delivery","label":"Toimitussisältö"}],
 "price_groups": [{"id":"log_frame","label":"Hirsirunko"}, …, {"id":"roof_structure","label":"Kattorakenne"}, … "delivery"],
 "templates": [ {
    "id": "saunamokki", "name": "Saunamökki", "description": "…", "category": "cottage", "shape": "rectangle",
    "rooms": ["Tupa","Pesuhuone","Löylyhuone"], "features": ["kiuas","savupiippu","laude","terassi"],
    "preview": {"area_m2": 35.0, "width_mm": 7000.0, "depth_mm": 5000.0, "terrace_m2": 14.0, "…": "…"},
    "params": [
      {"name":"width_mm","label":"Leveys (ulkomitta)","kind":"number","default":7000,"min":6000,"max":10000,"unit":"mm","step":100,"step_id":"size"},
      {"name":"roof_type","kind":"choice","default":"gable","choices":[{"id":"gable","label":"Harjakatto"}, …],"step_id":"roof","label":"…"},
      {"name":"profile_id","kind":"profile","default":"vaara-stabil-202x260","choices":"library_profiles","step_id":"profile","label":"…"}
    ],
    "roof_structure_default": "rafters",                // pohjamallin oletusjärjestelmä (luonnos)
    "price_from": {"net_cents": 3246000, "gross_cents": 4073000, "partial": true}   // oletusmitoilla; null kun show_prices=false
 }, … 9 kpl ],
 "profiles": [{"id":"vaara-stabil-202x260","name":"VAARA Stabil 202 × 260","width_mm":202.0,"height_mm":260.0,"species":["mänty","kuusi"],"status":"preliminary"}, … 7 kpl],
 "roof": {"types":[{"id":"gable","label":"Harjakatto"},{"id":"shed","label":"Pulpettikatto"},{"id":"flat","label":"Tasakatto"}],
          "pitch": {"min":10,"max":45,"step":1,"unit":"deg","note":"Mallikohtaiset rajat: templates[].params"},
          "materials": [{"id":"ruukki-classic","label":"Ruukki …","type":"metal","min_pitch_deg":6.35,"max_pitch_deg":null,"price_known":false,
                         "colors":[{"code":"RR11","name":"Havunvihreä","hex":"#354733","hex_status":"approximate"}, …]}, …],
          "structures": [{"id":"trusses","label":"Kattoristikot (NR)","description":"…","roof_types":["gable","shed","flat"]},
                         {"id":"rafters","label":"Kattoparret ja harjapalkki","description":"…","roof_types":["gable","shed","flat"]},
                         {"id":"purlins","label":"Orsikatto","description":"…","roof_types":["gable","shed"]}]},
 "windows": [{"id":"pihla-varma-avattava","label":"Pihla Varma avattava …","type":"side_hung","u_value":1.0,"price_known":false,"size_range":{"min_w":290,"max_w":3050,"min_h":290,"max_h":3050}}, …],
 "doors":   [ … samoin, vain ulko-/terassiovet … ],
 "finishes": {"exterior": [{"id":"tikkurila-valtti-color-5050","label":"Valtti Color 5050 Mesi","color_code":"5050","color_name":"Mesi","hex":"#E19846","hex_status":"from_source","price_known":true}, …],
              "interior": [ … ]},
 "delivery_levels": [{"id":"log_package","label":"Hirsipaketti","includes":["…"],"price_status":"priced"},
                     {"id":"shell","label":"Runkovalmis","includes":["…"],"price_status":"quote"},
                     {"id":"turnkey","label":"Avaimet käteen","includes":["…"],"price_status":"quote"}],
 "delta_steps": ["template","profile","roof","windows_doors","sauna","surface_treatment","extras","delivery"],
 "window_edit": {"max_added": 6, "added_size_mm": {"width": 900, "height": 900}, "bench_window_size_mm": {"width": 1000, "height": 400}, "note": "…"},
 "sauna": {"bench_shapes": [{"id": "straight", "label": "Suora laude", "description": "…"}, …], "bench_tiers": [1, 2, 3], "note": "…"},
 "disclaimers": [{"code":"ESTIMATE_NOT_BINDING","text":"…"}, {"code":"NOT_STRUCTURAL_APPROVAL","text":"…"}]
}
```
- `templates[]` sisältää lisäksi `has_sauna` (saunavaihe näytetään), valinnaisesti `reference` (vertailumalli ja lähde, esim. "Vastaa kokoluokaltaan Tervas Teno -sarjaa …, tervas.fi, haettu 2026-12-13") ja `variants[]` (`{id, width_mm, depth_mm, area_m2, reference_model, reference_area_m2, depth_source, status: "preliminary"}`). Vaihe `sauna` ("Sauna") on `layout`-vaiheen jälkeen; `heater_type` näytetään siinä (`step_id: "sauna"`), `size` vaiheessa `size` ja `own_entrance` vaiheessa `layout`.
- `params[].step_id` kertoo, missä vaiheessa kontrolli näytetään (`size`, `layout`, `profile`, `roof`, `extras`). Luvut: liukusäädin min/max/`step`; `choice`: valintanapit.
- **Moduulimitoitetut mallit** `katos` (avoin katos, hirsinen takaseinä, pilarit + palkki + ristikot), `varasto` ja `konehalli` (pieni konehalli / autotallihalli): `width_mm`/`depth_mm` `step: 2400` (min ja max ovat 2 400:n monikertoja). Arvo, joka ei ole `min + k · 2400`, hylätään 422 `CONFIG_INVALID` (`loc: params`); pohjamallin vaihdossa sellaista arvoa ei siirretä uuteen malliin. UI: liukusäädin pyöristää askeleeseen (`snapParam`), käännösavaimet `cfg.tpl.katos|varasto|konehalli`, `cfg.param.door_height_mm`, `cfg.feature.*`. Katoksella ei ole ikkunoita eikä ovia (tuotevalinnat eivät vaikuta); tasakattoinen katos vaatii syvyys ≤ leveys. Hinnat omasta esimerkkihinnastosta (ei Vieskan Elementin hintoja). Lumikuormaa ei voi asettaa konfiguraattorissa (vain projektin työkalusta käyttäjän/suunnittelijan syöttämänä).
  `kind: "profile"`: valinta `profiles[]`-listasta. Mallikohtaiset rajat ovat aina `templates[].params[]`; UI ei saa käyttää kovakoodattuja rajoja.
- `price_known` kertoo vain, onko tuotteelle hinta kirjastossa (ei hintaa → valinta on "tarjouksella"). Raakahintoja ei palauteta.
- Hiirellä/kosketuksella muutettavat mitat: lähetä PATCH vasta kun arvo on vakiintunut (esim. 250 ms viive); jokainen onnistunut PATCH palauttaa uuden mallin ja hinnan.
- Jos `show_prices` on `false`, `price_from` on `null` ja hintaa/deltaa ei näytetä missään.

### 5.3 `price`
```json
{
 "show_prices": true, "available": true, "currency": "EUR", "is_example": true,
 "totals": {"net_cents": 3354953, "vat_cents": 855513, "gross_cents": 4210466, "vat_pct": "25.50", "vat_source": "country_profile", "vat_status": "verified"},
 "groups": [
  {"id":"log_frame","label":"Hirsirunko","net_cents":1713209,"gross_cents":2150077,"price_status":"priced"},
  {"id":"windows_doors","label":"Ikkunat ja ovet","net_cents":607889,"gross_cents":762901,"price_status":"priced"},
  {"id":"roof","label":"Katto","net_cents":776936,"gross_cents":975055,"price_status":"priced"},
  {"id":"roof_structure","label":"Kattorakenne","net_cents":…,"gross_cents":…,"price_status":"priced"},
  {"id":"surface_treatment","label":"Pintakäsittely","net_cents":0,"gross_cents":0,"price_status":"none"},
  {"id":"fixtures","label":"Varusteet ja terassi","net_cents":256919,"gross_cents":322433,"price_status":"partial"},
  {"id":"delivery","label":"Toimitus","net_cents":null,"gross_cents":null,"price_status":"quote"}
 ],
 "quote_only_items": [{"id":"harvia-legend-240-sl","group":"fixtures","label":"Kiuas: Harvia Legend 240 SL musta (WK240LDSL)"}, …],
 "partial": true,
 "delivery_level": {"id":"log_package","label":"Hirsipaketti","price_status":"priced"},
 "level_quote_only": false,
 "disclaimers": [{"code":"ESTIMATE_NOT_BINDING","text":"…"}, {"code":"NOT_STRUCTURAL_APPROVAL","text":"…"}, {"code":"EXAMPLE_PRICES","text":"…"}, {"code":"QUOTE_ONLY_ITEMS","text":"…"}]
}
```
- `totals`: **alv 0 %** (`net_cents`), ALV-summa (`vat_cents`, maaprofiilin kanta; FI 25,5 %), **yhteensä** (`gross_cents`). Kuluttajalle näytä ensisijaisesti `gross_cents` ja erittele netto + ALV.
  `vat_status`: `verified` | `provisional` (alustava kanta → vastuuvapaus `VAT_PROVISIONAL`).
- `groups[]`: ryhmäsummat asiakastasolla (yleiskulut ja kate on jaettu ryhmiin, joten summa täsmää: `Σ net_cents = totals.net_cents`, `Σ gross_cents = totals.gross_cents` hinnoitelluilla ryhmillä).
  `price_status`: `priced` | `partial` (ryhmässä on tarjouksella hinnoiteltavia osia, ks. `quote_only_items`) | `quote` (ei hintaa → `null`, näytä "tarjouksella") | `none` (ei valintaa, 0 €; voi piilottaa).
  `delivery` (kuljetus) on aina `quote`, koska hinta riippuu rakennuspaikasta.
  `roof_structure` ("Kattorakenne"): kattoparret/vasat, orret, harjapalkki, ristikot, kiinnikkeet, aluslaudoitus/ruoteet ja aluskate (moottorin kustannuskategoriat `roof_structure` ja `structural_members`). Kun rakenne on mallissa, `roof`-ryhmä sisältää enää katteen ja kattopinnan muut osat (esimerkkihinta `items.roof_excl_structure`), jottei rakennetta lasketa kahdesti. Ristikko, jonka jänneväli ylittää hinnaston kaistat, on "tarjouksella": se tulee `quote_only_items[]`iin (`group: "roof_structure"`, `id` = materiaaliavain, esim. `roof:truss:gable:A`) ja ryhmä on `partial`. Rakennehinnat ovat esimerkkejä (`is_example`, OQ-ST-004).
- `quote_only_items[]`: osat, joiden hinta puuttuu; ne **eivät** sisälly summiin → näytä "Hintaan eivät sisälly: …" (`partial: true`).
- `delivery_level.price_status = "quote"` (runkovalmis, avaimet käteen): summa on silti hirsipaketin hinta; `level_quote_only: true`, `partial: true`, vastuuvapaus `QUOTE_ONLY_ITEMS`.
  Lisäksi hinta-arvio ei sisällä asennusta, perustusta eikä viimeistelyä.
- `is_example: true` → merkitse hinta esimerkkihinnaksi ("esimerkkihinta, ei sitova").
- `show_prices: false`: `{"show_prices": false, "available": false, "reason": "PRICES_HIDDEN"}` – ei summia eikä ryhmiä; piilota hintakentät, hinnat ja deltat.
- `available: false` (`reason: "PRICE_UNAVAILABLE"`): hinnastosta puuttuu tarvittava rivi → näytä "hinta tarjouksella".
- Hinta-arvio käyttää lyhyttä katkaisuoptimointiaikaa (`CONFIGURATOR_CUTTING_TIME_LIMIT_S`, 0,1 s) nopeuden vuoksi; tarjous (`generate_quotation`) käyttää täyttä aikaa ja voi olla hieman edullisempi.

### 5.4 `GET …/session/deltas?step=…`
`step` ∈ `template | profile | roof | windows_doors | sauna | surface_treatment | extras | delivery`. Vastaus:
```json
{
 "show_prices": true, "step": "roof", "currency": "EUR", "is_example": true, "base_gross_cents": 4210466, "base_net_cents": 3354953,
 "items": [
  {"option_id": "roof_type:flat", "delta_net_cents": -284876, "delta_gross_cents": -357519, "total_gross_cents": 3852947, "status": "priced"},
  {"option_id": "roof_structure:trusses", "delta_net_cents": …, "delta_gross_cents": …, "total_gross_cents": …, "status": "priced"},
  {"option_id": "roof_material:ruukki-classic", "delta_net_cents": null, "delta_gross_cents": null, "total_gross_cents": null, "status": "quote"}
 ]
}
```
- Delta = (hinta valinnan jälkeen) − (nykyinen hinta), asiakashintana (`delta_gross_cents` = ALV 25,5 % sis.; `delta_net_cents` = alv 0 %). Nykyisen valinnan delta on 0. Näytä esim. "+1 240 €" / "−3 575 €".
- `status`: `priced` (delta numeerinen) | `quote` ("tarjouksella": hinta puuttuu tai valinta tekisi osan hinnasta tarjouksella; delta `null`) | `unavailable` (valinta ei ole tällä konfiguraatiolla mahdollinen; piilota tai harmaa).
- `option_id`-muodot: `step=template`: pohjamallin id; `profile`: profiilin id; `roof`: `roof_type:<gable|shed|flat>`, `roof_material:<id|none>`, `roof_structure:<trusses|rafters|purlins>` (orret tasakatolla → `unavailable`); `windows_doors`: `windows:<id|none>`, `doors:<id|none>`, `window_remove:<ikkunan id>` (myös lisätyt `OXn`), `window_add:<seinän id>` (lisäys ulkoseinälle; ei paikkaa → `unavailable`; huom. delta sisältää myös hirsimäärän muutoksen, joten se voi vaihdella ikkunasta toiseen katkaisuoptimoinnin vuoksi); `sauna`: `bench_shape:<muoto>`, `bench_tiers:<1|2|3|auto>`, `heater_type:<wood|electric>`;
  `surface_treatment`: `finish_exterior:<id|none>`, `finish_interior:<id|none>`; `extras`: `<param>:<arvo>` (esim. `terrace_depth_mm:0`, `terrace_depth_mm:3500`, `heater_type:electric`; arvoina rajat ja oletus);
  `delivery`: `delivery:<level>`. Jatkuville mitoille (leveys, syvyys…) deltoja ei lasketa; hinta päivittyy PATCH-vastauksessa.
- Pohjamallin vaihto: delta lasketaan vaihdon jälkeisestä tilasta (mitat palaavat uuden mallin oletuksiin).
- Kutsu laskee ehdokkaat palvelimella (tyypillisesti 0,2–2 s kylmänä, välimuistista < 50 ms). Hae deltat kun käyttäjä avaa vaiheen, ei jokaisella muutoksella; hae uudelleen vasta kun `config_hash` muuttuu.
  Kuluttaa session minuuttirajaa (ei elinikäistä muutoskattoa).
- `show_prices: false` → `{"step","show_prices":false,"items":[]}`.

### 5.5 Jaettava linkki
`POST …/session/share` → `201`
```json
{"code": "aysapquwcgcq", "path": "/rakenna?c=aysapquwcgcq", "expires_at": "2027-06-11T08:01:07+00:00"}
```
- Koodi on 12 merkkiä (`a-z` ilman `i l o`, `2-9`), palautetaan vain tässä vastauksessa; kannassa vain tiiviste ja konfiguraatio (ei henkilötietoja). Voimassa `CONFIGURATOR_SHARE_TTL_DAYS` (180 pv).
  Enintään 10 linkkiä/sessio, 20/tunti/IP.
- Avaus: `GET …/shares/{code}` → `{"config": {…}, "price": {…}, "created_at": "…", "expires_at": "…"}` (esikatselu) ja/tai `POST …/sessions {"share_code": code}` (muokkaus uutena sessiona; alkuperäinen linkki ei muutu).
- Tuntematon, vanhentunut, virheellinen ja toisen organisaation koodi → sama `404 NOT_FOUND`.

### 5.6 Tarjouspyyntö `POST …/session/quote-request`
```json
{"name": "Matti Meikäläinen", "email": "matti@example.fi", "phone": "+358401234567", "message": "…",
 "country": "FI", "language": "fi", "consent": true,
 "desired_delivery_month": "2027-05", "site_municipality": "Ylivieska"}
```
- Pakolliset: `name`, `email`, `consent: true` (tiukka boolean; muuten 422 `CONSENT_REQUIRED`/`VALIDATION_ERROR`). Valinnaiset: `phone`, `message` (≤ 2000), `country`, `language`,
  `desired_delivery_month` (`YYYY-MM`, ei menneisyydessä, enintään 5 v päässä), `site_municipality` (≤ 120). Ylimääräiset kentät → 422.
- Vastaus `201 {"status":"received","reference":"49f68fbb","created_at":"…"}`. Sessio **lukitaan** (yksi pyyntö/sessio; sen jälkeen muutokset ja uusi pyyntö → `409 EMBED_SESSION_LOCKED`) – aloita uusi sessio jaetulla linkillä, jos haluat jatkaa.
- Valmistaja näkee liidin `GET /api/leads` (`source: "configurator"`, `desired_delivery_month`, `site_municipality`) ja `GET /api/leads/{id}`: `configuration` (valinnat) ja `price_estimate` (asiakkaan näkemä hinta-arvio;
  tallennetaan myös kun `configurator_show_prices = false`). Liidin projekti avautuu `GET /api/projects/{project_id}`. Henkilötiedot ja rakennuspaikkakunta anonymisoituvat (`DELETE /api/leads/{id}`, `LEAD_RETENTION_MONTHS`).
  Sähköpostia ei lähetetä; ei tilausta eikä maksua. Ota suostumusteksti ja tietosuojaselosteen linkki käyttöliittymään (OQ-I-005).

## 6. Organisaation asetukset `GET/PATCH /api/org/configurator`
```json
{"enabled": true, "configurator_show_prices": true, "allowed_origins": ["https://rakenna.example.fi"]}
```
Vastaus: `{slug, enabled, configurator_show_prices, allowed_origins}`. `enabled` vaatii organisaatiolla `slug`in. Globaali `CORS_ORIGINS` on aina sallittu lisäksi. `configurator_show_prices` oletus `true` (ratkaisee OQ-I-007:n konfiguraattorin osalta; upotetun suunnittelijan `list_components`-hinnat ovat edelleen auki).
Staging-bootstrap (`python -m app.bootstrap`) antaa valmistajaorganisaatiolle tunnuksen `lappilog` ja julkaisee konfiguraattorin (`enabled`, hinnat näkyvissä).

## 7. Virhekoodit
Muoto `{"detail": {"code": "…", "message": "…käännetty…", "lang": "…", …}}`.

| HTTP | code | Milloin |
|---|---|---|
| 401 | `EMBED_SESSION_INVALID` | token puuttuu, väärä muoto, tuntematon tai toisen organisaation |
| 401 | `EMBED_SESSION_EXPIRED` | sessio vanhentunut → aloita uusi |
| 403 | `ORIGIN_NOT_ALLOWED` | Origin ei sallittu / ei vastaa session Originia / puuttuu session aloituksessa |
| 404 | `NOT_FOUND` | tuntematon/käyttöön ottamaton valmistaja; tuntematon, vanhentunut tai virheellinen jaettu linkki |
| 409 | `EMBED_SESSION_LOCKED` | tarjouspyyntö jo lähetetty |
| 409 | `NOTHING_TO_UNDO`, `NOTHING_TO_REDO` | ei kumottavaa/palautettavaa |
| 422 | `CONFIG_INVALID` | virheellinen pohjamalli, parametri (`loc` = kenttä; rajojen ulkopuolella, tuntematon, väärä tyyppi), väri ilman katetta tai moottori hylkäsi yhdistelmän (`tool_code`, `details`); tila ei muutu |
| 422 | `CONFIG_OPTION_UNAVAILABLE` | tuote ei ole tarjolla (tuntematon, vahvistamaton, väärä laji, tuntematon katteen väri; `loc`) |
| 422 | `VALIDATION_ERROR` | pyyntörungon muoto (ylimääräiset kentät, `confirm_*`, NaN, väärä tyyppi, `step` puuttuu) |
| 422 | `CONSENT_REQUIRED` | suostumus puuttuu |
| 429 | `EMBED_LIMIT` | sessio-/muutoskatto, päiväkiintiö (org/origin/IP), jaettujen linkkien määrä |
| 429 | `RATE_LIMITED` | minuutti-/tuntiraja (session muutokset 60/min, sessiot 10/h/IP, liidit 5/h/IP, linkit 20/h/IP); `Retry-After`-otsake ja `detail.retry_after_s` |
| 503 | `BUSY` | raskaan laskennan samanaikaisuusraja täynnä; `Retry-After` |

Epäonnistunut muutos kuluttaa session muutoskattoa (paitsi 429), jotta virheellisiä kutsuja ei voi toistaa rajattomasti.

## 8. Rajat ja kiintiöt (ympäristömuuttujat, 0 = ei rajaa)
`CONFIGURATOR_SESSIONS_PER_DAY_PER_ORG` (3000), `CONFIGURATOR_SESSIONS_PER_DAY_PER_ORIGIN` (3000) – vain konfiguraattorisessiot, upotus ei kuluta; `EMBED_SESSIONS_PER_HOUR_PER_IP` (10), `EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG` (30),
`EMBED_TOOL_CALLS_PER_SESSION` (300 muutosta/sessio), `EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION` (60), `EMBED_LEADS_*` (liidit jaetaan upotuksen kanssa), `CONFIGURATOR_SHARES_PER_SESSION` (10), `CONFIGURATOR_SHARES_PER_HOUR_PER_IP` (20),
`CONFIGURATOR_SHARES_PER_DAY_PER_ORG` (2000), `CONFIGURATOR_SHARE_TTL_DAYS` (180), `CONFIGURATOR_CUTTING_TIME_LIMIT_S` (0,1), `CONFIGURATOR_DEFAULT_SLUG`, `CONFIGURATOR_PREWARM` (oletus false; true → pohjamallien lähtöhinnat lasketaan taustasäikeessä käynnistyksessä, suositus stagingiin/tuotantoon).
Rajoittimet ovat prosessikohtaisia (kuten upotuksessa); päiväkiintiöt lasketaan kannasta. Siivous (`python -m app.embed_cleanup`, tunnin välein) poistaa vanhentuneet sessiot, niiden luonnosprojektit ja jaetut linkit; liidin sisältävän session projekti säilyy.

## 9. Nopeus
Hinta-arvio muutosvastauksessa tavoite < 500 ms tavalliselle mallille: mitattu 0,2–0,3 s (uusi mitta, kylmä laskenta, paikallinen testikanta), välimuistista < 20 ms (`test_price_response_time_for_typical_model`, väljä raja 1,5 s).
`GET options` laskee pohjamallien lähtöhinnat; ensimmäinen kutsu prosessin käynnistyksen jälkeen kestää n. 2–3 s (sen jälkeen välimuistista) – käytä `CONFIGURATOR_PREWARM=true` tai hae `options` jo etusivulla.

## 10. Tunnetut rajaukset ja avoimet asiat
- Hinnoittelu on esimerkkihinnasto; komponenttihinnat (kiuas, piippu, laude, useimmat ikkunat/ovet/katteet) puuttuvat kirjastosta → "tarjouksella". Hirsipaketin sisältö (hirret + aukkotuotteet + katto + terassi + valitut varusteet) on luonnos – omistaja vahvistaa (OQ-I-010).
- Toimitus (kuljetus) on aina tarjouksella (ei etäisyys-/osoitepohjaista hintaa). Runkovalmis ja avaimet käteen ovat tarjouksella: hinnastossa ei ole työ-, perustus-, lattia- eikä eristysmääriä, joista ne voisi johtaa.
- Katteen hinta lisätään kattorakenteen esimerkkihinnan päälle (kuten tarjouslaskennassa); mahdollinen päällekkäisyys tarkistetaan hinnaston vahvistuksessa.
- Kattorakenne (schema 1.4): asiakas valitsee vain järjestelmän; poikkileikkaukset ja k-jako ovat kirjaston luonnosoletuksia, kunnes rakennuspaikka on valittu (ks. "Rakennuspaikka ja alustava mitoitus"). Ristikot mitoittaa ristikkovalmistaja, muut osat rakennesuunnittelija; ilman rakennuspaikkaa lumikuorma on tuntematon (`SNOW_LOAD_UNKNOWN`). Oletusjärjestelmät pohjamalleittain ovat luonnoksia (rantasauna ja aitta orret, autotalli ristikot, muut parret). Asiakas lähettää vain `config`-kentät; poikkileikkaukset, k-jaon ja kuormat asettaa palvelin (`CONFIGURATOR_ARG_ALLOWLIST`, puolustava tarkistus). Upotetussa suunnittelijassa vastaava raja palauttaa muille argumenteille 403 `ARG_NOT_ALLOWED`. Rakennehinnat ovat esimerkkejä (OQ-ST-004).
- Ikkuna-/ovivalinta tarjoaa vain mittasarjatuotteet (`size_range`); kiinteämittaiset tuotteet (esim. Lammin MSEA) vaativat aukkokohtaisen valinnan (jatkotyö).
- Kiukaan, piipun ja lauteen tuotevalinta tehdään pohjamallin säännöllä (kirjaston järjestys); asiakas valitsee kiuastyypin (`heater_type`) sekä lauteiden muodon ja tasot (`sauna`). Lauteen seinää, siiven puolta tai jakkaraa ei voi valita konfiguraattorissa (suunnittelijassa seinä ja siipi kyllä). Konfiguraattorin työkaluraja: `set_sauna_bench` {`room_id`, `shape`, `tiers`}, `remove_opening` {`opening_id`} (palvelin sallii vain ikkunat, ovi → `FORBIDDEN`), `place_window` {`id`, `wall_id`, `bench_window`, `width_mm`, `height_mm`}; ei `confirm_*`- eikä `allow_exterior`-argumentteja.
- Pienin kokoluokka paksulla profiililla voi olla kelvoton (sisätilat eivät mahdu) → 422 `CONFIG_INVALID`; UI näyttää virheen.
- Ei CAPTCHAa (OQ-I-008); IP-rajat ovat prosessikohtaisia; NAT-verkon takana rajoja voi nostaa ympäristömuuttujilla.
- Tekstit (vaihtoehtojen otsikot) ovat suomeksi; sv/de/en-versiot UI:n käännöksinä.

## 11. Käyttöliittymä (frontend, apps/web)
- Reitit: `/rakenna` (oletusvalmistaja `GET /api/public/configurator`) ja `/rakenna/[slug]`; jaettu linkki `?c=<koodi>` (myös `?k=`), koodi poistetaan osoitteesta latauksen jälkeen. `/rakenna/[slug]` käyttää samaa frame-ancestors-allowlistia kuin `/embed/[slug]` (`src/proxy.ts`, vaatii upotuksen käyttöönoton); `/rakenna` on aina `frame-ancestors 'none'`. Selaimen origin (web) on oltava valmistajan `allowed_origins`-listalla tai `CORS_ORIGINS`issa; asetuskortti lisää sen automaattisesti.
- Koodi: `src/components/configurator/` (ConfiguratorApp, useConfigurator, Steps, Viewer, PriceBar, Summary), `src/lib/configurator.ts` (tyypit, API, muotoilu), 3D-lisät `View3D` (`view`, `human`, `dims`, `lowPower`).
- Vaiheet `options.steps`-järjestyksessä (tyhjät `layout`/`extras` piilotetaan mallin parametrien mukaan) + UI:n oma yhteenveto-vaihe (01 Luonnoksesi, 02 rakennuspaikka ja toimituskuukausi, 03 yhteystiedot, 04 suostumus ja lähetys). Deltat haetaan kun vaihe avataan ja kun `config_hash` muuttuu. Mitat: PATCH 250 ms viiveellä, pyynnöt jonossa yksi kerrallaan; `EMBED_SESSION_EXPIRED` → uusi sessio nykyisellä konfiguraatiolla.
- Hinnat: sentit API:sta; esitys kokonaisina euroina säännöllä DISPLAY_ROUND_EUR (puolikas poispäin nollasta), erittely senttitarkasti; null → "Tarjouksella", ei koskaan 0 €; `show_prices=false` → hinnat, deltat ja lähtöhinnat piilossa.
- Saunavaihe (`SaunaStep`): laudemuotojen kuvakortit (`bench-shape-<muoto>`, SVG-pohjakuva), tasot (`bench-tiers-auto|1|2|3`), kiuastyyppi; deltat `sauna`-vaiheesta. Ikkunat ja ovet -vaiheen `WindowEditor`: nykyiset ikkunat (`window-row-<id>`, poisto `window-remove-<id>`, delta), lisäyslomake (seinä `window-add-wall` ilmansuuntineen, tuote `window-add-product`, laudeikkuna `window-add-bench` löylyhuoneen seinällä, `window-add`). Mallikortissa kokoluokat (`cfg-sizes-<id>`), kokovalinnat kortteina mittoineen.
- Tekstit: `cfg.*`-avaimet (fi, en täydet; sv, de luonnos). Tuotteiden nimet (ikkunat, katteet, kuullotteet) näytetään API:n otsikoilla; mallien, profiilien ja parametrien nimille on omat käännökset.
- Tunnettu aukko (backend): `GET /api/branding?slug=lappilog` palauttaa 404, koska `lappilog` on varattu slug; oletusvalmistajan brändiä ei voi hakea julkisesti, joten otsikossa näkyy `app.title`.

## Rakennuspaikka ja alustava mitoitus (D-024, 2026-12-29)

- Vaihe `site` heti pohjamallin jälkeen. `config.site = {snow_load, terrain}`; oletus `null` = ei mitoitusta, ja malli, hinta ja `spec_hash` ovat ennallaan.
- `snow_load`: maan lumikuorma merkkijonona Suomen arvojoukosta (`options.site.snow_loads`) tai `"unknown"` = suurin arvo (3,5). `terrain`: `0 | I | II | III | unknown`; puuttuva tai `unknown` = `0` (tuulisin). Muut arvot → 422.
- Vain suomalaiselle valmistajalle: muilla `options.site = null`, vaihetta ei ole ja PATCH → 422, koska tuuliarvot puuttuvat.
- Palvelin (`_apply_site`, viimeisenä `build_canon_spec`issä) asettaa kuormat ja ottaa moottorin ehdottamat koot käyttöön (`logengine.sizing.sizing_calls`), kunnes ehdotus ei muutu (enintään 4 kierrosta). Hinta seuraa uusia kokoja.
- `state.structural`: `null` tai `{status, snow_unknown, terrain_assumed, loads, members[], trusses[], openings[], alternatives[]}`. `status`: `ok` | `partial` (jotain jäi laskematta, `ok: null` tai `calculated: false`) | `exceeds` (jokin osa tai aukko ei riitä).
- `alternatives[]`: `{kind: roof_structure|param, id, value?, patch}`. Jokainen on laskettu samalla moottorilla ja saa tilan `ok`. `patch` lähetetään sellaisenaan `PATCH …/session`-kutsuun.
- Riittämätön tai laskematon osa ja leveän aukon ylityspalkki ovat `quote_only_items`-rivejä (`prelim:<kohde>`), eli hinta ei ole niiltä osin valmis.
- Liidin `configuration.structural` sisältää saman koosteen. Jos sitä ei voi laskea, tarjouspyyntö tallentuu ilman sitä.
- UI: `StructuralCard` (koko kortti vaiheessa `site`, muissa vaiheissa vain ylitys ja vaihtoehdot). E2E: `apps/web/e2e/structural.spec.ts`.

# Komponenttikirjastot (ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, lauteet)

Versio 0.1 · tarkistettu 2026-12-13 · ylläpitäjä: vaara-material-specialist

Kirjastot ovat hakemistossa `manufacturers/components/`. Ne ovat versioituja JSON-tiedostoja, joihin on kerätty valmistajien ja jälleenmyyjien **julkista** tuotedataa. Periaate on sama kuin Vaara-kirjastossa (CLAUDE.md §2, §13): arvoja ei keksitä. Jos arvoa ei löytynyt, kentän arvo on `null`. Jokaisella rivillä on lähde-URL ja status.

| Tiedosto | Sisältö | Rivejä |
|---|---|---|
| `windows.json` | Pihla Varma/Termo (avattava, kiinteä), Pihla MSEA-vakiokoot, Lammin MSEA-131/MEKA, saunaikkunat (Pihla, Kaski MEKA) | 21 |
| `doors.json` | Pihla Varma/Termo-ulko-ovet, Termo Patio, Kaski PO4/PO5 ja UO1, Harvian saunan lasiovet, Swedoorin väliovien karmit | 14 |
| `trims.json` | Sisävuorit ja peitelistat (Cello), smyygilaudat, ulkovuorilaudoiksi sopivat sileät ulkoverhouslaudat (PROF), yleinen hirsitalon vuorilauta (missing) | 20 |
| `chimneys.json` | Schiedel Saunapiippu, Permeter, Rondo Plus, Isokern; Jeremias Premium; Harvia WHP1500 | 15 |
| `sauna_heaters.json` | Harvia (Legend, M3, Pro, Cilindro, Vega, Virta), Narvi, IKI, HUUM, Helo | 26 |
| `sauna_benches.json` | Yleiset parametriset laudetyypit (guideline) sekä Thermoryn, Harvian ja Cellon laude-elementit | 20 |

## Tiedostomuoto (sopimus)

```json
{"catalog": "...", "catalog_version": "0.1", "checked": "2026-12-13", "_note": "...", "items": [ ... ]}
```

Jokaisella itemillä on aina kentät `id` (uniikki), `manufacturer`, `model`, `category`, `source` (URL tai null), `status`, `price_eur` (luku tai null), `price_status` ja `checked`.

Kategoriakohtaiset kentät:

- **windows**: `type` (side_hung|top_hung|tilt_turn|fixed|sliding|other), `width_mm`, `height_mm` tai `size_range` {min_w,max_w,min_h,max_h}, `frame_depth_mm`, `u_value`, `glazing`, `suitable_for`. Lisäkentät: `size_basis` (`module_nominal` | `frame_outer`), `module_dm`, `frame_depth_options_mm`, `u_value_range`, `made_to_measure`.
- **doors**: `type` (exterior|interior|sauna_glass|terrace|other), `width_mm`/`height_mm` tai `size_range`, `frame_depth_mm`, `u_value`, `glazing`. Lisäkentät: `size_basis`, `leaf_thickness_mm`, `weight_kg`.
- **trims**: `use` (exterior|interior|both), `width_mm`, `thickness_mm`, `profile` (flat|profiled|other), `wood`. Lisäkentät: `length_mm`, `price_unit` (kpl|jm), `purpose`, `material`.
- **chimneys**: `type` (element|steel|masonry|other), `flue_diameter_mm`, `outer_w_mm`/`outer_d_mm` tai pyöreälle `outer_diameter_mm`, `temp_class`, `clearance_combustible_mm`, `weight_kg_per_m`. Lisäkentät: `clearance_uninsulated_connector_mm`, `penetration`, `height_rules`.
- **sauna_heaters**: `type` (wood|electric|other), `power_kw`, `room_min_m3`, `room_max_m3`, `width_mm`, `depth_mm`, `height_mm`, `stones_kg`, `clearance_side_mm`, `clearance_front_mm`, `clearance_back_mm`, `clearance_ceiling_mm`, `flue_connection` (top|back|null), `flue_diameter_mm`. Lisäkentät: `clearance_floor_mm`, `min_room_height_mm`, `clearances_raw_mm`.
- **sauna_benches**: `type` (straight|l_shape|u_shape|corner|stepped|other), `tiers`, `top_bench_height_mm` tai `top_bench_to_ceiling_mm`, `depth_mm`, `step_mm`, `wood`, `parametric`. Lisäkentät: `*_range_mm`, `length_mm`, `element_height_mm`.

## Status-arvot

| status | Merkitys |
|---|---|
| `verified_from_source` | Arvo esiintyy mainitussa julkisessa lähteessä (luettu automaattisella verkkolukijalla). Ihmisen pitää tarkistaa se ennen tuotanto- tai tarjouskäyttöä. |
| `unverified` | Arvo on päätelty tuotenimestä tai URL:stä, eikä tuotesivua ole luettu. |
| `guideline` | Yleinen mitoitussuositus (ei tuote). |
| `missing` | Paikkamerkki. Lähdettä ei löytynyt, joten mitat tulevat käyttäjältä. |

`price_status` kertoo hinnan alkuperän (esim. `public_retail_price_k-rauta_2026`). Hinnat ovat kuluttajahintoja, jotka sisältävät ALV:n. Ne ovat vain esimerkkejä, eikä niitä saa käyttää sitovassa tarjouksessa.

## Käyttö moottorissa (ohjeet engine-agentille)

1. **Moduulimitta ja karmin ulkomitta.** Kun `size_basis = module_nominal` (esim. 12x12 = 1200 × 1200), karmin ulkomitta on julkisten esimerkkien perusteella yleensä moduuli − 10 mm (Kaskipuu: 9M = 890 mm, 21M = 2090 mm; Lammin 12M = 1190 mm; Harvia 8x21 = 790 × 2090). Pihlan ja Swedoorin osalta tätä ei ole vahvistettu. Tee siitä konfiguroitava sääntö, älä kovakoodattu.
2. **Aukon mitoitus.** Valmistajan ohjeiden mukaan karmin ja seinän väliin jätetään tilkerako 10–30 mm (Pihlan asennusohje). Hirsitalon painumavara ja liukukiinnitys lisätään moottorin omilla säännöillä (LOG_RULES.md). Kirjastoissa niitä ei ole.
3. **Suojaetäisyydet.** Hirsiseinä on palava rakenne. Kiukaan ja savupiipun `clearance_*`-arvot ovat pienimmät sallitut etäisyydet palavaan materiaaliin. Jos arvo on `null`, validoinnin on estettävä tuotantoon vapautus (CLAUDE.md §14), mutta luonnostelu on sallittua.
4. **Kiukaan valinta.** Kiuas sopii, kun `room_min_m3 ≤ V ≤ room_max_m3`. Lasi- ja hirsipintojen tilavuuslisä (esim. lasipinta-ala × 1,2 m³) on yleinen nyrkkisääntö (K-Rauta), eikä sitä ole tarkistettu valmistajakohtaisesti. Tee siitä konfiguroitava.
5. **Lauteet.** Ylälauteen korkeus lasketaan näin: huonekorkeus − `top_bench_to_ceiling_mm` (oletus 1100, alue 1000–1200). Tasojen väli on 400–450 mm, askelma 300–350 mm ja syvyys 500–600 mm. Istumapaikka vie 600 mm henkilöä kohti.

## Päivitys

Kun lisäät rivejä tai muutat niitä, nosta `catalog_version`-arvoa, päivitä `checked`-päivä ja kirjaa löydökset tiedostoon `docs/COMPONENTS_FINDINGS.md`. Tiedostot on tuotettu kertaluonteisella skriptillä. Jatkossa niitä muokataan suoraan JSONina, ja jokaiselle uudelle riville kirjataan lähde-URL.

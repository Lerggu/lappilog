# Pintakäsittelyt ja kattomateriaalit (kuullotteet, pelti-, huopa- ja tiilikatteet)

Versio 0.1 · tarkistettu 2026-12-13 · ylläpitäjä: vaara-material-specialist

Kirjastot ovat hakemistossa `manufacturers/components/` ja noudattavat samaa sopimusta kuin `docs/COMPONENTS.md`: arvoja ei keksitä, puuttuva arvo on `null`, ja jokaisella rivillä on lähde-URL, `status` ja `checked`.

| Tiedosto | Sisältö | Rivejä |
|---|---|---|
| `finishes.json` | Tikkurila Valtti -kuullotekortti (39 sävyä, malli Valtti Color), Arctic-kortti (11 sävyä, Supi Arctic Saunasuoja), Supi Saunasuoja (sävyttämätön perusrivi) | 51 |
| `roofing.json` | Ruukki (Classic, Classic Silence, Classic LowCarbon, Trendic, Tiilikainen, Pohjalainen, T20, S18, Monterrey, Hyygge), Weckman Teräsaateli, Vesivek Teräs-Tapio ja Suora-Seppo, Katepal (Classic KL, Rocky, Jazzy, 3T, Katrilli, Ambient, Forte, TopTite 6°), Icopal PlanoPro, Kerabit (K+, S+, 10+), BMI Ormax Protector+, Benders (Palema, Exklusiv, Carisma, Hansa, Tvilling, Piano), sekä paikkamerkit Piskolle ja Kattoässä/Arecolle | 34 |

## Tiedostomuoto

Kehys on `{"catalog", "catalog_version", "checked", "_note", "items": [...]}`.

### finishes.json

Kentät ovat `id`, `manufacturer`, `model`, `category` (`wall_stain` | `interior_stain`), `color_code`, `color_name`, `hex`, `hex_status`, `use` (`exterior` | `interior`), `coverage_m2_per_l`, `pack_sizes_l`, `source`, `status`, `price_eur`, `price_status`, `price_unit` (`l`) ja `checked`.

Lisäkentät:

- `rgb`: [r, g, b] Tikkurilan sivulta.
- `hex_source`: yksittäisen värisivun URL.
- `color_card`: värikartan nimi.
- `gloss`: kiiltoaste.
- `appearance_note`: kuultavuushuomautus.
- `compatible_products`: muut tuotteet, joihin samaa korttia voi sävyttää. Jokaisella on oma status.
- `price_detail`: pakkauskohtaiset hinnat ja lähteet.
- `suitable_for`: käyttökohde.

**Huomio sopimuksesta:** `coverage_m2_per_l` on objekti eikä yksittäinen luku. Sen kentät ovat `{min, max}` ja Valtti Colorilla lisäksi `sawn: [4, 8]` ja `planed_or_log: [8, 12]`. Laske hirsiseinille arvolla `planed_or_log` ja käytä konservatiivisesti alarajaa (8 m²/l).

Valtti-sävyt on mallinnettu vain yhdelle tuotteelle (Valtti Color, himmeä), jotta rivejä ei tulisi 4 × 39. Valtti Color Extra (kiiltävä) ja Valtti Plus Color ovat `compatible_products`-listassa vahvistettuina. Valtti Akvacolor on listassa statuksella `unverified`, koska jälleenmyyjä puhuu vain "kuultavista puunsuojasävyistä".

### roofing.json

Kentät ovat `id`, `manufacturer`, `model`, `category` (`roofing`), `type` (`felt` | `metal` | `tile` | `shingle` | `other`), `min_pitch_deg`, `max_pitch_deg`, `weight_kg_m2`, `cover_width_mm`, `colors` [{`code`, `name`, `hex`, `hex_status`, `color_family`}], `source`, `status`, `price_eur`, `price_unit` (`m2`), `price_status` ja `checked`.

Lisäkentät:

- `subtype`: standing_seam, tile_profile, corrugated, modular_tile, straight_profile, roll_seam, concrete tai clay.
- `min_pitch_ratio`: lähteen suhde, esim. "1:4".
- `min_pitch_deg_note`: kertoo, jos aste on laskettu suhteesta kaavalla atan(1/n). BUG-028: suhteesta lasketut asteet pyöristetään ylöspäin 2 desimaaliin; jos lähteen ilmoittama aste on pienempi kuin suhteen kulma, käytetään suurempaa (selitys `min_pitch_deg_note`issa), jotta kaltevuusvaroitus ei jää laukeamatta.
- `total_width_mm`, `profile_height_mm`, `thickness_mm`, `weight_options`, `coating` ja `warranty`.
- Tiilet: `tiles_per_m2`, `tile_size_mm` ja `batten_spacing_mm`.
- Huovat: `pack_m2`, `pack_kg` ja `weight_status`. Huopien neliöpaino on laskettu pakkauspainosta (`derived_from_pack`).
- `colors_status`/`colors_note`, jos värilista on epävarma.
- `market_note`, `alt_source` ja `price_note`.

Tiilissä `cover_width_mm` on valmistajan rakennusleveys (sv. *byggbredd*), Ormaxilla 298 mm.

## Värien (hex) alkuperä

| Ryhmä | hex_status | Miten saatu |
|---|---|---|
| Tikkurila Valtti ja Arctic (50 sävyä) | `from_source` | RGB/HEX on luettu suoraan Tikkurilan värisivuilta (`tikkurila.com/pro/colors/<nimi>-<koodi>` ja `/for-everyone/colors/...`). RGB ja hex tarkistettiin ristiin. |
| Ruukki/Weckman/Vesivek RR-värit | `approximate` | RR-koodi on muunnettu lähimmäksi RAL-sävyksi hextoral.com-taulukolla (sivu ilmoittaa "approximately matching" ja "No Warranty"), ja RAL on muunnettu sRGB:ksi Wikipedian taulukosta *List of RAL colours*. Ruukki itse ei julkaise hex-arvoja, ja sen esitteen mukaan värikartat ovat suuntaa-antavia. |
| RR2H3, RR887, RR946 | `missing` | RAL-vastaavuutta ei löytynyt. |
| Huopa-, bitumilaatta- ja tiilikatteet | `missing` | Valmistajat ilmoittavat vain värinimen. Käytä kenttää `color_family` (black/grey/red/brown/green/white/copper/silver), joka on johdettu nimestä. Näyttöväri valitaan sovelluksen omasta neutraalista paletista. |

**Kuultavuus:** kuullotteen todellinen sävy riippuu puulajista, pinnan karheudesta (sahattu, höylätty tai hirsi), puun omasta väristä, kerrosmäärästä ja vanhenemisesta. Tikkurilan hex on näyttöväri, ei hirren pinnalta mitattu sävy. 3D-näkymässä kuullote kannattaa renderöidä puutekstuurin päälle osittain läpinäkyvänä kerroksena, ei peittävänä värinä. Lisäksi käyttöliittymään tarvitaan huomautus: "näytön väri on suuntaa-antava, katso sävymallit myymälästä". Tikkurilan mukaan Supi Arctic -sävyt näyttävät korttia vaaleammilta.

## Lisenssi- ja käyttöhuomiot

- **Tikkurilan väriarvot:** sävynimet, koodit ja RGB-arvot ovat Tikkurilan julkista markkinointiaineistoa. Niiden käyttö sävyjen tunnistamiseen ja havainnollistamiseen suunnittelusovelluksessa on tavanomaista, mutta tavaramerkkien (Tikkurila, Valtti, Supi) ja koko värikartan käytöstä kaupallisessa SaaS-tuotteessa kannattaa sopia Tikkurilan kanssa. Tämä koskee erityisesti white label -käyttöä (CLAUDE.md §15). Älä esitä sovellusta Tikkurilan hyväksymäksi.
- **RR→RAL→hex:** kyseessä on kolmannen osapuolen likimääräinen vastaavuus. RAL-sävyjen virallinen digitaalinen data on RAL gGmbH:n lisensoimaa, ja Wikipedian sRGB-arvot ovat yhteisön likiarvoja. Käytä niitä vain havainnekuvissa, ei tilauksissa. Tilauksessa käytetään aina valmistajan omaa koodia (esim. RR33).
- **Hinnat:** kuluttajahinnat sisältävät ALV:n, ja ne on poimittu Prismasta, Netraudasta ja K-Raudasta joulukuussa 2026. Ne ovat vain esimerkkejä. Kuullotteiden hinta on sävyttämättömän tuotteen hinta, ja sävytys maksaa erikseen. Katteiden €/m²-hinta on laskettu pakkaus- tai kappalehinnasta (`derived_*`). Hinta on jätetty nulliksi, jos sivu ei kertonut yksikköä (Ruukki Classic 14,80 €, Tiilikainen 23,55 €, Weckman 26,10 €/kpl; ks. `price_note`).

## Puutteet ja avoimet kysymykset

1. **Pisko ja Kattoässä/Areco:** julkista teknistä dataa ei löytynyt. Niille on lisätty paikkamerkit statuksella `missing`.
2. **Kattoväreistä ei ole virallisia hex-arvoja.** Pyydä Ruukilta ja BMI:ltä digitaaliset värimallit (esim. sRGB/CIELab) tai lisenssi niiden käyttöön.
3. **Ruukki Classic:** FI-esitteessä on 0,6 mm, 6,2 kg/m² ja minimikaltevuus 1:9. Kansainvälisessä tuotesivussa on 0,5 mm, 5,2 kg/m², 6° ja eri värivalikoima. Kirjastossa käytetään FI-esitettä, ja ero on kirjattu `alt_source`-kenttään.
4. **Ruukki Hyygge:** lähteen paino 2,35 kg/m² (0,6 mm) vaikuttaa teräkselle liian pieneltä. Tarkistettava.
5. **Monterrey ja Hyygge** ovat kansainvälisiä tuotesivuja. Niiden saatavuutta Suomessa ei ole vahvistettu.
6. **Benders:** tiedot ovat Ruotsin esitteestä 2026. Suomalaiset sävynimet ja saatavuus pitää vahvistaa. Palema-tiilen värilista on lyhennetty, ja täysi lista on esitteessä.
7. **Huopakatteet:** neliöpainot on laskettu pakkauksista, ja takuu puuttuu useimmilta. Kerabit K+ -värit on päätelty jälleenmyyjien URL-osoitteista, ja Kerabit S+ -värit puuttuvat kokonaan. Katepal Foxy puuttuu esitteestä 2022.
8. **Supi Saunasuoja:** Interior wood stains- ja Timeless Translucent -korttien sävyjä ei ole kerätty.
9. **Muut puuttuvat tiedot:** Valtti Color Extra-, Plus Color- ja Akvacolor-tuotteille ei ole erillisiä hintarivejä. Arctic-kortin ulkokäyttöön tarkoitettu Valtti Arctic on mainittu vain `compatible_products`-kentässä.
10. **Validointi:** kattokaltevuuden validoinnissa käytetään `min_pitch_deg`-arvoa. Jos arvo on `null`, luonnostelu sallitaan, mutta tuotantoon vapautus estetään (CLAUDE.md §14). Valmistajien kaltevuusrajat ovat suuntaa-antavia, ja paikalliset määräykset ja asennusohjeet ovat aina ensisijaisia.

## Päivitys

Kun lisäät rivejä tai muutat niitä, nosta `catalog_version`-arvoa, päivitä `checked`-päivä ja lisää jokaiselle uudelle riville lähde-URL.

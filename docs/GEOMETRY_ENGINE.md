# Geometriamoottori (T-002, vaihe 2)

Omistaja: geometry-engineer. Hirsisäännöt ja niiden statukset: [LOG_RULES.md](LOG_RULES.md).
Tietomalli (rajapintasopimus): `engine/logengine/model.py`.

## Sisääntulot ja julkinen rajapinta

```python
from logengine.generate import generate_model, spec_hash, SpecValidationError
from logengine.validate import validate_spec

model = generate_model(spec, library)               # BuildingSpec + Library → GeneratedModel
model = generate_model(spec, library, strict=True)  # error-issue → SpecValidationError
issues = validate_spec(spec, library)               # list[Issue], sama esikäsittely kuin generoinnissa
h = spec_hash(spec, library)                        # sha256 heksana
```

- `spec_hash` = sha256( kanoninen spec-JSON + `"|"` + `library.version` ). Kanoninen JSON =
  `json.dumps(spec.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
  Moottorin versio ei sisälly hashiin; se on erikseen kentässä `engine_version`.
- Parametrit (`LogRuleParams`, `engine/logengine/logs/params.py`) ovat valinnainen avainsana-argumentti
  `params=`; oletukset ovat simulaatioarvoja (LOG_RULES.md).
- `cutting=CuttingParams(...)` (valinnainen): katkaisuparametrit, joiden mukaan pitkät hirret jatketaan
  (suurin kappale = aihio − 2 × päätyvara − terä, LOG_RULES R-09). Oletus `CuttingParams()`. Ei vaikuta
  `spec_hash`iin. Generoi malli samoilla parametreilla kuin katkaisuoptimointi (BUG-002).

Kirjaston lataus (`library.py`): profiilien ja aihioiden kentät, joita `LogProfile`/`RawMaterialProfile` ei tunne
(esim. kirjastoon 0.3 lisätty `cross_section`), ohitetaan moottorissa; ne säilyvät JSONissa. Näin kirjaston laajennus
ei kaada generointia; kun moottori alkaa käyttää kenttää, se lisätään malliin.

## Virheet

Valittu käytäntö: **generointi palauttaa aina mallin**, josta virheelliset kohteet on jätetty pois.

| Taso | Vaikutus |
|---|---|
| `error` | Kohde (seinä, aukko, kerros) ohitetaan, muu malli generoidaan. `production_blocked = True`. `strict=True` → `SpecValidationError` (sisältää `issues`). |
| `blocks_production` | Luonnostelu sallittu, tuotanto estetty (`production_blocked = True`). |
| `warning` / `info` | Ei vaikuta generointiin. |

Issue-koodit: `UNKNOWN_PROFILE`, `EFFECTIVE_HEIGHT_MISSING`, `WALL_ZERO_LENGTH`, `WALL_NOT_AXIS_ALIGNED`,
`WALL_CROSSING_UNSUPPORTED` (vaihe 2: vain ulkoseinän risteys; kahden väliseinän risteys on X-liitos), `DUPLICATE_ID`, `FLOOR_LEVEL_UNSUPPORTED`, `MANUFACTURER_MISMATCH`,
`OPENING_UNKNOWN_WALL`, `OPENING_OUTSIDE_WALL`, `OPENING_AT_JOINT`, `OPENING_ABOVE_WALL_TOP`, `OPENING_OVERLAP`,
`WALL_OVERLAP`, `SPLICE_NOT_POSSIBLE` (error); `EFFECTIVE_HEIGHT_SIMULATED`, `PROFILE_DATA_UNVERIFIED`,
`LOG_RULES_SIMULATED`, `EMPTY_MODEL`, `CORNER_JOINT_UNVERIFIED` (blocks_production; lohenpyrstö- ja citynurkka);
`OPENING_NEAR_JOINT`, `OPENING_NO_LOG_ABOVE`, `OPENING_ON_INVALID_WALL`, `T_JOINT_COURSE_MISMATCH`,
`CORNER_COURSE_MISMATCH`, `MULTIPLE_WALLS_AT_NODE`, `SHORT_LOG_SEGMENT`, `SPLICE_NEAR_JOINT`, `DENSITY_MISSING`,
`RAW_MATERIAL_UNKNOWN`, `NO_WALLS` (warning); `WALL_HEIGHT_ROUNDED`, `FREE_WALL_END`,
`CORNER_RULES_PRELIMINARY`, `CORNER_COURSE_LEVEL_SIMPLIFIED` (info).

Vaihe 2 (schema 1.1): `X_JOINT_COURSE_MISMATCH`, `ROOF_FOOTPRINT_NOT_RECTANGLE`, `ROOF_WINGS_MISMATCH`,
`ROOF_WING_NOT_ADJACENT`, `ROOF_WING_RIDGE_HIGHER`, `ROOF_EAVES_CLASH`, `ROOF_SHAPE_UNSUPPORTED`,
`ROOF_GABLE_WALL_MISSING`, `ROOF_BASE_HEIGHT_VARIES`, `ROOF_OVERHANG_INVALID` (warning); `X_JOINT_PRELIMINARY`,
`INNER_CORNER_NO_OVERHANG`, `SHED_WALLS_SIMPLIFIED`, `ROOF_GEOMETRY_SIMULATED` (info). `ROOF_TYPE_NOT_IN_MVP` poistui
(pulpettikaton päädyt generoidaan).

Vaiheen 2 QA-korjaukset (docs/QA_PHASE2.md): `ROOF_NOT_GENERATED` (warning; ulkoseiniä on, mutta kattoa ei muodostettu
→ katon pinta-ala ja kustannusrivi puuttuvat, BUG-017) ja `EXTERIOR_PERIMETER_OPEN` (warning; ulkoseinät eivät
muodosta yhtä suljettua akselinsuuntaista kehää). Työkalun omat huomautukset palautetaan `ToolOutcome.issues`-listassa
(uusi kenttä, oletus tyhjä): `FOOTPRINT_CLEARED` (info, ks. alla).

## Koordinaatisto (DECISIONS D-003)

- x itään, y pohjoiseen, z ylös, millimetrit, kulmat asteina.
- z = 0 on alimman hirsikerran alapinta.
- Seinä annetaan keskilinjana `start → end`. Seinän **paikallinen akseli s** kulkee keskilinjaa pitkin:
  s = 0 alkupisteessä, s = L loppupisteessä. `Log.start_mm` on hirren alkupää s-akselilla (voi olla < 0
  nurkkaulkonemassa). `Log.origin` on hirren alkupään alapinnan keskipiste (keskilinjalla).
  `Log.direction` = seinän yksikkösuunta. `MachiningOperation.position_mm` mitataan hirren alkupäästä.
- `Opening.offset_mm` mitataan keskilinjalla seinän alusta aukon reunaan, `sill_mm` z = 0:sta.

## Algoritmi

1. **Seinät** (`geometry/walls.py`): profiili kirjastosta, nousukorkeus `effective_course_height.value`,
   pituus, suunta. MVP: vain akselinsuuntaiset suorat seinät.
2. **Topologia** (`geometry/topology.py`): nurkka = kahden kohtisuoran seinän päätepisteet yhtyvät
   (toleranssi 1 mm); T-liitos = seinän pää toisen seinän keskilinjan sisäpisteessä; muuten vapaa pää.
   Liitoksista syntyy `Joint` (`F0-JC-<A>-<B>`, `F0-JT-<isäntä>-<varsi>`) ja salvokset seinien akseleille.
   Vaihe 2: **X-liitos** = kahden väliseinän keskilinjat risteävät molempien sisäpisteessä → `F0-JX-<A>-<B>`
   (speksijärjestys), molemmat seinät jatkuvat ja saavat `cross_notch`-salvoksen (LOG_RULES R-05c). **Sisänurkka** =
   ulkoseinien nurkka, jonka seinärunkojen välinen kulma-alue on ulkoseinäketjun ulkopuolella ja vastakkainen
   kulma-alue sisäpuolella (säteenheitto ulkoseinien keskilinjoja vastaan) → `WallEnd.inner`, salvoksen
   `params.inner_corner = "yes"`, ei nurkkaulkonemaa (R-04g).
3. **Kertajako** (`geometry/courses.py`): kertamäärä tehollisesta nousukorkeudesta, puolikkaat ala- ja
   ylähirret harjan suuntaisiin seiniin (LOG_RULES R-01…R-03).
4. **Validointi** (`validate.py`, myös katto: `geometry/roof.py`, ks. "Katto"): päällekkäiset seinät, aukot, liitosalueet, profiilitiedot, issuet.
   - `WALL_OVERLAP` (BUG-005, `geometry/walls.py::drop_overlapping_walls`, ennen topologiaa): kaksi samansuuntaista
     seinää, joiden hirsirungot leikkaavat (keskilinjojen etäisyys < (t₁ + t₂)/2 − 1 mm ja akselivälit limittyvät
     > 1 mm). Myöhempi seinä (listajärjestys) on error ja jätetään pois kuten muut virheelliset seinät; sen aukot
     saavat `OPENING_ON_INVALID_WALL`. Päistään toisiinsa jatkuvat kollineaariset seinät eivät ole päällekkäisiä.
   - `EMPTY_MODEL` (BUG-011): ei yhtään kelvollista seinää → blocks_production (lisäksi `NO_WALLS` warning).
5. **Hirret** (`logs/builder.py`), seinä kerrallaan, kerta kerrallaan:
   kerran koko ulottuvuus [s0, s1] nurkkien/T-liitosten mukaan (nurkkatyypin säännöt `logs/corners.py`: vain
   ristinurkka ulkonee, muut päättyvät risteävän seinän ulkopintaan; docs/LOG_RULES.md "Nurkkatyypit") → aukkojen kohdat poistetaan → liian pitkät
   kappaleet jatketaan → salvokset ja muut työstöt → tilavuus, paino, QR.
   Päätykolmion / pulpettipäädyn kerrat lisätään katon laskemille alueille (`GableRegion`, `geometry/roof.py`):
   suorakaiteella MVP-sääntö (harjaa vastaan kohtisuorat ulkoseinät omien nurkkiensa ulkopinnoista), L/T/U:lla
   siipien päätysivuilta, pulpetilla yksipuoliset vinot + korkean seinän lisäkerrat (R-10, R-10b, R-10c). Useampi alue
   samalla seinällä jatkaa saman kerran osanumerointia (tunnisteet yksilöllisiä).
6. **Numerointi** (`generate.py`): asennusjärjestys = lajittelu avaimella
   (alapinnan z, kerroksen järjestys, seinän järjestys speksissä, start_mm, kerta, osa);
   `number = assembly_order` = 1…N.

## Tunnisteet

| Kohde | Muoto | Esimerkki |
|---|---|---|
| Hirsi | `<kerros>-<seinä>-C<kerta 2 num.>-S<osa 1..>` | `F0-W1-C03-S2` |
| Työstö | `<hirsi>-M<nro 2 num.>` (järjestys: paikka, laji) | `F0-W1-C03-S2-M01` |
| Nurkka | `<kerros>-JC-<seinä A>-<seinä B>` (speksijärjestys) | `F0-JC-W1-W2` |
| T-liitos | `<kerros>-JT-<isäntä>-<varsi>` | `F0-JT-W2-W5` |
| X-liitos (vaihe 2) | `<kerros>-JX-<seinä A>-<seinä B>` (speksijärjestys) | `F0-JX-W5-W6` |
| Katon lape | `RF-<siipi>-S<n>` (päärunko: S1 = pienemmän koordinaatin puoli; siipi: S1 = vasen) | `RF-A-S2` |
| Katon viiva | `RL-<siipi>-<R harja / V laakso / E räystäs / G päätyräystäs><n>` | `RL-B-V1` |
| Jatkos | `<kerros>-<seinä>-C<kerta>-SP<nro>` | `F0-W1-C00-SP1` |
| QR | `LL1|<spec_id>|<hirsi>|<pituus mm>|<profiili>` | `LL1|test-building-17|F0-W1-C09-S1|6500|vaara-stabil-202x260` |

Kerran numero kasvaa alhaalta ylös; puolikas alahirsi on kerta 0, puolikas ylähirsi viimeinen
seinäkerta, päätykolmion kerrat jatkavat numerointia. `WallResult.courses` = seinän hirsikertojen
lukumäärä ilman päätykolmiota (puolikkaat mukaan lukien), `top_z_mm` = seinän yläpinta (n · H).

## Determinismi

- Ei satunnaisuutta, ei aikaleimoja, ei riippuvuutta dict/set-järjestyksestä: kaikki läpikäynnit
  speksin listajärjestyksessä tai eksplisiittisesti lajiteltuina.
- Pyöristys: pituudet ja koordinaatit 0,1 mm (`r1`), tilavuudet 1e-6 m³, paino 0,1 kg. Kappaleiden rajat
  pyöristetään ennen pituuksien laskemista, joten kerran kappaleiden summa täsmää tarkasti. `-0.0 → 0.0`.
- Sama spec + kirjasto → bitilleen sama JSON (testi `test_deterministic_json` ja kultainen tilannekuva).

## Kultainen tilannekuva

`engine/tests/golden/test_building_model.json` = `GeneratedModel.model_dump(mode="json")` testirakennuksesta
(§17). Testi `tests/test_generate_golden.py` vertaa. Vaihe 2 päivitys (2026-12-12): hirret, liitokset, seinät ja
aiemmat issuet bitilleen ennallaan; lisätty kentät `roof`, `rooms`, `terraces` ja info `ROOF_GEOMETRY_SIMULATED`;
muuttuneet `schema_version` 1.0 → 1.1 ja `spec_hash` (speksin uudet oletuskentät `footprint`, `roof.wings`,
`roof.shed_high_side`) sekä `library_version` 0.2 → 0.3 (vaara-material-specialistin samanaikainen kirjastopäivitys).
Tarkoituksellisen muutoksen jälkeen:

```bash
cd engine && LOGENGINE_UPDATE_GOLDEN=1 .venv/bin/pytest -q tests/test_generate_golden.py
```

Kirjaston muutos (esim. `library_version`, nousukorkeus, tiheys) muuttaa tilannekuvaa; päivitä silloin.

## Testirakennuksen tulos (kirjasto 0.2, simuloidut nousukorkeudet)

| Seinä | Profiili | Kertoja | top_z | Hirsiä |
|---|---|---|---|---|
| W1 etelä (päätyseinä) | 202×260, H 250 | 10 + 7 päätykolmio | 2500 | 32 |
| W2 itä (räystäs) | 202×260 | 11 (½ + 9 + ½) | 2500 | 16 |
| W3 pohjoinen (päätyseinä) | 202×260 | 10 + 7 | 2500 | 23 |
| W4 länsi (räystäs) | 202×260 | 11 | 2500 | 16 |
| W5 väliseinä | 110×210, H 200 | 12 | 2400 | 12 |

Yhteensä 99 hirttä, nimellinen valmis tilavuus 17,675 m³ (josta päätykolmiot 2,171 m³), 6 liitosta
(4 ristinurkkaa, 2 T-liitosta), ei jatkoksia (pisin hirsi 8 500 mm < 12 160 mm).
`production_blocked = True` (simuloidut nousukorkeudet ja säännöt).

## Pohjamuodot (vaihe 2, `geometry/footprint.py`)

`create_building` (`shape`): `rectangle` (oletus, MVP-käytös muuttumaton: ei `footprint`ia, `roof.wings = []`),
`L`, `T`, `U`. Kanoninen kehys: päärunko [0, U] × [0, `main_depth_mm`], siivet ulkonevat +v-suuntaan
(`wing_direction` north/south/east/west kuvaa kehyksen rakennukseen; north/south: u = x, east/west: u = y).
`width_mm`/`depth_mm` ovat aina kokonaismitat x/y. L: siipi `wing_position` left (pienempi koordinaatti) / right.
T: siiven reuna `wing_offset_mm` päärungon alusta (oletus keskellä). U: kaksi siipeä, kumpikin `wing_width_mm`.

- Ulkopintojen monikulmio normalisoidaan vastapäivään lounaisimmasta kärjestä; seinä *i* = sivu *i* siirrettynä
  sisään t/2 (`centerline_loop`, kärjet = siirrettyjen suorien leikkaukset). Suorakaide tuottaa samat W1…W4 kuin MVP.
- `BuildingSpec.footprint` tallentaa muodon, monikulmion ja `wall_ids` (sivu → seinä); `roof.wings` = katon siivet
  (päärunko role = main, harja päärungon suuntaan; siivet role = wing, harja kohtisuoraan).
- Mitoitusrajat (suunnittelun järkevyysrajat, EIVÄT valmistajatietoa): päärungon syvyys ja siiven leveys ≥ 1 500 mm,
  siiven ulkonema ≥ 1 000 mm, T:n päärunko siiven ohi ja U:n siipien väli ≥ 1 000 mm, L:n päärunko jatkuu siiven ohi
  ≥ 1 000 mm. Harjakatolla siiven leveys ≤ päärungon syvyys (muuten siiven harja nousisi päärungon harjan yli →
  `VALIDATION_ERROR`; tasakatolla sallittu). Pulpettikatto ei ole sallittu L/T/U:lle.
- **Mittamuutos**: `update_building_dimensions` (leveys/syvyys) hylätään L/T/U:lle selkeällä virheellä (valittu
  ratkaisu: skaalaus vaatisi seinien, aukkojen ja väliseinien uudelleensovituksen siivittäin). Tavoiteseinäkorkeuden voi
  muuttaa. Mitat muutetaan luomalla rakennus uudelleen tai siirtämällä seiniä.
- `set_log_profile` L/T/U:lle: ulkopinnat pysyvät monikulmiolla (keskilinjat siirretään, väliseinien päät ja aukkojen
  maailmanpaikat säilyvät).

## Katto (vaihe 2, `geometry/roof.py` → `GeneratedModel.roof: RoofResult`)

Referenssi kuten R-10: kattolinja tasossa T = ulkoseinien yläpinta (ylin, jos vaihtelee → `ROOF_BASE_HEIGHT_VARIES`)
seinien ulkopinnoilla, nousu `pitch_deg`. Räystäs `overhang_mm` vaakasuunnassa ulkopinnasta (myös päätyräystäs),
räystään reuna z = T − o·tan p. Rakennepaksuutta, ruodelinjaa tai mitoitusta ei mallinneta (`status = simulated`,
info `ROOF_GEOMETRY_SIMULATED`).

| Kenttä | Sisältö |
|---|---|
| `planes[]` | `RoofPlane`: 3D-monikulmio (vastapäivään ylhäältä, räystäät mukaan), `slope_deg`, `plan_area_m2`, `area_m2` (= vaaka / cos p) |
| `lines[]` | `RoofLine`: `ridge`, `valley`, `eave`, `verge`; alku/loppu 3D, pituus |
| `area_m2`, `plan_area_m2` | summat (pyöristys 0,001 m² vasta summasta) |
| `rafters[]` | `RafterLayout` siivittäin: `rafter_pair` (harja), `rafter` (pulpetti), `joist` (tasakatto); jako 900 / 600 mm, kpl, pituus lappeen suunnassa räystäineen. **Luonnos, simulated** (`RoofParams`) |
| `base_z_mm`, `eave_z_mm`, `ridge_z_mm` | T, räystäs, ylin kohta |
| `gable_wall_ids` | seinät, joille muodostettiin päätykolmio- tai pulpettipäätyhirsiä |

Tuetut: `gable` suorakaide (2 lapetta) ja L/T/U (päärungon harja läpi; siipi ristipäätynä: siiven harja päättyy
päärungon lappeelle kohtaan v₁ − w/2, kattolaaksot siiven räystäskulmista siiven harjan päähän, päärungon lappeesta
leikataan laaksojen välinen kolmio); `shed` suorakaide (`shed_high_side` min/max); `flat` suorakaide ja L/T/U
(päärunko + siivet räystäineen, siipi päättyy päärungon räystään reunaan). `shed` + L/T/U → `ROOF_SHAPE_UNSUPPORTED`,
`roof = null`. Ulkoseinät eivät suorakaide eikä siipiä → `ROOF_FOOTPRINT_NOT_RECTANGLE`, `roof = null`, päätykolmiot
MVP-säännöllä. Siivet eivät vastaa ulkoseiniä (seinää siirretty) → `ROOF_WINGS_MISMATCH` (katto siipien mukaan).

Testirakennus (§17): harja 4 232,1 mm, räystäs 2 211,3 mm, lappeet 2 × 31,5 m² vaaka = 72,746 m² kaltevana, 11
kattotuoliparia k900 (luonnos).

## Huoneet ja terassit (vaihe 2, `geometry/areas.py`)

- `GeneratedModel.rooms[]` (`RoomResult`): `area_m2` (monikulmion pinta-ala sellaisenaan), `perimeter_mm`.
- `GeneratedModel.terraces[]` (`TerraceResult`): `area_m2`, `perimeter_mm`, `level_mm` (korko), `bbox`, alustava
  materiaalilista `materials[]` (terassilauta m² ja jm peittävällä leveydellä 120 mm, kannattimet k400 jm, tolpat
  ruudukossa 1 800 mm, reunalauta jm). Kaikki `status = simulated` (`TerraceParams`; yleisiä luonnosoletuksia, ei
  toimittajatietoa), kannattimet ja tolpat ympäröivästä suorakaiteesta.

### Sijaintitarkistukset työkaluissa (QA vaihe 2: BUG-017, BUG-018, BUG-022, OBS-8)

Rakennuksen ääriviivat lasketaan kerroksen ulkoseinistä (`geometry/polygons.py: exterior_loop`): ulkoseinien
keskilinjojen on muodostettava yksi suljettu akselinsuuntainen silmukka; ulkopinta = keskilinja siirrettynä t/2
ulos, sisäpinta = t/2 sisään (seinäkohtainen paksuus). Jos kehä on auki tai epäsäännöllinen (esim. ulkoseinä
T-liitoksessa toiseen ulkoseinään), ääriviivaa ei ole: sijaintitarkistukset ohitetaan ja validointi antaa
`EXTERIOR_PERIMETER_OPEN`-varoituksen. Muotoa (yksinkertaisuus, ala) tarkistetaan silti.

| Työkalu | Sääntö | Virhe |
|---|---|---|
| `create_room`, `update_room` (polygon) | yksinkertainen (ei itseleikkausta, ei päällekkäisiä kärkiä/paluuta), ala ≥ 0,5 m² (`LIMITS.min_room_area_mm2`), kokonaan sisäpinnan sisällä, toleranssi 50 mm (`ROOM_INSIDE_TOL_MM`); sivut pilkotaan ääriviivan leikkauskohdista, joten U-pihan kautta kulkeva sivu havaitaan | `VALIDATION_ERROR` |
| `add_terrace`, `update_terrace` (muoto) | yksinkertainen; ei limity rakennuksen ulkoääriviivan kanssa yli 10 mm (`TERRACE_OVERLAP_TOL_MM`; seinää vasten sallittu, U-pihalla sallittu) | `VALIDATION_ERROR` |
| `add_interior_wall`, `add_wall` (kind interior), `update_wall` (väliseinän paikka) | päät, keskipiste ja koko keskilinja ulkoääriviivan sisällä (toleranssi 1 mm); ulkotilaa rajaava seinä on ulkoseinä | `VALIDATION_ERROR` |
| `remove_wall` ulkoseinälle | vaatii `allow_exterior: true`; muuten "Ulkoseinää ei voi poistaa; muuta rakennuksen muotoa tai mittoja …". `footprint`-lukko → `LOCKED_FIELD` (ohitettavissa `confirm_locked`illa kuten muutkin lukot); lukittu seinä → `LOCKED_FIELD`. Jos seinä on `footprint.wall_ids`issa, `footprint = null` (muoto vapaa) ja `ToolOutcome.issues` = `FOOTPRINT_CLEARED` (info). Katon siivet säilyvät. | |

`footprint`-lukko (`locked_fields` sisältää `footprint`in tai sen alipolun) suojaa pohjamuodon myös suorakaiteella
(OBS-8): muutos hylätään (`LOCKED_FIELD`), jos rakennuksen ulkoääriviiva muuttuisi (`update_building_dimensions`
leveys/syvyys, `update_wall` ulkoseinälle, ulkoseinän poisto/lisäys). Profiilinvaihto, joka säilyttää ulkomitat, ja
`target_wall_height_mm` eivät ole pohjamuodon muutoksia; seinäkorkeus lukitaan omalla polullaan.

Rajoitus: jo olemassa olevia huoneita ja terasseja ei tarkisteta uudelleen, kun rakennuksen mittoja muutetaan
(esim. rakennus kasvaa terassin päälle); tarkistus tehdään vain kyseisen huoneen/terassin muutoksessa.

### Havainnot OBS-9 ja OBS-11

- OBS-9: seinän lukko koskee seinän omaa geometriaa ja profiilia, ei siitä johdettuja hirsiä. `set_roof_pitch`
  muuttaa lukitun päätyseinän päätykolmiohirsiä (katon lukko `roof.locked` estää kaltevuuden muutoksen). Tarkoitettu.
- OBS-11: päätykolmio- ja pulpettipäätyhirsien `volume_m3` lasketaan viistetystä poikkileikkauksesta
  (`_gable_profile`: puolisuunnikas/kolmio × paksuus), ei ympäröivästä suorakaiteesta; nimellistilavuus = Σ hirsien
  `volume_m3`. Testi `test_gable_log_volume_is_trimmed_obs11`.
- OBS-10 (simulaattori ohittaa lukituspyynnön) koskee services/api-simulaattoria, ei moottoria.

## Kustannukset (vaihe 2)

`calculate_costs(..., model=GeneratedModel)` lisää rivit `roof` (määrä = `model.roof.area_m2`, €/m²) ja `terrace`
(terassien pinta-ala yhteensä, €/m²), ellei `extras` anna samaa avainta (extras ohittaa). Hinnat
`pricing.items.roof` / `pricing.items.terrace`; puuttuessa koodin ESIMERKKI-oletus (`EXAMPLE_ITEM_DEFAULTS`: roof 95 €/m²,
terrace 120 €/m², `is_example_price = True`, kuvaukseen "ESIMERKKI-oletushinta"). Ilman `model`-argumenttia käytös on
ennallaan.

## Rajoitukset (vaihe 2)

- Vain akselinsuuntaiset suorat seinät, yksi kerros (taso 0); X-liitos vain kahden väliseinän välillä.
- L/T/U: siivet aina päärungon samalta pitkältä sivulta (U) / yksi siipi (L, T); ei kiertoa muihin kulmiin kuin 90°.
- Ristipäädyn kattolaaksojen kattotuolit, laaksopalkit ja harjojen liitos ovat yksinkertaistuksia; pulpetti vain
  suorakaiteelle; aumakattoa ei ole.
- Hirret ovat suorakaiteisia (nimellinen w × h); todelliset profiilit (pontti, ura) DXF/STEP:stä myöhemmin.
- Salvosten, jatkosten ja aukkojen työstöjen mitat ovat vain paikkoja ja pituuksia; syvyyksiä ei keksitä.
- Tilavuudesta ei vähennetä työstöjä (päätykolmion viisto huomioidaan).
- Ei karapuita, tappeja, tiivisteitä eikä sähkövarauksia omina osinaan (vain merkintä aukon katkaisussa).

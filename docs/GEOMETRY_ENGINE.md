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

- `spec_hash` = sha256( kanoninen spec-JSON + `"|"` + `library.version` [+ `"|components:"` + komponenttikirjaston
  `version#digest16`, vain jos speksi käyttää komponentteja, ks. "Komponentit"] ). Kanoninen JSON =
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

## Komponentit (schema 1.2: ikkunat, ovet, vuorilaudat, savupiiput, kiukaat, lauteet)

Moduulit: `logengine/components.py` (lataus, haku), `logengine/fittings.py` (geometria ja tarkistukset, kutsutaan
`validate.prepare`-funktion lopussa → samat issuet `validate_spec`issä ja `generate_model`issa), `costs/calc.py`
(`component_cost_lines`), `ops.py` (työkalut). Testikirjasto: `engine/tests/fixtures/components/` (TESTIDATA).

### Kirjasto

`load_library()` lukee myös `manufacturers/components/{windows,doors,trims,chimneys,sauna_heaters,sauna_benches}.json`
(`load_library(components_dir=...)` testeissä) → `Library.components: ComponentLibrary` (`version` = `windows=<catalog_version>;…`
luetuista tiedostoista, `digest` = tuotteiden sha256, `catalogs[]`, tuotelistat kategorioittain, `load_issues[]`).
Lataus on salliva: puuttuva tiedosto/hakemisto → tyhjä kategoria; rikkinäinen JSON → kategoria ohitetaan;
rivi ilman id:tä tai toistuva id (kaikkien kategorioiden yli) ohitetaan; epäkelpo numero → `null`; tuntemattomat kentät
ohitetaan. Ohitukset näkyvät `load_issues`issa ja (kun komponentteja käytetään) info-issuena `COMPONENT_LIBRARY_ISSUES`.
Mallit (`model.py`): `WindowProduct`, `DoorProduct`, `TrimProduct`, `ChimneyProduct`, `SaunaHeaterProduct`,
`SaunaBenchProduct` (kentät kuten tiedostosopimuksessa; kaikki valinnaisia; lisäksi `price_unit`). Moottori ei täydennä
puuttuvia arvoja.

### Speksi (schema 1.2, taaksepäin yhteensopiva)

| Kenttä | Sisältö |
|---|---|
| `Opening.product_ref` | `windows` (ikkuna) / `doors` (ovi) -tuotteen id |
| `Opening.trim_exterior_ref`, `trim_interior_ref` | `trims`-tuotteen id; väliseinällä sisävuorilauta molemmille puolille, ulkovuori ohitetaan (info) |
| `Floor.fixtures[]` | `Fixture {id, kind: chimney\|sauna_heater\|sauna_bench, product_ref?, room_id?, x_mm, y_mm, rotation_deg: 0\|90\|180\|270, params{}, locked}` |

Kalusteen (x_mm, y_mm) = pohjaprojektion keskipiste. Paikallinen kehys: leveys x, syvyys y, **etupuoli −y** (kiukaan
luukku, lauteen askelmat), takapuoli +y; kierto vastapäivään (0 → etupuoli etelään, 90 → itään, 180 → pohjoiseen,
270 → länteen). `params`: laude `length_mm, depth_mm, tiers, top_bench_height_mm, step_rise_mm, lower_depth_mm,
ceiling_height_mm`; kiuas `ceiling_height_mm`; savupiippu `height_mm`. Savupiippu ja kiuas vaativat tuotteen, laude voi
olla parametrinen (ilman tuotetta).

**Yhteensopivuus ja hash.** Speksi, joka ei käytä 1.2-ominaisuuksia (`uses_components` = ei kalusteita eikä aukkojen
tuote-/vuorilautaviitteitä), tuottaa bitilleen saman mallin ja `spec_hash`in kuin ennen: kanonisesta JSONista poistetaan
tyhjät 1.2-kentät ja `schema_version` 1.2 → 1.1, `GeneratedModel.schema_version = "1.1"` ja uudet tuloskentät jätetään
serialisoinnista pois, kun ne ovat tyhjiä (§17-golden ennallaan). Komponentteja käyttävällä speksillä `schema_version =
"1.2"`, `component_catalog = "<version>#<digest16>"` ja komponenttikirjaston sisältö kuuluu `spec_hash`iin (API:n
mallivälimuisti ei palauta vanhentunutta tulosta, kun tuotetietoja päivitetään). Huom. vanhan 1.1-speksin vapaamuotoinen
`product_ref` tulkitaan nyt kirjastoviitteeksi.

**Aukon koko vs. tuote (valittu käytäntö).** `Opening.width_mm/height_mm` = tuotteen nimellismitta (karmin ulkomitta);
yläpuolen liikevara lisätään hirsien aukotuksessa kuten ennenkin (`opening_top_allowance_mm`). Ristiriita on **varoitus**
`OPENING_PRODUCT_SIZE_MISMATCH` (toleranssi 1 mm; mittasarjatuotteella `size_range`n ulkopuolella). Automaattinen mitoitus
vain pyynnöstä: `set_opening_product resize: true` (kiinteä koko → tuotteen mitat; mittasarja → nykyinen koko rajataan
sarjaan) ja `add_window`/`add_door` tuotteella ilman erikseen annettua kokoa. Mitoitus läpäisee normaalit aukkotarkistukset
(virheelliseksi muuttuva aukko → `VALIDATION_ERROR`).

### Tulos (`GeneratedModel`, vain kun komponentteja käytetään)

- `opening_details[]` (`OpeningDetailResult`, kelvolliset aukot, joilla tuote tai vuorilauta): `product_category`,
  `frame` (Box3: aukon kokoinen karmi seinän keskellä, syvyys `frame_depth_mm`; puuttuessa seinän paksuus ja
  `frame_depth_status = simulated`), `trims[]` (`OpeningTrimResult`: `side` exterior/interior, `face_normal`, `width_mm`,
  `thickness_mm`, `pieces[]` head/sill/left/right Box3:na seinän pinnassa, `total_length_mm`). Vuorilaudan jako (luonnos):
  ylä- ja alalauta aukon leveys + 2 × leveys, sivulaudat aukon korkeus; ovessa ei alalautaa. Ulkopuoli päätellään
  ulkoseinien kehästä (avoimella kehällä keskipisteestä).
- `fixtures[]` (`FixtureResult`): `footprint`, `bbox` (Box3), `height_mm`, `parts[]` (`body`, `chimney_stack`,
  `bench_tier` + `tier`), `room_id` (annettu tai keskipisteestä päätelty), `params_used`, `notes`, `status`.
  Kiuas: tuotteen leveys × syvyys × korkeus (puuttuessa `outer_diameter_mm`, `round`), `room_volume_m3`, `effective_room_volume_m3`, `connects_to` (lähin
  savupiippu, puukiuas). Savupiippu: z = 0 … sääntökorkeus (ks. Säännöt; tai `params.height_mm`), `round`
  pyöreälle, `roof_z_mm` = katon pinnan korko piipun keskikohdassa. Laude: tasot takaa eteen, ylin taso
  `top_bench_height_mm`, alemmat `step_rise_mm` alempana, syvyydet `depth_mm` (ylin) ja `lower_depth_mm`.
  Laudetyypit l_shape/u_shape/corner piirretään suorana (info `BENCH_SHAPE_SIMPLIFIED`).
- Box3 = `{min: Point3, max: Point3}` maailman koordinaateissa (kaikki akselinsuuntaisia, koska seinät ja kierrot ovat).

### Säännöt (`fittings.ComponentRules`, luonnosarvot – EI viranomaisvaatimuksia)

| Sääntö | Arvo | Status |
|---|---|---|
| Kiukaan mitoitustilavuus = huoneen ala × sisäkorkeus × `log_wall_volume_factor` + lasipinta-ala × `glass_m3_per_m2` | 1,5 / 1,2 m³/m² | preliminary (kiuasvalmistajien asennusohjeiden yleinen ohje, esim. Harvia; tarkistettava tuotekohtaisesti) |
| Sisäkorkeus: kiukaan `params.ceiling_height_mm`, muuten kerroksen matalin seinän yläpinta (info `SAUNA_CEILING_ASSUMED`) | – | simulated |
| Lasipinnat: saunan seinillä olevat ikkunat ja `sauna_glass`-ovet (aukon keskikohta 20 mm seinäpinnasta huoneen sisällä) | – | simulated |
| Savupiipun yläpää harjan (katon puuttuessa seinien yläpinnan) yläpuolella + lisä lappeen metriä kohden piipusta harjaan (vaakaetäisyys lähimpään harjalinjaan / cos p) | 800 mm + 100 mm/m | simulated (kirjaston piipputuotteiden `height_rules`-lähteissä mainittu "0,8 m + 0,1 m/lapemetri"; ei moottorin viranomaisväite) |
| Puukiukaan ja savupiipun keskipisteiden suurin etäisyys | 1 500 mm | simulated |
| Laude-oletukset (pituus, syvyydet, tasot, korkeus, nousu) | 1 800 / 600 / 400 mm, 2, 1 000 mm, 400 mm | simulated (järjestys: params → tuote → oletus) |

Suojaetäisyydet ja tilavuusalueet tulevat aina tuotteesta. Hirsiseinä on palava pinta: etäisyys mitataan kalusteen
pohjasuorakaiteesta lähimmän seinän hirsirungon pintaan kussakin suunnassa (vain seinät, joiden kohdalla kaluste on).
`SaunaBenchProduct.step_mm` tulkitaan tasojen väliseksi nousuksi (avoin kysymys). Jos `step_mm` puuttuu, nousu on
tuotteen `tier_rise_range_mm`-välin keskiarvo (varalla `step_rise_range_mm`; esim. [400, 450] → 425 mm) ja
`params_used.step_rise_source` kertoo lähteen; järjestys: `params.step_rise_mm` → `step_mm` → välin keskiarvo → oletus.

**Statussanasto (tuotedata).** `verified` ja `verified_from_source` = vahvistettu lähteestä (ei infoa; karmin syvyys
`frame_depth_status = verified`, kiuas `status = verified`), `guideline` = yleinen mitoitusohje (info
`COMPONENT_DATA_GUIDELINE`), muut (`unverified`, `missing`, puuttuva) = info `COMPONENT_DATA_UNVERIFIED`. Huom.
`verified_from_source` tarkoittaa, että arvo esiintyy lähteessä; ihmisen tarkistus ennen tuotantoa (CLAUDE.md §14) on
edelleen tarpeen.

**Savupiippu kiukaan päällä.** Jos savupiipun keskipiste on puukiukaan pohjaprojektion sisällä, piippu tulkitaan
kiukaan päälle asennetuksi: piipun osa ja `bbox` alkavat kiukaan yläpinnasta (`params_used.base_z_mm`, `on_heater`) eikä
paria raportoida `FIXTURE_OVERLAP`-varoituksena. Muuten piippu alkaa lattiasta kuten ennen.

### Issuet (schema 1.2)

| Koodi | Taso | Ehto |
|---|---|---|
| `COMPONENT_UNKNOWN` | blocks_production (aukko/vuorilauta, aukko pysyy) / error (kaluste pudotetaan) | tuotetta ei kirjastossa |
| `FIXTURE_PRODUCT_KIND_MISMATCH`, `FIXTURE_PRODUCT_REQUIRED`, `DUPLICATE_ID` | error | väärä kategoria / savupiippu tai kiuas ilman tuotetta / toistuva tai varattu id → kaluste pudotetaan |
| `COMPONENT_DATA_MISSING` | blocks_production | tarkistukseen tai geometriaan tarvittava tuotearvo on null (mitat, suojaetäisyydet, tilavuusalue, karmin syvyys, vuorilaudan leveys/paksuus) |
| `COMPONENT_DATA_UNVERIFIED` | info | tuotteen status ei ole `verified`, `verified_from_source` eikä `guideline` (esim. `unverified`, `missing`, puuttuu) |
| `COMPONENT_DATA_GUIDELINE` | info | tuotteen status `guideline` (yleinen mitoitusohje, esim. parametrinen laudetyyppi), schema 1.3 |
| `OPENING_PRODUCT_KIND_MISMATCH`, `OPENING_PRODUCT_SIZE_MISMATCH` | warning | ikkunatuote ovessa tms. / koko ≠ tuote |
| `TRIM_REF_INVALID`, `TRIM_OUTSIDE_WALL`, `TRIM_OVERLAP` | warning | viite ei ole trims / vuorilauta yli seinän pään, yläpinnan tai lattian / kahden aukon vuorilaudat päällekkäin |
| `TRIM_USE_MISMATCH`, `TRIM_EXTERIOR_ON_INTERIOR_WALL` | info | `use` ≠ puoli / ulkovuori väliseinällä |
| `HEATER_NOT_IN_SAUNA` | warning | huoneen function tai nimi ei sisällä "sauna" tai kiuas ei ole huoneessa |
| `HEATER_ROOM_VOLUME` | warning | mitoitustilavuus room_min_m3…room_max_m3 ulkopuolella |
| `HEATER_ROOM_HEIGHT` | warning | sisäkorkeus < tuotteen `min_room_height_mm` |
| `HEATER_CLEARANCE` | warning | etu/taka/sivu-etäisyys hirsiseinään tai etäisyys kattoon < tuotteen clearance_* |
| `HEATER_NO_CHIMNEY`, `HEATER_CHIMNEY_FAR`, `HEATER_FLUE_MISMATCH` | warning | puukiuas ilman savupiippua / yli 1 500 mm / savuliitäntä ≠ hormi |
| `CHIMNEY_CLEARANCE`, `CHIMNEY_HEIGHT_LOW` | warning | etäisyys hirsiseinään < clearance_combustible_mm / annettu korkeus alle luonnossäännön |
| `CHIMNEY_HEIGHT_SIMULATED`, `SAUNA_CEILING_ASSUMED` | info | korkeussääntö simuloitu / sisäkorkeus oletettu |
| `BENCH_OUTSIDE_ROOM`, `BENCH_HEATER_CLASH`, `BENCH_HEATER_CLEARANCE`, `BENCH_TIERS_INVALID` | warning | laude ei mahdu huoneeseen (tai rakennukseen) / päällekkäin kiukaan kanssa / kiukaan suojaetäisyyden sisällä / tasot eivät mahdu |
| `FIXTURE_COLLIDES_WALL`, `FIXTURE_OVERLAP`, `FIXTURE_OUTSIDE_BUILDING`, `FIXTURE_ROOM_UNKNOWN`, `FIXTURE_PARAM_INVALID` | warning | kaluste seinän sisällä / kalusteet päällekkäin / ulkona / tuntematon room_id / epäkelpo parametri |
| `BENCH_SHAPE_SIMPLIFIED`, `FIXTURE_PARAM_UNKNOWN`, `COMPONENT_LIBRARY_ISSUES` | info | |

### Kustannukset

`calculate_costs(..., model=)` lisää rivit (järjestys: kategoria, tuotteen id): `windows`, `doors` (kpl), `trims`
(jm = vuorilautojen `total_length_mm`, kun `price_unit` on jm/m; `price_unit = kpl` + `length_mm` → kpl = Σ ⌈osan pituus /
myyntipituus⌉ osittain, ei jatkosten optimointia), `chimney`, `sauna` (kiukaat, lauteet; kpl).
Hinta = tuotteen `price_eur`; puuttuva hinta (tai vuorilaudan epäselvä yksikkö) → rivi "hinta puuttuu", määrä mukana,
summa 0 €, `is_example_price = False` ja `CostBreakdown.issues` += `COMPONENT_PRICE_MISSING` (warning). Ei keksittyjä
hintoja. `is_example_price = False` vain, kun `price_status` alkaa jollakin: verified, list_price, public_list_price,
public_retail_price, quoted (julkinen vähittäishinta on todellinen hinta, ei tarjous). Laudetuotteen `length_mm` on lauteen
pituuden oletus.
Tuotteella hinnoitellut aukot vähennetään yleisestä `windows_doors`-rivistä (ei tuplalaskentaa).

### Työkalut (`ops.py`)

| Työkalu | Argumentit | Huom. |
|---|---|---|
| `set_opening_product` | `opening_id`, `product_ref` (pakollinen avain, null poistaa), `resize` = false | kategoria windows/doors aukon lajin mukaan |
| `set_opening_trim` | `opening_id`, `exterior_ref?`, `interior_ref?` | puuttuva avain = ei muutosta, null poistaa |
| `add_fixture` | `kind`, `x_mm`, `y_mm`, `product_ref?`, `room_id?`, `rotation_deg` = 0, `params?`, `floor_id?`, `id?` (oletus FX1, FX2 …) | params-avaimet kalustelajin mukaan, muuten VALIDATION_ERROR |
| `update_fixture` | `fixture_id`, `product_ref?`, `room_id?`, `x_mm?`, `y_mm?`, `rotation_deg?`, `params?` (yhdistetään; null poistaa) | |
| `remove_fixture` | `fixture_id` | |
| `list_components` (compute) | `category` (myös 1.3: `finishes`, `roofing`, `wall_stain`, `interior_stain`), `type?`, `manufacturer?`, `status?`, `use?`, `min_power_kw?`, `max_power_kw?`, `room_volume_m3?`, `width_mm?`, `height_mm?`, `subcategory?`, `pitch_deg?`, `color?`, `limit` = 50 (1–200) | `ops.run_list_components(args, library)` → `{category, catalog, total, items, truncated}`; ehto, jonka arvo tuotteelta puuttuu, ei täyty. `wall_stain`/`interior_stain` = `finishes` + `subcategory`; `pitch_deg` vaatii tiedossa olevan min-kaltevuuden (puuttuva max ei rajaa pois); `color` = värikoodin tai -nimen osamerkkijono |

Tuntematon tuote tai väärä kategoria → `VALIDATION_ERROR` (sijaintia ei hylätä työkalussa; sijainti- ja
turvaetäisyystarkistukset ovat issueita). `add_window`/`add_door`/`update_opening` validoivat `product_ref`in samoin.
Lukitukset: `Fixture.locked` (`set_lock target: "fixture"`) ja `locked_fields`-polut kuten
`floors[F0].fixtures[FX1].params`; lukitun aukon tuote/vuorilauta on lukittu muutos. `LIMITS["fixtures"] = 50`.

## Pintakäsittely ja katemateriaali (schema 1.3)

Moduuli `logengine/finishes.py` (kutsutaan `validate.prepare`-funktion lopussa komponenttien jälkeen), kustannukset
`costs/calc.py`, työkalut `ops.py`. Testikirjasto: `engine/tests/fixtures/components/{finishes,roofing}.json` (TESTIDATA).

### Kirjasto

- `manufacturers/components/finishes.json` → `ComponentLibrary.finishes: FinishProduct[]`; yksi rivi = yksi värisävy.
  Kentät: `id, manufacturer, model, category` (`wall_stain` | `interior_stain`), `color_code, color_name, hex` (`#RRGGBB`
  tai null), `hex_status, use, coverage_m2_per_l` (m²/l yhdellä kerralla), `pack_sizes_l[]`, `source, status, price_eur,
  price_status, price_unit`.
- `manufacturers/components/roofing.json` → `ComponentLibrary.roofing: RoofingProduct[]`. Kentät: `id, manufacturer,
  model, category` ("roofing"), `type` (felt | metal | tile | shingle | other), `min_pitch_deg, max_pitch_deg,
  weight_kg_m2, cover_width_mm, colors[] {code, name, hex, hex_status}`, `source, status, price_eur, price_unit,
  price_status`.
- Salliva lataus kuten muilla: epäkelpo `hex` → null, epäkelvot `pack_sizes_l`-alkiot pois, toistuva värikoodi
  ohitetaan (`load_issues`). `hex` normalisoidaan isoiksi kirjaimiksi.
- Riittoisuus voi olla luku tai lähdedatan väli `{"min", "max", "planed_or_log": [a, b], "sawn": [...]}`: tällöin
  `coverage_range_m2_per_l` = `planed_or_log`-väli (hirsi = höylätty/hirsipinta; puuttuessa `[min, max]`),
  `coverage_basis` = planed_or_log | min_max, ja laskennassa käytetty `coverage_m2_per_l` = välin **alaraja**
  (varovainen: suurin litramäärä). Tulkitsematon väli → null + `load_issues`.
- Värin `code` puuttuu, mutta `name` on → valintatunnisteeksi nimi (`code_from_name = true`; koodia ei keksitä);
  `color_family` (esim. red/grey) välitetään tulokseen näyttövärin valintaan, kun hex puuttuu. Väri ilman koodia ja nimeä
  ohitetaan.
- Tiivisteeseen (`digest`) ja `version`iin 1.3-kategoriat tulevat vain, kun tiedostot ovat olemassa / ei-tyhjiä: ilman
  niitä 1.2-kirjaston tiiviste ja komponenttispeksien `spec_hash` pysyvät ennallaan.

### Speksi (schema 1.3, taaksepäin yhteensopiva)

`BuildingSpec.finish: Finish | null` = `{exterior_stain_ref, interior_stain_ref, roof_material_ref, roof_color_code}`
(kaikki valinnaisia). `uses_finish` = jokin kenttä ei-null. Ilman finishiä kanoninen JSON jättää kentän pois ja
`schema_version` (1.2/1.3) normalisoidaan käytettyjen ominaisuuksien tasolle: finish → "1.3", komponentit → "1.2",
muuten "1.1" (`generate.effective_schema_version`). §17-golden ja vanhojen speksien hash ovat ennallaan;
`GeneratedModel.finish` jätetään serialisoinnista pois, kun se on null. Finishiä käyttävän speksin hashiin kuuluu
komponenttikirjaston tunniste (kuten 1.2).

### Tulos `GeneratedModel.finish: FinishResult`

- `render_colors`: `{exterior_walls, interior_walls, roof}` = hex tai null (null → käyttöliittymän oletusväri).
- `surfaces[]` (`FinishSurface`, side exterior/interior): `product_ref, color_code, color_name, hex, hex_status,
  gross_area_m2, openings_area_m2, area_m2, coats` (2, `coats_status = simulated`), `coverage_m2_per_l, liters`
  (= area × coats / riittoisuus; null, jos riittoisuus puuttuu), `coverage_range_m2_per_l` ja `liters_range`
  [pienin, suurin] riittoisuusvälin mukaan, `packs[] {size_l, count}` (ehdotus `liters`ille: suurinta pakkausta,
  jäännökselle pienin riittävä), `status = simulated`.
  - Ulkopinta = Σ ulkoääriviivan särmä × särmän seinän yläpinnan korko + päätykolmiot ja pulpettipäädyt (katon
    alueista `GableRegion`, ala integroituna) − ulkoseinien aukot (w × h).
  - Sisäpinta = Σ sisäpinnan särmä × korko − väliseinien T-päät ulkoseinää vasten + väliseinien molemmat puolet
    (pituus − liittyvien seinien puolikkaat) × väliseinän korko − aukot (ulkoseinän aukko kerran, väliseinän kahdesti).
  - Ei mukana: nurkkaulkonemat, hirsien pyöristys/profiili, sisäkatto, päätykolmioiden sisäpinnat, X-liitosten
    vähennykset (luonnos).
  - §17-testirakennus: ulkopinta 70,00 + 10,39 − 7,86 = 72,53 m²; sisäpinta 92,29 − 7,86 = 84,43 m².
- `roofing` (`RoofingResult`): `product_ref, type, color_code, color_name, color_family, hex, hex_status, roof_area_m2` (= `RoofResult.area_m2`, lappeiden
  todellinen ala), `waste_pct` (10 %, `waste_status = simulated`), `area_m2` = lappeet × (1 + hukka), `weight_kg`
  (jos `weight_kg_m2`), `pitch_deg` (tasakatto 0°), `min/max_pitch_deg`.
- Säännöt `finishes.FinishRules` (LUONNOSARVOT, simulated): `coats = 2`, `roofing_waste_pct = 10`.

### Issuet (schema 1.3)

| Koodi | Taso | Ehto |
|---|---|---|
| `COMPONENT_UNKNOWN` | blocks_production | finish-viite ei ole kirjastossa (pinta ohitetaan) |
| `FINISH_REF_INVALID` | warning | viite on väärässä kategoriassa (kuullote ≠ finishes, kate ≠ roofing); ohitetaan |
| `FINISH_USE_MISMATCH` | info | ulkoseinälle `interior_stain` tai päinvastoin (sallitaan) |
| `ROOF_PITCH_MATERIAL` | warning | katon kaltevuus (tasakatto 0°) tuotteen min/max-alueen ulkopuolella |
| `ROOF_COLOR_UNKNOWN` | warning | värikoodi ei kuulu katteelle (väri ohitetaan) |
| `ROOF_COLOR_WITHOUT_MATERIAL` | warning | värikoodi ilman katemateriaalia |
| `ROOF_MATERIAL_NO_ROOF` | warning | kattoa ei muodostettu → katteen määrää ei lasketa |
| `ROOF_COLOR_NOT_SELECTED`, `FINISH_COLOR_HEX_MISSING`, `FINISH_QUANTITY_SIMULATED` | info | väri valitsematta / hex puuttuu / määrät luonnosarvoja |
| `COMPONENT_DATA_MISSING` | blocks_production | `coverage_m2_per_l`, `pack_sizes_l` (kun litrat lasketaan) tai `min_pitch_deg` puuttuu |
| `ROOF_MAX_PITCH_UNKNOWN` | info | `max_pitch_deg` puuttuu (lähde ei ilmoita ylärajaa); yläraja tarkistettava valmistajalta |
| `COMPONENT_DATA_UNVERIFIED` / `COMPONENT_DATA_GUIDELINE` | info | statussanaston mukaan |

### Kustannukset

`component_cost_lines` lisää kategoriat `finishes` ja `roofing` (rivit järjestyksessä kategoria, tuotteen id):
kuullote `price_unit` l/€/l → määrä litroina (`CostLine.unit = "l"`, uusi yksikkö); `price_unit` kpl/pack/tlk ja tasan yksi
pakkauskoko → ⌈litrat / koko⌉ kpl; kate `price_unit` m2/€/m² → m² hukan kanssa. Puuttuva hinta tai muu yksikkö → rivi
"hinta puuttuu" (summa 0) + `COMPONENT_PRICE_MISSING`. Huom: yleinen katon €/m²-rivi (`items.roof`, esimerkkihinta)
säilyy ennallaan; katemateriaalin rivi tulee sen lisäksi (avoin kysymys: tuplalaskenta, kun hinnastossa on katon
kokonaishinta).

### Työkalut

| Työkalu | Argumentit | Huom. |
|---|---|---|
| `set_wall_finish` | `exterior_stain_ref?`, `interior_stain_ref?` | puuttuva avain = ei muutosta, null poistaa; tuntematon id tai muu kuin finishes → `VALIDATION_ERROR`; väärä alaluokka → info `FINISH_USE_MISMATCH` |
| `set_roof_material` | `roof_material_ref` (pakollinen avain, null poistaa katteen ja värin), `color_code?` | tuntematon id/kategoria tai värikoodi → `VALIDATION_ERROR`; ilman color_codea vanha väri säilyy, jos sama koodi on uudella tuotteella; kaltevuus alueen ulkopuolella → työkalun issue `ROOF_PITCH_MATERIAL` |

Kun kaikki finish-kentät poistetaan, `finish = null` ja hash palaa ennalleen. Lukitus: `locked_fields`-polut
`finish`, `finish.roof_material_ref` jne.

## Pohjamallit (`logengine/templates.py`)

Muokattavat lähtöpohjat, jotka rakennetaan VAIN olemassa olevilla validoiduilla työkaluilla (`create_building`,
`set_roof_type`, `add_interior_wall`, `create_room`, `add_door`, `add_window`, `add_terrace`, `add_fixture`,
`ops.apply_tool` peräkkäin) → deterministinen tavallinen luonnosspeksi. Tunnisteet ovat kiinteät (W5…, R1…, D1…, O1…,
T1, FX1 kiuas, FX2 savupiippu, FX3 laude).

| id | Nimi | Kategoria | Huoneet | Säädettävät parametrit (oletus, min–max) |
|---|---|---|---|---|
| `rantasauna` | Pieni rantasauna | sauna | pukuhuone, löylyhuone; kiuas, piippu, laude, kuisti | width 4400 (4200–6500), depth 3000 (2600–4500), sauna_width 2100 (1800–2400), terrace_depth 1800 (0–3500) |
| `saunamokki` | Saunamökki | cottage | tupa, pesuhuone, löylyhuone; kiuas, piippu, laude, terassi | width 7000 (6000–10000), depth 5000 (4400–7000), wet_width 2200 (1800–3200), sauna_depth 2100 (1800–3000), terrace_depth 2000 (0–3500) |
| `saunarakennus-l` | L-muotoinen saunarakennus | sauna | oleskelu/pukuhuone (L-monikulmio), pesuhuone, löylyhuone; terassi sisänurkassa | width 8500 (7700–12000), depth 6500 (5600–10000), main_depth 3600 (3000–4500), wing_width 3000 (2500–3600), sauna_width 2100 (1800–2800), wash_width 1800 (1400–2600); roof_type gable/flat |
| `pihasauna-pulpetti` | Pihasauna pulpettikatolla | sauna | pukuhuone, löylyhuone | width 4200 (4000–6000), depth 2600 (2400–4000), sauna_width 1900 (1700–2200), terrace_depth 0 (0–2500), korkeus 2400 (2200–3000), kaltevuus 12° (5–30), roof_type shed (korkea räystäs etelään) |
| `aitta` | Aitta | outbuilding | aitta (ovi 800 × 1800, ikkuna 500 × 400) | width 3000 (2400–5000), depth 3000 (2400–5000), korkeus 2300 (2000–3000); profiili 134 × 210 |
| `vierasmaja` | Vierasmaja | cottage | oleskelu, makuuhuone; terassi | width 5000 (4700–8000), depth 4000 (3400–6000), bedroom_width 2300 (2000–2600), terrace_depth 1500 |
| `puuvaja` | Varasto / puuvaja | storage | varasto; pariovi | width 4000 (2700–7000), depth 2500 (2000–4500), door_width 1800 (1000–3000); profiili 134 × 210 |
| `autotalli` | Autotalli (1 auto) | garage | autotalli; nosto-/pariovi leveänä aukkona (2500 × 2100), sivuovi, ikkuna | width 4200 (3600–6000), depth 6500 (5500–8000), door_width 2500 (2200–3000), korkeus 2700 (2500–3200) |
| `tyohuonemaja` | Toimisto-/työhuonemaja | office | työhuone, 3 ikkunaa; terassi | width 4000 (3000–6000), depth 3500 (3000–5000), terrace_depth 1500 |

Kaikilla lisäksi `target_wall_height_mm`, `roof_pitch_deg`, `roof_type` (gable/shed/flat; L: gable/flat) ja
`profile_id` (kirjaston profiili; oletus 202 × 260, aitta ja puuvaja 134 × 210); saunoilla `heater_type` (wood/electric,
oletus wood). Yksittäisen parametrin min/max on valittu niin, että muut oletuksina malli generoituu ilman error- ja
sijoitusvaroituksia; ristiehdot (esim. pukuhuone ≥ 1 400 mm, tupa ≥ 3 000 mm, oleskelu ≥ 1 800 mm, L-siipi ≤
päärungon syvyys ja ≥ 2 000 mm ulkonema) tarkistetaan → `VALIDATION_ERROR` (`details[0].loc` = parametri).

**Kalusteet vain kirjastosta.** Löylyhuoneen mitoitustilavuus lasketaan samalla säännöllä kuin `HEATER_ROOM_VOLUME`
(ala × matalin seinän yläpinta × 1,5 + ikkunat × 1,2). Kiuas = kirjaston järjestyksessä ensimmäinen tyypin
(`heater_type`) kiuas, jolla mitat ja kaikki suojaetäisyydet ovat tiedossa, tilavuus osuu alueelle ja joka mahtuu nurkkaan
suojaetäisyyksineen (sivulla laude ja seinä, edessä vastakkainen seinä); puukiukaalle valitaan teräspiippu (mitat ja
suojaetäisyys tiedossa), ensisijaisesti saman hormihalkaisijan tuote (järjestys: sama Ø, kiukaan Ø tuntematon, eri Ø).
Piippu sijoitetaan kiukaan päälle. Laude = `generic-straight`, jos se on kirjastossa, muuten parametrinen. Jos sähkökiuas
ei sovi, kokeillaan puukiuasta; jos mikään ei sovi, kiuasta ei lisätä. Valinnat ja puutteet kerrotaan yhteenvedossa
("Huom: …"). Oikealla kirjastolla (12/2026) valinnat: rantasauna ja saunamökki `harvia-legend-240-sl`, L-sauna ja
pihasauna `iki-original-iki`, piippu `schiedel-saunapiippu-115`; sähkökiukaista mikään ei sovi oletuslöylyhuoneisiin
(tiedossa olevat tilavuusalueet ≤ 10 m³ tai suojaetäisyydet puuttuvat).

**Työkalut.** `list_templates` (compute; `category?`) → `{total, items[{id, name, description, category, defaults,
params[{name, label, kind number|choice|profile, default, min, max, unit | choices}], preview{area_m2 (ulkomitoin),
area_basis, rooms, width_mm, depth_mm, shape, features, terrace_m2?}}], unsupported[]}` (`ops.run_list_templates(args)`).
`create_from_template` (mutate; `template_id`, `name?`, `width_mm?`, `depth_mm?`, `target_wall_height_mm?`,
`roof_pitch_deg?`, `roof_type?`, `profile_id?`, `terrace_depth_mm?`, `sauna_width_mm?`, `sauna_depth_mm?`,
`wet_width_mm?`, `wash_width_mm?`, `bedroom_width_mm?`, `main_depth_mm?`, `wing_width_mm?`, `door_width_mm?`,
`heater_type?`): korvaa rakennuksen kuten `create_building` (säilyttää id:n, valmistajan, `locked_fields`in ja
`finish`in); mallille kuulumaton parametri → `VALIDATION_ERROR`; lukitut kohteet → `LOCKED_FIELD` ilman vahvistusta.

**Ei tuettu: grillikota.** 6-/8-kulmainen kota vaatii vinoja seiniä, viistonurkkia ja aumakaton; moottori tukee vain
akselinsuuntaisia seiniä, joten mallia ei ole (`list_templates.unsupported`).

## Rajoitukset (vaihe 2)

- Vain akselinsuuntaiset suorat seinät, yksi kerros (taso 0); X-liitos vain kahden väliseinän välillä.
- L/T/U: siivet aina päärungon samalta pitkältä sivulta (U) / yksi siipi (L, T); ei kiertoa muihin kulmiin kuin 90°.
- Ristipäädyn kattolaaksojen kattotuolit, laaksopalkit ja harjojen liitos ovat yksinkertaistuksia; pulpetti vain
  suorakaiteelle; aumakattoa ei ole.
- Hirret ovat suorakaiteisia (nimellinen w × h); todelliset profiilit (pontti, ura) DXF/STEP:stä myöhemmin.
- Salvosten, jatkosten ja aukkojen työstöjen mitat ovat vain paikkoja ja pituuksia; syvyyksiä ei keksitä.
- Tilavuudesta ei vähennetä työstöjä (päätykolmion viisto huomioidaan).
- Ei karapuita, tappeja, tiivisteitä eikä sähkövarauksia omina osinaan (vain merkintä aukon katkaisussa).
- Pintakäsittely: pinta-alat luonnoksia (ei nurkkaulkonemia, profiilimuotoja, sisäkattoa); käsittelykerrat ja katteen
  hukka simuloituja; katteen limitys/kiinnikkeet/listat eivät sisälly.
- Pohjamallit: yksi kerros, akselinsuuntaiset seinät; grillikota ei tuettu; ovien kääntösuuntia ja kiukaan eteen jäävää
  kulkutilaa ei tarkisteta.
- Komponentit: kalusteet vain tason 0 kerroksessa; savupiipun läpivientiä katon rakenteeseen tai hormin vetoa ei
  mallinneta; laude aina suorana porraslauteena; karmin paikka seinän syvyyssuunnassa (keskellä) on luonnos.

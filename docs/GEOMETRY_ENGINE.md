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
  `bench_tier` + `tier`, `bench_step`), `room_id` (annettu tai keskipisteestä päätelty), `params_used`, `notes`, `status`.
  Kiuas: tuotteen leveys × syvyys × korkeus (puuttuessa `outer_diameter_mm`, `round`), `room_volume_m3`, `effective_room_volume_m3`, `connects_to` (lähin
  savupiippu, puukiuas). Savupiippu: z = 0 … sääntökorkeus (ks. Säännöt; tai `params.height_mm`), `round`
  pyöreälle, `roof_z_mm` = katon pinnan korko piipun keskikohdassa. Laude: tasot takaa eteen, ylin taso
  `top_bench_height_mm`, alemmat `step_rise_mm` alempana, syvyydet `depth_mm` (ylin) ja `lower_depth_mm`.
  Laudemuoto `params.shape` (oletus tuotteen `type`, muuten straight): `straight`, `l_shape`, `u_shape`, `stepped`
  (ks. "Saunan lauteet ja ikkunat"). Muut kirjaston laudetyypit (esim. corner) piirretään suorana (info
  `BENCH_SHAPE_SIMPLIFIED`).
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
| L/U-lauteen siiven pituus takaseinästä (`bench_wing_length_mm`, jos ei `params.wing_length_mm`) | 1 500 mm | simulated |
| Porraslauteen askelman syvyys (`bench_footstep_depth_mm`) / nousu alimmasta tasosta (`bench_footstep_rise_mm`, jos tuotteella ei `step_rise_range_mm`) | 300 / 300 mm | simulated |
| Laudeikkunan alareuna ylimmän lauteen yläpuolella (`bench_window_sill_above_top_mm`) | 200 mm | simulated (OQ-SAUNA-002) |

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
| `set_sauna_bench` | `room_id`, `shape` (straight/l_shape/u_shape/stepped), `tiers?` (1–3), `wall?` (n/e/s/w), `wing_side?` (left/right), `wing_length_mm?`, `product_ref?`, `floor_id?` | ks. "Saunan lauteet ja ikkunat" |
| `place_window` | `wall_id`, `room_id?`, `width_mm` = 900, `height_mm` = 900, `sill_mm?`, `bench_window` = false, `product_ref?`, `id?` | ulkoseinän vapaa kohta automaattisesti |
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

## Kantavat rakenteet (schema 1.4: kattoristikot, kattoparret, orret, pilarit, palkit)

Moduuli `logengine/structure.py` (kutsutaan `validate.prepare`-funktion lopussa pintakäsittelyn jälkeen), kirjasto
`manufacturers/structural/structural.json`, kustannukset `costs/calc.py` (`structure_cost_lines`), työkalut `ops.py`,
testit `engine/tests/test_geometry_structure.py`.

**EI RAKENNESUUNNITTELIJAN MITOITUSTA (CLAUDE.md §14).** Alustava mitoitus: ks. "Alustava mitoitus" luvun lopussa. Malli tuottaa osien geometrian, määrät, liitosdetaljien luonnosmäärät ja
kustannusarvion. Sallittu jänneväli haetaan VAIN kirjaston julkisesta, nimetystä jännevälitaulukosta
(`span_tables`, tällä hetkellä tyhjä → OQ-ST-001); muuten `allowed_span_mm = null`, `result = "not_checked"` ja
`STRUCTURE_SIZING_REQUIRED` (blocks_production: luonnostelu sallittu, tuotanto estetty). Kattoristikot mitoittaa
ristikkovalmistaja: malli antaa vain määrän, jännevälin, kaltevuuden, k-välin ja räystään tilausluonnokseen
(`STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER`, blocks_production). Maan ominaislumikuorma s_k vain käyttäjän/suunnittelijan
syöttämänä lähteineen (`snow_load_kn_m2` + `snow_load_source`, FI-arvojoukko YM 6/16); puuttuu → `SNOW_LOAD_UNKNOWN`
(warning). Katon lumikuorma s = μ1·Ce·Ct·s_k on alustava tieto (ks. "Lumikuorma"); NR-ristikot tarkistetaan julkisia
vähimmäismittoja vasten (ks. "NR-ristikot", varoitukset, ei estoa).
Kattorakenteen muutos on tavallinen speksimuutos: `apply_tool` palauttaa tilan `draft`-tilaan ja muuttunut `spec_hash`
mitätöi spec_hash-kohtaiset hyväksynnät (D-014).

### Kirjasto `manufacturers/structural/structural.json` → `Library.structural: StructuralLibrary`

| Kenttä | Sisältö |
|---|---|
| `sections[]` | `{id, name, kind: sawn\|glulam, material: C24\|GL30c, width_mm, height_mm, status, source, uses[]}`; `uses` ∈ rafter, joist, verge_rafter, beam, ridge_beam, purlin, column (työkalujen validointi). Nimellismitat = yleiset kaupalliset mittasarjat, `status: preliminary`; lujuus/tiheys `null` (ei käytetä) |
| `connectors[]` | kiinnikkeet ja luonnosmääräsääntö (`rule`): `rafter_tie` 2/ristikko tai parsi, `ridge_hanger` 1/parsi harjapalkkiin, `purlin_bracket` 2/orsi, `beam_bracket` 2/palkki tai harjapalkki, `column_base` + `column_cap` 1/pilari, `settlement_adjuster` 1/rungon sisäpuolinen pilari |
| `sheathing[]`, `underlays[]` | aluslaudoitus (m², hukka 10 %), ruoteet (jm, jako 350 mm), tuuletusrimat (jm = kantavien osien lappeenpituus), aluskate (m², limitys 10 %); kaikki `simulated` |
| `system_defaults` | järjestelmäkohtaiset LUONNOSoletukset (`simulated`): trusses k900 (päätyräystään parret c24-48x148), rafters k900 c24-48x198 + harjapalkki gl30c-90x270, purlins orsiväli 1 200 mm lappeen suunnassa gl30c-115x270 (myös harjaorsi), joists (tasakatto) k600 c24-48x223, `truss_render` (ristikon piirtopaksuus 48 × 148, vain 3D) |
| `span_tables[]` | `{id, name, source, status (verified\|preliminary), member_kind, rows[{section_id, spacing_mm, snow_load_kn_m2, max_span_mm}]}`. Haku: sama poikkileikkaus, taulukon jako ≥ todellinen ja lumikuorma ≥ annettu (pienin tällainen rivi). Lähteettömiä/simuloituja taulukoita ei käytetä. **Tyhjä** |
| `snow_rules` | Katon lumikuorman muotokerroin μ1 (`mu1: {flat_value 0.8, full_until_deg 30, zero_from_deg 60}`) ja `ce_default`/`ct_default` 1,0 (preliminary). Lähde SFS-EN 1991-1-3 §5.3.2 taulukko 5.2, `status: source_published`, `agent_verified: false` (standardia ei ladattu). Puuttuva → katon lumikuormaa ei lasketa (`ROOF_SNOW_RULES_MISSING`) |
| `truss_rules` | NR-ristikoiden vähimmäismitat ja rajat (Rakennustieto, *Naulalevyrakenteiden suunnitteluohje* v1.0, 25.3.2024, `status: source_published`, `agent_verified: false`, ks. lähdeluettelo `manufacturers/structural/README.md`): `min_thickness_mm` 42 (L ≤ 18 m) / 45; `min_chord_height_mm` (paarteet ja reunasauvat) 68 (L ≤ 5 m) / 90; `min_web_height_mm` 58 (L ≤ 5 m) / 68; `braced_web_min_height_mm` 120; `typical_lumber` 42 × 72–223 mm, pituus ≤ 6 000 mm (sormijatkettuna 15 000 mm); `strength_class_range` C18–C35 (C40); `single_piece_max_height_mm` 3 300–3 800; `truss_types` harjaristikko, pukkiristikko (nimetty ohjeessa), pulpetti- ja tasakattoristikko (preliminary). Liitteen 1 mittasuosituksia EI ole viety (ohjetta ei voitu ladata) |
| `system_defaults.open_side` | Katoksen avoimen sivun luonnosoletus (pohjamalli `katos`): pilari `gl30c-140x140`, palkki `gl30c-115x270`, pilariväli 2 400 mm (simulated, ei mitoitettu) |

Puuttuva tiedosto → tyhjä kirjasto (`STRUCTURE_DEFAULTS_MISSING`, osia ei muodosteta). Kirjaston `version#digest` kuuluu
`spec_hash`iin vain rakenteita käyttävillä spekseillä.

### Speksi (schema 1.4, taaksepäin yhteensopiva)

- `Roof.structure: RoofStructure | null` = `{system, spacing_mm?, member_section?, ridge_section?, purlin_section?,
  sheathing: boards|battens|none = boards, underlay: membrane|none = membrane, snow_load_kn_m2?, snow_load_source?,
  snow_load_country?}`. `snow_load_kn_m2` = maan ominaislumikuorma s_k (käyttäjän/suunnittelijan syöttämä, ks. "Lumikuorma");
  `snow_load_country = null` jätetään kanonisesta JSONista pois (aiempien 1.4-speksien hash ennallaan).
  `system`: `trusses` (NR-ristikot), `rafters` (kattoparret + harjapalkki; pulpetissa parret ilman harjapalkkia;
  tasakatossa vasat), `purlins` (orret hirsipäätyjen varassa; ei tasakatolle), `none` (ei kantavaa rakennetta, vain
  luonnos). `null`-kentät = kirjaston oletus.
- `BuildingSpec.columns: Column[]` = `{id, x_mm, y_mm, base_z_mm=0, height_mm?, section_id, purpose?, locked}`;
  `height_mm = null` → tuettavan palkin alapinta (palkin `support_ids` sisältää pilarin), muuten kattolinja pisteessä,
  muuten ulkoseinien yläpinta.
- `BuildingSpec.beams: Beam[]` = `{id, start{x,y}, end{x,y}, top_z_mm?, section_id, support_ids[], purpose?, locked}`;
  `top_z_mm = null` → ulkoseinien yläpinta. `purpose` ∈ terrace_canopy | open_space | ridge_support | other.
- `uses_structure` = `roof.structure` ei null tai pilareita/palkkeja. Muuten kanoninen JSON jättää `roof.structure`,
  `columns` ja `beams` pois ja `schema_version` normalisoidaan (1.4 → käytettyjen ominaisuuksien taso). §17-golden ja
  vanhojen speksien hash ovat ennallaan (testi `test_spec_without_structure_unchanged_hash_and_golden`).
  `GeneratedModel.structure` jätetään serialisoinnista pois, kun se on null.

### Geometria

Viite (D-009): kattolinja kulkee ulkoseinän yläpinnan tasossa T seinän ulkopinnalla. **Kantavien osien yläpinta
asetetaan kattolinjaan** ja osa piirretään sen alapuolelle (rakennepaksuutta ei lisätä katon korkoon; ylimmän hirsikerran
kohdalla osa leikkaa hirttä – todellinen liitos on lovi/kiinnike painumavaralla). Info `STRUCTURE_GEOMETRY_SIMULATED`.
Jako on **tasajako**: `positions(a, b, s)` = n = ⌈(b − a)/s⌉ + 1 kohtaa, todellinen jako ≤ nimellinen.

| Katto | trusses | rafters | purlins |
|---|---|---|---|
| harja, suorakaide | ristikko/kohta harjan suunnassa välillä [päädyn sisäpinta + b/2, …] (hirsipääty) tai [ulkopinta + b/2, …]; jänneväli = räystässeinien ulkopintojen väli; päätyräystään parret (2 × 2) kun räystäs > 0 | parsipari/kohta (S1 = pienemmän v:n lape, S2 = suuremman), räystään päästä harjalle; harjapalkki päätyjen ulkopinnasta toiseen, yläpinta = parsien alapinta harjalla (z_r − h/cos p); päätyräystään parret | harjaorsi harjalla (räystäästä räystääseen, päätyräystäät mukaan); väliorret lappeittain räystässeinän keskilinjan ja harjan välillä, n = ⌈lappeen pituus / orsiväli⌉ − 1 / lape |
| harja, L/T/U | päärunko kuten yllä; siipi omassa kehyksessään kaukopäädystä päärungon ulkopintaan (liittymäpää ilman päätyä); laaksot yksinkertaistettu (`STRUCTURE_VALLEY_SIMPLIFIED`) | + laaksoparret laaksolinjoille (`valley_rafter`) | siiven orret päättyvät liittymään (`STRUCTURE_WING_PURLIN_SUPPORT`) |
| pulpetti | pulpettiristikot (`truss_type: mono`, ääriviiva 2 pistettä) | parret räystäältä räystäälle, päätyräystään parret | väliorret matalan ja korkean seinän välissä (päätyjen varassa) |
| tasakatto | tasakattoristikot (`flat`, alapaarre puuttuu: korkeus valmistajalta) | vasat lyhyemmän sivun suuntaan (oletus k600 c24-48x223) | ei tueta → `STRUCTURE_SYSTEM_UNSUPPORTED` (työkalu hylkää) |

Pilarit pystyakselina (x, y, base_z) → (x, y, top); palkit vaakasuorina, keskiöakseli z = top_z − h/2.
Hirsirungon sisällä oleva pilari → kiinnike `settlement_adjuster` + info `STRUCTURE_SETTLEMENT_ALLOWANCE`.

### Tulos `GeneratedModel.structure: StructureResult` (3D-piirron sopimus)

```json
{"system": "rafters", "spacing_mm": 900, "sheathing": "boards", "underlay": "membrane",
 "members": [
  {"id": "RS-A-R01-S1", "kind": "rafter", "source": "roof", "wing_id": "A", "section_id": "c24-48x198", "material": "C24",
   "width_mm": 48, "height_mm": 198, "render_width_mm": 48, "render_height_mm": 198,
   "start": {"x": -450.5, "y": 226, "z": 2125.6}, "end": {"x": 3049.5, "y": 226, "z": 4146.3},
   "up": {"x": -0.5, "y": 0, "z": 0.866025}, "length_mm": 4041.5, "volume_m3": 0.03841,
   "outline": [], "bottom_chord": [], "span_mm": 2899, "pitch_deg": 30,
   "depends_on": ["RF-A-S1", "RS-A-RB", "W4"], "status": "simulated"},
  {"id": "RS-A-T01", "kind": "truss", "section_id": null, "width_mm": null, "height_mm": null,
   "render_width_mm": 48, "render_height_mm": 148, "start": {"x": 0, "y": 226, "z": 2500}, "end": {"x": 6000, "y": 226, "z": 2500},
   "up": {"x": 0, "y": 0, "z": 1}, "outline": [{"x": -500, "y": 226, "z": 2211.3}, {"x": 3000, "y": 226, "z": 4232.1}, {"x": 6500, "y": 226, "z": 2211.3}],
   "bottom_chord": [{"x": 0, "y": 226, "z": 2500}, {"x": 6000, "y": 226, "z": 2500}], "span_mm": 6000, "volume_m3": null, "…": "…"}
 ],
 "trusses": [{"wing_id": "A", "truss_type": "gable", "count": 10, "span_mm": 6000, "pitch_deg": 30, "spacing_mm": 900,
              "actual_spacing_mm": 838.7, "overhang_mm": 500, "top_chord_length_mm": 4041.5, "status": "simulated", "note": "…",
              "type_name_fi": "harjaristikko", "height_mm": 1732.1, "two_part": false, "min_thickness_mm": 42,
              "min_chord_height_mm": 90, "min_web_height_mm": 68, "ground_snow_load_kn_m2": 2.75, "roof_snow_load_kn_m2": 2.2}],
 "materials": [{"key": "roof:sawn:c24-48x198", "group": "roof", "category": "sawn", "ref": "c24-48x198",
                "description": "Sahatavara C24 48 × 198 (kattoparsi)", "quantity": 80.83, "unit": "jm", "count": 20,
                "volume_m3": 0.7682, "pieces": [{"length_mm": 4041.5, "count": 20}], "span_mm": null, "status": "simulated", "note": "…"}],
 "sizing": [{"target": "A:rafter", "member_kind": "rafter", "section_id": "c24-48x198", "span_mm": 2899, "spacing_mm": 900,
             "snow_load_kn_m2": null, "allowed_span_mm": null, "table_id": null, "result": "not_checked",
             "note": "Vaatii rakennesuunnittelijan mitoituksen …"}],
 "snow_load_kn_m2": 2.75, "snow_load_status": "user_entered", "snow_load_source": "YM 6/16 kartta, Rovaniemi",
 "roof_snow_load": {"ground_kn_m2": 2.75, "ground_status": "user_entered", "ground_source": "YM 6/16 kartta, Rovaniemi",
                    "country": "FI", "pitch_deg": 30, "mu1": 0.8, "ce": 1.0, "ct": 1.0, "roof_kn_m2": 2.2,
                    "status": "preliminary", "method": "s = μ1 · Ce · Ct · s_k …", "source": "SFS-EN 1991-1-3 …"},
 "library_version": "structural-0.2-draft", "status": "simulated", "notes": ["…"]}
```

Piirto-ohje (frontend):
- **Laatikko-osat** (kaikki paitsi `truss`): akseli `start → end` on poikkileikkauksen keskiöakseli. Korkeus
  `render_height_mm` vektorin `up` suuntaan, leveys `render_width_mm` suuntaan `normalize(cross(end − start, up))`.
  Parret ja päätyräystään parret ovat lappeen suuntaisia (`up` = lappeen normaali), harjapalkit, orret, vasat ja
  palkit vaakasuoria (`up` = +z), pilarit pystysuoria (`up` = +y; neliöpoikkileikkauksella merkityksetön).
  `width_mm/height_mm = null` → poikkileikkaus tuntematon (piirrä render-mitoilla).
- **Ristikot** (`kind = truss`): piirrä yläpaarre polylinjana `outline` (harjassa 3 pistettä: räystään pää → harja →
  räystään pää; pulpetissa ja tasakatossa 2 pistettä), yläpinta ko. viivalla ja paksuus alaspäin; alapaarre `bottom_chord`
  (alapinta tukiseinien yläpinnalla, paksuus ylöspäin; tasakattoristikoilla tyhjä). Paksuudet `render_*`.
- Tunnisteet: katon osat `RS-<siipi>-<koodi>`: `T01…` ristikko, `R01-S1/S2` parsi lappeittain, `RB` harjapalkki,
  `G<n>-S1/S2` päätyräystään parsi (pulpetissa `G1`, `G2`), `V<n>` laaksoparsi, `RP` harjaorsi, `P01-S1…` orsi
  (pulpetissa `P01…`), `J01…` vasa. Käyttäjän pilarit `C<n>` ja palkit `B<n>` (`source = user`). Sama syöte → samat id:t.
- `depends_on`: seinät (räystäs- ja päätyseinät), katon lappeet (`RF-…`), laaksolinjat (`RL-…`), harjapalkki, pilarit.
- Kaikki osat `status = simulated`. Näytä varoitukset (`issues`) ja `sizing[].result = not_checked` muodossa "vaatii
  rakennesuunnittelijan mitoituksen".

### Issuet (schema 1.4)

| Koodi | Taso | Ehto |
|---|---|---|
| `STRUCTURE_SIZING_REQUIRED` | blocks_production | jokin osa ilman taulukkoarvoa tai ristikoita mallissa |
| `STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER` | blocks_production | `system = trusses` |
| `STRUCTURE_SPAN_EXCEEDS_TABLE` | warning | jänneväli ylittää taulukon arvon |
| `SNOW_LOAD_UNKNOWN` | warning | kattorakenne valittu, lumikuorma puuttuu |
| `ROOF_STRUCTURE_NOT_DESIGNED` | warning | `system = none` |
| `STRUCTURE_NO_ROOF`, `STRUCTURE_SYSTEM_UNSUPPORTED` | warning | kattoa ei muodostettu / orret tasakatolla |
| `STRUCTURE_RIDGE_SUPPORT`, `STRUCTURE_PURLINS_NEED_GABLE`, `STRUCTURE_WING_PURLIN_SUPPORT` | warning | tuenta puuttuu (ei hirsipäätyä / siiven liittymä) |
| `STRUCTURE_SUPPORT_UNKNOWN`, `STRUCTURE_SUPPORT_MISSING`, `STRUCTURE_COLUMN_HEIGHT_INVALID`, `STRUCTURE_HEIGHT_UNKNOWN`, `STRUCTURE_SECTION_UNKNOWN`, `STRUCTURE_DEFAULTS_MISSING` | warning | pilari-/palkkitiedot tai kirjasto puutteellisia |
| `STRUCTURE_GEOMETRY_SIMULATED`, `STRUCTURE_SETTLEMENT_NOTE`, `STRUCTURE_SETTLEMENT_ALLOWANCE`, `STRUCTURE_VALLEY_SIMPLIFIED`, `STRUCTURAL_LIBRARY_ISSUE` | info | luonnoshuomautukset |
| `ROOF_SNOW_LOAD_PRELIMINARY` | warning | s_k annettu ja katto muodostettu: katon lumikuorma s = μ1·Ce·Ct·s_k kN/m² (alustava, ei mitoitus) |
| `SNOW_LOAD_NOT_IN_NATIONAL_SET` | warning | (käsin muokattu speksi) s_k ei kuulu maan kansallisen liitteen arvojoukkoon |
| `SNOW_LOAD_COUNTRY_UNKNOWN`, `SNOW_LOAD_NATIONAL_VALUES_MISSING`, `ROOF_SNOW_RULES_MISSING` | info | s_k:n maa puuttuu / maalle ei lähteellistä arvojoukkoa / kirjastosta puuttuu μ1-sääntö |
| `NR_TRUSS_TWO_PART` | warning | ristikon korkeus > 3 800 mm (`two_part = true`, kaksiosainen esim. pukkiristikolla) |
| `NR_TRUSS_CHORD_LENGTH`, `NR_TRUSS_RENDER_BELOW_MIN` | warning | yläpaarre > 15 000 mm / ristikon piirtomitta alle NR-vähimmäismitan |
| `NR_TRUSS_MIN_DIMENSIONS`, `NR_TRUSS_HEIGHT_LIMIT`, `NR_TRUSS_CHORD_JOINT` | info | NR-vähimmäismitat jännevälille / korkeus 3 300–3 800 mm (`two_part = null`) / yläpaarre > 6 000 mm |
| `OPEN_SIDES_BY_DESIGN` | info (validate) | ulkokehä avoin, mutta katon siivet annettu ja palkki `purpose = open_space` (katos); korvaa `EXTERIOR_PERIMETER_OPEN`-varoituksen |
| `STRUCTURE_PRICE_MISSING` | warning (kustannuksissa) | hinta puuttuu (esim. ristikko > 10 m) → rivi 0 €, konfiguraattorissa "tarjouksella" |

### Lumikuorma (OQ-ST-002 osittain ratkaistu)

- **Maan ominaislumikuorma s_k** (`roof.structure.snow_load_kn_m2`) on aina käyttäjän tai suunnittelijan syöttämä arvo
  lähteineen (`snow_load_source`, status `user_entered`). Ohjelma **ei päättele** arvoa paikkakunnasta, eikä AI, upotus tai
  konfiguraattori voi asettaa sitä (`policy.AI_DENIED_ARGS`: `snow_load_kn_m2`, `snow_load_source`, `snow_load_country`).
- **Kansallinen arvojoukko** luetaan maaprofiilista (`manufacturers/countries/country_profiles.json` →
  `snow_load.characteristic_ground_values_kn_m2`): FI = 2,0 / 2,5 / 2,75 / 3,0 / 3,5 kN/m² (YM:n asetus lumikuormista 6/16,
  SFS-EN 1991-1-3:n kansallinen liite, voimaan 1.1.2017; arvo luetaan asetuksen kartasta). Muilla mailla `null` → arvo
  hyväksytään tarkistamattomana (`SNOW_LOAD_NATIONAL_VALUES_MISSING`, info).
- **Työkalu** `set_roof_structure`: maa = `snow_load_country` → projektin maa (`apply_tool(country=…)`: projektin tai
  organisaation maa) → aiempi arvo. Maa puuttuu kokonaan → `VALIDATION_ERROR` (`loc: snow_load_country`); tuntematon maa
  → `VALIDATION_ERROR`; arvo kansallisen joukon ulkopuolelta → `VALIDATION_ERROR` (`details[0].allowed`). Arvo ja lähde
  annetaan ja poistetaan yhdessä; poisto poistaa myös maan. Kutsu, joka ei koske lumikuormaa, säilyttää arvon tarkistamatta
  sitä uudelleen.
- **Katon lumikuorma** `StructureResult.roof_snow_load` (`RoofSnowLoad`): s = μ1 · Ce · Ct · s_k, Ce = Ct = 1,0
  (kirjaston oletus), μ1 harja- ja pulpettikatolle SFS-EN 1991-1-3 §5.3.2 taulukon 5.2 mukaan: 0° ≤ α ≤ 30° → 0,8;
  30° < α < 60° → 0,8 · (60 − α) / 30; α ≥ 60° → 0 (tasakatto α = 0 → 0,8). Status `preliminary`: vain kinostumaton
  tapaus, ei kinostumia, lumiesteitä, epäsymmetristä kuormaa eikä mitoitusta. Pyöristys μ1 4 desimaalia, s 3 desimaalia.
  Näkyy varoituksena `ROOF_SNOW_LOAD_PRELIMINARY`. s_k puuttuu → `SNOW_LOAD_UNKNOWN` kuten ennen.
- **Ristikkovalmistajalle** jokainen `trusses[]`-rivi saa `ground_snow_load_kn_m2` ja `roof_snow_load_kn_m2`;
  tilausluonnoksen `truss_order[]` ja `snow_load`-lohko välittävät ne (ks. docs/API.md).

### NR-ristikot (sääntötarkistus, ei mitoitusta)

Rakennekirjaston `truss_rules` (lähde: Rakennustieto, *Naulalevyrakenteiden suunnitteluohje* v1.0, 25.3.2024).
Jokainen `trusses[]`-rivi täydennetään: `type_name_fi` (harjaristikko / pulpettiristikko / tasakattoristikko),
`min_thickness_mm`, `min_chord_height_mm`, `min_web_height_mm` jännevälin L mukaan (raja L ≤ arvo → rivin arvo),
`height_mm` = luonnoskorkeus (kattolinjan nousu alapaarteen tasosta harjalla: harja (L/2)·tan α, pulpetti L·tan α,
tasakatto `null`) ja `two_part` (≤ 3 300 → false, 3 300–3 800 → null = valmistaja ratkaisee, > 3 800 → true).
Varoitukset/infot ks. Issuet; **mikään NR-sääntö ei estä luonnosta**, ja `STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER` +
`STRUCTURE_SIZING_REQUIRED` estävät tuotannon kuten ennen. Pukkiristikko (nimetty ohjeessa) näkyy vain kaksiosaisuuden
huomautuksessa; geometriaa ei mallinneta. Saksi- ja ullakkoristikoita ei ole (julkista lähdettä ei tarkistettu, OQ-ST-008).
Puuttuva `truss_rules` → kentät `null`, ei NR-issueita (arvoja ei keksitä).

### Määrät ja kustannukset

`StructureResult.materials` = materiaaliluettelo ja hankinnan syöte (`create_purchase_order_draft`: `structural_lines`,
`truss_order`, huomautus "ei Vaaran toimitukseen"). Ryhmät `roof` (CostLine.category `roof_structure`) ja
`columns_beams` (`structural_members`). Hinnat `pricing.json` → `structure` (ESIMERKKIHINNAT, `is_example: true`):
`sawn_jm[poikkileikkaus]` €/jm, `glulam_m3[materiaali]` €/m³, `trusses[gable|mono|flat]` €/kpl jännevälikaistoittain
(`max_span_mm`; viimeinen kaista `price: null` = tarjouksella), `connectors` €/kpl, `sheathing` €/m² tai €/jm, `underlay`
€/m². Organisaation hinnasto ilman `structure`-osiota → tiedoston esimerkkiosio, rivit merkitään "ESIMERKKI-oletushinta".
**Ei tuplalaskentaa:** kun katon kantava rakenne hinnoitellaan omina riveinään (system ≠ none ja osia on), katon
€/m²-rivi käyttää hintaa `items.roof_excl_structure` (esimerkki 57 €/m² = 95 − 38; puuttuessa koodin esimerkkioletus,
merkitty). `system = none` tai ei rakennetta → `items.roof` kuten ennen.

### Työkalut

| Työkalu | Argumentit | Huom. |
|---|---|---|
| `set_roof_structure` | `system`, `spacing_mm?` (300–2400), `member_section?`, `ridge_section?`, `purlin_section?`, `sheathing?`, `underlay?`, `snow_load_kn_m2?` + `snow_load_source?` (yhdessä), `snow_load_country?` (ISO-2; oletus projektin maa) | järjestelmän vaihto palauttaa järjestelmäkohtaiset kentät oletuksiin (laudoitus, aluskate ja lumikuorma säilyvät); ristikoille ei poikkileikkauksia; orret eivät tasakatolle; poikkileikkauksen `uses` tarkistetaan |
| `add_column` | `x_mm, y_mm, section_id` (uses column), `base_z_mm?`=0, `height_mm?`, `purpose?`, `id?` | id `C<n>` |
| `add_beam` | `start, end, section_id` (uses beam), `top_z_mm?`, `support_ids?` (pilarit/seinät, ≤ 10), `purpose?`, `id?` | pituus 100–30 000 mm; id `B<n>` |
| `update_structural_member` | `member_id` + pilarin (`x_mm, y_mm, base_z_mm, height_mm, section_id, purpose`) tai palkin (`start, end, top_z_mm, section_id, support_ids, purpose`) kentät | muu kenttä → VALIDATION_ERROR; generoituja `RS-…`-osia ei muuteta (NOT_FOUND) |
| `remove_structural_member` | `member_id` | pilari poistetaan myös palkkien tuista |

Avoin sivu (katos): `remove_wall` + `allow_exterior: true` + `keep_roof_outline: true` tallentaa ennen ensimmäistä
poistoa suorakulmaisen rungon ulkoääriviivan katon siiveksi `A` (`roof.wings`), jolloin katto ja kattorakenne
lasketaan edelleen; ei-suorakulmainen runko ilman siipiä → `VALIDATION_ERROR`. Avoin sivu tuetaan pilareilla ja
palkilla (`purpose: open_space`) → `OPEN_SIDES_BY_DESIGN` (info) `EXTERIOR_PERIMETER_OPEN`-varoituksen sijaan.
`set_roof_type` sai valinnaisen `gable_logs`-kentän (false = päädyt eivät ole hirttä, esim. avoin katos).

Rajat: 60 pilaria, 60 palkkia (`LIMITS`). Lukitus: `Column.locked`/`Beam.locked`, `locked_fields`-polut
`columns[C1]`, `beams[B1]`, `roof.structure`; `Roof.locked` lukitsee myös kattorakenteen. `create_building` poistaa
pilarit ja palkit (sijainnit vanhaan runkoon), kattorakenteen järjestelmä säilyy.

## Pohjamallit (`logengine/templates.py`)

Muokattavat lähtöpohjat, jotka rakennetaan VAIN olemassa olevilla validoiduilla työkaluilla (`create_building`,
`set_roof_type`, `set_roof_structure`, `add_interior_wall`, `create_room`, `add_door`, `add_window`, `add_terrace`, `add_fixture`,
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
| `katos` | Katos (avoin, hirsinen takaseinä) | outbuilding | katos-huone (alue); takaseinä hirttä, etusivu ja päädyt avoimia; pilarit `C1…` moduulijaolla + palkki `B1` (open_space); ristikot | width 7200 (4800–14400), depth 4800 (2400–7200), **askel 2 400**; korkeus 2600 (2400–3200), kaltevuus 20° (10–35), roof_type gable/flat (tasakatto vain depth ≤ width); profiili 134 × 210 |
| `varasto` | Varasto (moduulimitoitus) | storage | varasto; pariovi | width 4800 (2400–9600), depth 2400 (2400–4800), **askel 2 400**; door_width 1500 (1000–2400), korkeus 2400 (2200–3000), kaltevuus 20°; profiili 134 × 210; parret |
| `konehalli` | Pieni konehalli / autotallihalli | garage | halli; halliovi etupäädyssä, sivuovi, 2 ikkunaa; ristikot | width 7200 (4800–12000), depth 9600 (7200–14400), **askel 2 400**; door_width 3000 (2400–4000), door_height 3000 (2100–3000, ≥ 400 mm seinän yläpinnasta), korkeus 3600 (3400–4200), kaltevuus 20° (10–35) |
| `saunamokki-kylpytupa` | Saunamökki kylpytuvalla | sauna | tupa (jos ≥ 1 800 mm), kylpytupa (pesuhuone), löylyhuone; XXL: eteinen 1 500; kiuas, piippu, laude, laudeikkuna; terassi | `size` M/L/XL/XXL (oletus L → 6800 × 2200), width 4000–10000, depth 2200–3200, sauna_width 2200 (1800–2600), wash_width 2000 (1600–2800), `own_entrance` no/yes, terrace_depth 1500 (0–2500), korkeus 2400 (2200–2800), kaltevuus 25°; profiili 134 × 210 |
| `saunamokki-oma-sisaankaynti` | Saunamökki tuvalla ja saunan omalla sisäänkäynnillä | sauna | tupa, pesuhuone, löylyhuone; kaksi ulko-ovea etusivulla | `size` M/L/XL/XXL (oletus L → 7100 × 2800), width 6000–10000, depth 2400–4000, sauna_width 2200, wash_width 1500 (1400–2400), terrace_depth 1500 |
| `saunamokki-monitoimi` | Saunamökki monitoimitilalla ja terassilla | sauna | monitoimitila, pukuhuone ja pesu, löylyhuone; sisäänkäyntiterassi | `size` M/L/XL/XXL (oletus L → 6500 × 3000), width 6000–10000, depth 2600–4000, wash_width 1400 (1400–2000), `own_entrance`, terrace_depth 2400 (0–3500) |
| `pihasauna-kuisti` | Pihasauna kuistilla | sauna | löylyhuone; kuisti = terassi edessä | width 2400 (2200–3200), depth 2400 (2200–3200), terrace_depth 1200 (0–2000), korkeus 2300, kaltevuus 12°, roof_type shed (oletus) |
| `pihasauna-pukuhuone` | Pihasauna eristetyllä pukuhuoneella | sauna | pukuhuone (ovi 700), löylyhuone | width 3900 (3700–5000), depth 2400 (2400–3200), sauna_width 1900 (1800–2200), terrace_depth 0 (0–2000), kaltevuus 12°, roof_type shed |
| `aitta-makuuhuone` | Aitta makuuhuoneella | outbuilding | oleskelu + makuuhuone (jos mahtuu), muuten yksi tila; terassi | `size` S/M/L/XL/XXL (oletus L → 5200 × 3600), width 3000–8000, depth 2400–5000, bedroom_width 2300 (2000–2800), terrace_depth 1200 |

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
params[{name, label, kind number|choice|profile, default, min, max, unit, step? | choices}], preview{area_m2 (ulkomitoin),
area_basis, rooms, width_mm, depth_mm, shape, features, terrace_m2?}}], unsupported[]}` (`ops.run_list_templates(args)`).
`create_from_template` (mutate; `template_id`, `name?`, `width_mm?`, `depth_mm?`, `target_wall_height_mm?`,
`roof_pitch_deg?`, `roof_type?`, `profile_id?`, `terrace_depth_mm?`, `sauna_width_mm?`, `sauna_depth_mm?`,
`wet_width_mm?`, `wash_width_mm?`, `bedroom_width_mm?`, `main_depth_mm?`, `wing_width_mm?`, `door_width_mm?`,
`door_height_mm?`, `heater_type?`, `size?`, `own_entrance?`, `panorama_width_mm?`, `bath_depth_mm?`): korvaa rakennuksen kuten `create_building` (säilyttää id:n, valmistajan, `locked_fields`in ja
`finish`in); mallille kuulumaton parametri → `VALIDATION_ERROR`; lukitut kohteet → `LOCKED_FIELD` ilman vahvistusta.

**Moduulimitoitus (katos, varasto, konehalli).** Vieskan Elementin hallien ja katosten tapaan leveys ja syvyys
2 400 mm:n askelin: `TemplateParam.step` (näkyy `list_templates`- ja konfiguraattorin `params[].step`-kentässä; muilla
malleilla ei kenttää / konfiguraattorissa 100). Arvon on oltava `min + k · step` (toleranssi 0,5 mm), muuten
`VALIDATION_ERROR` ("ei ole moduulijaon mukainen", `loc` = parametri). Hinnat ovat omia esimerkkihintoja
(`pricing.json`), ei Vieskan hintoja. Katos rakennetaan työkaluilla `create_building` → `set_roof_type(gable_logs=false)`
→ `remove_wall(keep_roof_outline)` × 3 → `update_wall` (takaseinä ulkomittaan 0…W) → `add_column` × n → `add_beam` →
`create_room`; pilari- ja palkkipoikkileikkaus ja pilariväli rakennekirjaston `system_defaults.open_side`-oletuksista
(puuttuu → `VALIDATION_ERROR`). Katoksen jäykistys, pilarien perustukset ja palkin mitoitus vaativat
rakennesuunnittelijan (`STRUCTURE_SIZING_REQUIRED`). Pulpettikattoa ei tarjota katokselle: yksi räystäsjohde (takaseinä)
ei saa korotusta pulpettisäännöllä (R-10b), joten parsien tuenta jäisi virheelliseksi.

**Ei tuettu: grillikota.** 6-/8-kulmainen kota vaatii vinoja seiniä, viistonurkkia ja aumakaton; moottori tukee vain
akselinsuuntaisia seiniä, joten mallia ei ole (`list_templates.unsupported`).

### Vertailumalleja vastaavat pohjamallit ja kokoluokat (2026-12-13)

Omistajan pyynnöstä mallistoon lisättiin kuusi **omaa** parametrista pohjamallia, jotka vastaavat kokoluokaltaan ja
tilaohjelmaltaan Tervaksen mallistoa (tervas.fi). Malleissa ei käytetä Tervaksen kuvia, piirustuksia, hintoja eikä
tavaramerkkejä nimissä; hirret ovat VAARA-profiileja ja hinnat omia esimerkkihintoja (`pricing.json`). Lähde ja
vertailumalli kirjataan kenttään `Template.reference` (näkyy `list_templates`- ja konfiguraattorin `templates[].reference`-
kentässä), esim. "Vastaa kokoluokaltaan Tervas Teno -sarjaa (M 9,5 / L 15,0 / XL 19,1 / XXL 24,8 m², …), tervas.fi,
haettu 2026-12-13".

**Kokoluokat ovat parametri** `size` (`TemplateParam kind=choice`), ei erillisiä malleja. `SizeVariant` (`Template.variants`,
`describe()` → `{id, width_mm, depth_mm, area_m2, reference_model, reference_area_m2, depth_source, status:
"preliminary"}`): leveys johdetaan vertailualasta ja runkosyvyydestä `width = round(area · 10⁶ / depth / 100) · 100`
(ulkomitat; vertailualan perusta – sisä- vai ulkomitta – on avoin, OQ-TPL-001). Runkosyvyys on lähteestä vain
Teno-sarjalle, muille **oletus** (`depth_source` kertoo). Jos `width_mm`/`depth_mm` annetaan erikseen, ne voittavat
kokoluokan mitat (vain annettu mitta).

| id | Vastaa (kokoluokka) | Kokoluokat → ulkomitat (mm), vertailuala m² |
|---|---|---|
| `saunamokki-kylpytupa` | Tervas Teno | M 4300 × 2200 (9,5) · L 6800 × 2200 (15,0) · XL 8000 × 2400 (19,1) · XXL 9500 × 2600 (24,8); syvyys lähteestä |
| `saunamokki-oma-sisaankaynti` | Tervas Naruska | M 6100 × 2600 (15,8) · L 7100 × 2800 (19,8) · XL 7600 × 3200 (24,2) · XXL 8900 × 3600 (32,2); syvyys oletus |
| `saunamokki-monitoimi` | Tervas Nellim (ja Sevetti) | M 6000 × 2800 (16,8) · L 6500 × 3000 (19,6) · XL 7300 × 3400 (24,9) · XXL 7200 × 3400 (24,4); syvyys oletus |
| `pihasauna-kuisti` | Tervas Havu / Naava | 2400 × 2400 (5,7), mitat johdettu |
| `pihasauna-pukuhuone` | Tervas Lastu | 3900 × 2400 (9,3), mitat johdettu |
| `aitta-makuuhuone` | Tervas Lokka | S 3500 × 2400 (8,3) · M 4400 × 3600 (15,8) · L 5200 × 3600 (18,7) · XL 6500 × 4400 (28,4) · XXL 6800 × 4400 (29,9); syvyys oletus |

Tilat jaetaan lännestä itään täyden syvyyden viipaleiksi (väliseinät W5…); löylyhuone on itäpäädyssä: kiuas
takanurkassa, laude itäseinällä ja **laudeikkuna** `O9` (1000 × 400) itäseinälle `place_window(bench_window=true)`-
työkalulla. `own_entrance = yes` lisää saunaosalle oman ulko-oven. Terassin katos on valittavissa (schema 1.6,
`terrace_roof`, ks. "Katettu terassi"); suljettua kuistia ei mallinneta (OQ-TPL-002). Smart-
malleja ei tehty (valmistaja selvittämättä).

### Vertailumallisto 2: Smartia ja Salvos (2026-12-13)

Kuusi omaa parametrista mallia, jotka vastaavat kokoluokaltaan ja tilaohjelmaltaan Smartian (smartia.fi) ja Salvoksen
(salvos.fi) julkisia malleja. Valmistajien ja mallien nimet vain `reference`-kentässä ja kokovariantin
`reference_model`-kentässä; nimissä ja kuvauksissa ei tavaramerkkejä. Seinät aina VAARA-profiileja. Kokovariantit
(`size`, `_named_variants`: kuten `_variants`, mutta vertailumallin nimi kokoluokittain) ovat johdettuja luonnosmittoja
(`status: preliminary`); kaikkien runkosyvyys on **oletus** (OQ-TPL-004, -005).

| id | Nimi | Huoneet | Kokoluokat → ulkomitat (mm), vertailuala m² | Muut parametrit |
|---|---|---|---|---|
| `pihasauna-panoraama` | Pihasauna panoraamaikkunalla ja pikkutuvalla | pikkutupa (jos ≥ 1 300 mm) + löylyhuone; S: vain löylyhuone | S 3100 × 2600 (8,0 Aava 8) · M 3800 × 2600 (10,0 Aava 10) · **L** 5000 × 2600 (13,0 Aava 13/4C) | width 3000–6000, depth 2400–3200, sauna_width 2000 (1700–2400), `panorama_width_mm` 1400 (800–1800; rajataan löylyhuoneeseen 300 mm nurkista, yksihuoneisessa myös oven tila), terrace 0 (0–2500), korkeus 2300, kaltevuus 9° (5–25), **pulpetti** (korkea räystäs edessä) / harja; 134 × 210 |
| `pihasauna-tupa` | Pihasauna tuvalla ja kesäkeittiöllä | tupa ja kesäkeittiö, pesuhuone, löylyhuone (laudeikkuna) | S 6000 × 2600 (15,5) · M 6300 × 2800 (17,5) · **L** 6700 × 3000 (20) · XL 7700 × 3200 (24,5) · XXL 8200 × 3600 (29,5) | width 6000–10000, depth 2600–4000, sauna_width 2000, wash_width 1500 (1400–2400), `own_entrance`, terrace 1500 (0–3000); 134 × 210 |
| `hirsihuvila-parvi` | Hirsihuvila korkealla harjalla (parvivaraus) | olohuone ja keittiö, kylpyhuone, makuuhuone; L/XL: makuuhuone 2 länsipäädyssä | S 6400 × 5000 (32) · **M** 7600 × 5600 (42,6) · L 9000 × 6200 (55,5) · XL 9500 × 6600 (62,5) | width 6200–11000, depth 4800–7200, bedroom_width 2600 (2200–3600), `bath_depth_mm` 2000 (1600–2800), terrace 2000, korkeus 2700, kaltevuus 38° (25–45), vain harjakatto; 202 × 260. Parvi `loft` (oletus kyllä) + polviseinä `knee_wall_mm` 0–1200 (schema 1.6, "Parvi ja 1,5-kerros") |
| `minisauna` | Minisauna | pukuhuone (jos ≥ 1 300 mm) + löylyhuone (laudeikkuna); S: vain löylyhuone | S 2500 × 2400 (6) · **M** 3800 × 2400 (9) · L 4200 × 2600 (11) | width 2400–5000, depth 2200–3200, sauna_width 1900 (1700–2200), terrace 0 (0–2000), harja / pulpetti; 134 × 210. Ei lupavapausväitettä (OQ-TPL-008) |
| `saunamokki-tupakeittio` | Saunamökki tupakeittiöllä ja kylpyhuoneella | [makuuhuone, jos tupakeittiölle jää ≥ 2 800 mm] tupakeittiö, kylpyhuone ja WC (etelä), löylyhuone (pohjoinen, laudeikkuna) | S 6600 × 4400 (29) · **M** 8000 × 4000 (32) · L 8600 × 5000 (43) | width 6000–11000, depth 3800–6000, wet_width 2200 (1800–2800), sauna_depth 1900 (1800–2200), bedroom_width 2400 (2200–3200), terrace 1500; 134 × 210 |
| `vapaa-ajan-asunto-3mh` | Vapaa-ajan asunto, kolme makuuhuonetta | olohuone ja keittiö, kylpyhuone, makuuhuone (itä), makuuhuoneet 2 ja 3 (länsi) | S 10100 × 7200 (73) · **M** 10800 × 7600 (82) · L 11300 × 8000 (90) | width 9700–12000, depth 6600–8400, bedroom_width 3000 (2600–3500), `bath_depth_mm` 2200 (1800–2800), terrace 2500 (0–3500), kaltevuus 27°; 202 × 260; **ristikot** |

Panoraamaikkuna on `O9` löylyhuoneen etuseinällä (W1), sijoitettu `place_window(bench_window=true)`-työkalulla (alareuna
ylin laude + 200 mm, kiuas luoteisnurkassa). Uudet `create_from_template`-parametrit: `panorama_width_mm`,
`bath_depth_mm`. Testit: `tests/test_geometry_templates_ref2.py` (kaikki kokoluokat ilman virheitä ja
sijoitusvaroituksia, determinismi, nimet ilman tavaramerkkejä, kokoluokkien huonejako, virheelliset parametrit) sekä
yleiset parametrirajatestit (`test_geometry_templates.py`).

### Saunan lauteet ja ikkunat (`logengine/sauna.py`, `ops.py`)

**Laudemuodot** (`Fixture.params.shape`, luonnosgeometria, status simulated; mitat ja tasot tuotteesta tai säännöistä):

| Muoto | Geometria | Osat (`parts[].id`) |
|---|---|---|
| `straight` | tasot takaseinästä eteen: taso k on vyöhyke [a₍ₖ₋₁₎, aₖ], aₖ = `depth_mm` + k · `lower_depth_mm` | `T1…Tn` |
| `l_shape` | kuten suora + siipi sivuseinällä (`wing_side` left/right lauteen paikallisessa kehyksessä), siiven pituus `wing_length_mm` takaseinästä; tasot porrastuvat myös siivessä, osat eivät mene päällekkäin | `Tk`, `TkL`/`TkR` |
| `u_shape` | siivet molemmilla sivuilla | `Tk`, `TkL`, `TkR` |
| `stepped` | `tiers` sisältää askelman: istuintasoja `max(1, tiers − 1)` + askelma (`bench_step`, syvyys `step_depth_mm`, nousu tuotteen `step_rise_range_mm`-keskiarvo tai sääntö) | `Tk`, `S1` |

L/U-muodon pohjaprojektio on monikulmio (`footprint`); suorakaiteet (`parts_rects`) käytetään törmäys- ja
suojaetäisyystarkistuksissa (`BENCH_HEATER_CLASH`, `BENCH_HEATER_CLEARANCE`, `FIXTURE_OVERLAP`). Virheellinen muoto →
warning `BENCH_SHAPE_INVALID` ja suora piirto (siipi < tasojen syvyys + 100 mm; U: pituus < 2 · syvyys + 300 mm);
askelma liian matalalla → info `BENCH_STEP_SKIPPED`.

**`set_sauna_bench`** (mutate): vain akselinsuuntainen suorakaidehuone (muuten `VALIDATION_ERROR`). Tuote oletuksena
kirjaston `generic-<shape>` (jos on), muuten nykyinen. Korvaa huoneen nykyisen lauteen säilyttäen tunnisteen (tai luo
uuden). Seinä: annettu, muuten nykyisen lauteen seinä, sitten järjestys e, w, n, s; L-siiven puoli: annettu, muuten
left → right; siiven pituus pisin mahtuva 50 mm:n askelin. Tasot: annettu, muuten tuotteen oletuksesta alaspäin 1:een
(oletus 2). Ehdot: laude huoneen sisällä 5 mm:n välyksellä, ei kiukaan pohjaprojektion + tuotteen suojaetäisyyksien
alueella (vain tunnetut arvot). Mikään ei mahdu → `VALIDATION_ERROR`, jonka viesti kertoo syyt (esim. "laude seinällä e
olisi kiukaan suojaetäisyyden sisällä"). Kiinteät tuotetiedot vain kirjastosta; muodot ovat luonnoksia.

**`place_window`** (mutate): ikkuna vain ulkoseinälle; `room_id` rajaa seinän osuuden huoneen kohdalle (huoneen oltava
seinän vieressä). Sijainti: keskeltä ±50 mm:n askelin (enintään 40 askelta suuntaansa), ensin tiukka kierros (ei
`OPENING_NEAR_JOINT`), sitten väljä; muut aukkojen säännöt kuten `add_window`. `bench_window = true`: löylyhuone
päätellään, oletuskoko 1000 × 400, alareuna = ylin laude + 200 mm (`prepare().fittings`), ja lauteen kohtaa
yritetään ensin. Ei paikkaa → `VALIDATION_ERROR` (`details[0].type = "no_free_position"`). Ikkunan poisto =
olemassa oleva `remove_opening`; ovia ja ulkoseiniä ei voi poistaa konfiguraattorissa (ks. docs/CONFIGURATOR.md).

Testit: `engine/tests/test_geometry_sauna.py` (mallit ja kokoluokat, determinismi, muotojen geometria kaikissa
kierroissa, validointi, työkalut, laudeikkuna, §17-testirakennuksen hash ennallaan).

## Tontti ja sijoittelu (schema 1.5, `geometry/site.py`)

CLAUDE.md §8 "myöhemmin"-osuus luonnostasolla. **Ei määräystenmukaisuustarkastusta**: tarkistukset ovat varoituksia vain
käyttäjän syöttämiä rajoja vasten; ohjelma ei keksi kaava-, etäisyys- tai paloturvallisuusarvoja. Jokaisessa SITE_*-issuessa
ja asemapiirroksessa on leima "ei määräystenmukaisuustarkastus".

### Monirakennusratkaisu (valinta ja perustelu)

Nykyinen malli: projekti = yksi `BuildingSpec`, jota versioidaan (`ProjectVersion.spec`), ja kaikki työkalut, kumoa/palauta,
lukitukset ja hyväksyntöjen mitätöinti toimivat sen päällä. **Valittu ratkaisu (pienin turvallinen):** tontti tallennetaan
projektin speksiin kenttään `BuildingSpec.site` (tämän projektin rakennus = päärakennus `main`), ja muut saman tontin
rakennukset (sauna, autotalli …) ovat `site.buildings[]`-massamalleja (ääriviiva + sijainti + korkeus + kerrosluku).
Rakennuksen voi kopioida toisesta saman organisaation projektista (`add_site_building.linked_project_id`): palvelin kopioi
ääriviivan ja korkeuden **tilannekuvana** speksiin. Perustelut:
- Ei uusia tauluja eikä migraatiota; versiointi, tapahtumaloki, kumoa/palauta ja lukitus toimivat sellaisinaan.
- Determinismi: malli riippuu vain speksistä ja kirjastosta (ei toisen projektin elävästä tilasta) → spec_hash kattaa kaiken.
- Hirsirakennukset pysyvät omina projekteinaan (omat hirret, tarjoukset, tuotanto); tontilla niitä edustaa massamalli.
Hylätyt vaihtoehdot: (a) useita täysiä `BuildingSpec`-rakennuksia yhdessä projektissa – muuttaisi kaikki työkalut, tarjoukset,
tilaukset ja tuotannon monirakennustietoisiksi; (b) erillinen tonttitaulu, johon projektit linkitetään – vaatii migraation,
oman versioinnin ja kumoamisen sekä projektien välisen invalidoinnin. Linkitetyn kopion päivitys (resync) on avoin (OQ-SITE-006).

### Tietomalli (`model.py`)

| Kenttä | Kuvaus |
|---|---|
| `site.boundary`, `boundary_source` | Tonttiraja monikulmiona (mm, tontin paikallinen koordinaatisto), lähde vapaana tekstinä |
| `site.north_deg` | Todellisen pohjoisen suunta asteina myötäpäivään tontin +y-akselista (0 = D-003) |
| `site.latitude_deg`, `longitude_deg` | Valinnainen sijainti (auringon suunta käyttöliittymässä) |
| `site.building_areas[]` | Rakennusalat `{id BA<n>, polygon, label}` (käyttäjän piirtämät) |
| `site.rules` | `building_rights_m2` (k-m²) + `building_rights_source`, `min_boundary_distance_mm`, `min_building_distance_mm`, `fire_distance_mm`, `max_floors`, `max_height_mm`, `notes` (kaavamääräykset tekstinä), `source`, `status = user_entered`. None = ei annettu → ei tarkisteta |
| `site.terrain` | Luonnos: `points[{x, y, z_mm}]` (IDW, p = 2) tai `slope_pct` + `slope_direction_deg` (atsimuutti, johon maasto laskee) |
| `site.placement` | Päärakennuksen sijainti: tontti = R(`rotation_deg`, vastapäivään) · paikallinen + (`x_mm`, `y_mm`) |
| `site.buildings[]` | Muut rakennukset `{id SB<n>, name, kind residential\|sauna\|garage\|storage\|other, outline, x_mm, y_mm, rotation_deg, height_mm, floors, linked_project_id}` |

Yhteensopivuus: `site = None` poistetaan kanonisesta JSONista → vanhat hashit, golden-malli ja §17-malli ennallaan.
Speksin oletusversio pysyy 1.4:nä; `effective_schema_version` = 1.5 vain, kun `site` on asetettu. `GeneratedModel.site`
(`SiteResult`) jätetään serialisoinnista pois, kun None. Tontin muutos muuttaa spec_hashin (tarjoukset vanhenevat) ja palauttaa
suunnitelman tilaan draft kuten muutkin muutokset (konservatiivinen; avoin OQ-SITE-007). `create_building` ja
`create_from_template` säilyttävät tontin.

### Tulos `GeneratedModel.site`

`disclaimer`, `north_deg`, `boundary_area_m2`, `boundary_perimeter_mm`, `boundary_valid`, `buildings[]` (tontin koordinaatein:
`polygon` = ulkoseinien ulkopinnat, `footprint_area_m2`, `floors`, `floor_area_m2`, `height_mm` (harja z = 0:sta),
`inside_boundary`, `inside_building_area`, `boundary_distance {a, b, distance_mm}`, `terrain_min/max_z_mm`), `distances[]`
(rakennusparit, lyhimmät pisteet mittaviivoja varten), `floor_area_total_m2`, `floor_area_method`, `floor_area_status =
simulated`, `building_rights_m2`, `building_rights_used_pct`.

Päärakennuksen ääriviiva: tason 0 ulkoseinien ulkopinta (`exterior_loop`); avoimella kehällä seinien rajaava suorakaide
(`SITE_FOOTPRINT_APPROXIMATE`). Etäisyydet mitataan ulkoseinän ulkopinnasta (räystäät ja terassit eivät sisälly, OQ-SITE-005).
**Kerrosala (luonnos):** ulkoseinien ulkopintojen ala × kerrosluku, ei kaavan/määräysten lisäyksiä tai vähennyksiä (OQ-SITE-003).

### Issuet (kaikki warning/info; eivät estä generointia eivätkä tuotantoa)

warning: `SITE_BOUNDARY_INVALID`, `SITE_BUILDING_AREA_INVALID`, `SITE_BUILDING_OUTLINE_INVALID`,
`SITE_BUILDING_OUTSIDE_BOUNDARY`, `SITE_BUILDING_OUTSIDE_BUILDING_AREA`, `SITE_BOUNDARY_DISTANCE_BELOW_MIN`,
`SITE_BUILDING_DISTANCE_BELOW_MIN`, `SITE_FIRE_DISTANCE_BELOW_USER_VALUE` (vain käyttäjän `fire_distance_mm`),
`SITE_BUILDINGS_OVERLAP`, `SITE_FLOOR_AREA_EXCEEDS_RIGHTS`, `SITE_MAX_FLOORS_EXCEEDED`, `SITE_HEIGHT_EXCEEDS_LIMIT`;
info: `SITE_NOT_COMPLIANCE_CHECK` (aina), `SITE_BOUNDARY_MISSING`, `SITE_RULES_MISSING`, `SITE_FLOOR_AREA_PRELIMINARY`,
`SITE_FOOTPRINT_APPROXIMATE`, `SITE_NO_MAIN_FOOTPRINT`, `SITE_TERRAIN_HEIGHT_DIFFERENCE`; työkalun huomautus
`SITE_RULE_SOURCE_MISSING` (rakennusoikeus ilman lähdettä).

### Työkalut (`ops.py`)

`set_site_boundary`, `set_north`, `set_building_area`, `set_site_rules`, `set_terrain` (käyttäjän lähtötiedot; **ei AI:lle**),
`place_building`, `add_site_building`, `update_site_building`, `remove_site_building` (sijoittelu; AI saa ehdottaa). Rajat:
tonttiraja ja rakennusalan monikulmio ≤ 200 pistettä, rakennusaloja ≤ 10, muita rakennuksia ≤ 20, korkeuspisteitä ≤ 200,
koordinaatit ±1 000 000 mm. Lukitus `locked_fields`-polulla (esim. `site.placement`, `site.buildings[SB1]`, `site`).
Upotus ja konfiguraattori eivät saa tonttityökaluja. Argumentit: docs/API.md "Tontti".

### Asemapiirros

`GET /api/projects/{id}/export/site-plan.svg` ja `site-plan.pdf` (sekä osio `report.pdf`:ssä, kun tontti on): tonttiraja,
rakennusalat, rakennukset, lyhimmät etäisyydet, pohjoisnuoli (north_deg), mittakaava/-jana, leima ja käyttäjän rajat.

### Aurinko (käyttöliittymä, luonnos)

`apps/web/src/lib/site.ts` `sunPosition`: deklinaatio ja ajantasaus NOAA GML "General Solar Position Calculations",
atsimuutti Meeus *Astronomical Algorithms* luku 13; tarkkuus noin ±0,5°, ei taittumista. Vaatii käyttäjän leveys-/pituusasteen.

## Parvi ja 1,5-kerros (schema 1.6, `logengine/loft.py`)

Luonnostason parvi tai 1,5-kerroksen yläkerta, polviseinä ja päätykolmion aukot. Kaikki parven mitat, rakennepaksuudet ja
kynnysarvot ovat **simuloituja luonnosoletuksia** (`LoftParams`, OQ-LOFT-001). Ne eivät ole valmistajan tai viranomaisen
arvoja. Ohjelma **ei** tarkista määräystenmukaisuutta: huonekorkeus, kerrosala, poistuminen, kaide ja portaat jäävät
suunnittelijalle (`LOFT_REGULATIONS_NOT_CHECKED`). Välipohjapalkkien mitoitus kuuluu aina rakennesuunnittelijalle
(`STRUCTURE_SIZING_REQUIRED`).

### Versiointi (taaksepäin yhteensopiva)

`LOFT_SCHEMA_VERSION = "1.6"` otetaan käyttöön vain, jos jokin seuraavista on asetettu: `spec.loft`, `spec.knee_wall_mm`
tai `terraces[].roof` (`uses_loft`). Kanoninen hash-sanakirja poistaa nämä kentät, kun ne ovat `None`, joten vanhojen
speksien `spec_hash` ja tulos eivät muutu. Tulosmallin `loft` ja `terrace_roofs` jätetään pois tyhjinä (`_V12_OUTPUT_KEYS`).
Rakennekirjaston tunniste tulee hashiin myös silloin, kun parvi tai terassikatos tuottaa kantavia osia
(`uses_structure`).

### Speksi

- `BuildingSpec.knee_wall_mm` (0–2 500): polviseinä.
  - Ulkoseinien tavoitekorkeus on `target_wall_height_mm + knee_wall_mm`, ja kerrat pyöristyvät kuten ennenkin
    (`WALL_HEIGHT_ROUNDED` mainitsee polviseinän).
  - `WallLayout.ground_top` = alakerran korkeus ilman polviseinää.
  - Ulkoseiniin liittyvät väliseinät rajataan isäntäseinän `ground_top`-korkeuteen. Väliseinät jäävät siis alakertaan.
  - Päätykolmiot nousevat polviseinän päältä.
  - Info-issue `KNEE_WALL`.
- `BuildingSpec.loft: Loft`:
  - `id` (oletus `L1`).
  - `kind`: `loft` = parvi osalle pohja-alaa, avoin reuna ja kaide; `half_storey` = yläkerta koko sisäalalle.
  - `side`: `start` tai `end` = harjan suuntainen pääty; `full` = koko sisäala.
  - `depth_mm`: syvyys päätyseinän sisäpinnasta.
  - `floor_z_mm`: puuttuessa = alakerran ulkoseinien `ground_top` + lattiarakenne.
  - `joist_section` ja `joist_spacing_mm`: oletukset tulevat rakennekirjaston `system_defaults.joists`-kohdasta.
  - `floor_build_up_mm`, `roof_build_up_mm`, `railing`, `railing_height_mm`.
  - `access: LoftAccess` (`ladder`/`stair`, keskipiste ja mitat x/y-suunnassa).
  - `rooms: list[Room]` ja `locked`.

### Geometria

- **Kehys:** u kulkee harjan suuntaan ja v poikittain (`interior_frame`). Parven alue on ulkoseinien sisäpintojen
  suorakaide, joka rajataan u-suunnassa `side`- ja `depth`-arvoilla. Avoimet reunat (`open_edges`) ovat ne parven
  reunat, jotka eivät ole seinää vasten.
- **Korot:**
  - `ground_storey_top_z_mm` = alakerran ulkoseinien `ground_top`.
  - `joist_top_z_mm` = vasojen yläpinta.
  - `floor_z_mm` = lattiapinta.
  - `wall_top_z_mm` = kattolinjan taso (D-009).
  - `knee_height_above_floor_mm` = seinän yläpinta − lattia.
- **Vapaa korkeus:**
  - Jokainen kattolape rajataan parven suorakaiteeseen.
  - Lappeen alapinta = kattolinja − `roof_build_up_mm / cos(kaltevuus)`.
  - Vyöhyke ≥ h rajataan puolitasolla `z_alapinta − floor_z ≥ h` (Sutherland–Hodgman).
  - Kulkuaukon ala vähennetään.
  - Kynnykset ovat 1 500 ja 2 200 mm (luonnos).
  - `usable_area_m2` = ala ≥ 1 500 mm; `full_height_area_m2` = ala ≥ 2 200 mm.
  - `clear_height_max_mm` = suurin vapaa korkeus parven alueella.
  - Analyyttinen tarkistus on testissä `test_geometry_loft.py`.
- **Kaiteet:** avoimille reunoille. Tikkaiden tai portaan kohdalle jätetään aukko (`railing_gap_mm`).
- **Kulkuaukko:**
  - Varauksen parven sisäpuolinen osa on välipohjan reikä (`access.hole`).
  - Vasat katkaistaan, ja aukon reunoille tulevat vaihtopalkit (`trimmer`) ja vaihtosidepalkit (`header`).
  - Itse tikkaita tai porrasta ei mallinneta.
- **Huoneet:** parven huoneiden on oltava parven alueella; muuten `LOFT_ROOM_OUTSIDE`. Pinta-alat ovat tuloksessa
  `loft.rooms`.

### Kantavat osat (`structure.py`, source `loft`)

Osat syntyvät rakennekirjaston poikkileikkauksista, ja kaikilla on status `simulated`.

| Tunniste | Osa | Huomio |
|---|---|---|
| `LF-{L}-J01…` | Vasa (`floor_joist`) | k-jaolla v-suunnassa; tukipituus 100 mm kummassakin päässä (luonnos) |
| aukon reunojen vasat | Vaihtopalkki (`trimmer`) | |
| `LF-{L}-H1/H2` | Vaihtosidepalkki (`header`) | |
| `LF-{L}-C{h}{i}` | Katkaistu vasa | |
| `LF-{L}-RL{n}` | Kaide (`railing`) | piirtomitat 45 × 95, ei poikkileikkausta |

Lisäksi muodostuu misc-materiaalit `loft_flooring` (m²) ja `loft_railing` (jm). Materiaaliryhmä on `loft`, ja kustannusten
lähdeluokka on `loft_structure`. Hinnat tulevat `pricing.json` → `structure.misc`-kohdasta (`is_example: true`). Jos
organisaation hinnastossa ei ole misc-rivejä, käytetään tiedoston esimerkkiriviä, jonka nimessä on merkintä
"ESIMERKKI-oletushinta".

### Päätykolmion aukot (sääntö R-10c, luonnos)

Kun schema 1.6 on käytössä, ikkuna saa olla seinän yläpinnan yläpuolella päätykolmiossa tai pulpettipäädyssä, jos se
mahtuu kattolinjan alle niin, että aukon yläpuolelle jää vähintään yksi hirsikerta molemmissa reunoissa. Tämä tuottaa
info-issuen `OPENING_IN_GABLE`.

- Hirsien generoija jakaa päätykolmion kerrat aukon kohdalta (`split_by_openings`).
- Ilman 1.6-kenttiä vanha sääntö pätee: aukko seinän yläpinnan yläpuolella on virhe.
- Liitosalueiden läheisyystarkistus ohittaa päätykolmion aukolle ne liittyvät seinät, jotka päättyvät aukon alareunan
  alapuolelle.
- `sill_mm`-yläraja on nostettu 3 000 → 8 000 mm (`add_window`, `update_opening`).

### Issuet

| Koodi | Taso | Selitys |
|---|---|---|
| `LOFT_NO_BUILDING` | warning | ei ulkoseiniä tai sisäala liian pieni |
| `LOFT_DEPTH_DEFAULT` | info | syvyys oletuksesta |
| `LOFT_DEPTH_CLIPPED` | warning | syvyys rajattu sisäpituuteen |
| `LOFT_BELOW_INTERIOR_WALLS` | warning | käyttäjän lattiakorko on väliseinien yläpinnan alapuolella |
| `LOFT_ACCESS_OUTSIDE` | warning | kulkuaukko ei osu parven reunaan tai alueelle |
| `LOFT_STAIR_OPENING_RAILING` | info | porrasaukon reunakaide on suunnittelijan asia |
| `LOFT_ACCESS_MISSING` | warning | ei kulkua |
| `LOFT_RAILING_MISSING` | warning | avoin reuna ilman kaidetta |
| `LOFT_NO_ROOF` | warning | ei kattoa, joten vapaata korkeutta ei laskettu |
| `LOFT_LOW_HEADROOM` | warning | suurin vapaa korkeus < 1 500 mm |
| `LOFT_ROOM_OUTSIDE` | warning | huone parven ulkopuolella |
| `LOFT_JOISTS_AT_OPENING` | warning | vasat osuvat seinän aukon kohdalle |
| `LOFT_GEOMETRY_SIMULATED` | info | |
| `LOFT_REGULATIONS_NOT_CHECKED` | info | |
| `LOFT_JOIST_POCKETS_NOT_MACHINED` | blocks_production | vasojen kolot ja tuennat hirsiin mallintamatta (OQ-LOFT-002) |
| `KNEE_WALL` | info | |
| `OPENING_IN_GABLE` | info | |

### Työkalut (`ops.py`)

- **`set_loft`**:
  - Luo tai päivittää parven (patch).
  - Oletussyvyys = max(1 200, min(sisäpituus − 600, round(0,4 · sisäpituus, −2))).
  - Validointi hylkää seuraavat:
    - syvyys, joka on suurempi kuin sisäpituus
    - `depth_mm`, kun `side = full`
    - tuntematon tai väärän käyttötarkoituksen poikkileikkaus
    - huoneet, jotka ovat parven ulkopuolella (toleranssi 50 mm)
  - `access_kind` sijoittaa kulun automaattisesti. Varaukset ovat luonnosarvoja (OQ-LOFT-003):
    - parvella (`side` = `start` tai `end`) varaus tulee alakertaan avoimen reunan eteen ja keskelle: tikkaat
      600 × 1 200, porras 1 000 × 2 800
    - `side = full`: välipohjan aukko päätyseinän ja räystässeinän nurkkaan: tikkaille luukku 700 × 1 000, portaalle
      1 000 × 2 800
  - `none` poistaa kulun.
- **`remove_loft`**: poistaa parven.
- **`set_knee_wall`**: 0 tai `null` poistaa polviseinän.
- **Lukitus:** `loft.locked` estää muutokset ilman vahvistusta. `create_building` nollaa parven ja polviseinän.

## Katettu terassi (schema 1.6, `loft.py` `_terrace_roofs`)

Valinnainen katos terassin päälle: `Terrace.roof: TerraceRoof`. Kentät:

- `type`: `extension` = päärakennuksen lappeen jatke; `shed` = oma pulpetti; `gable` = oma harja
- `pitch_deg`, `overhang_mm` (300), `eave_z_mm`
- `post_section`, `beam_section`, `rafter_section`, `post_spacing_mm`, `rafter_spacing_mm`, `locked`

Tulos on `GeneratedModel.terrace_roofs: list[TerraceRoofResult]`, jonka kentät ovat:

- `planes` ja `lines`: `TR-{T}-S1/S2`, `E1/E2`, `R1`
- `area_m2`, `plan_area_m2`, `high_z_mm`, `eave_z_mm`, `clear_height_mm`, `posts`
- `attached_side` ja `attached_wall_ids`
- `requested_type` (pyydetty) ja `type` (toteutunut)

### Toiminta

- **Liittyminen:** terassi liittyy ulkoseinään, jos sen reuna on enintään 150 mm seinän ulkopinnasta. Muuten katos
  on vapaasti seisova (`TERRACE_ROOF_FREESTANDING`), ja sen korkea reuna on omilla pilareilla.
- **`extension`:**
  - Sallittu vain räystässivulla. Räystässivu tunnistetaan pääkaton korosta ±1 mm seinäpinnasta.
  - Kaltevuus on sama kuin pääkatolla (`TERRACE_ROOF_PITCH_FROM_MAIN`). Kaltevuutta ei saa antaa.
  - Muualla moottori tekee pulpetin (`TERRACE_ROOF_EXTENSION_UNSUPPORTED`, `type = shed`). Työkalu hylkää lappeen
    jatkeen päätysivulla jo ennen generointia.
- **`shed`:** oletuskaltevuus on 14° (luonnos), ja korkea reuna on seinällä räystäslinjan alapuolella.
- **`gable`:** harja on kohtisuorassa seinään nähden.
- **Rakenneosat** (source `terrace_roof`):
  - pilarit `…P{k}`, palkit `…B` ja seinäpuu `TR-{T}-LG`
  - parret `TR-{T}-R01…` (harjakatoksessa `-S1/-S2`)
  - harjapalkki `TR-{T}-RB` ja harjapilari `TR-{T}-RP`
  - liittimet
  - Oletukset tulevat `system_defaults.open_side`-kohdasta (pilarit gl30c-140x140, palkki gl30c-115x270, k2400) ja
    `rafters`-kohdasta (c24-48x198 k900).
  - Katteen misc-rivi on `terrace_roof_cover` (m²).
  - Kustannusten lähdeluokka on `terrace_roof`.
- **Varoitukset:**
  - `TERRACE_ROOF_LOW_CLEARANCE`: vapaa korkeus palkin alla < 2 000 mm (luonnos). Tyypillistä lappeen jatkeelle
    matalalla räystäällä.
  - `TERRACE_ROOF_JUNCTION`: katoksen ja pääkaton liitos, pellitys ja vesikatto ovat suunnittelijan asia.
  - `TERRACE_ROOF_BBOX`: ei-suorakaiteinen terassi katetaan rajaavalla suorakaiteella.
  - `TERRACE_ROOF_EMPTY`.
  - `TERRACE_ROOF_SIMULATED` (info).
- **Työkalu `set_terrace_roof`:**
  - `none` poistaa katoksen.
  - Poikkileikkausten käyttötarkoitukset tarkistetaan.
  - `terraces[T].roof.locked` lukitsee katoksen.

## Käyttöliittymä (apps/web)

- **3D (`View3D.tsx`, käytössä myös konfiguraattorin `Viewer`-näkymässä):**
  - parven lattialaatta kulkuaukkoineen
  - terassikatosten lappeet ja linjat (katon näyttötila koskee myös niitä)
  - parven ja katoksen osat näkyvät aina, kattorakenne vain valinnalla
  - three.js-objekteilla ei ole data-*-attribuutteja (käytetään `userData`)
- **2D (`Plan2D.tsx` + `LoftPlan2D.tsx`):**
  - kerrosvalinta Pohjakerros / Parvi (tai Yläkerta)
  - parven tasolla alue, vapaan korkeuden vyöhykkeet ≥ 1 500 / ≥ 2 200 mm, kulkuaukko, kaiteet, huoneet ja selite
  - pohjakerroksessa parven reuna katkoviivana ja terassikatokset katon ääriviivan kanssa
- **Oikea paneeli (`LoftPanel.tsx`):**
  - parvi tai yläkerta, polviseinä ja pinta-alayhteenveto
  - terassieditorissa katoksen tyyppi, kaltevuus ja räystäs
- **Konfiguraattori:** pohjamallien parametrit `loft` (kyllä/ei), `knee_wall_mm` ja `terrace_roof`
  (ei / jatke / pulpetti / harja). Hintaryhmä `loft` näytetään vain, kun sille on rivejä.

## Pohjamallit: parvi ja terassikatos

- **`hirsihuvila-parvi` ("Hirsihuvila parvella"):**
  - Parametrit `loft` (oletus kyllä) ja `knee_wall_mm` (0–1 200).
  - `set_loft side=end`: syvyys on makuuhuoneen leveys + väliseinä, kulkuna tikkaat.
  - Päätyikkuna 800 × 800 itäpäädyssä, alareuna parven lattia + 600 mm. Jos ikkuna ei mahdu, jätetään vain merkintä.
  - Korvaa OQ-TPL-006:n tilavarauksen.
- **Kaikki pohjamallit, joilla on `terrace_depth_mm`:** parametri `terrace_roof` (oletus `none`, joten vanhat tulokset
  eivät muutu). Lappeen jatke vaihtuu pulpetiksi, jos terassi ei ole räystässivulla, ja tästä jätetään merkintä.

## Rajoitukset (vaihe 2)

- Vain akselinsuuntaiset suorat seinät, yksi hirsikerros (taso 0) + valinnainen parvi / 1,5-kerroksen yläkerta (schema 1.6, ei toista hirsikerrosta); X-liitos vain kahden väliseinän välillä.
- L/T/U: siivet aina päärungon samalta pitkältä sivulta (U) / yksi siipi (L, T); ei kiertoa muihin kulmiin kuin 90°.
- Ristipäädyn kattolaaksojen kattotuolit, laaksopalkit ja harjojen liitos ovat yksinkertaistuksia; pulpetti vain
  suorakaiteelle; aumakattoa ei ole.
- Hirret ovat suorakaiteisia (nimellinen w × h); todelliset profiilit (pontti, ura) DXF/STEP:stä myöhemmin.
- Salvosten, jatkosten ja aukkojen työstöjen mitat ovat vain paikkoja ja pituuksia; syvyyksiä ei keksitä.
- Tilavuudesta ei vähennetä työstöjä (päätykolmion viisto huomioidaan).
- Ei karapuita, tappeja, tiivisteitä eikä sähkövarauksia omina osinaan (vain merkintä aukon katkaisussa).
- Pintakäsittely: pinta-alat luonnoksia (ei nurkkaulkonemia, profiilimuotoja, sisäkattoa); käsittelykerrat ja katteen
  hukka simuloituja; katteen limitys/kiinnikkeet/listat eivät sisälly.
- Pohjamallit: yksi kerros, akselinsuuntaiset seinät; grillikota ei tuettu; terassikatos valinnainen (`terrace_roof`, schema 1.6), kuistin
  seinät eivät; vertailumallien kokoluokat ovat johdettuja (OQ-TPL-001); ovien kääntösuuntia ja kiukaan eteen jäävää
  kulkutilaa ei tarkisteta.
- Komponentit: kalusteet vain tason 0 kerroksessa; savupiipun läpivientiä katon rakenteeseen tai hormin vetoa ei
  mallinneta; lauteet suora/L/U/porras (muut tyypit suorana), ei jakkaraa eikä vinoja/kaarevia lauteita; karmin paikka seinän syvyyssuunnassa (keskellä) on luonnos.

## Alustava mitoitus (`logengine/sizing.py`, D-023)

Ohjaa luonnosta ja hintaa. Ei poista `STRUCTURE_SIZING_REQUIRED`-estettä eikä väitä määräystenmukaisuutta. Tulos: `GeneratedModel.structure.preliminary` (`PreliminaryDesign`).

- **Käynnistyy** vain, kun `roof.structure.snow_load_kn_m2` ja `wind_terrain` (`0 | I | II | III`) on annettu ja maa on FI (muuten `PRELIM_COUNTRY_UNSUPPORTED`). Ilman `wind_terrain`-kenttää kanoninen JSON ja `spec_hash` ovat ennallaan.
- **Lähtöarvot** `manufacturers/structural/preliminary_design.json` lähteineen ja statuksineen. Tiedoston tiiviste on `spec_hash`issa vain, kun mitoitus on käytössä, joten lähtöarvon muutos mitätöi hyväksynnät.
- **Kuormat:** lumi μ ≥ 0,8 (seinään liittyvä matalampi katos 1,6), tuulen puuskanopeuspaine EN 1991-1-4 (vb,0 21 m/s), oma paino oletuksena, parvella hyötykuorma. Yhdistelmät 1,35 G ja 1,15 G + 1,5 S + 1,5 · 0,6 W.
- **Tarkistukset:** palkit yksiaukkoisina (taivutus, leikkaus, hetkellinen ja lopullinen taipuma), pilarit nurjahdus. Ristikot mitoittaa ristikkovalmistaja.
- **Aukot** yli 2 400 mm ulkoseinässä: alustava liimapuinen ylityspalkki. Kuormana katto, parvi, yläpuolinen seinä, päätyseinällä orsien tukireaktiot ja seinään tukeutuva terassikatos. L/T/U-muodossa "ei laskettu".
- **Ei laskettu** (`ok: null`): osa, jonka kuormitusta ei tiedetä, esim. katoksen palkki orsikatolla. Pilari on laskematon, jos yhdenkin siihen tukeutuvan palkin kuorma puuttuu.
- **Huomautukset:** `PRELIM_MEMBER_INSUFFICIENT`, `PRELIM_OPENING_REVIEW` (warning), `PRELIM_COUNTRY_UNSUPPORTED` (info).
- **Ei mukana:** laaksojen kinostumat, noste, jäykistys, tukipaineet, kiepahdus, värähtely, palo, liitokset, perustukset ja hirsiseinien kantavuus.

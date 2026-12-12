# Geometriamoottori (T-002)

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

## Virheet

Valittu käytäntö: **generointi palauttaa aina mallin**, josta virheelliset kohteet on jätetty pois.

| Taso | Vaikutus |
|---|---|
| `error` | Kohde (seinä, aukko, kerros) ohitetaan, muu malli generoidaan. `production_blocked = True`. `strict=True` → `SpecValidationError` (sisältää `issues`). |
| `blocks_production` | Luonnostelu sallittu, tuotanto estetty (`production_blocked = True`). |
| `warning` / `info` | Ei vaikuta generointiin. |

Issue-koodit: `UNKNOWN_PROFILE`, `EFFECTIVE_HEIGHT_MISSING`, `WALL_ZERO_LENGTH`, `WALL_NOT_AXIS_ALIGNED`,
`WALL_CROSSING_UNSUPPORTED`, `DUPLICATE_ID`, `FLOOR_LEVEL_UNSUPPORTED`, `MANUFACTURER_MISMATCH`,
`OPENING_UNKNOWN_WALL`, `OPENING_OUTSIDE_WALL`, `OPENING_AT_JOINT`, `OPENING_ABOVE_WALL_TOP`, `OPENING_OVERLAP`,
`WALL_OVERLAP`, `SPLICE_NOT_POSSIBLE` (error); `EFFECTIVE_HEIGHT_SIMULATED`, `PROFILE_DATA_UNVERIFIED`,
`LOG_RULES_SIMULATED`, `EMPTY_MODEL`, `CORNER_JOINT_UNVERIFIED` (blocks_production; lohenpyrstö- ja citynurkka);
`OPENING_NEAR_JOINT`, `OPENING_NO_LOG_ABOVE`, `OPENING_ON_INVALID_WALL`, `T_JOINT_COURSE_MISMATCH`,
`CORNER_COURSE_MISMATCH`, `MULTIPLE_WALLS_AT_NODE`, `SHORT_LOG_SEGMENT`, `SPLICE_NEAR_JOINT`, `DENSITY_MISSING`,
`RAW_MATERIAL_UNKNOWN`, `ROOF_TYPE_NOT_IN_MVP`, `NO_WALLS` (warning); `WALL_HEIGHT_ROUNDED`, `FREE_WALL_END`,
`CORNER_RULES_PRELIMINARY`, `CORNER_COURSE_LEVEL_SIMPLIFIED` (info).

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
3. **Kertajako** (`geometry/courses.py`): kertamäärä tehollisesta nousukorkeudesta, puolikkaat ala- ja
   ylähirret harjan suuntaisiin seiniin (LOG_RULES R-01…R-03).
4. **Validointi** (`validate.py`): päällekkäiset seinät, aukot, liitosalueet, profiilitiedot, issuet.
   - `WALL_OVERLAP` (BUG-005, `geometry/walls.py::drop_overlapping_walls`, ennen topologiaa): kaksi samansuuntaista
     seinää, joiden hirsirungot leikkaavat (keskilinjojen etäisyys < (t₁ + t₂)/2 − 1 mm ja akselivälit limittyvät
     > 1 mm). Myöhempi seinä (listajärjestys) on error ja jätetään pois kuten muut virheelliset seinät; sen aukot
     saavat `OPENING_ON_INVALID_WALL`. Päistään toisiinsa jatkuvat kollineaariset seinät eivät ole päällekkäisiä.
   - `EMPTY_MODEL` (BUG-011): ei yhtään kelvollista seinää → blocks_production (lisäksi `NO_WALLS` warning).
5. **Hirret** (`logs/builder.py`), seinä kerrallaan, kerta kerrallaan:
   kerran koko ulottuvuus [s0, s1] nurkkien/T-liitosten mukaan (nurkkatyypin säännöt `logs/corners.py`: vain
   ristinurkka ulkonee, muut päättyvät risteävän seinän ulkopintaan; docs/LOG_RULES.md "Nurkkatyypit") → aukkojen kohdat poistetaan → liian pitkät
   kappaleet jatketaan → salvokset ja muut työstöt → tilavuus, paino, QR.
   Päätyseinille lisätään päätykolmion kerrat kattolinjaan asti.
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
(§17). Testi `tests/test_generate_golden.py` vertaa. Tarkoituksellisen muutoksen jälkeen:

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

## Rajoitukset (MVP)

- Vain akselinsuuntaiset suorat seinät, yksi kerros (taso 0); ei X-risteyksiä.
- Hirret ovat suorakaiteisia (nimellinen w × h); todelliset profiilit (pontti, ura) DXF/STEP:stä myöhemmin.
- Salvosten, jatkosten ja aukkojen työstöjen mitat ovat vain paikkoja ja pituuksia; syvyyksiä ei keksitä.
- Tilavuudesta ei vähennetä työstöjä (päätykolmion viisto huomioidaan).
- Ei karapuita, tappeja, tiivisteitä eikä sähkövarauksia omina osinaan (vain merkintä aukon katkaisussa).

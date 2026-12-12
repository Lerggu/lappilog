# Hirsisäännöt (luonnostila)

Omistaja: log-construction-specialist (toteutus T-002 geometry-engineer). Toteutus:
`engine/logengine/geometry/courses.py`, `engine/logengine/logs/builder.py`, `engine/logengine/validate.py`,
parametrit `engine/logengine/logs/params.py` (`LogRuleParams`).

**Yksikään alla olevista säännöistä ei ole Vaaran vahvistama.** `manufacturers/vaara/technical_rules.json`
ja `joints.json` ovat tyhjiä (status `missing`, kirjasto 0.2). Siksi jokainen generoitu malli saa
issuen `LOG_RULES_SIMULATED` (blocks_production) ja `production_blocked = True`.

Statukset: **simuloitu sääntö / vahvistettava** = moottorin oma oletus luonnostelua varten;
**yleinen käytäntö / vahvistettava** = yleistä hirsirakentamisen käytäntöä, ei valmistajakohtaista tietoa.

| # | Sääntö | Arvo / toteutus | Status |
|---|---|---|---|
| R-01 | Kerrat tehollisesta nousukorkeudesta H (`effective_course_height`), ei nimelliskorkeudesta | H kirjastosta; jos status ≠ verified → `EFFECTIVE_HEIGHT_SIMULATED` (blocks_production) per profiili; puuttuva H → error | CLAUDE.md §2, §5; H-arvot itse simuloituja (D-004) |
| R-02 | Ulkoseinän kertamäärä | n = lähin kokonaisluku `target_wall_height_mm / H` (puolikas ylöspäin), väh. 1; top_z = n·H; poikkeama → info `WALL_HEIGHT_ROUNDED` | simuloitu sääntö / vahvistettava |
| R-02b | Väliseinän kertamäärä | jos liittyy ulkoseinään: n = floor(min(ulkoseinien top_z) / H), ei nouse ulkoseinää korkeammaksi | simuloitu sääntö / vahvistettava |
| R-02c | Seinän yläpinta | top_z = n·H; ylimmän täyden hirren pontin ulkonema (nimellis − H) jätetään huomiotta | simuloitu sääntö / vahvistettava |
| R-03 | Lomitus puolen kerran siirrolla | harjan suuntaiset seinät (räystässeinät, `wall.axis == roof.ridge_axis`) alkavat **puolikkaalla alahirrellä** (vaikutus H/2, hirren korkeus nimellis − H/2) ja päättyvät puolikkaaseen ylähirteen (korkeus H/2); päätyseinät alkavat täydellä hirrellä. Kaikki päättyvät korkeuteen n·H | yleinen käytäntö / vahvistettava (puolikkaan hirren mitat simuloitu) |
| R-04a | Ristinurkka (`cross`) | hirsi jatkuu risteävän seinän ulkopinnan yli `corner_overhang_mm` (oletus 250); `corner_notch` jokaisessa risteyksessä, leveys = risteävän seinän paksuus; yksi `corner_cross`-Joint per nurkka. Salvoksen syvyyttä ja muotoa ei määritetä | yleinen käytäntö / vahvistettava; salvosmitat puuttuvat |
| R-04b | Lyhytnurkka (`short`) | hirsi päättyy risteävän seinän ulkopintaan; `corner_notch`, Joint `corner_short`; info `CORNER_RULES_PRELIMINARY` | simuloitu sääntö / vahvistettava |
| R-04c | Jiirinurkka (`miter`) | kuten lyhytnurkka, `corner_notch.params.miter_deg = 45`, Joint `corner_miter` | simuloitu sääntö / vahvistettava |
| R-05 | T-liitos | väliseinän pää isäntäseinän keskilinjalla → `t_joint`. Väliseinän hirsi menee isäntäseinään `t_joint_entry_ratio` × isännän paksuus sisäpinnasta (oletus 0,5 → keskilinjaan, 202-seinässä 101 mm). `t_notch` väliseinähirren päähän (pituus = sisäänmeno) ja jokaiseen isäntäseinän hirteen, jonka korkeusalue leikkaa väliseinän korkeuden (leveys = väliseinän paksuus; params z_from/z_to) | simuloitu sääntö / vahvistettava |
| R-05b | Eri nousukorkeudet T-liitoksessa (esim. 110×210 vs 202×260) | kerrat lasketaan seinäkohtaisesti; warning `T_JOINT_COURSE_MISMATCH` (nurkassa `CORNER_COURSE_MISMATCH`). Todellinen sovitus (lohenpyrstö, kerrosten yhteensovitus) vaatii valmistajan säännön | vahvistettava |
| R-06 | Aukot | kerta katkaistaan, jos sen korkeusalue [z, z + vaikutuskorkeus] leikkaa aukon alueen (sill … sill + korkeus + liikevara). Hirsiaukko pyöristyy siis kerran rajoihin. Katkaisupäihin `opening_cut` (params opening_id, log_end, karapuu_groove = "vahvistettava") | yleinen käytäntö / vahvistettava |
| R-06b | Aukon yläpuolinen liikevara | `opening_top_allowance_mm` = **0 mm** (VAARA Stabil on painumaton, mutta ei liikkumaton – CLAUDE.md §2) | simuloitu sääntö / vahvistettava |
| R-07 | Aukkojen validointi | seinän ulkopuolella → error `OPENING_OUTSIDE_WALL`; risteävän seinän kohdalla → error `OPENING_AT_JOINT`; päällekkäin → error `OPENING_OVERLAP` (jälkimmäinen hylätään); yläreuna (+ liikevara) yli top_z → error `OPENING_ABOVE_WALL_TOP`; reuna alle **300 mm** risteävän seinän pinnasta → warning `OPENING_NEAR_JOINT`; ei ehjää kertaa yläpuolella → warning `OPENING_NO_LOG_ABOVE` | 300 mm simuloitu / vahvistettava |
| R-08 | Lyhin hirsikappale | alle **300 mm** → warning `SHORT_LOG_SEGMENT` | simuloitu sääntö / vahvistettava |
| R-09 | Jatkokset | suurin kappale = aihion pituus − 2 × päätyvara − terä (`CuttingParams`: oletus 12 200 − 2 × 20 − 5 = **12 155 mm**; laskenta `optimize/capacity.py::max_piece_length_mm`, sama kuin katkaisuoptimoinnissa, BUG-002). Katkaisuparametrit tulevat `LogRuleParams.cutting`ista tai `generate_model(..., cutting=CuttingParams(...))`:sta; kun materiaalit lasketaan muilla parametreilla, malli generoidaan samoilla, jotta jokainen hirsi mahtuu aihioon. Pidempi kappale jaetaan m = ceil(L / käyttöpituus) tasaosaan, jatkoskohtia siirretään −500 / +500 mm parillisilla / parittomilla kerroilla → vierekkäisten kertojen porrastus **≥ 1 000 mm** (jos porrastettua jakoa ei löydy hyvin lyhyellä aihiolla, jaetaan ilman porrastusta; jos aihio on lyhyempi kuin lyhin sallittu kappale R-08 → error `SPLICE_NOT_POSSIBLE`). Jatkos = `splice`-Joint, kappaleiden päihin `end_cut` (splice_type = butt_simulated). Jatkos alle 300 mm salvoksesta → warning `SPLICE_NEAR_JOINT` | simuloitu sääntö / vahvistettava (sallittu jatkostyyppi, paikka ja porrastus) |
| R-10 | Päätykolmio | kun `roof.type = gable` ja `gable_logs`: harjaa vastaan kohtisuorat ulkoseinät (harja y → x-suuntaiset seinät) jatkuvat kerroksittain seinän yläpinnasta. Kattolinja kulkee z = top_z:ssa räystässeinien ulkopintojen kohdalla ja nousee kulmassa `pitch_deg` harjaan (keskikohta). Jokainen hirsi: `top_cut` (slope_deg, bottom/top_length, cut_height, start/end_setback), `gable_cut` molempiin päihin, tilavuus viistetyn muodon mukaan. Kerrat lopetetaan, kun alapinnan pituus < **300 mm** (harjapalkki täyttää) | simuloitu sääntö / vahvistettava |
| R-11 | Vapaa seinän pää | hirsi päättyy keskilinjan päähän, `end_cut`; info `FREE_WALL_END` | simuloitu sääntö |
| R-12 | Paino | volume × `density_kg_m3`; jos tiheys puuttuu → `weight_kg = null` ja warning `DENSITY_MISSING` per profiili | – |
| R-13 | Tilavuus | nimellinen valmis w × h × L (työstöjä ei vähennetä); päätykolmiohirsillä tarkka viistetty poikkileikkaus | – |

## Vaaralta vahvistettavat (ehdotus OPEN_QUESTIONS.md:hen)

1. Tehollinen nousukorkeus jokaiselle profiilille (110/134 × 210, × 260 …) – nyt nimellinen − 10 mm (simuloitu).
2. Ristinurkan salvoksen muoto ja mitat (syvyys, pontin käsittely), sallittu ulkonema (min/max), lyhyt- ja jiirinurkan sääntö.
3. Puolikkaan alahirren mitat ja käytäntö (kumpi seinäsuunta, ylähirren käsittely).
4. T-liitoksen tyyppi (lohenpyrstö, ura) ja sisäänmenosyvyys; eri nousukorkeuksien (210 vs 260) yhteensovitus.
5. Aukkojen liikevara (mm) painumattomalle hirrelle, karapuu-uran mitat, aukon minimietäisyys nurkasta/T-liitoksesta.
6. Sallitut jatkokset (tyyppi, minimiporrastus, minimietäisyys salvoksesta), käytettävä aihiopituus ja päätyvarat.
7. Päätykolmion kattolinjan referenssi (ulkopinta vs. keskilinja, ruodelinja) ja harjapalkin liitos.
8. Lyhin valmistettava hirsikappale.
9. Tiheys (kg/m³) painolaskentaan.

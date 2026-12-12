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
| R-04d | Lohenpyrstönurkka (`dovetail`) | tasanurkka: hirsi päättyy risteävän seinän ulkopintaan (ei ulkonemaa); `dovetail_notch` hirren päähän (leveys = risteävän seinän paksuus, params shape = dovetail, log_end, end_grain_visible = yes, dimensions_status = missing, status = simulated), Joint `corner_dovetail`; info `CORNER_RULES_PRELIMINARY` + blocks_production `CORNER_JOINT_UNVERIFIED`. Lohenpyrstön kulmaa, kielen pituutta ja syvyyttä ei mallinneta | periaate: RT 103762, Puuinfo, Timber Frame; mitat puuttuvat / simuloitu |
| R-04e | Citynurkka (`city`) | tasanurkka kuten R-04d; `city_notch` (shape = concealed_flush, joint_concealed = yes, end_grain_visible = no), Joint `corner_city`; info `CORNER_RULES_PRELIMINARY`, `CORNER_COURSE_LEVEL_SIMPLIFIED` + blocks_production `CORNER_JOINT_UNVERIFIED`. Piilosalvoksen geometriaa ei mallinneta | periaate: Puuinfo, Timber Frame, Honka, Kuusamo; mitat puuttuvat / simuloitu |
| R-04f | Kerrosten taso jiiri- ja citynurkassa | lähteiden mukaan kerrat tyypillisesti samassa tasossa (tasanousu); moottori käyttää silti R-03:n puolen kerran lomitusta kaikille nurkkatyypeille → info `CORNER_COURSE_LEVEL_SIMPLIFIED` (miter, city) | yksinkertaistus / vahvistettava (OQ-V-011) |
| R-04g | Sisänurkka (vaihe 2, L/T/U) | ulkoseinien nurkka, jonka kulma-alue on rakennuksen ulkopuolella: hirret päättyvät risteävän seinän sisäpintaan (keskilinja + t/2) **ilman ulkonemaa** kaikilla nurkkatyypeillä, jotta päät eivät työnny huonetilaan; salvos kuten nurkkatyypissä, `params.inner_corner = yes`; info `INNER_CORNER_NO_OVERHANG`. `LogRuleParams.inner_corner_overhang = True` palauttaa ulkoneman | simuloitu sääntö / vahvistettava (sisänurkan liitostapa) |
| R-05 | T-liitos | väliseinän pää isäntäseinän keskilinjalla → `t_joint`. Väliseinän hirsi menee isäntäseinään `t_joint_entry_ratio` × isännän paksuus sisäpinnasta (oletus 0,5 → keskilinjaan, 202-seinässä 101 mm). `t_notch` väliseinähirren päähän (pituus = sisäänmeno) ja jokaiseen isäntäseinän hirteen, jonka korkeusalue leikkaa väliseinän korkeuden (leveys = väliseinän paksuus; params z_from/z_to) | simuloitu sääntö / vahvistettava |
| R-05b | Eri nousukorkeudet T-liitoksessa (esim. 110×210 vs 202×260) | kerrat lasketaan seinäkohtaisesti; warning `T_JOINT_COURSE_MISMATCH` (nurkassa `CORNER_COURSE_MISMATCH`). Todellinen sovitus (lohenpyrstö, kerrosten yhteensovitus) vaatii valmistajan säännön | vahvistettava |
| R-05c | Ristiliitos (X) kahden väliseinän välillä (vaihe 2) | molemmat seinät jatkuvat liitoksen läpi; `cross_notch` kummankin seinän jokaiseen hirteen, jonka korkeusalue leikkaa toisen seinän korkeuden (leveys = toisen seinän paksuus, params z_from/z_to, dimensions_status = missing); Joint `x_joint` (`F0-JX-A-B`); lomitus syntyy R-03:n vaiheista (x- ja y-seinät eri vaiheessa); info `X_JOINT_PRELIMINARY`, eri nousukorkeudet → warning `X_JOINT_COURSE_MISMATCH`. Väliseinä, joka liittyy muihin vain X-liitoksella, ei nouse kumppaniaan korkeammaksi. Ulkoseinän läpi menevä seinä on edelleen error `WALL_CROSSING_UNSUPPORTED`. CNC-hinta: `cnc.cross_notch` tai varalla `corner_notch` | simuloitu sääntö / vahvistettava |
| R-06 | Aukot | kerta katkaistaan, jos sen korkeusalue [z, z + vaikutuskorkeus] leikkaa aukon alueen (sill … sill + korkeus + liikevara). Hirsiaukko pyöristyy siis kerran rajoihin. Katkaisupäihin `opening_cut` (params opening_id, log_end, karapuu_groove = "vahvistettava") | yleinen käytäntö / vahvistettava |
| R-06b | Aukon yläpuolinen liikevara | `opening_top_allowance_mm` = **0 mm** (VAARA Stabil on painumaton, mutta ei liikkumaton – CLAUDE.md §2) | simuloitu sääntö / vahvistettava |
| R-07 | Aukkojen validointi | seinän ulkopuolella → error `OPENING_OUTSIDE_WALL`; risteävän seinän kohdalla → error `OPENING_AT_JOINT`; päällekkäin → error `OPENING_OVERLAP` (jälkimmäinen hylätään); yläreuna (+ liikevara) yli top_z → error `OPENING_ABOVE_WALL_TOP`; reuna alle **300 mm** risteävän seinän pinnasta → warning `OPENING_NEAR_JOINT`; ei ehjää kertaa yläpuolella → warning `OPENING_NO_LOG_ABOVE` | 300 mm simuloitu / vahvistettava |
| R-08 | Lyhin hirsikappale | alle **300 mm** → warning `SHORT_LOG_SEGMENT` | simuloitu sääntö / vahvistettava |
| R-09 | Jatkokset | suurin kappale = aihion pituus − 2 × päätyvara − terä (`CuttingParams`: oletus 12 200 − 2 × 20 − 5 = **12 155 mm**; laskenta `optimize/capacity.py::max_piece_length_mm`, sama kuin katkaisuoptimoinnissa, BUG-002). Katkaisuparametrit tulevat `LogRuleParams.cutting`ista tai `generate_model(..., cutting=CuttingParams(...))`:sta; kun materiaalit lasketaan muilla parametreilla, malli generoidaan samoilla, jotta jokainen hirsi mahtuu aihioon. Pidempi kappale jaetaan m = ceil(L / käyttöpituus) tasaosaan, jatkoskohtia siirretään −500 / +500 mm parillisilla / parittomilla kerroilla → vierekkäisten kertojen porrastus **≥ 1 000 mm** (jos porrastettua jakoa ei löydy hyvin lyhyellä aihiolla, jaetaan ilman porrastusta; jos aihio on lyhyempi kuin lyhin sallittu kappale R-08 → error `SPLICE_NOT_POSSIBLE`). Jatkos = `splice`-Joint, kappaleiden päihin `end_cut` (splice_type = butt_simulated). Jatkos alle 300 mm salvoksesta → warning `SPLICE_NEAR_JOINT` | simuloitu sääntö / vahvistettava (sallittu jatkostyyppi, paikka ja porrastus) |
| R-10 | Päätykolmio | kun `roof.type = gable` ja `gable_logs`: harjaa vastaan kohtisuorat ulkoseinät (harja y → x-suuntaiset seinät) jatkuvat kerroksittain seinän yläpinnasta. Kattolinja kulkee z = top_z:ssa räystässeinien ulkopintojen kohdalla ja nousee kulmassa `pitch_deg` harjaan (keskikohta). Jokainen hirsi: `top_cut` (slope_deg, bottom/top_length, cut_height, start/end_setback), `gable_cut` molempiin päihin, tilavuus viistetyn muodon mukaan. Kerrat lopetetaan, kun alapinnan pituus < **300 mm** (harjapalkki täyttää) | simuloitu sääntö / vahvistettava |
| R-10b | Pulpettikatto (vaihe 2, vain suorakaide) | kattolinja T:stä matalan räystässeinän ulkopinnalla, nousu `pitch_deg` kohti `shed_high_side`-puolta. Päätyseinät (harjaa = räystäslinjaa vastaan kohtisuorat): yksipuolinen vino (`gable_cut` vain matalassa päässä), korkea pää pystysuora korkean seinän **sisäpintaa** vasten (`end_cut` reason = shed_high_wall_abutment). Korkean räystään seinä: suorakaiteiset lisäkerrat T:stä ylöspäin päätyseinien ulkopintojen välille (`end_cut` reason = shed_raised_wall_end), ylin katkaistu kattolinjaan korkean seinän sisäpinnalla; alle **50 mm** jäävä ylin hirsi jätetään pois. Info `SHED_WALLS_SIMPLIFIED` | simuloitu sääntö / vahvistettava (yksinkertaistus: korkea seinä omistaa nurkan T:n yläpuolella) |
| R-10c | Päätykolmiot L/T/U-muodossa (vaihe 2) | katon siivistä (`roof.wings`): päärungon molemmat harjaa vastaan kohtisuorat sivut ja kunkin siiven päärungosta poispäin oleva sivu. Kolmio muodostetaan sille ulkoseinän osalle, jonka ulkopinta on sivulla (esim. L:n länsiseinästä vain päärungon kohta); kattolinja sivun päistä (ulkopinnat) kuten R-10. Saman seinän useampi alue jatkaa kerran osanumerointia | simuloitu sääntö / vahvistettava |
| R-10d | Kattotuolien / vasojen alustava jako (vaihe 2) | harja- ja pulpettikatto k900, tasakatto k600, tasajako harjan suuntaan räystäineen (`RoofParams`); ristipäädyn laaksojen lyhyet kattotuolit yksinkertaistettu. **Ei rakennelaskentaa** | simuloitu luonnosarvo |
| R-11 | Vapaa seinän pää | hirsi päättyy keskilinjan päähän, `end_cut`; info `FREE_WALL_END` | simuloitu sääntö |
| R-12 | Paino | volume × `density_kg_m3`; jos tiheys puuttuu → `weight_kg = null` ja warning `DENSITY_MISSING` per profiili | – |
| R-13 | Tilavuus | nimellinen valmis w × h × L (työstöjä ei vähennetä); päätykolmiohirsillä tarkka viistetty poikkileikkaus | – |

## Nurkkatyypit

Omistajan vaatimus 2026-12-12: "Nurkkamalleja pitää olla citynurkka, lohenpyrstö ja muita mitä löydät netistä".
Selvitys (log-construction-specialist, D-007). Taulukko kertoo vain sen, mitä lähteet sanovat; **mikään lähde ei anna
salvosten mittoja**, joten mitat ovat `null` / simuloituja. **Yksikään nurkkatyyppi ei ole Vaaran vahvistama**
(`manufacturers/vaara/joints.json` → `corner_types`, OQ-V-009…011). Toteutus: `engine/logengine/logs/corners.py`.

| Tunniste | Nimi (fi / en) | Kuvaus lähteiden mukaan | Ulkonema | Salvostyyppi (moottori) | Lähteet | Status |
|---|---|---|---|---|---|---|
| `cross` | ristinurkka, pitkänurkka / cross corner, long corner | "risteävien hirsien päät ulottuvat nurkan yli" (RT 103762 s. 5); ylitys "voi olla pidempi tai lyhyempi, myös vaihdellen hirsikertojen välillä" (s. 11, kuva 16); näkyvä päätypuu alttiimpi säärasitukselle | kyllä (`corner_overhang_mm`, oletus 250 simuloitu) | `corner_notch`, Joint `corner_cross` | [1] [2] [3] [5] [6] | yleinen käytäntö; mitat simuloitu |
| `short` | lyhytnurkka (lyhyt ristinurkka, Honka: mininurkka / koteloitu mininurkka) / short (cross) corner | "risteävien hirsien päät eivät jatku seinä- tai nurkkaliitoksen yli" (Puuinfo); voidaan suojata nurkkalaudoin; Kuusamo: päät eivät jatku nurkan yli, julkisivu tasainen | ei | `corner_notch`, Joint `corner_short` | [2] [5] [6] | simuloitu |
| `miter` | jiirinurkka (Kontio: Neo-nurkka) / mitre corner, neo corner | tasanurkka; "hirsikerrat ovat tyypillisesti yhdessä tasossa" (RT 103762 s. 11, 21); "Jiirin ulkonurkka usein listoitetaan" (kuva 18); Kontio: ulkokulmat peitetään listoilla | ei | `corner_notch` (params miter_deg = 45), Joint `corner_miter` | [1] [3] [7] | simuloitu; tasanousu ei toteutettu |
| `dovetail` | lohenpyrstönurkka, lohenpyrstösalvos / dovetail corner | tasanurkka (RT 103762 s. 5); ylhäältä katsoen "lohen pyrstö" (Timber Frame); lyhytnurkan perinteinen salvos (Puuinfo); kerroissa "puolikkaan hirren ero ristikkäisillä seinillä" (RT s. 21); päätypuu näkyvissä (RT s. 17) | ei | `dovetail_notch` (uusi), Joint `corner_dovetail` | [1] [2] [3] [4] | periaate julkinen; mitat puuttuvat; simuloitu |
| `city` | citynurkka (Honka: nollanurkka; Kuusamo: sheered corner joint) / city corner, zero corner | Puuinfo: lyhytnurkka voi olla "perinteinen lohenpyrstö tai uudempi citynurkka"; Honka: "hirsiliitos jää rakenteen sisään", tasanousu; Kuusamo: piilotettu lohenpyrstö "completely concealed within the structure", 9 mm nurkkalista; Timber Frame käyttää nimeä citynurkka jiirinurkan synonyyminä | ei | `city_notch` (uusi), Joint `corner_city` | [2] [3] [5] [6] | termi vaihtelee valmistajittain; mitat puuttuvat; simuloitu; tasanousu ei toteutettu |

Löydetyt, mutta **ei toteutettu** omana tyyppinä: Honka "ristinurkka peitelaudoilla" ja "nollanurkka peitelaudoilla"
(peitelauta on verhous, ei salvos → käytä `cross`/`city`); Kontio "Eagle corner" (ei kuvausta lähteessä); RT 103762:n
tirolinurkka/-salvos (mainittu matalien hirsien viisteen yhteydessä, ei kuvausta). Karhun-, lukko- tai kartionurkasta ei
löytynyt valmistajalähdettä.

Termihuomio: "citynurkka" ei ole vakiintunut. Timber Frame rinnastaa sen jiirinurkkaan, Puuinfo pitää sitä
lyhytnurkan uudempana muotona, ja Hongan nollanurkka sekä Kuusamon sheered corner kuvaavat samaa ideaa (tasanurkka, liitos
piilossa). Sovelluksessa `city` = tasanurkka, jonka liitos on piilossa; `miter` = näkyvä 45° jiiri.

Geometria moottorissa (kaikki simuloituja, R-04a…R-04f): vain `cross` jatkuu risteävän seinän ulkopinnan yli
`corner_overhang_mm`; muut päättyvät ulkopintaan (hirren pää = risteävän seinän keskilinja + puolipaksuus). Salvoksen
leveys = risteävän seinän paksuus. Puolen kerran lomitus (R-03) on voimassa kaikille. Uusien salvoslajien CNC-hinta: oma
esimerkkihinta `pricing.json`issa; vanhassa hinnastossa käytetään `corner_notch`-hintaa ja rivi kertoo sen.

Lähteet (haettu 2026-12-12):
1. RT 103762 Teollisen hirsirakennuksen suunnitteluperusteet, ohjekortti, Rakennustieto Oy 1/2025 (PDF Timber Framen sivulla: https://timberframe.fi/wp-content/uploads/2026/03/RT-kortti-hirsirakentaminen-20.1.2026.pdf), s. 5, 11, 17, 21.
2. Puuinfo, Hirsirakenteiden yksityiskohtia: https://www.puuinfo.fi/node/3333
3. Oy Timber Frame Ltd, "Mitkä ovat perinteisimmät hirsitalon liitostyypit?": https://timberframe.fi/mitka-ovat-perinteisimmat-hirsitalon-liitostyypit/
4. Wikikko, Lohenpyrstönurkka (perinnerakentaminen, käsin veisto): https://wikikko.info/wiki/Lohenpyrst%C3%B6nurkka
5. Honkarakenne, Nurkkavaihtoehdot / Nollanurkka: https://www.honka.fi/fi/hirsivaihtoehdot/nollanurkka/ ; Product options: https://honka.com/en/?p=293
6. Kuusamo Hirsitalot, Kuusamo LOGsystem: https://kuusamohirsitalot.fi/?p=20248
7. Kontio, Log solutions: https://www.kontio.com/en/log-solutions ; Designing a log building – Architectural guide (PDF): https://www.kontio.com/hubfs/Website/Images/PDF/Designing_a_log_building_Architectural_guide.pdf

Ei saatu luettua: timberhirsi.fi ja pohjanhirsi.fi (sivustoa ei tavoitettu, robots.txt ei vastannut 2026-12-12).
Pohjan Timber (ent. Pohjan Timber-hirsi Oy, https://www.pohjantimber.fi/) etusivu ja esittely-PDF eivät mainitse nurkkatyyppejä.
Vaara: vaaranpalkki.fi kertoo, että puurakenneosien valmistajan jatkojalostuksessa "nurkat salvotaan" CNC-työstöllä, mutta
ei nimeä nurkkatyyppejä; tuotekatalogi 2023 ja Puuinfon VAARA Stabil -sivu eivät mainitse nurkkia.

## Vaaralta vahvistettavat (ehdotus OPEN_QUESTIONS.md:hen)

1. Tehollinen nousukorkeus jokaiselle profiilille (110/134 × 210, × 260 …) – nyt nimellinen − 10 mm (simuloitu).
2. Ristinurkan salvoksen muoto ja mitat (syvyys, pontin käsittely), sallittu ulkonema (min/max), lyhyt-, jiiri-, lohenpyrstö- ja citynurkan säännöt ja mitat (OQ-V-009…011).
3. Puolikkaan alahirren mitat ja käytäntö (kumpi seinäsuunta, ylähirren käsittely).
4. T-liitoksen tyyppi (lohenpyrstö, ura) ja sisäänmenosyvyys; eri nousukorkeuksien (210 vs 260) yhteensovitus.
5. Aukkojen liikevara (mm) painumattomalle hirrelle, karapuu-uran mitat, aukon minimietäisyys nurkasta/T-liitoksesta.
6. Sallitut jatkokset (tyyppi, minimiporrastus, minimietäisyys salvoksesta), käytettävä aihiopituus ja päätyvarat.
7. Päätykolmion kattolinjan referenssi (ulkopinta vs. keskilinja, ruodelinja) ja harjapalkin liitos.
8. Lyhin valmistettava hirsikappale.
9. Tiheys (kg/m³) painolaskentaan.
10. Vaihe 2: sisänurkan (L/T/U) liitostapa ja ulkonema; väliseinien ristiliitoksen (X) salvos ja sallittu toteutus;
    pulpettikaton korkean seinän ja päätyseinän liitos T:n yläpuolella.

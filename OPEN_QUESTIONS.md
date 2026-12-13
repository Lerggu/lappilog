# Avoimet kysymykset ja puuttuvat valmistajatiedot

Päivitetty 2026-12-12. Status: avoin / selvitetty. Kysymykset Vaaran Palkki Oy:lle merkitty [VAARA].

- OQ-001 [VAARA] avoin: Tehollinen nousukorkeus kullekin profiilille (nyt simulaatio = nimelliskorkeus − 10 mm).
- OQ-002 [VAARA] avoin: 141 mm aihion korkeus 237 vai 238 mm (lähde-ero, CLAUDE.md §2).
- OQ-003 [VAARA] avoin: DXF/STEP-profiilit, pontit, toleranssit, vakiopituudet (alustava 12 200 mm).
- OQ-004 [VAARA] avoin: hinnasto, minimitilaus, toimitusajat, mahdollinen tilausrajapinta.

## Aalto 1:n löydökset (2026-12-12)
- OQ-V-001 [VAARA] avoin: Aihion 141 mm korkeus 237 (katalogi 2023 s.6) vai 238 mm (Puuinfo 4.2.2025)? Kirjastossa 237, 238 huomautuksena.
- OQ-V-002 [VAARA] avoin: Tehollinen nousukorkeus ja pontti/limitys kaikille 7 profiilille.
- OQ-V-003 [VAARA] avoin: ETA 22/0397 koko teksti ja DoP (tiheys, lämmönjohtavuus, lujuus, kosteus, painuma numeroina, toleranssit).
- OQ-V-004 [VAARA] avoin: Tuotetunnukset, saatavat pituudet (vakio/max/min), puulajikohtaiset erot.
- OQ-V-005 [VAARA] avoin: Hinnasto (aihio vs höylätty), minimitilaus, toimitusajat, tilausrajapinta. Nykyiset hinnat ovat esimerkkejä.
- OQ-V-006 [VAARA] avoin: DXF/STEP-profiilit.
- OQ-V-007 [VAARA] avoin: Nurkka-, T- ja jatkosliitosten säännöt (salvoksen muoto, ulkonema, T-liitoksen syvyys, 210/260-kertojen yhteensovitus), puolikas alahirsi, liikevarat aukkojen yläpuolella, karapuu-urat, aukon minimietäisyys liitoksesta, lyhin valmistettava hirsi, jatkostyypit ja limitys, päätykolmion viitelinja, konetuki.
- OQ-V-008 [VAARA] avoin: Ovatko 110×210, 110×260, 134×210 ja 240×260 yhä vakiotuotteita (vaaranpalkki.fi listaa vain 134/202/270×260)?
- OQ-T-001 avoin: Testirakennuksen ikkuna O4 on 46 mm väliseinän W5 T-liitoksesta (simuloitu raja 300 mm) – siirretäänkö ikkunaa testispeksissä?

## Nurkkatyypit (D-007, 2026-12-12)
- OQ-V-009 [VAARA] avoin: Mitä nurkkatyyppejä VAARA Stabil -hirteen voidaan työstää – ja tekeekö työstön Vaara vai jatkojalostaja (vaaranpalkki.fi: "nurkat salvotaan" puurakenneosien valmistajan jatkojalostuksessa) (ristinurkka/pitkänurkka, lyhytnurkka, jiirinurkka, lohenpyrstönurkka, citynurkka / piilosalvoksellinen tasanurkka)? Yksikään tarkastettu Vaaran lähde (vaaranpalkki.fi, tuotekatalogi 2023, Puuinfo-tuotesivu) ei nimeä tai mitoita nurkkatyyppejä (haettu 2026-12-12). Kaikki tyypit ovat sovelluksessa simuloituja; lohenpyrstö- ja citynurkka saavat lisäksi tuotannon estävän huomion CORNER_JOINT_UNVERIFIED.
- OQ-V-010 [VAARA] avoin: Kunkin tuetun nurkan salvosmitat ja säännöt: salvoksen syvyys ja muoto, lohenpyrstön kulma ja kielen pituus, citynurkan piilosalvoksen geometria, ristinurkan ulkonema (min/max, vaihteleeko kerroittain – RT 103762 kuva 16), jiiri-/citynurkan nurkkalista tai peitelauta, DXF/STEP-mallit, vähimmäisetäisyys aukosta nurkkaan sekä lyhin nurkkasalvoksellinen hirsi.
- OQ-V-011 [VAARA] avoin: Ovatko jiiri- ja citynurkassa hirsikerrat samassa tasossa (tasanousu, RT 103762 s. 11 ja 21) vai puolen kerran lomituksella? Luonnosmoottori käyttää nyt lomitusta kaikille nurkille (CORNER_COURSE_LEVEL_SIMPLIFIED). Miten tasanousu vaikuttaa VAARA Stabil -profiilin ponttiin ja alimpaan/ylimpään kertaan?

## Vaihe 2 (2026-12-12)
- OQ-V-012 [VAARA] avoin: Pontin ja uran poikkileikkaus sekä DXF/STEP ja käyttölupa kaikille 7 profiilille (julkisista lähteistä ei löydy; luonnos käyttää profile_sketch_defaults.json-simulaatiota).
- OQ-V-013 [VAARA] avoin: Salvoaako nurkat Vaara vai jatkojalostaja, ja mitkä nurkkatyypit sopivat Stabil-aihioille?
- OQ-V-014 [OMISTAJA] avoin: Täytetäänkö vaaranpalkki.fi:n lomake "Lataa Vaara Stabil tekninen dokumentaatio" (luovuttaa nimen ja yrityksen) tai otetaanko yhteys Vaaraan suoraan?
- OQ-V-015 [VAARA] avoin: ETA 22/0397 -asiakirjan koko teksti liitteineen.
- OQ-V-016 [VAARA] avoin: Sisänurkan liitostapa, väliseinien X-liitos ja pulpettikaton nurkkaliitos (LOG_RULES kohta 10).
- OQ-Q-001 [OMISTAJA] avoin: Toimitussisällöt (hirsipaketti / sääsuojattu / avaimet käteen) ja niiden sisältö.
- OQ-Q-002 [OMISTAJA] avoin: ALV 25,5 % kaikille riveille? Toimitus-, maksu-, takuu- ja peruutusehdot sekä oletusvoimassaolo (nyt 30 pv).
- OQ-Q-003 [OMISTAJA] avoin: Saako esimerkkihinnoilla tehdyn tarjouksen lähettää/hyväksyä (nyt sallittu, leimattu EI SITOVA)? Tarvitaanko kahden silmän periaate tarkastukseen?
- OQ-S-001 [OMISTAJA] avoin: Miten ensimmäinen tuotannon omistaja luodaan (oikea sähköposti, kertakäyttöinen BOOTSTRAP_ENABLED-ajo)? Tuotantoon ei nyt synny käyttäjää automaattisesti.
- OQ-S-002 [OMISTAJA] avoin: Saako AI kirjoittaa tarjousehtoja sisäisessä kanavassa (nyt sallittu, merkitään "AI:n kirjoittama – tarkasta")? Näytetäänkö optimoinnin säästö (savings_eur) asiakkaalle?

## Komponentit (2026-12-13)
- OQ-C-001 [OMISTAJA] avoin: Mitkä ikkuna-, ovi-, kiuas- ja katetoimittajat kuuluvat todelliseen valikoimaan? Saako valmistajien BIM-objekteja käyttää 3D-näkymässä (lisenssi)?
- OQ-C-002 [OMISTAJA] avoin: Tikkurilan värikartan kaupallinen käyttö (erityisesti white label) – sovitaanko Tikkurilan kanssa?
- OQ-C-003 [TOIMITTAJA] avoin: Hirsitalon vuorilautojen vakiomitat ja ikkunoiden/ovien painumavarat.
- OQ-C-004 avoin: Ikkunan/oven width_mm = moduulimitta vai karmin ulkomitta (Kaskipuu/Lammi/Harvia: moduuli − 10 mm; Pihla/Swedoor vahvistamatta).
- OQ-C-005 avoin: Kiukaan mitoituskertoimet, savupiipun korkeussääntö ja suojaetäisyydet vahvistettava tuotekohtaisista asennusohjeista ja määräyksistä; kuullotteen riittoisuus (nyt 8 m²/l hirrelle) ja katteen hukka 10 %.
- OQ-C-006 avoin: Ruukki Classic -tiedot ristiriitaiset (FI-esite vs. kansainvälinen), Hyygge-paino 2,35 kg/m² epäuskottava, Harvia Legend 240 teho 21 kW tarkistettava.

## Vaihe 3 (2026-12-13)
- OQ-P-001 [OMISTAJA] avoin: Provisiomalli (yksi % vs. tuoteryhmittäin, maksuhetki).
- OQ-P-002 [OMISTAJA] avoin: Kuluttajien avoin itserekisteröinti (nyt vain kutsulla), sähköpostivahvistus/CAPTCHA.
- OQ-P-003 [OMISTAJA] avoin: Mitkä valmistajat näkyvät kuluttajille (accepts_quote_requests), syntyykö tilaus automaattisesti hyväksynnästä, sisäiset kommentit?
- OQ-P-004 avoin: Monen organisaation käyttäjä (organisaation vaihto) puuttuu.
- OQ-P-005 [OMISTAJA] avoin: Sähköpostivarmennus ja kutsulinkin toimitus suoraan vastaanottajalle (nyt kutsuja saa linkin; tilit merkitään email_verified=false). Estetäänkö varmentamattoman tilin toiminnot? Salasanan palautus puuttuu.
- OQ-C-007 avoin: Icopal PlanoPro ja BMI Ormax: lähteen asteluku pienempi kuin suhteen kulma (11° vs 1:5, 14° vs 1:4) – käytetty suurempaa.

## Vaihe 4 (2026-12-13)
- OQ-P4-001 [OMISTAJA] avoin: Kuormarajat ja kuljetusmuoto (oletukset 13 600 mm / 24 000 kg / 80 m³ ovat esimerkkejä).
- OQ-P4-002 [VAARA] avoin: Tiheys (OQ-V-004) → pakkaus- ja kuormalaskelmat luonnoksia.
- OQ-P4-003 [VAARA] avoin: Vahvistetut toleranssit (OQ-V-006) ja tallennusmuoto technical_rules.json rules[id=tolerances].
- OQ-P4-004 [OMISTAJA/KONEVALMISTAJA] avoin: Koneiden rajapinnat (Hundegger, WEINMANN, Krüsi) ja koneprofiilien rajat; BTLx/DXF/STEP/IFC-vienti jatkotyönä.
- OQ-P4-005 [OMISTAJA] avoin: Kuka kirjaa rakennesuunnittelijan hyväksynnän (nyt valmistajan owner ulkopuolisen suunnittelijan nimellä ja pätevyydellä)? Simuloidut kestoarviot jonoille hyväksyttäviä?

## Vaihe 5 (2026-12-13)
- OQ-I-001 [OMISTAJA] avoin: ALV SE/NO/DE/AT/EE viranomaislähteestä; rajat ylittävä myynti (käännetty verovelvollisuus, OSS).
- OQ-I-002 [OMISTAJA] avoin: Ammattikäännökset sv/de (luonnos) ja tarvitaanko no/et-kielet; moottorin viestien lokalisointi.
- OQ-I-003 [SUUNNITTELIJA] avoin: Lumi-, tuuli- ja määräystiedot maittain kansallisista liitteistä.
- OQ-I-004 [OMISTAJA] avoin: Embed: CAPTCHA, liidien säilytysaika ja GDPR-suostumusteksti, julkisten tuotehintojen näyttö; oman verkkotunnuksen vahvistus ja TLS; markkinapaikan provisioehdot.
- OQ-I-005 [OMISTAJA] avoin: Liidien säilytysaika (nyt `LEAD_RETENTION_MONTHS`=24, esimerkkiarvo) ja tietosuojaselosteen linkki suostumuksessa (SEC-049).
- OQ-I-006 [OMISTAJA] avoin: Verkkotunnuksen DNS TXT -vahvistuksen toteutus (resolveri/EU-alue, `services/intl.txt_lookup` TODO) ja vahvistamattomien väitteiden vanhenemisaika (SEC-042); tunnuksen/hakemistolistauksen operaattorihyväksyntä (SEC-043).
- OQ-I-007 [OMISTAJA] osittain ratkaistu 2026-12-13: konfiguraattorissa hinnat näytetään (asiakashinta; organisaatiokohtainen asetus `configurator_show_prices`, oletus true). Upotetun suunnittelijan `list_components` palauttaa edelleen `price_eur` (UI väittää "ei hintoja") (SEC-047) – avoin.
- OQ-I-008 [OMISTAJA] avoin: CAPTCHA/proof-of-work -palvelun valinta (EU-alue) embed-sessiolle ja liidille sekä liidin sähköpostivahvistus (SEC-046). Nyt vain per-IP/origin/org-kiintiöt.
- OQ-I-009 [OPERAATTORI] avoin: `INTERNAL_API_TOKEN` (API + web) ja `EMBED_IP_HASH_SALT` (API) Key Vault -salaisuuksina ja niiden kytkentä `infra/apps.bicep`iin (ei lisätty: puuttuva KV-salaisuus rikkoisi julkaisun). Siivousjobin Bicep-validointia (`az bicep build`) ei voitu ajaa (az/bicep ei asennettu).

## Kuluttajakonfiguraattori (2026-12-13, docs/CONFIGURATOR.md)
- OQ-I-010 [OMISTAJA] avoin: Toimitussisältötasojen sisältö. Nyt vain "Hirsipaketti" on hinnoiteltu (hirsirunko + ikkunat/ovet + katto + terassi + valitut varusteet, esimerkkihinnastolla); "Runkovalmis" ja "Avaimet käteen" ovat "tarjouksella", koska hinnastossa ei ole työ-, perustus-, lattia- eikä eristysmääriä. Vahvista tasojen sisältö ja hinnoittelutapa (esim. €/m² tai kiinteä lisä).
- OQ-I-011 [OMISTAJA/VAARA] avoin: Toimituksen (kuljetus) hinta: etäisyys-/osoitepohjainen hinnoittelu (€/km, minimit) ja lähtöpaikka. Nyt aina "tarjouksella".
- OQ-I-012 [OMISTAJA] avoin: Konfiguraattorin hinnoittelun päällekkäisyys: katteen (`roofing`) hinta lisätään kattorakenteen esimerkkihinnan (`items.roof`, 95 €/m²) päälle kuten tarjouslaskennassa; vahvista, sisältääkö kattohinta katteen.
- OQ-I-013 [OMISTAJA] avoin: Konfiguraattorin tarjouspyynnön suostumusteksti, tietosuojaselosteen linkki ja liidien käsittelyprosessi (kuka vastaa asiakkaalle, SLA); sähköposti-ilmoitus valmistajalle (nyt ei lähetetä).
- OQ-I-014 [VAARA/OMISTAJA] avoin: Komponenttien hinnat (kiukaat, savupiiput, lauteet, ikkunat, ovet, katteet): kirjastossa `price_eur = null` → "tarjouksella". Hinnat/jälleenmyyntikatteet tarvitaan, jotta kokonaishinta ei jää osittaiseksi.
- OQ-I-015 [OMISTAJA] avoin: Konfiguraattorin hinta-arvion katkaisuoptimointiaika (`CONFIGURATOR_CUTTING_TIME_LIMIT_S` 0,1 s vs. tarjouksen 1–2 s) – arvio voi poiketa tarjouksesta hieman; hyväksytäänkö, vai lasketaanko täysi optimointi asynkronisesti?

## Kantavat rakenteet (2026-12-13, schema 1.4, docs/GEOMETRY_ENGINE.md "Kantavat rakenteet")
- OQ-ST-001 [SUUNNITTELIJA] avoin: Julkinen, nimetty jännevälitaulukko (esim. kattoparret/orret/liimapuupalkit C24/GL30c k-jaoittain ja lumikuormittain) ja sen käyttöoikeus. `manufacturers/structural/structural.json` → `span_tables` on tyhjä, joten sallittu jänneväli = `null` ja jokainen osa saa `STRUCTURE_SIZING_REQUIRED` (estää tuotannon). Taulukkoa käytetään vain, jos sillä on lähde ja status verified/preliminary; malli ei laske rakenteita itse.
- OQ-ST-002 [SUUNNITTELIJA/OMISTAJA] **osittain ratkaistu 2026-12-13**: Maan ominaislumikuorma s_k on käyttäjän/suunnittelijan syöttämä (`roof.structure.snow_load_kn_m2` + `snow_load_source`, status `user_entered`, maa `snow_load_country`); Suomessa arvo valitaan joukosta 2,0 / 2,5 / 2,75 / 3,0 / 3,5 kN/m² (YM:n asetus lumikuormista 6/16, SFS-EN 1991-1-3:n kansallinen liite, voimaan 1.1.2017; maaprofiili FI `snow_load.characteristic_ground_values_kn_m2`), muut arvot hylätään; muille maille arvojoukko `null`. Ohjelma ei päättele arvoa paikkakunnasta; AI, upotus ja konfiguraattori eivät voi asettaa sitä. Katon lumikuorma s = μ1·Ce·Ct·s_k (Ce = Ct = 1,0, μ1 SFS-EN 1991-1-3 taulukko 5.2) on alustava ja välitetään ristikoiden tilausluonnokseen. **Avoinna:** (a) arvojoukko ja asetuksen tunniste tarkistettava asetuksen tekstistä (kehitysympäristö ei saanut ladattua lähdettä; `agent_verified: false`); (b) kunta-/karttapohjainen apu (ei automaattista päättelyä ilman lupaa ja lähdettä); (c) Ce/Ct-arvot ja kinostumat, lumiesteet (taulukon 5.2 huomautus: lumiesteiden tai räystäskaiteen kanssa μ1 ei saa olla alle 0,8 – agentin tieto standardista, tarkistettava), epäsymmetriset kuormitustapaukset ja korkeuserot rakennesuunnittelijalta; (d) muiden maiden kansalliset arvojoukot. Liittyy OQ-I-003:een ja OQ-ST-007:ään.
- OQ-ST-003 [OMISTAJA/RISTIKKOVALMISTAJA] avoin: Ristikkovalmistaja(t), tilausmuoto ja mahdollinen rajapinta. Nyt tilausluonnoksessa on `truss_order[]` (määrä, jänneväli, kaltevuus, k-jako, räystäs ja yläpaarteen pituus), mutta mitään ei lähetetä. Ristikkojen geometria on suorakaidekaavio (`truss_render_section_mm` 48 × 148, simulated) eikä valmistajan mitoitus.
- OQ-ST-004 [OMISTAJA] avoin: Rakennehinnat. `pricing.json` → `structure` (sahatavara €/jm, liimapuu €/m³, ristikot €/kpl jännevälikaistoittain, kiinnikkeet €/kpl, laudoitus/ruoteet/aluskate €/m²) ja `items.roof_excl_structure` (57 €/m²) ovat esimerkkejä (`is_example: true`). Ristikko, jonka jänneväli ylittää kaistat, on "tarjouksella". Vahvista myös, ettei hinnoittelu ole päällekkäinen: rakenteen ollessa mallissa kattopinta hinnoitellaan `roof_excl_structure`-hinnalla eikä `items.roof`-hinnalla (95 €/m²).
- OQ-ST-005 [TOIMITTAJA/VAARA] avoin: Poikkileikkausmittasarjat, lujuusluokat, tiheydet ja kosteus sahatavara- ja liimapuutoimittajalta (nyt `density_kg_m3`/lujuus `null`, mittasarja preliminary). Voiko orret ja harjaorren tilata VAARA-hirsiprofiilina? Painumavarakiinnikkeiden (`settlement_adjuster`) tuote ja säätövara Vaaralta: painumaton hirsi ei ole täysin liikkumaton (`STRUCTURE_SETTLEMENT_NOTE`).
- OQ-ST-006 [OMISTAJA/SUUNNITTELIJA] avoin: Pohjamallien oletusjärjestelmät ovat luonnoksia: rantasauna ja aitta orret, autotalli ristikot, muut kattoparret. Kirjaston luonnosoletukset (simulated) ovat k900 parret c24-48x198 + harjapalkki gl30c-90x270, orsiväli 1200 gl30c-115x270, ristikot k900 ja tasakaton vasat k600 c24-48x223. Vahvistettava.
- OQ-ST-007 [SUUNNITTELIJA] avoin: μ1-sääntö (SFS-EN 1991-1-3 §5.3.2 taulukko 5.2: 0,8 kun 0° ≤ α ≤ 30°; 0,8·(60 − α)/30 kun 30° < α < 60°; 0 kun α ≥ 60°) ja Ce = Ct = 1,0 -oletukset on kirjattu omistajan toimeksiannosta (`structural.json` → `snow_rules`, `status: source_published`, `agent_verified: false`); standardin ja kansallisen liitteen teksti tarkistettava. Mallissa vain kinostumaton tapaus koko katolle; L/T/U-laaksojen kinostumat, lumiesteet ja epäsymmetrinen kuorma puuttuvat.
- OQ-ST-008 [OMISTAJA/SUUNNITTELIJA] avoin: Rakennustiedon *Naulalevyrakenteiden suunnitteluohje* v1.0 (25.3.2024, https://tiedostot.rakennustieto.fi/Naulalevyrakenteiden%20suunnitteluohje_250324.pdf) ei ollut ladattavissa kehitysympäristöstä (verkkorajaus 2026-12-13). `truss_rules`-arvot (b_min 42/45 mm raja 18 m; paarteet 68/90 mm ja uumat 58/68 mm raja 5 m; nurjahdustuettu uuma 120 mm; sahatavara 42 × 72–223 mm, pituus ≤ 6 000 / sormijatkettuna 15 000 mm; C18–C35 (C40); yksiosaisen korkeus noin 3 300–3 800 mm) on kirjattu toimeksiannosta `agent_verified: false` → tarkistettava ohjeesta. Liitteen 1 mittasuosituksia ei ole viety. Pukkiristikko on mallissa vain kaksiosaisen ristikon huomautus (käyttötapa tarkistettava ohjeesta). Pulpetti- ja tasakattoristikon nimet `preliminary`. Saksi- ja ullakkoristikko jätetty pois (julkista lähdettä ei tarkistettu). Ristikon korkeus (`height_mm`) on luonnos: kattolinjan nousu alapaarteen tasosta, ei kantapään korkeutta eikä paarteiden korkeuksia.
- OQ-ST-009 [OMISTAJA] avoin: Moduulimitoitetut pohjamallit (katos, varasto, konehalli) on tehty Vieskan Elementin hallien ja katosten periaatteella (2,4 m moduuli), mutta sivuja https://vieskanelementti.fi/halli-omilla-mitoilla ja /moduulihallit ei voitu ladata kehitysympäristöstä (verkkorajaus 2026-12-13): moduulijako 2 400 mm on toimeksiannosta, mallien mittavälit ja varustus ovat omia luonnosoletuksia. Hinnat omasta esimerkkihinnastosta. Vahvistettavaksi: tarjotaanko katos, varasto ja konehalli Vaaran hirsirungolla, mittavälit, halliovien tuotteet (kirjastossa ei halliovia) ja onko katoksen pulpettikatto tarpeen (moottori ei tue pulpettikattoa yhden räystässeinän rungolle). Katoksen pilarit ja palkki (`system_defaults.open_side` gl30c-140x140 / gl30c-115x270, k2400), jäykistys ja perustukset vaativat rakennesuunnittelijan.

## Tontti ja sijoittelu (2026-12-13, schema 1.5, docs/GEOMETRY_ENGINE.md "Tontti")
- OQ-SITE-001 [OMISTAJA/SUUNNITTELIJA] avoin: Kaava-aineistot (asemakaava, rakennusala, rakennusoikeus, kaavamääräykset) syötetään nyt käsin. Kunta- ja maakohtaiset rajapinnat (esim. Maanmittauslaitoksen kiinteistörajat, kuntien kaavapalvelut) ja niiden käyttöehdot selvitettävä ennen automaattista tuontia. Ohjelma ei päättele mitään kaava-arvoa.
- OQ-SITE-002 [OMISTAJA] avoin: Maastomalli: nyt vain käyttäjän korkeuspisteet (IDW) tai tasainen kaltevuus, ei maanpinnan geometriaa 3D:ssä eikä perustuksen mitoitusta. Lähde (esim. MML:n korkeusmalli) ja tarkkuusvaatimus selvitettävä.
- OQ-SITE-003 [SUUNNITTELIJA] avoin: Kerrosalan laskentasääntö. Luonnos laskee ulkoseinien ulkopintojen alan × kerrosluvun (status simulated). Kaavan/MRL:n ja rakentamismääräysten mukaiset lisäykset ja vähennykset (esim. ulkoseinän paksuuden ylittävä osa, ullakko- ja kellaritilat, kerrosalaan laskettavat aputilat) puuttuvat.
- OQ-SITE-004 [SUUNNITTELIJA/VIRANOMAINEN] avoin: Paloturvallisuusetäisyydet rakennusten välillä ja tonttirajaan: ohjelma ei määritä arvoja; varoitus vain käyttäjän syöttämällä `fire_distance_mm`-arvolla. Palotekninen ratkaisu kuuluu pääsuunnittelijalle.
- OQ-SITE-005 [SUUNNITTELIJA] avoin: Etäisyydet mitataan ulkoseinän ulkopinnasta; räystäät, terassit, katokset ja muut ulokkeet eivät sisälly. Korkeus mitataan z = 0:sta (alimman hirren alapinta), ei maanpinnasta.
- OQ-SITE-006 [OMISTAJA] avoin: Linkitetyn projektin ääriviiva on tilannekuva lisäyshetkeltä; päivitys (resync) ja ilmoitus linkitetyn projektin muuttumisesta puuttuvat.
- OQ-SITE-007 [OMISTAJA] avoin: Tontin muutos muuttaa spec_hashin ja palauttaa suunnitelman tilaan draft (tarjoukset vanhenevat, hyväksynnät mitätöityvät) kuten muutkin muutokset, vaikka hirret eivät muutu. Päätettävä, mitkä hyväksynnät sijoittelu oikeasti mitätöi.

## Vertailumalleja vastaavat pohjamallit ja saunan muokkaus (2026-12-13, docs/GEOMETRY_ENGINE.md "Vertailumalleja vastaavat pohjamallit", "Saunan lauteet ja ikkunat")
- OQ-TPL-001 [OMISTAJA] avoin: Tervaksen mallien (Teno, Naruska, Nellim, Sevetti, Havu, Naava, Lastu, Lokka) tarkat ulkomitat ja pohjaratkaisut. Mallistoon tehtiin omat parametriset mallit, jotka vastaavat **kokoluokaltaan** julkaistuja pinta-aloja (tervas.fi ja piharakennusesite 11/2023, haettu 2026-12-13). Pohjapiirustuksia ei käytetty. Avoimia ovat myös: onko ala sisä- vai ulkomittojen mukaan (luonnos tulkitsee ulkomitoiksi), runkosyvyydet (lähteestä vain Teno; Naruska, Nellim/Sevetti, Lokka oletuksia, `depth_source`), huonejako ja aukkojen paikat. Kokoluokkien mitat ovat `preliminary`. Varmista myös, että vertailumallin nimen mainitseminen `reference`-kentässä (ei mallinimissä) on omistajan mielestä hyväksyttävää.
- OQ-TPL-002 [OMISTAJA] avoin: Katettua terassia/kuistia ei voi mallintaa (katto ei jatku terassin yli; seinän poisto `keep_roof_outline`-asetuksella antoi ROOF_WINGS_MISMATCH / EXTERIOR_PERIMETER_OPEN). Kuisti- ja terassimalleissa terassi on kattamaton taso, ja rajoitus mainitaan kuvauksessa. Katoksen tai terassikaton tuki on jatkotyötä (pilarit + palkki + katon jatke).
- OQ-TPL-003 [OMISTAJA] avoin: Smart-mallien valmistaja on selvittämättä; malleja ei tehty.
- OQ-SAUNA-001 [OMISTAJA/LAUDEVALMISTAJA] avoin: Lauteiden mitoitussäännöt ovat luonnosarvoja (`ComponentRules`, status simulated): L/U-siiven oletuspituus 1 500 mm takaseinästä (työkalu valitsee pisimmän mahtuvan 50 mm:n askelin), askelman syvyys 300 mm ja nousu 300 mm (jos tuotteella ei ole `step_rise_range_mm`-tietoa), siiven minimi = tasojen syvyys + 100 mm, U-lauteen minimipituus 2 × syvyys + 300 mm ja lauteen välys seinästä 5 mm. Vahvistettava laudevalmistajalta tai suunnittelijalta, samoin kulmaratkaisu (tasot porrastuvat myös siivessä) ja se, lasketaanko askelma "tasoksi" (kirjaston `generic-stepped` tiers 3 = kaksi istuintasoa + askelma; luonnos tulkitsee niin).
- OQ-SAUNA-002 [OMISTAJA/SUUNNITTELIJA] avoin: Laudeikkunan alareunan korkeus ylimmän lauteen yläpuolella (luonnos 200 mm) ja oletuskoko 1000 × 400. Lisäksi avoinna: lasin turvallisuusvaatimukset löylyhuoneessa ja ikkunan etäisyys kiukaasta (kiuasvalmistajan ohje). Konfiguraattorissa lisätyn ikkunan koko on 900 × 900 (luonnos).
- OQ-SAUNA-003 [OMISTAJA] avoin: Lauteilla ei ole hintaa kirjastossa (`sauna_benches.json`), joten muodon ja tasojen vaihto näkyy "tarjouksella". Lauteiden hinnoitteluperuste (€/jm, €/kpl muodon mukaan) tarvitaan. Jakkaraa (irtojakkara/askelma) ei ole mallinnettu.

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
- OQ-I-007 [OMISTAJA] avoin: Saako upotettu suunnittelija näyttää komponenttien julkiset vähittäishinnat (`list_components` palauttaa `price_eur`; UI väittää "ei hintoja") (SEC-047). Jätetty ennalleen.
- OQ-I-008 [OMISTAJA] avoin: CAPTCHA/proof-of-work -palvelun valinta (EU-alue) embed-sessiolle ja liidille sekä liidin sähköpostivahvistus (SEC-046). Nyt vain per-IP/origin/org-kiintiöt.
- OQ-I-009 [OPERAATTORI] avoin: `INTERNAL_API_TOKEN` (API + web) ja `EMBED_IP_HASH_SALT` (API) Key Vault -salaisuuksina ja niiden kytkentä `infra/apps.bicep`iin (ei lisätty: puuttuva KV-salaisuus rikkoisi julkaisun). Siivousjobin Bicep-validointia (`az bicep build`) ei voitu ajaa (az/bicep ei asennettu).

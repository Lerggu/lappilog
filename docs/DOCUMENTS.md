# Dokumentit: IFC-vienti, lupapiirustussarja, seinäpiirustukset ja Excel (CLAUDE.md §5, §10)

**Tila: toteutettu luonnostilassa (2026-12-13).** Kaikki neljä (`model.ifc`, `permit-drawings.pdf`, `wall-drawings.pdf`, `materials.xlsx`) ovat *suunnitteluvientejä*, eivät §9-valmistustiedostoja eivätkä
rakennuslupa-asiakirjoja. Ne eivät vaadi tuotantovapautusta (valmistustiedostojen portti ei koske niitä), mutta ne on leimattu
luonnokseksi, niissä ei ole sisäisiä kustannuksia muille kuin valmistajan owner/designer-roolille (hintoja vain `materials.xlsx`:ssä, asiakashinta), ja ne vaativat JWT-kirjautumisen projektin organisaatiossa
(upotus- ja konfiguraattorisessioille ei ole vientireittejä). Reitit: `docs/API.md` "Suunnitteluviennit".

## model.ifc (IFC4)
- Toteutus: `services/api/app/exports/ifc.py` (IfcOpenShell, riippuvuus `services/api/pyproject.toml`; pip-pyörä, ei järjestelmäpaketteja).
- Yksiköt mm; geometria `IfcExtrudedAreaSolid` (seinät hirsikerroksittain porrastettuna ääriviivana, katon lappeet tasoekstruusiona,
  rakenteet suorakaideprofiilina akselin suuntaan). Koordinaatisto = rakennuksen paikallinen (D-003); tontilla IfcBuilding sijoitetaan
  `site.placement`-siirrolla ja -kierrolla, `TrueNorth` = `site.north_deg`.
- Rakenne: IfcProject → (IfcSite: tonttiraja Curve3D, lat/lon jos annettu) → IfcBuilding → IfcBuildingStorey → IfcWall, IfcOpeningElement
  (+ IfcRelVoidsElement/IfcRelFillsElement) + IfcWindow/IfcDoor, IfcSpace, IfcRoof + IfcSlab ROOF, IfcColumn/IfcBeam/IfcMember, terassi-IfcSlab,
  kiintokalusteiden osat (IfcBuildingElementProxy), muut tontin rakennukset massamalleina (IfcBuilding + proxy).
- Ominaisuudet (Pset_Lappilog*): `Design` (DesignStatus, SpecHash, Version, EngineVersion, LibraryVersion, ProductionBlocked, DraftNotice),
  `LogProfile` (ProfileId, ProductCode, nimellismitat, EffectiveCourseHeight + status + lähde, ProfileStatus, Species; puuttuva = null),
  `Wall`, `Opening`, `Log` (detail=logs), `Roof`, `Structure`, `Space`, `Site`. Materiaali: IfcMaterial per hirsiprofiili.
- `detail=logs`: seinät ilman omaa runkogeometriaa, hirret IfcMember-osina (suorakulmaiset, luonnos); `detail=walls` oletus.
- Deterministinen: GlobalId = uuid5(spec_hash | avain); tiedoston aikaleima = päiväys (vrk-tarkkuus).
- Rajoitukset: ks. OPEN_QUESTIONS.md OQ-DOC-003/004. Validointi: `ifcopenshell.validate` (EXPRESS) + geometrian luku testeissä; ulkoinen
  katselin- ja buildingSMART-validointi avoinna.

## permit-drawings.pdf (alustava lupapiirustussarja)
- Toteutus: `services/api/app/exports/permit_drawings.py` (reportlab, A3 vaaka, `invariant=1`); asemapiirros käyttää `site_plan.site_plan_drawing`-piirtäjää.
- Sivut: (1) kansilehti, piirustusluettelo mittakaavoineen, tunnusluvut, rajoitukset, mallin varoitukset; (2) asemapiirros, jos tontti
  (mittakaava 1:50/1:100/1:200, isommille 1:500 …); (3) pohjapiirros kerroksittain: seinät, aukot, huoneet pinta-aloineen, terassit, kalusteet,
  mittaketjut (aukot ja väliseinät sivuittain + ulkomitat), aukko- ja huoneluettelo, pohjoisnuoli, mittajana; (4) julkisivut: 2×2, yhteinen
  mittakaava; tontilla ilmansuunnat (`site.north_deg`, rakennuksen kierto huomioiden), muuten etu/taka/päädyt; hirsikerrat luonnoksena,
  korkomerkit (alin hirsi ±0, seinän yläreuna, räystäs, harja); (5) leikkaus A–A kohtisuoraan harjaa vasten, taso valitaan aukkojen kohdalta
  välttäen samansuuntaisia seiniä: leikatut hirret, takana olevat seinät, katon leikkaus, lähin ristikko/vasat jos kantava kattorakenne on valittu.
- Nimiö joka sivulla: projekti, rakennus, piirustuslaji, mittakaava, päiväys, versio + `spec_hash`-lyhenne (8 merkkiä), tarkastusstatus
  (suunnitelman status + "tarkastamaton"), sivu x/y; leima "ALUSTAVA – EI RAKENNUSLUPA-ASIAKIRJA" ja "Ei määräystenmukaisuustarkastusta; vaatii
  pätevän pääsuunnittelijan ja rakennesuunnittelijan tarkastuksen ja hyväksynnän. Ei valmistustiedosto."
- Tunnusluvut (`compute_stats`, status simulated, laskentatapa näkyy taulukossa): pohja-ala (ulkopinnat), kerrosala (pohja-ala × kerrokset),
  huoneistoala (huonepolygonien summa; "–" jos huoneita ei ole), kokonaisala (kerrosala + terassit), tilavuus (suorakaide + harja/pulpetti:
  pohja-ala × seinän yläreuna + kattotila; muuten "–"), terassit erikseen. **Ei RT-ohjeen, rakentamismääräyskokoelman, kaavan eikä kunnan
  mukainen laskelma** (OQ-DOC-002).
- Rajoitukset: perustusta ei mallinneta; z = 0 on alimman hirren alapinta (ei tonttikorko); tehollinen nousukorkeus on simuloitu; ei energia-,
  palo-, LVIS- tai esteettömyysselvityksiä; kuntakohtaiset vaatimukset avoinna (OQ-DOC-001); sv/de ovat luonnoskäännöksiä.

## wall-drawings.pdf (seinäpiirustukset ja hirsikaaviot)
- Toteutus: `services/api/app/exports/wall_drawings.py` (reportlab, A3 vaaka, `invariant=1`, deterministinen); nimiö ja kehys jaettu
  `permit_drawings._Sheets`-luokan kanssa (leimat vaihdettavissa). Kielet fi/en/sv/de (`pdf_glossary.json`, avaimet `wall.*`).
- Sivut: jokaiselle seinälle (kerrosjärjestyksessä) yksi A3-sivu; jos seinän hirsiluettelo ei mahdu (~46 riviä), seinälle tulee
  useampi sivu (piirros toistuu, luettelo jatkuu). Sivumäärä >= seinien määrä.
- Sivun sisältö: seinän julkisivu hirsikerroksittain (vasen reuna = seinän alkupiste, ks. sivun huomautus); jokainen hirsi numeroituna
  samalla numerolla kuin `logs.csv` ja `materials.xlsx`; päätykolmion hirret viistettyinä; aukot (tunnus, mitat, parapetti z);
  liitokset ja nurkat (nurkkatyyppi + risteävä seinä, T-liitos, jatkos); työstöt punaisina merkintöinä (salvokset, reiät, sähkövaraus;
  aukon katkaisu, päätykatkaisu ja päätykolmion viisto näkyvät muodossa); kerrosnumerot vasemmalla ja kerrosten yläreunan korko oikealla;
  seinän korkeusmitta; mittaketjut (aukkojen paikat ja seinän pituus keskilinjalla); mittajana; seinäkohtainen hirsiluettelo (numero,
  kerta, profiili, pituus, työstöt).
- Nimiö: projekti, rakennus, piirustuslaji (Seinäpiirustus <seinä>), mittakaava (1:20…1:500, valitaan seinän koon mukaan), päiväys, versio
  + `spec_hash`-lyhenne (8 merkkiä), tarkastusstatus (suunnitelman status + "tarkastamaton"), sivu x/y.
- Leima: "LUONNOS – ei valmistuspiirustus" (punainen), kun `production_blocked` tai tehollinen nousukorkeus on simuloitu/puuttuu; muuten
  "SUUNNITTELUPIIRUSTUS – EI VALMISTUSTIEDOSTO". Lisäksi sivulla huomautus simuloidusta nousukorkeudesta. Geometria on alustava
  suorakulmainen hirsigeometria (§5); ei DXF/STEP-profiileja eikä konekohtaisia työstötietoja.
- Ei hintoja eikä sisäisiä kustannuksia (sama sisältö kaikille rooleille). Ei tuotantovapautusporttia (D-021): suunnitteluvienti.

## materials.xlsx (Excel-työkirja)
- Toteutus: `services/api/app/exports/materials_xlsx.py` (openpyxl, riippuvuus `pyproject.toml`). Kielet fi/en/sv/de (avaimet `xlsx.*`).
- Välilehdet: **Tiedot** (projekti, versio, `spec_hash`, päiväys, status, tuotannon esto, tehollinen nousukorkeus + status, hinnaston
  esimerkkimerkintä, yleisö, leima "LUONNOS – esimerkki- ja simuloidut arvot"), **Hirsiluettelo** (1 rivi / hirsi: numero, id, kerros,
  seinä, kerta, osa, profiili, pituus, alku, korkeus, tilavuus, paino, työstöt, liitokset, asennusjärjestys, QR; sisäinen kustannus vain
  `can_see_internal`), **Katkaisusuunnitelma** (1 rivi / pala, kuten cutting.csv), **Materiaalit** (hirret profiileittain, ostettava /
  nimellinen / todellinen tilavuus, hukka, hyödynnettävä ylijäämä, materiaalitase, terassi-, rakenne- ja kuullote/kate-rivit statuksineen),
  **Rakenteet** (seinät tehollisine nousukorkeuksineen + statuksineen, katto, kantavat osat, ristikot, huoneet, terassit), **Aukot**,
  **Kustannukset**.
- Luottamusraja (D-011/SEC-038, sama kuin report.pdf): `ctx.can_see_internal` (valmistajan owner/designer) → sisäiset kustannusrivit, kate,
  hirsikohtainen cost_eur ja katkaisun säästö €; muut (viewer, asiakasorganisaatio) → Kustannukset-välilehdellä vain asiakashinta (ilman
  ALV / sis. ALV) ja Hirsiluettelossa ei kustannussaraketta. Esimerkkihinnat merkitty ("ESIMERKKIHINTA").
- Deterministinen: kiinteä tekijä, luonti-/muokkausaika = vientipäivä, zip-jäsenten aikaleimat kiinteät. Merkkijonosolut tallennetaan
  aina tekstinä (ei kaavoina; kaavainjektio estetty).
- Ei tuotantovapautusporttia (suunnitteluvienti); ei valmistustiedosto.

## Testit
`services/api/tests/test_permit_exports.py`: IFC-entiteetit, `ifcopenshell.validate`, geometrian ulottuma, `detail=logs`, sauna + tontti
(IfcSite, TrueNorth, IfcSpace, sijoitus), PDF-sisältö (`pdftotext`/`pdfinfo`: sivumäärä, A3, nimiö, leima, mittakaavat, tunnusluvut), roolit
(viewer, asiakasorganisaatio, toinen organisaatio 404, ei kirjautumista/sessiotunniste 401), ei julkisia reittejä, kirjaus kerran.
Esimerkkien tallennus: `PERMIT_EXAMPLES_DIR=/polku/ pytest -k write_example`.

`services/api/tests/test_wall_materials_exports.py` (wall-drawings.pdf ja materials.xlsx): sivumäärä >= seinät, nimiö, leima, hirsinumerot
luettelossa, kielet, determinismi, usean sivun seinä; xlsx: välilehdet, rivimäärä = hirret, katkaisurivit, sisäiset kustannukset eivät näy
viewerille/asiakasorganisaatiolle, kaavainjektio, roolit, toinen organisaatio 404, ei kirjautumista 401, kirjaus kerran.
Esimerkit: `PERMIT_EXAMPLES_DIR=/polku/ pytest -k write_wall_material`.

## structural-brief.pdf (lähtötiedot rakennesuunnittelijalle, 2026-12-29)

`GET /api/projects/{id}/export/structural-brief.pdf` (JWT). Kuormat, laskettujen osien käyttöasteet, ristikot, leveät aukot, materiaaliarvot, oletukset, avoimet kohdat ja lähteet. Leima "ALUSTAVA – EI RAKENNELASKELMA". Vain suomeksi, ei hintoja eikä asiakkaan tietoja. 404, jos alustavaa mitoitusta ei ole (kuormat puuttuvat).

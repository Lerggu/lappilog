# Dokumentit: IFC-vienti ja alustava lupapiirustussarja (CLAUDE.md §10)

**Tila: toteutettu luonnostilassa (2026-12-13).** Molemmat ovat *suunnitteluvientejä*, eivät §9-valmistustiedostoja eivätkä
rakennuslupa-asiakirjoja. Ne eivät vaadi tuotantovapautusta (valmistustiedostojen portti ei koske niitä), mutta ne on leimattu
luonnokseksi, niissä ei ole hintoja tai sisäisiä kustannuksia, ja ne vaativat JWT-kirjautumisen projektin organisaatiossa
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

## Testit
`services/api/tests/test_permit_exports.py`: IFC-entiteetit, `ifcopenshell.validate`, geometrian ulottuma, `detail=logs`, sauna + tontti
(IfcSite, TrueNorth, IfcSpace, sijoitus), PDF-sisältö (`pdftotext`/`pdfinfo`: sivumäärä, A3, nimiö, leima, mittakaavat, tunnusluvut), roolit
(viewer, asiakasorganisaatio, toinen organisaatio 404, ei kirjautumista/sessiotunniste 401), ei julkisia reittejä, kirjaus kerran.
Esimerkkien tallennus: `PERMIT_EXAMPLES_DIR=/polku/ pytest -k write_example`.

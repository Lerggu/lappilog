# AI Log Designer – projektin pääohje

## 1. Tavoite
Rakenna toimiva selainpohjainen SaaS-ohjelmisto hirsirakennusten suunnitteluun, myyntiin ja tuotantoon. Ensimmäinen versio käyttää yksinomaan Vaaran Palkki Oy:n VAARA Stabil -painumattomia hirsiä. Asiakas suunnittelee tekstillä, puheella tai suoraan 2D/3D-mallissa. Yhdistä suunnittelu, materiaalilaskenta, optimointi, tarjous, hankinta, tuotanto ja kokoonpano. Älä toteuta pelkkää käyttöliittymädemoa.

## 2. VAARA-materiaalikirjasto
Alustavat katalogimitat millimetreinä; vahvista ajantasaisuus valmistajalta.

| Valmis profiili | RAW-aihio |
|---|---|
|110 × 210|116 × 237|
|110 × 260|116 × 288|
|134 × 210|141 × 237|
|134 × 260|141 × 288|
|202 × 260|210 × 288|
|240 × 260|248 × 288|
|270 × 260|278 × 288|

Alustava vakiopituus 12 200 mm; pintamateriaali mänty tai kuusi. Tue sekä aihioiden että profiloitujen hirsien hankintaa. Nimelliskorkeus ei ole tehollinen nousukorkeus. Painumaton ei tarkoita täysin liikkumatonta.

Lähteet tarkistettavaksi:
- https://vaaranpalkki.fi/
- https://vaara.fi/wp-content/uploads/2023/02/tuotekatalogivaara.pdf
- https://puuinfo.fi/tuotteet/insinooripuutuotteet/painumaton-vaara-stabil-hirsi/
- https://www.eota.eu/etassessments/15978 (ETA 22/0397)

Tallenna tuotetunnus, nimellismitat, aihiomitat, tehollinen nousukorkeus, pituudet, puulaji, tiheys, kosteus, lujuus, lämmönjohtavuus, painuma, pontti, poikkileikkaus, toleranssit, työstösäännöt, hinnat, toimitusajat, sertifikaatit ja lähdekohtainen vahvistusstatus. Puuttuvat arvot null. Selvitä myös 141 mm aihion korkeuden 237/238 mm lähde-ero. Älä keksi tietoja. Hallintapaneelista päivitettävä versioitu kirjasto.

## 3. Käyttöliittymä ja AI-suunnittelu
Vasen paneeli: chat, puheohjaus, projektit, mallikirjasto, historia. Keskellä interaktiivinen 3D, 2D, julkisivut, leikkaukset, hirsikaaviot ja räjäytyskuvat. Oikealla mitat, materiaalit, aukot, kustannukset, hukka ja varoitukset. Tue hiiri- ja kosketusmuokkausta, automaattitallennusta, kumoa/palauta ja versioita.

Esimerkkikäsky: suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260 mm. Käyttäjä voi muuttaa mittoja, aukkoja, kattokaltevuutta ja profiileja keskustelemalla. Älä muuta lukittuja ominaisuuksia ilman hyväksyntää. Kaikki näkymät päivittyvät samasta tietomallista.

## 4. Parametrinen geometria
Käytä millimetrejä ja determinististä laskentamoottoria. Mallinna Building, Floor, Room, Wall, Log, LogProfile, Opening, Window, Door, Joint, MachiningOperation, Beam, Column, Roof, Foundation, Terrace, Material ja Assembly. Jokaisella yksilöllinen tunniste, geometria, sijainti ja riippuvuudet. AI ohjaa validoituja työkaluja eikä keksi geometriaa. Sama syöte tuottaa saman mallin.

## 5. Hirsien generointi
Muodosta hirsikerrat tehollisesta nousukorkeudesta. Huomioi nurkat, T-liitokset, jatkokset, aukot, päätykolmiot, karapuut, tapit, tiivisteet, sähkövaraukset ja liikevarat. Tue risti-, lyhyt- ja jiirinurkkia hyväksyttyjen sääntöjen perusteella. Jokaiselle hirrelle numero, seinä, kerros, profiili, pituus, sijainti, tilavuus, paino, työstöt, kustannus, QR ja asennusjärjestys. Näytä yksittäiset hirret ja kokoonpano. Alustava suorakulmainen geometria vain luonnostilassa; todelliset DXF/STEP-profiilit myöhemmin.

## 6. Materiaalioptimointi
Toteuta cutting stock -optimointi 12 200 mm alustavalle aihiolle. Huomioi terän leveys, päätyvarat, höyläys, työstöhukka, sallitut jatkokset, varasto, profiili, laatu, kone- ja kuljetusrajat. Erottele ostettava tilavuus, valmis nimellistilavuus, todellinen tilavuus, hukka ja hyödynnettävä ylijäämä. Tue useiden projektien yhteisoptimointia. Näytä säästö euroina ja prosentteina. Ehdota mittamuutoksia, älä toteuta ilman hyväksyntää.

## 7. Hankinta ja hinnoittelu
Muodosta Vaaralle tilausluonnos: profiilit, aihiot, puulaji, pituudet, määrät, m³, toimitusaika ja osoite. PDF/Excel/sähköposti, API vain jos vahvistettu. Hyväksyntä ennen lähettämistä.
Laske raaka-aine, höyläys, katkaisu, CNC, aukot, ikkunat, ovet, katto, lattia, perustukset, eristeet, tarvikkeet, LVI/sähkövaraukset, työ, pakkaus, kuljetus, yleiskulut, kate ja ALV. Hinnastot €/m³, €/jm, €/m², €/kpl, €/h, €/km ja €/työstö. Erota sisäinen kustannus ja asiakashinta. Testihinnat selvästi esimerkeiksi.

## 8. Myynti ja mallikirjasto
Asiakas voi suunnitella, tallentaa, jakaa, pyytää tarjouksen, hyväksyä tarkastetun tarjouksen, tilata ja seurata toimitusta. Toimitussisällöt hirsipaketista avaimet käteen -toimitukseen yrityksen todellisen valikoiman mukaan. Parametriset saunat, mökit, talot, vierasmajat, autotallit, varastot, toimistot ja majoitusrakennukset. Myöhemmin tonttirajat, maasto, rakennusoikeus, kaava, ilmansuunnat ja useita rakennuksia; ei automaattista määräystenmukaisuusväitettä.

## 9. Tuotanto ja CNC
Hyväksytyt tilaukset, varasto, työmääräimet, konejonot, katkaisu, höyläys, työstö, laadunvalvonta, QR-merkintä, pakkaus, toimitus ja reklamaatiot. Konekohtaiset adapterit Hundegger-, WEINMANN-, Krüsi- tai muille koneille vasta rajapintojen varmistamisen jälkeen. BTL/BTLx/DXF/STEP/IFC/CSV/JSON soveltuvin osin. Tarkasta mitat, toleranssit, työstöt, törmäykset ja koneen rajoitukset. Estä valmistustiedostojen vapautus ilman hyväksyttyä validointia.

## 10. Dokumentit
PDF/SVG/DXF/IFC/STEP/Excel/CSV/JSON soveltuvin osin. Pohja-, julkisivu-, leikkaus-, seinä- ja hirsipiirustukset, katkaisulistat, materiaalit, tilaukset, tarjoukset, pakkaus- ja kokoonpano-ohjeet sekä alustavat lupapiirustukset. Mittakaava, mitat, päiväys, versio, projekti ja tarkastusstatus.

## 11. Valmiin ohjelmiston agentit
Palvelimella toimiva pääagentti koordinoi asiakaspalvelu-, arkkitehti-, hirsisuunnittelu-, optimointi-, hankinta-, tarjous-, tuotanto-, tarkastus- ja logistiikka-agentteja. Käytä vain tehtävään tarvittavia agentteja. Agentit käyttävät yhteistä tietomallia ja validoituja työkaluja; laskenta ohjelmakoodilla. Rajaa työkalujen käyttöoikeudet. Asiakkaan hyväksyntä ennen sitovia tilauksia tai olennaisia muutoksia. Nämä agentit eivät tarvitse Claude Codea tuotantoympäristössä.

## 12. Teknologia ja API
Ehdotettu pino: Next.js, React, TypeScript, Tailwind, Three.js/React Three Fiber; Python, FastAPI, Pydantic, PostgreSQL; OpenCascade/CadQuery, IfcOpenShell, OR-Tools; Claude API ja tool calling; Docker, S3, varmuuskopiot. Redis tarvittaessa. Modulaarinen moniasiakasarkkitehtuuri, käyttöoikeudet ja auditointi.
Työkalut: create_project, create_building, update_building_dimensions, create_room, update_room, add_wall, update_wall, set_log_profile, add_window, add_door, move_opening, set_roof_type, set_roof_pitch, add_terrace, regenerate_geometry, generate_logs, calculate_materials, optimize_raw_material, calculate_costs, generate_quotation, generate_drawings, validate_design, create_purchase_order_draft, generate_production_plan, export_manufacturing_data. JSON Schema, palvelinvalidointi, tapahtumaloki ja peruutus.

## 13. Tietokanta ja materiaalitiedostot
Taulut: Users, Organizations, Customers, Projects, ProjectVersions, Buildings, Floors, Rooms, Walls, Logs, Manufacturers, LogProfiles, RawMaterialProfiles, TechnicalRules, Joints, MachiningOperations, Openings, Windows, Doors, Roofs, Foundations, Terraces, Materials, Inventory, PriceLists, Quotations, Orders, PurchaseOrders, ProductionJobs, MachineProfiles, Shipments, Documents, Certificates, AIConversations, AuditLogs.

Hakemisto manufacturers/vaara/: catalog.json, profiles.json, raw_materials.json, technical_rules.json, joints.json, machining_rules.json, pricing.json, certificates.json, suppliers.json, README.md, documents/, geometry/dxf/, geometry/step/. Lähde, versio, tarkastaja, päivämäärä ja status jokaiselle tekniselle tiedolle.

## 14. Turvallisuus
Huomioi Eurokoodit, lumi, tuuli, kantavuus, jäykistys, palo, energia, kosteus, perustukset, aukot ja liitokset. Erillinen validoitu rakennelaskenta ja pätevän suunnittelijan hyväksyntä. Statukset: luonnos, alustava, tarkastus kesken, rakennesuunnittelijan hyväksymä, valmistusteknisesti hyväksytty, asiakkaan hyväksymä, tuotantoon vapautettu. Muutokset mitätöivät niihin liittyvät hyväksynnät. AI ei korvaa pätevää suunnittelijaa. Puuttuvat tekniset tiedot estävät tuotannon, eivät luonnostelua.

## 15. Kaupallistaminen
Consumer: suunnittelu ja tarjouspyyntö. Professional: tekniset piirustukset ja laskenta. Manufacturer: hankinta, optimointi, tuotanto, CNC ja jälleenmyyjät. White label: upotettava valmistajan omalla brändillä toimiva suunnittelija.

## 16. Kehitysvaiheet
1. MVP: projektit, Vaara-kirjasto, suorakulmainen rakennus, hirret, aukot, 3D/2D, chat, materiaalit, kustannukset, katkaisuoptimointi, tallennus, PDF/CSV.
2. Ammattisuunnittelu: monimutkaiset muodot, väliseinät, katot, terassit, oikeat profiilit ja liitokset, julkisivut ja tarjoukset.
3. Myynti ja hankinta: portaali, tilaukset, jälleenmyyjät.
4. Teollinen valmistus: CNC, varasto, QR, laadunvalvonta, logistiikka.
5. Kansainvälistyminen: kielet, maakohtaiset säännöt, white label ja markkinapaikka.

## 17. Testirakennus
6 000 × 8 000 mm, yksi kerros, 48 m² ulkomittojen mukaan, tavoiteseinäkorkeus 2 600 mm, ulkoseinä 202 × 260 (aihio 210 × 288), väliseinä 110 × 210 (aihio 116 × 237), harjakatto 30°, ovi 1 000 × 2 100, neljä ikkunaa 1 200 × 1 200. Aihio 12 200 mm. Tehollinen nousukorkeus vain erikseen merkitty simulaatioarvo, kunnes vahvistettu. Testaa aukot, mittamuutokset, hirsiluettelo, katkaisusuunnitelma, hukka, kustannus ja tilausluonnos. Testaa myös virheelliset syötteet, materiaalitasapaino ja käyttöoikeudet.

## 18. Puuttuvat valmistajatiedot
Hanki DXF/STEP, nousukorkeudet, pontit, toleranssit, pituudet, liitokset, lujuus, lämmönjohtavuus, painuma, kosteus, työstöohjeet, DoP/ETA, hinnasto, minimitilaus, toimitusaika ja mahdolliset API:t. Kirjaa puuttuvat tiedot OPEN_QUESTIONS.md-tiedostoon. Älä oleta yhteistyösopimusta tai olemassa olevaa tilausrajapintaa.

## 19. Claude Code – kehitysagentit
Toimi pääagenttina. Tarkista käytössä olevan Claude Code -version subagent- ja rinnakkaistyöominaisuudet. Luo todelliset projektikohtaiset agentit hakemistoon .claude/agents/ tuetulla Markdown/frontmatter-formaatilla. Älä vain simuloi agentteja keskustelussa.

| Agentti | Vastuu |
|---|---|
| project-manager | Tehtävät, riippuvuudet, hyväksyntä |
| system-architect | Arkkitehtuuri ja rajapinnat |
| geometry-engineer | Parametrinen geometria |
| log-construction-specialist | Hirsisäännöt, aukot ja liitokset |
| vaara-material-specialist | Lähteet, katalogit, sertifikaatit ja puuttuvat tiedot |
| frontend-developer | UI, 2D ja 3D |
| backend-developer | API ja liiketoimintalogiikka |
| database-engineer | Tietomallit ja migraatiot |
| ai-engineer | Tuotantoagentit ja tool calling |
| optimization-engineer | Katkaisu, hukka ja kustannukset |
| manufacturing-engineer | Tuotanto, CNC ja kokoonpano |
| qa-engineer | Riippumaton katselmointi ja testaus |
| security-engineer | Tietoturva ja käyttöoikeudet |
| documentation-agent | Dokumentointi ja jatkuvuus |

Määrittele jokaiselle nimi, kuvaus, tehtävät, työkalut, vähimmät tarvittavat käyttöoikeudet, mallivalinta, luettavat dokumentit, muokkausalue, hyväksymiskriteerit ja raportointi. Käytä vain tuettuja asetuksia; tiedostorajoja ei saa väittää teknisesti pakotetuiksi, ellei niitä todella valvota.

## 20. Agenttien koordinointi
Jaa tehtävät tunnisteen, vastuuhenkilön, tavoitteen, lähtötietojen, riippuvuuksien, tiedostojen, hyväksymiskriteerien ja testien mukaan. Suorita riippumattomat tehtävät rinnakkain, normaalisti 2–4 agenttia kerrallaan. Estä samojen tiedostojen samanaikainen muokkaus; käytä tarvittaessa Git-haaroja/worktree-ympäristöjä. Pääagentti yhdistää tulokset. Jos rinnakkaisuus ei ole käytettävissä, työskentele peräkkäin. Agentit eivät kierrä käyttörajoja.

Jokainen merkittävä ominaisuus: määrittely, suunnittelu, toteutus, automaattiset testit, riippumaton katselmointi, korjaukset, integraatiotesti, dokumentointi ja pääagentin hyväksyntä. Älä merkitse testaamatonta työtä valmiiksi. Raportoi todelliset testitulokset.

## 21. Pysyvä projektimuisti
Luo project-memory/ ja tiedostot PROJECT_STATE.md, DECISIONS.md, TASKS.md, AGENT_REPORTS.md, TECHNICAL_FINDINGS.md, VAARA_VERIFIED_DATA.md, OPEN_QUESTIONS.md, BUGS.md, TEST_RESULTS.md, NEXT_ACTIONS.md. Agentit lukevat olennaiset tiedot ennen työtä ja raportoivat tulokset. Pääagentti koordinoi yhteisten tiedostojen päivitykset. Uusi istunto jatkaa tallennetusta tilasta.

## 22. Itsenäisyys ja kustannukset
Valitse vain tarpeelliset agentit, kevyemmät mallit rutiineihin ja tehokkaammat vaikeisiin tehtäviin, jos saatavilla. Seuraa käyttökiintiötä. Kysy omistajalta merkittävistä kustannuksista, liiketoimintamuutoksista, turvallisuudesta, ulkoisista käyttöoikeuksista ja peruuttamattomista toimista. Älä ohita hyväksyntöjä tai lähetä tilauksia itsenäisesti. Älä tallenna API-avaimia lähdekoodiin.

## 23. Aloita toteutus nyt
Tarkasta olemassa oleva hakemisto ja säilytä toimiva koodi. Luo agentit ja projektimuisti. Jaa ensimmäiset tehtävät: arkkitehtuuri, Vaara-kirjasto, geometria, tietokanta ja testit. Sovi yhteiset rajapinnat ennen rinnakkaista toteutusta. Rakenna MVP vaiheittain, testaa ja käynnistä toimiva sovellus. Dokumentoi asennus ja käynnistys.

Luo README.md, ARCHITECTURE.md, ROADMAP.md, DATABASE.md, API.md, GEOMETRY_ENGINE.md, VAARA_MATERIALS.md, LOG_RULES.md, MATERIAL_OPTIMIZATION.md, PRODUCTION.md, TESTING.md, PROGRESS.md ja OPEN_QUESTIONS.md. Päivitä PROGRESS.md jokaisen työvaiheen jälkeen. Älä pysäytä luonnostilan kehitystä puuttuvien valmistajatietojen vuoksi, mutta estä tuotantokäyttö. Älä käytä kuvageneraattoria teknisen geometrian korvikkeena.

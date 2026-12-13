# Tuotanto ja CNC (kehitysvaihe 4: teollinen valmistus)

**Tila: toteutettu luonnostilassa (2026-12-13). Valmistustiedostojen vapautus on estetty** (CLAUDE.md §9, §14, D-013): kirjasto on
oikeasti aina `production_blocked` (simuloidut nousukorkeudet ja hirsisäännöt), toleranssit ja tiheys puuttuvat, eikä konekohtaisia
adaptereita ole. Reitit ja vastausmuodot: `docs/API.md` luku "Vaihe 4". Taulut: `docs/DATABASE.md` (migraatio 0006).

## Mitä on toteutettu
| Alue | Toteutus | Sijainti |
|---|---|---|
| Tuotantotyöt | `ProductionJob` tilauksesta; luonti sallittu luonnoksena, **vapautus portin takana**; työvaiheet katkaisu → höyläys → työstö → laadunvalvonta → pakkaus → lastaus; tilakone + tapahtumaloki + audit | `services/production.py`, `routers/production.py` |
| Vapautusportti | tilaus vahvistettu, malli ei `production_blocked`, validointi ajettu ja hyväksytty, rakennesuunnittelijan + valmistusteknisen hyväksyntä voimassa, tarjous hyväksytty, suunnitelma ei muuttunut. Ei ohitettavissa | `production.release_reasons` |
| Hyväksynnät (§14) | `DesignApproval` (structural / manufacturing / customer-johdettu): hyväksyjä, aika, `spec_hash`; **suunnitelman muutos mitätöi** | `production.on_spec_changed` |
| Valmistusvalidointi | engine `validate_for_production`: mallin esto, mitat/profiilit, työstöjen paikat, toleranssit, koneen rajat, tuetut työstöt, törmäykset (manuaalinen) | `engine/logengine/production/validation.py` |
| Koneprofiili + jonot | yleinen `MachineProfile` (nimi, laji, max pituus/poikkileikkaus, tuetut työstöt, `unverified`) + konejonot; kestot `simulated` | `production.py`, `production/estimate.py` |
| Adapterirajapinta | **abstrakti** `MachineAdapter`, rekisteri tyhjä; ei Hundegger/WEINMANN/Krüsi-toteutuksia | `production/machines.py` |
| Varasto | `InventoryItem`, vain lisättävä tapahtumaloki, varaus työlle, otto, hylky, ylijäämän palautus; saldo ei negatiivinen (rivilukko + CHECK) | `services/inventory.py` |
| Optimointi varastolla | `optimize_with_inventory`: varastopätkät ensin, loput uusille 12 200 mm aihioille; deterministinen | `engine/logengine/optimize/stock.py` |
| QR-tarrat | jokaiselle hirrelle satunnainen tunniste; PDF A4-arkki (3×8) tai tarrarulla (60×35 mm); QR = `{PUBLIC_BASE_URL}/q/<token>` | `exports/production_pdf.py` (segno) |
| Skannaus | `POST /api/production/scan`: idempotentti, hirsikohtainen vaiheiden järjestys, vaiheen auto-päätös | `production.scan` |
| Laadunvalvonta | tarkistuslistat vaiheittain, tarkastukset, poikkeamat (rework/reject/resolve) | `services/quality.py`, `production/qc.py` |
| Pakkaus ja kuormat | nipuet asennusjärjestyksessä, kuormajako (konfiguroitavat rajat), kytkentä vaiheen 3 toimituksiin | `services/logistics.py`, `production/packing.py` |
| Kokoonpano-ohje | asennusjärjestys kerroksittain ja hirsikerroittain, PDF + JSON, leima | `production/assembly.py` |
| Luonnosviennit | `cutting|machining|packing .csv`, `cutting|machining .json` – leima "LUONNOS – ei valmistukseen" joka rivillä | `exports/production_csv.py` |
| Reklamaatiot | `Claim` (tilaus/toimitus/hirsi); asiakas tekee portaalista omalle tilaukselleen | `services/claims.py`, `routers/claims.py` |

## Vapautusportti (CLAUDE.md §9, §14)
Sama funktio (`release_reasons`) ohjaa sekä työn vapautusta (`POST /jobs/{id}/release`) että valmistustiedostojen vientiä
(`POST /jobs/{id}/manufacturing-files`). Pyynnöissä ei ole ohituskenttää (`extra=forbid`), ja jokainen kielto kirjataan audit-lokiin
(`production_job.release.refused`, `manufacturing_files.refused`). Syykoodit (`details.reasons[].code`):

| Koodi | Ehto |
|---|---|
| `ORDER_NOT_CONFIRMED` | tilaus ei ole `confirmed` / `in_production` |
| `STALE` | projektin nykyinen `spec_hash` ≠ työn `spec_hash` (suunnitelma muuttunut tilauksen jälkeen) |
| `PRODUCTION_BLOCKED` | malli `production_blocked` (D-013) – tämä nostaa vastauksen pääkoodin arvoon `PRODUCTION_BLOCKED` |
| `VALIDATION_NOT_APPROVED` | ei validointia, jonka status `passed` ja jonka ihminen on hyväksynyt tälle `spec_hash`ille |
| `APPROVAL_MISSING_STRUCTURAL` / `_MANUFACTURING` | voimassa olevaa hyväksyntää ei ole (puuttuu tai mitätöity) |
| `CUSTOMER_APPROVAL_MISSING` | tarjous ei ole `accepted` tälle `spec_hash`ille |

Pääkoodi on `PRODUCTION_BLOCKED`, jos malli on estetty, muuten `RELEASE_BLOCKED`. Kun portti on auki, `manufacturing-files` palauttaa
silti 501 `NOT_IMPLEMENTED`, koska konekohtaista adapteria ei ole.

### Validointi (`validate_for_production`)
Tulos: `failed` > `incomplete` > `passed`. Tarkistukset: `MODEL_NOT_BLOCKED`, `DIMENSIONS`, `MACHINING_POSITIONS`,
`TOLERANCES_CONFIRMED` (unverified, kunnes Vaara vahvistaa, OQ-V-006), `MACHINE_PROFILE` / `MACHINE_MAX_LENGTH` /
`MACHINE_CROSS_SECTION` / `MACHINE_OPERATIONS` (vahvistamaton tai puuttuva raja = unverified; ylitys = failed) ja `COLLISIONS`
(`manual`: törmäystarkastusta ei ole toteutettu, ihminen kuittaa `confirm_manual_checks`). Validointi ei hyväksy itseään:
`POST /validations/{id}/approve` on omistajan toiminto ja vaatii statuksen `passed`.

### Hyväksynnät ja mitätöinti
`DesignApproval` sitoo hyväksynnän versioon + `spec_hash`iin. `mark_drafts_stale` kutsuu `on_spec_changed`: jokainen uusi versio
(muutos, undo, redo, palautus) merkitsee muulle hashille tehdyt hyväksynnät ja validoinnit mitätöidyiksi (`invalidated_at`) ja
pysäyttää vapautetut/käynnissä olevat työt (`on_hold`, tapahtuma `auto_hold`). Mitätöinti ei peruunnu, vaikka undo palauttaisi
saman hashin – hyväksynnät tehdään uudelleen. Portti tarkistaa lisäksi hashin itse. Rakennesuunnittelijan hyväksyntä vaatii
`qualification`-tiedon; AI ei hyväksy mitään (vain omistaja kirjaa).

## Tilakoneet
- **Työ:** `draft → released → in_progress → completed`; `released|in_progress → on_hold`; `draft|on_hold → released` (portti uudestaan);
  `draft|released|in_progress|on_hold → cancelled` (syy pakollinen, varaukset puretaan). `completed` vaatii: kaikki vaiheet
  `done|skipped`, ei ratkaisemattomia poikkeamia, ei ottamatonta varausta. `released → in_progress` ensimmäisestä skannauksesta/aloituksesta.
- **Vaihe:** `pending → in_progress → done`; `pending → skipped` (vain planing/machining, syy pakollinen). Skannaus aloittaa vaiheen;
  viimeinen skannaus päättää sen.
- **Poikkeama:** `open → rework | rejected → resolved`; `open → resolved`. Hylkäys = hirren uusintavalmistus; päätös aina ihmisen.
- **Reklamaatio:** `open → in_progress → resolved | rejected`; `open → resolved | rejected`.
- **Tarkastus:** `passed | failed | tolerance_missing | incomplete` (`failed` avaa poikkeaman).

## Skannaus
Hirsi voidaan skannata vaiheessa vain, jos se on skannattu kaikissa aiemmissa ei-ohitetuissa vaiheissa, työ on vapautettu ja
ajantasainen, eikä hirrellä ole ratkaisematonta poikkeamaa. Laadunvalvontavaihe vaatii kirjatun, ei-hylätyn tarkastuksen hirrelle.
Sama skannaus toistettuna → `duplicate: true` (ei uutta riviä).

## Varasto ja optimointi
- Erä = (laji `raw|profile`, aihio/profiili, puulaji, pituus, sijainti, erä). Vastaanotto yhdistyy samaan erään; `idempotency_key`
  (esim. lähetenumero) estää tuplalisäyksen.
- `quantity_on_hand` ≥ 0 ja `quantity_reserved` ≤ `quantity_on_hand` (CHECK + rivilukko; lukitusjärjestys item-id).
- Katkaisusuunnitelma: lyhin varastopätkä ensin, suurin mahtuva hirsi ensin; mahtumissääntö on sama `capacity.py` (terä, päätyvarat).
  Loput `optimize_cutting`illa uusille aihioille. Tyhjä varasto → sama suunnitelma kuin ennen. Vastaus erottaa `inventory_bars`,
  `new_bars` (= ostettavat, `summary.to_purchase`) ja `reusable_offcuts`.
- Varaus (`stock/reserve`) vain vapautetulle työlle; otto (`stock/issue`) kun katkaisu on aloitettu; **hyödynnettävä ylijäämä**
  (`offcut_reusable`, ≥ `min_reusable_offcut_mm`) palautetaan uutena erinä (`source=offcut`, erä = työn numero) kun katkaisu on valmis.
  Uudet ostettavat aihiot eivät kuulu saldoon, ennen kuin ne vastaanotetaan (`receive`).

## Pakkaus ja logistiikka
Nipuet asennusjärjestyksessä (uusi nippu kerroksen vaihtuessa, enintään N hirttä, valinnaiset tilavuus-/painorajat). Painot puuttuvat,
koska tiheys on null (OQ-V-004) → pakkauslista ja kuormajako ovat `draft` + leima, eikä painorajaa voida tarkistaa. Kuorma:
next-fit asennusjärjestyksessä; rajat (pituus, paino, tilavuus) pyynnöstä tai asetuksista `LOAD_MAX_*` (**esimerkkiarvot**, vastaus
kertoo `limits_source`). Rajan ylittävä nippu → `over_limit` ja kytkentä estetty. `link-shipments` luo kustakin kuormasta vaiheen 3
toimituksen (`planned`, huomautus "Kuorma n/N"); mitään ei lähetetä.

## Luottamusrajat ja roolit
- Tuotanto on vain valmistajaorganisaatiolle. Luku/skannaus/tarkastus/vastaanotto: owner, designer ja uusi rooli **`production`**.
  Muokkaus (työn luonti, jonot, varaus, pakkaus, kuormat, poikkeamien käsittely, reklamaatiot): owner/designer.
  Vapautus, hyväksynnät, validoinnin hyväksyntä, koneen vahvistus, peruutus, tilan päättäminen: vain owner.
- `production`-rooli: kutsutaan `POST /api/invitations {purpose: "production"}` (vain valmistajan omistaja). Rooli ei ole `can_edit`,
  näkee tilaukset ja tarjoukset asiakasnäkymänä (ei kustannuksia, ei provisiota, ei sisäisiä huomautuksia).
- Asiakas näkee vain toimitus- ja reklamaatiotilan (vaiheen 3 toimitukset + `GET /api/claims`, rajaus `customer_org_id`, D-011/BUG-023);
  ei tuotantotöitä, varastoa, laatupoikkeamia eikä sisäisiä huomautuksia. QR-tunnisteet eivät sisällä henkilötietoja.

## Mikä estää tuotannon nyt
- Nousukorkeudet ja hirsisäännöt R-01…R-13 ovat simuloituja → malli `production_blocked` (docs/LOG_RULES.md).
- Toleranssit (OQ-V-006), tiheys/paino (OQ-V-004), todelliset profiilit (DXF/STEP) ja työstösäännöt (OQ-V-003, OQ-V-007) puuttuvat.
- Koneiden rajapintoja ei ole varmistettu → ei adaptereita, ei BTLx/DXF/STEP/IFC-vientiä.
- Rakennesuunnittelijan hyväksyntä on käsin kirjattava; AI ei korvaa pätevää suunnittelijaa.

## Adapterirajapinta (jatkotyö, ei toteutettu)
`logengine.production.MachineAdapter` (abstrakti): `describe()`, `check_machine(profile)`, `export_job(job, fmt) -> bytes`. Adapteri
rekisteröidään (`_REGISTRY`) vasta, kun (1) koneen/ohjelmiston rajapinta on varmistettu valmistajalta, (2) koneprofiili on `verified`
lähteineen ja (3) vapautusportti on auki. Adapteri palauttaa tiedoston; sen lähettäminen koneelle on erillinen, ihmisen hyväksymä toimi.
Muodot (BTL/BTLx, DXF, STEP, IFC) ovat jatkotyötä; luonnos-CSV/JSON on saatavilla jo nyt leimattuna.

## Avoimet / jatkotyö
- Toleranssien, tiheyden, nousukorkeuksien ja työstösääntöjen vahvistus Vaaralta (OPEN_QUESTIONS.md).
- Kuormarajat (pituus/paino/tilavuus) ja kuljetusmuoto: oletukset ovat esimerkkiarvoja.
- Törmäystarkastus ja koneen rajoitukset todellisista koneprofiileista; arvioitujen kestojen kalibrointi.
- Skannaussovellus/mobiili (`/q/<token>`-reitti webissä, PWA); tarrojen tulostus tulostinkohtaisesti.
- Hankinnan kytkentä: ostettavien aihioiden vastaanotto varastoon tilausluonnoksesta.

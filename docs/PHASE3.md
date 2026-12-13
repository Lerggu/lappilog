# Vaihe 3 – Myynti ja hankinta (portaali, tilaukset, jälleenmyyjät)

Suunnitelma ja toteutuksen rajaukset (CLAUDE.md §7, §8, §11, §14, §15, §16, §22). Reitit ja vastausmuodot: `docs/API.md` luku "Vaihe 3".
Taulut: `docs/DATABASE.md` (migraatio 0004).

## Organisaatiolajit ja roolit
| Org.kind | Kuka | Näkee |
|---|---|---|
| `manufacturer` | valmistaja/myyjä | omat projektit, sisäiset kustannukset (owner/designer, D-011), tarjousjono, tilaukset, jälleenmyyjäraportti |
| `reseller` | jälleenmyyjä (sopimus valmistajan kanssa) | omat asiakkaat ja projektit, omat tarjouspyyntönsä, omat myyntinsä ja provisionsa; **ei** valmistajan kustannuksia eikä muiden jälleenmyyjien tietoja |
| `customer` | asiakasorganisaatio tai yksittäinen asiakas (henkilökohtainen org) | vain itselleen jaetut projektit, niiden lähetetyt tarjoukset (asiakasversio), omat tilaukset/toimitukset |

Jäsenyysrooli `customer` (uusi): portaalikäyttäjä; ei muokkausoikeutta, näkee organisaatioonsa jaetut projektit, voi kommentoida,
pyytää tarjousta sekä hyväksyä/hylätä lähetetyn tarjouksen. Roolien `owner`/`designer`/`viewer` oikeudet ennallaan.
Tarjouksen hyväksyntä/hylkäys portaalissa: rooli `customer` tai `owner` (ei `designer`/`viewer`).

## Luottamusrajat (jatkaa D-010/D-011)
1. Asiakas/jälleenmyyjä ei koskaan saa `internal`-serialisointia: portaali käyttää aina `variant=customer` (`quotations.view_json`).
   Tilaus-, toimitus- ja provisiovastaukset rakennetaan erillisillä serialisoinneilla (`customer` / `reseller` / `internal`);
   tilauksille tallennetaan vain asiakashinta (net/vat/gross senteissä) – kustannuksia ei kopioida tilaukseen lainkaan.
2. Asiakas näkee tarjouksen vasta kun se on lähetetty (`sent_at` asetettu). Luonnos/tarkastettu pysyy sisäisenä.
3. Jaettu projekti = `project_shares`-rivi (project_id, customer_org_id, ei peruutettu). Ei riviä → 404 (ei paljasteta olemassaoloa).
   Kaikki portaalikyselyt rajataan `customer_org_id = ctx.org_id`.
4. Tarjouspyynnössä kuluttajan/jälleenmyyjän oma projekti **kopioidaan** valmistajan organisaatioon (tilannevedos, versio 1);
   alkuperäinen ei koskaan avaudu valmistajalle. Pyytäjälle luodaan automaattisesti jako kopioon, jolloin tarjous näkyy portaalissa.
5. Jälleenmyyjä: provisio = sopimusprosentti × tilauksen **veroton asiakashinta** (net_cents), pyöristys ROUND_HALF_UP senttiin
   (nimetty sääntö COMMISSION_ROUND_HALF_UP), prosentti jäädytetään tilaukselle luontihetkellä. Epäaktiivinen sopimus → 0 %.
6. Kutsutoken: `secrets.token_urlsafe(32)`, kannassa vain SHA-256-tiiviste; kertakäyttöinen, vanhenee (1–30 pv, oletus 7);
   token palautetaan vain luontivastauksessa. Ei sähköpostin lähetystä: valmistaja toimittaa linkin itse.
7. Tuotantoon estäminen (§14): tilauksen vahvistus ja tuotantoon vienti → 409 `PRODUCTION_BLOCKED` + `details.reasons[]`, jos
   projektin nykyinen malli on `production_blocked` (simuloidut/puuttuvat tekniset tiedot). Luonnostilaus sallittu aina.
8. Lähetys: tilausluonnoksen (PurchaseOrder) "lähetetty" on pelkkä tilamerkintä (`approved → sent`, vain owner). Mitään ei
   lähetetä ulos (§7, §22).

## Tilakoneet
- Kutsu: `pending → accepted | expired | revoked` (johdettu: accepted_at, revoked_at, expires_at).
- Tarjouspyyntö: `new → in_progress → quoted → closed`; `new|in_progress → closed`; `quoted → closed`.
  `quoted` asettuu automaattisesti, kun pyynnön projektin tarjous merkitään `sent`; `closed(accepted|rejected)`, kun tarjous
  hyväksytään/hylätään. `closed_reason`: `accepted, rejected, declined, withdrawn, other`.
- Tarjous (D-010) ennallaan; uutta: `decided_via` (`staff|customer|reseller`). Asiakas hyväksyy vain `sent`-tilasta;
  esimerkkihinnat vaativat edelleen `acknowledge_example_prices`.
- Tilaus: `draft → confirmed → in_production → delivered → completed`; `draft|confirmed|in_production → cancelled` (syy pakollinen).
  Vahvistus: owner; tarjouksen oltava `accepted`; spec_hash ei saa olla muuttunut (409 `STALE`); ei `production_blocked`;
  esimerkkihintainen tilaus vaatii `acknowledge_example_prices`.
- Toimitus: `planned → dispatched → delivered`; `planned|dispatched → cancelled`. Luonti vain tilauksen ollessa `confirmed|in_production`.
- Tilausluonnos (PurchaseOrder): `draft → approved → sent` (+ `stale`); `sent` vain owner, vain merkintä.

## Auditointi ja rajat
Kaikki tilasiirrot → `audit_logs` (organisaationa se organisaatio, jonka resurssia muutetaan; toimija `user_id`:ssä, portaalitoimissa
`data.actor_org_id`). Tilaus- ja toimitustapahtumat lisäksi `order_events`-tauluun (asiakkaalle näkyvä historia).
Nopeusrajat (prosessikohtaiset, kuten SEC-004): kutsut 30/h/org, tarjouspyynnöt 10/h/käyttäjä, kutsun hyväksynnän virheelliset
yritykset 20/15 min/IP → 429. Listat: `limit` (oletus 50, max 200) + `offset`, kokonaismäärä `X-Total-Count`.

## QA-korjaukset (2026-12-13, docs/QA_COMPONENTS_PHASE3.md; omistaja salli itsenäisen etenemisen)
Päätökset (pääagentti), jotka täsmentävät yllä olevaa:
- **Asiakasrajaus (BUG-023):** tarjouksella, tilauksella ja kommentilla on `customer_org_id`. Tarjous osoitetaan luonnissa tai viimeistään
  lähetyksessä (oletus projektin ainoa aktiivinen jako; usea jako → 422 `CUSTOMER_REQUIRED`); tarjouspyynnöstä syntyvä tarjous kuuluu pyytäjälle.
  Portaalin tarjous-, PDF-, päätös-, tilaus- ja kommenttikyselyt rajataan `customer_org_id = ctx.org_id`. Kommenttiketju = projekti + asiakasorganisaatio.
  Päivittää luottamusrajaa 3: jako antaa pääsyn projektiin, mutta sisältö (tarjous, tilaus, ketju) on vastaanottajakohtaista.
- **Kutsut (SEC-035):** kutsun luonti on yhtenäinen (ei `EMAIL_IN_USE`). Olemassa olevalla osoitteella hyväksyntä vaatii tilin salasanan ja
  liittää jäsenyyden vain, jos tili ei vielä kuulu organisaatioon (muuten 409 `ACCOUNT_IN_ORGANIZATION`). Uudet tilit `email_verified=false`;
  valmistaja näkee merkinnän "Sähköpostia ei vahvistettu" kutsu- ja jakolistoissa, tarjouspyyntöjonossa ja tilauksessa. Toiminta muuten ennallaan;
  varsinainen sähköpostivarmennus on avoin kysymys (OPEN_QUESTIONS-ehdotus raportissa).
- **Tilauksen huomautukset (BUG-024):** `customer_notes` (näkyy) ja `internal_notes` (vain internal). Tapahtumien `note`, `cancel_reason` ja
  toimituksen `tracking_note` ovat asiakkaalle näkyviä (dokumentoitu kenttäkuvauksissa).
- **IP (SEC-036):** `TRUSTED_PROXY_HOPS` (oletus 1, Azure Container Apps), ks. SECURITY.md. **Nopeusrajat (BUG-027):** kommentit 20/min/käyttäjä,
  60/min/ketju; asiakkaan kommenttikiintiö 200/ketju, henkilökunnan 1000/ketju.
- **Tarjouspyyntö (BUG-025):** lähdeprojektin rivilukko + osittainen uniikki-indeksi (409 `ALREADY_REQUESTED`). **Kutsun hyväksyntä (BUG-026):**
  advisory-lukko sähköpostille + uniikkirikko → 409 `ACCEPT_CONFLICT`. **Indeksi (BUG-030):** `quote_requests.quotation_id`.
- **Komponentit (engine):** BUG-028 katteiden `min_pitch_deg` pyöristetty ylöspäin (2 desim.); BUG-029 nimenomainen `heater_type=electric` ilman
  sopivaa kiuasta → VALIDATION_ERROR (loc heater_type); BUG-031 `COMPONENT_DATA_MISSING`-viesti kertoo, ettei status kata puuttuvia kenttiä, ja
  `list_components`-rivillä on `fields_missing`; BUG-032 työkaluskeeman kuvaukset listaavat mallikohtaiset rajat.
- **SEC-037:** API palauttaa vapaatekstit sellaisenaan (JSON); PDF escapoi (`exports/pdf.py:P`), testattu (`test_markup_in_free_text_…`).

## Rajaukset ja avoimet
- Ei kuluttajan itserekisteröintiä (vain kutsu); kuluttaja-/jälleenmyyjätilit syntyvät kutsusta. Avoin kysymys omistajalle.
- Sähköpostilla jo olemassa oleva käyttäjä voi hyväksyä kutsun vain, jos hänellä ei ole jäsenyyttä (SEC-035); monen organisaation käyttäjä ja
  organisaatiovalinta kirjautumisessa puuttuvat (kirjautuminen valitsee vanhimman jäsenyyden).
- Tilaus luodaan valmistajan toimesta hyväksytystä tarjouksesta (`POST …/quotations/{id}/order`); automaattista luontia ei ole.
- Jälleenmyyjän itse kutsuma asiakas näkee vain sille jaetut projektit; jälleenmyyjän tarjouspyynnön tarjous kulkee jälleenmyyjälle.
- `PRODUCTION_BLOCKED` on käytännössä aina voimassa, kunnes hirsisäännöt/nousukorkeus on vahvistettu (OPEN_QUESTIONS.md).

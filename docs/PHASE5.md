# Vaihe 5 – Kansainvälistyminen (kielet, maaprofiilit, white label, markkinapaikka)

Tila: toteutettu, testattu (`services/api/tests/test_phase5.py`, `engine/tests/test_countries.py`). Käännökset ovat **luonnoksia**
(`draft_translation`); ammattikäännös tarvitaan ennen julkista käyttöä. Maakohtaisia rakennusmääräyksiä EI ole mallinnettu eikä
ohjelmisto väitä mitään määräystenmukaisuutta (CLAUDE.md §8, §14).

## 1. Suunnitelma
1. Kielet: fi (lähde), sv, en, de. Kielen valinta: `?lang=` > käyttäjän asetus > `Accept-Language` > organisaation kieli > fi.
   Käyttäjän oma asetus voittaa otsakkeen, koska selain lähettää otsakkeen aina.
2. Maaprofiilit (`manufacturers/countries/country_profiles.json`, `engine/logengine/countries.py`): FI, SE, NO, DE, AT, EE.
3. White label: brändäys, julkinen branding-API, upotettava suunnittelija (embed), CORS ja CSP organisaatiokohtaisesti.
4. Markkinapaikan perusta: valmistajahakemisto, toimitusmaasuodatus, ohjausten kirjaus. Ei maksuja eikä provisioita.
5. AI: järjestelmäkehote ja simulaattori käyttäjän kielellä; kielto väittää määräystenmukaisuutta.

## 2. Kielet ja virheet
- Koodit `fi|sv|en|de`; oletus `fi`. `GET /api/i18n` palauttaa kielet ja käännöstilan (`fi: source`, muut `draft_translation`).
- Virheissä `detail.code` on aina vakaa. `detail.message` on pyydetyllä kielellä: `fi` säilyttää alkuperäisen tarkan viestin,
  muut kielet saavat luettelon yleisviestin (`app/i18n/errors.json`: 84 koodia fi/en, 41 koodia sv/de). Puuttuva → en → fi.
  `detail.lang` kertoo viestin todellisen kielen; `Content-Language` asetetaan aina virhevastauksiin.
- PDF (raportti, tarjous, tarrat, kokoonpano-ohje): `?lang=` tai käyttäjän kieli; sanastot `app/i18n/pdf_glossary.json` (172 avainta).
- Insinöörin yksityiskohtaiset viestit (engine, työkalujen tulokset) ovat toistaiseksi suomeksi.

## 3. Maaprofiilit ja ALV
- Profiili: maa, valuutta (EUR/SEK/NOK), ALV-kannat lähteineen, formaatit, yksiköt (mm sisäisesti).
- `snow_load`, `wind_load`, `building_regulations`: `null`, status `missing`, huomautus "tarkistettava kansallisesta liitteestä".
- **ALV-kantoja EI ole voitu todentaa lähteestä** (verkkoyhteys viranomaissivuille estetty). Arvot: FI 25,5, SE 25, NO 25, DE 19, AT 20,
  EE 24, status `provisional`, `checked_on: null`. Tarjous saa varoituksen `VAT_RATE_PROVISIONAL` ja vastuuvapauslauseen. Omistajan
  on tarkistettava kannat ennen tuotantokäyttöä.
- ALV-ensisijaisuus tarjouksessa: pyynnön `vat_pct` > maaprofiilin normaalikanta > hinnaston ALV. `data.vat_source` = `request|country_profile|price_list`.
- Maa on organisaatiolla (`organizations.country`) ja projektilla (`projects.country`, oletus organisaation maa).
- Valuutta: sisäinen EUR (`amount_minor`). Tarjous pysyy EUR:na. Näyttövaluutta (SEK/NOK) vain käsin annetulla `fx_rate`-kurssilla
  (sääntö `FX_ROUND_HALF_UP`, ohjeellinen, `fx_rate_entered_manually`); ilman kurssia 422 `FX_RATE_REQUIRED`. Ei ulkoista kurssirajapintaa.

## 4. White label
- Brändäys (`org_branding`): nimi, logo (PNG/JPEG/WebP, max 200 000 t, taikatavutarkistus, SVG hylätään), värit `#rrggbb`,
  sähköpostiallekirjoitus (pelkkää tekstiä), `published`.
- Oma verkkotunnus: kenttä `custom_domain`; **`custom_domain_verified` asettaa vain operaattori kannassa**, ei API. DNS/TLS ei automatisoitu.
  Julkinen hakuun vain vahvistettu verkkotunnus.
- Julkinen branding: vain `slug,name,logo_url,colors,language,country,embed_enabled`; ei sisäisiä kustannuksia, org-id:tä eikä sähköposteja (D-011).
- Embed: `org_embed_settings` (enabled, allowed_origins ≤ 20, vain https-originit; ei jokereita/IP/polkuja).
  Frontend asettaa CSP `frame-ancestors` -otsakkeen lukemalla `GET /api/public/orgs/{slug}/embed` (`csp_frame_ancestors`).
  CORS: `PublicCORS`-middleware; julkiset GET-reitit `*`, `/api/public/embed/{slug}/…` organisaation allowed_origins-listalla, muuten `CORS_ORIGINS`.
- Anonyymi luonnossessio: token `es_…` (kannassa vain SHA-256), otsake `X-Embed-Session`, sidottu Originiin, projekti kuuluu valmistajalle
  (`projects.source='embed'`, ei näy `GET /api/projects`-listassa). Sallitut työkalut: suunnittelutyökalut ilman `create_project`, kustannus-, tilaus-
  ja tuotantotyökalut kielletty. Rajat: kutsut/sessio, kutsut/min, sessiot/tunti/IP, sessiot/pv/org, liidit/tunti/IP, liidit/pv/org (`config.py`).
- Liidi: `POST …/session/quote-request` (suostumus pakollinen) → `embed_leads` (henkilötietoa), sessio lukitaan, `marketplace_referrals`-rivi. Ei sisäisiä kustannuksia.
- Siivous: `python -m app.embed_cleanup` (vanhentuneet sessiot + säilytysajan ylittäneet liidit anonymisoidaan) ajetaan tunnin välein Container Apps Job -työnä (`infra/apps.bicep`, `embedCleanup`, cron `17 * * * *`; BUG-051).

## 5. Markkinapaikan perusta
- `manufacturer_profiles`: `listed` (opt-in, vaatii slugin), kuvaus, verkkosivu, `ships_to_countries`, `languages`.
- Julkinen hakemisto `GET /api/public/manufacturers` (suodatus `country`, `language`, `q`, `accepts_quote_requests`; sivutus, `X-Total-Count`).
- Kirjautunut kuluttaja: `GET /api/manufacturers?country=XX`. Pyyntö vieraaseen maahan: 422 `COUNTRY_NOT_SERVED`, jos valmistaja on ilmoittanut toimitusmaat.
- `marketplace_referrals`: vain kirjaus; `commission_pct` aina null.

## 6. AI
Pääkehote vakio (välimuisti); toinen lohko `language_block(lang,country)`. Sääntö 11: ei määräystenmukaisuusväitteitä. Simulaattori vastaa
fi/en/sv/de (kiinteät vastaukset; en/sv/de-komennot normalisoidaan suomeksi). Työkalut ennallaan.

## 7. Rajoitukset
Rajoittimet ovat prosessikohtaisia (usea replika → jaettu varasto, esim. Redis). CAPTCHA puuttuu (OQ-I-004). Sähköpostia ei lähetetä.

## 8. QA-korjaukset (docs/QA_PHASE5.md, 2026-12-13)
- **Rajat (SEC-046, BUG-050, BUG-053)**, kaikki ympäristömuuttujia (`config.py`, 0 = ei rajaa): `PUBLIC_REQUESTS_PER_MINUTE_PER_IP` (120, sivulataukset/hakemisto),
  `EMBED_API_REQUESTS_PER_MINUTE_PER_IP` (600, session tila/työkalut/työkalukutsu; oma ämpäri, ei kuluta julkista rajaa), `EMBED_SESSIONS_PER_HOUR_PER_IP` (10),
  `EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG` (30), `EMBED_SESSIONS_PER_DAY_PER_ORIGIN` (250, kannasta), `EMBED_SESSIONS_PER_DAY_PER_ORG` (500),
  `EMBED_LEADS_PER_HOUR_PER_IP` (5), `EMBED_LEADS_PER_DAY_PER_IP` (10), `EMBED_LEADS_PER_DAY_PER_ORIGIN` (100, kannasta), `EMBED_MAX_LEADS_PER_DAY_PER_ORG` (200).
  IP-rajoitusavain: IPv6 = /64-etuliite, IPv4-mapped = IPv4. NAT-/yritysverkon takana IP-rajat voi nostaa ympäristömuuttujilla. CAPTCHA: ei toteutettu (OQ-I-004).
- **Frame-ancestors (SEC-045)**: proxy käyttää LRU-välimuistia (hyvät/negatiiviset erillään), stale-while-error (1 h) ja `X-Internal-Token`-otsaketta
  (`INTERNAL_API_TOKEN` sekä API:ssa että webissä, vain ympäristöstä/Key Vaultista). Ilman muuttujaa haku kuluttaa normaalia IP-rajaa. Fail closed ilman hyvää arvoa.
- **Verkkotunnus (SEC-042)**: uniikki vain vahvistetuille (`custom_domain_verified`); asetettaessa luodaan satunnainen DNS TXT -haaste
  (`_lappilog-verify.<domain>` = `lappilog-verify=<token>`, vain omistajan näkymässä). `POST /api/org/branding/domain/verify` odottaa DNS-hakua (`services/intl.txt_lookup`, TODO, OQ-I-006); toistaiseksi vahvistaa operaattori.
- **Tunnukset (SEC-043)**: varatut sanat (`intl_validation.RESERVED_SLUGS`) ja vapautuneen slugin karenssi 90 vrk (`slug_reservations`, `SLUG_QUARANTINE_DAYS`); entinen omistaja saa slugin takaisin.
- **Liidit (SEC-049)**: `LEAD_RETENTION_MONTHS` (oletus 24 = esimerkkiarvo, OQ-I-005) → anonymisointi siivousajossa; `DELETE /api/leads/{id}` (owner); `ip_hash` = HMAC-SHA256 suolalla `EMBED_IP_HASH_SALT`
  (Key Vault; ilman suolaa tuotannossa ei tallenneta lainkaan); migraatio 0009 nollasi vanhat suolaamattomat tiivisteet.
- **Brändi (SEC-048, BUG-052)**: `brand_name` ilman Cc/Cf/Zl/Zp-merkkejä. Ulkoista `logo_url`:ia ei tueta (turvallisempi: ei kolmannen osapuolen pikseliä, CSP `img-src` sallii vain oman API-originin); vain ladattu logo.
  Web: `?org=`-brändäys näyttää vain julkaistun (API palauttaa 404 muille); kirjautumissivun alustatunniste on web-tiimin tehtävä.
- **Upotus (BUG-046/047/049, SEC-044)**: `confirm_*` → 403 `ARG_NOT_ALLOWED`; epäonnistuneet työkalukutsut kuluttavat kutsukattoa; `consent` StrictBool; käyttöön ottamaton upotus = 404.
- **Muut**: `Vary: Accept-Language` + `Content-Language` maaprofiilivastauksiin (BUG-048); `allowed_origins`-oletusportti (:443/:80) normalisoidaan pois (BUG-054). SEC-047 (julkiset hinnat embedissä) jätetty ennalleen, OQ-I-007.

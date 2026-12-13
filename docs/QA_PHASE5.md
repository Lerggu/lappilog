# QA- ja tietoturvakatselmointi: vaihe 5 (commit 05f2e75, kielet, maaprofiilit, white label, embed, markkinapaikka)

Päiväys 2026-12-13 · katselmoija security-engineer / QA (riippumaton) · lähdekoodia ei muokattu.
Numerointi jatkaa: BUG-046… ja SEC-042… (edellinen: BUG-045, SEC-041).
Tarkastetut: `services/api/app/routers/{public,intl}.py`, `services/{embed,intl}.py`, `intl_validation.py`, `embed_cleanup.py`, `ratelimit.py`,
`errors.py`, `i18n/__init__.py`, `ai/prompts.py` (language_block), `services/quotations.py` (resolve_vat), migraatio 0008, `main.py` (PublicCORS),
`apps/web/src/{proxy.ts,lib/csp.ts,lib/brand.ts,lib/phase5.ts,components/Brand.tsx,components/embed/EmbedApp.tsx}`, `next.config.ts`, `infra/apps.bicep`,
docs/PHASE5.md, docs/API.md "Vaihe 5", D-011, D-015, CLAUDE.md §14-§15.
Probe-testit: `services/api/tests/qa_probes/test_qa5_phase5.py` (33 testiä). Vahvistetut virheet ovat `xfail(strict=True)`: testi kuvaa ODOTETUN
käytöksen ja muuttuu XPASS-virheeksi, kun korjaus tulee (silloin xfail poistetaan). Web-puolen löydökset (SEC-045 osin, BUG-052) on todennettu
koodista ja API-tason toistolla; selainta ei ajettu (toinen agentti muokkaa apps/web-käännöksiä).

## Testitulokset (todelliset luvut)

| Komento | Tulos |
|---|---|
| `cd engine && .venv/bin/pytest -q` | **854 passed** (108 s) |
| `cd services/api && TEST_DATABASE_URL=…/lappilog_qa5 TEST_MIGRATION_DATABASE_URL=…/lappilog_qa5_mig .venv/bin/pytest -q` (lähtötaso, ilman probeja) | **585 passed, 1 warning** (369 s) |
| `… pytest -q tests/qa_probes/test_qa5_phase5.py -rxX` | **23 passed, 10 xfailed** (9 s) |
| `… pytest -q tests` (koko sarja probeineen) | **608 passed, 10 xfailed, 1 warning** (358 s) = 585 + 23 |

## Yhteenveto

Peruspuolustus on kunnossa: embed-token on 256-bittinen (`secrets.token_urlsafe(32)`, kannassa vain SHA-256), sessio on sidottu organisaatioon ja
Originiin, vanheneminen ja liidin jälkeinen lukitus toimivat, työkaluallowlist ei sisällä kustannus-/tarjous-/hankinta-/tuotanto-/set_lock-/
create_project-työkaluja, CORS-allowlist ei heijasta vierasta originia eikä sallii tunnuksia, Origin-vertailu on tarkka (null, http, kauttaviiva,
isot kirjaimet, aliverkkotunnus-liite hylätään), värit ja logo validoidaan palvelimella (CSS-injektio, SVG, polyglot palvelu `nosniff` + sandbox-CSP),
`Accept-Language`/`?lang` normalisoidaan kiinteään joukkoon (ei otsakeinjektiota), AI:n kielilohko saa vain kiinteän kielinimen ja staattisen
maaprofiilin, ALV-ensisijaisuus (pyyntö > maaprofiili > hinnasto) ja rajat (0-100, ei NaN) pitävät. Vakavia (kriittinen/korkea) löydöksiä ei ole.
Keskitasoa ovat embedin saatavuuteen (anonyymi DoS) ja verkkotunnus-/tunnuskaappaukseen liittyvät asiat.

| Tunniste | Vakavuus | Aihe |
|---|---|---|
| SEC-045 | Keskitaso | Next-proxyn frame-ancestors-haku jakaa yhden IP-rajan: yksi hyökkääjä kaataa kaikkien tenanttien upotukset (fail closed) |
| SEC-042 | Keskitaso | Vahvistamaton `custom_domain` varaa verkkotunnuksen oikealta omistajalta (DOMAIN_TAKEN) |
| SEC-046 | Keskitaso | Organisaatiokohtaiset päiväkiintiöt (500 sessiota, 200 liidiä) tyhjennettävissä anonyymisti; ei CAPTCHAa, sähköpostia ei vahvisteta |
| BUG-051 | Keskitaso | `embed_cleanup` ei ole ajastettu infra/-määrityksissä: sessiot ja projektit kertyvät rajatta |
| BUG-050 | Matala-keski | IP-rajat avaimena täysi IPv6-osoite (/64 ohittaa sessio- ja liidirajat) |
| BUG-048 | Matala-keski | `/api/countries`: `Cache-Control: public` mutta kieli Accept-Languagesta ilman `Vary` |
| SEC-043 | Matala-keski | Varattuja tunnuksia (api, admin, www, embed, login) voi ottaa slugiksi; vapautunut slug on heti otettavissa (upotusosoitteen kaappaus) |
| SEC-049 | Matala-keski | Liidien henkilötiedoille ei säilytysaikaa eikä poisto-oikeutta; `ip_hash` suolaamaton |
| SEC-048 | Matala | `?org=<slug>` ja brand_name: tenantin hallitsema nimi/logo näytetään aidolla kirjautumissivulla (kalastelu); bidi-merkit sallittu |
| BUG-046 | Matala | Embed hyväksyy `confirm_replace`/`confirm_locked` (source='ui') |
| BUG-047 | Matala | Epäonnistuneet työkalukutsut eivät kasvata session kutsulaskuria (rollback) |
| BUG-049 | Matala | `consent` hyväksyy pydantic-koersion (`"yes"`, `1`) |
| SEC-044 | Matala | 404 vs 403 EMBED_DISABLED paljastaa julkaisemattoman organisaation slugin |
| BUG-052 | Matala | Ulkoinen `logo_url` estyy omalla CSP:llä (`img-src` ei salli vierasta https-originia) |
| BUG-053 | Matala | NAT-/CGNAT-takana 10 sessiota/tunti/IP ja yhteinen 120/min julkinen raja estävät aidot kävijät; tool-kutsut kuluttavat julkista rajaa |
| BUG-054 | Matala | `allowed_origins` säilyttää oletusportin (`https://x.fi:443`), joka ei koskaan täsmää selaimen Originiin |
| SEC-047 | Info | Embedin `list_components` palauttaa `price_eur` (julkiset vähittäishinnat) vaikka UI väittää "ei hintoja" |

## Löydökset (vakavuusjärjestyksessä)

### SEC-045 (keskitaso) Frame-ancestors-haku kuluttaa jaetun IP-rajan: anonyymi DoS kaikkiin upotuksiin
- Tiedostot: `apps/web/src/proxy.ts:23` (fetch ilman asiakkaan IP:tä), `:29` (`cache.clear()` yli 500 avaimella), `services/api/app/routers/public.py:32` (`_public`), `routers/auth.py:38` (`_client_ip`).
- Toisto (API-taso): `tests/qa_probes/test_qa5_phase5.py::test_embed_config_not_starvable_by_shared_ip_quota`. Proxy kutsuu `GET /api/public/orgs/{slug}/embed` jokaisesta `/embed/*`-pyynnöstä, ja kaikki haut tulevat Next-palvelimen yhdestä IP:stä. Hyökkääjä pyytää `/embed/<satunnainen>` yli 120 kertaa minuutissa: (1) jokainen uniikki slug on välimuistin ohitus ja 501. avain tyhjentää koko välimuistin (myös aidot 60 s:n merkinnät), (2) API vastaa 429 kaikille proxyn hauille, (3) proxy tulkitsee virheen "fail closed" -tilaksi, `frame-ancestors 'none'`, ja kaikki tenanttien upotukset menevät rikki, kunnes hyökkäys loppuu (virheen TTL 5 s).
- Odotettu: yhden anonyymin asiakkaan liikenne ei vaikuta muiden upotuksiin. Todellinen: 429 -> `'none'`.
- Korjaus: proxy välittää asiakkaan IP:n (X-Forwarded-For) tai käyttää sisäistä, rajoittamatonta reittiä/jaettua salaisuutta; negatiivinen välimuisti (tuntematon slug) pitkä TTL ja erillinen kokorajoitus ilman `clear()`-tyhjennystä (LRU); aidolle tenantille pitkä "stale-while-error"-välimuisti (palvelee viimeisen hyvän allowlistin API-virheessä, rajoitetun ajan). Slugin kirjainkoko normalisoitava (`toLowerCase()`) avaimeksi.

### SEC-042 (keskitaso) Verkkotunnuksen kaappaus vahvistamattomalla väitteellä
- Tiedostot: `routers/intl.py:169` (asetus, `custom_domain_verified=False`), `:143` (409 DOMAIN_TAKEN), migraatio 0008 (`uq_organizations_custom_domain` kaikille riveille, ei vain vahvistetuille).
- Toisto: `test_unverified_domain_claim_does_not_block_real_owner`. Mikä tahansa owner (myös asiakasorganisaatio) asettaa `custom_domain=brand.example.fi`; todellinen omistaja saa `409 DOMAIN_TAKEN` eikä voi ottaa omaa tunnustaan käyttöön ennen kuin operaattori purkaa varauksen.
- Odotettu: vahvistamaton väite ei estä toista. Todellinen: ensimmäinen väittäjä varaa.
- Korjaus: uniikkius vain vahvistetuille (`unique where custom_domain_verified`), vahvistus DNS TXT -haasteella; vahvistamattomat väitteet vanhenevat (esim. 14 pv) ja rajataan määrällisesti.

### SEC-046 (keskitaso) Organisaation päiväkiintiöiden anonyymi tyhjennys
- Tiedostot: `services/embed.py:60-67` (500 sessiota/pv/org), `:155-161` (200 liidiä/pv/org), `routers/public.py:313-336`, `ratelimit.py` (per IP, muistissa, per replika).
- Toisto (laskennallinen + BUG-050-testi): sessio 10/h/IP ja liidi 5/h/IP. 100 IP-osoitetta (tai yksi IPv6 /64) täyttää 500 sessiota ja 200 liidiä tunneissa; sen jälkeen aidot kävijät saavat `EMBED_LIMIT` koko päivän. Liidit eivät vaadi sähköpostin vahvistusta, joten roskaliidit täyttävät valmistajan jonon ja osoitteita voi käyttää kolmannen osapuolen häiritsemiseen (osoite tallentuu, viestiä ei lähetetä).
- Odotettu: yksittäinen hyökkääjä ei estä muita; liidit erotettavissa roskasta. Todellinen: kiintiöt jaettu kaikille anonyymeille.
- Korjaus: CAPTCHA / proof-of-work liidille ja sessiolle (docs/PHASE5.md §7 myöntää puutteen), liidin sähköpostivahvistus ennen valmistajalle näkymistä, liidikiintiö jaettuna aidon (sessio-aktiivisuus >= N työkalukutsua) ja muun liikenteen kesken, jaettu raja-arkisto (Redis) usealle replikalle, hälytys kiintiön täyttyessä.

### BUG-051 (keskitaso) Siivousajoa ei ole ajastettu
- Tiedostot: `embed_cleanup.py`, `services/embed.py:180` (`purge_expired`, 500 / ajo), `infra/apps.bicep` (ei Container Apps Job -resurssia), `.github/workflows` (ei ajastusta).
- Toisto: `test_embed_cleanup_is_scheduled_in_infra` (grep infra + workflows: ei viittausta). Jokainen sessio luo projektin, version, audit- ja tool_event-rivejä ja jää kantaan; 500 sessiota/pv/org ja aktiiviset editoinnit (<= 300 versiota/sessio) kasvattavat tietokantaa rajatta, eikä `purge_expired` poista mitään ilman ajoa.
- Odotettu: ajastettu työ (esim. tunnin välein) ja hälytys. Todellinen: vain manuaalinen `python -m app.embed_cleanup`.
- Korjaus: Container Apps Job (cron) bicepissä, silmukka kunnes `purge_expired` palauttaa 0; kohtuullinen aikaraja vanhentuneelle; mittari ajoon.

### BUG-050 (matala-keski) IPv6-osoitteet rajoittimen avaimena
- Tiedostot: `routers/auth.py:38-49` (`_client_ip` palauttaa täyden osoitteen), `ratelimit.py` (`es:`/`el:`/`pub:`-avaimet).
- Toisto: `test_session_rate_limit_aggregates_ipv6_prefix`: 15 sessiota osoitteista `2001:db8:1:2::1..f` (sama /64) kaikki läpi, vaikka raja on 10/h.
- Korjaus: normalisoi IPv6 /64-etuliitteeksi (IPv4 /32) ennen avaimen muodostusta.

### BUG-048 (matala-keski) `/api/countries` välimuistissa ilman `Vary: Accept-Language`
- Tiedosto: `routers/public.py:62`, `:71` (`_cache(response, 300)` + `_lang(request)`).
- Toisto: `test_countries_cache_varies_on_accept_language`. Maiden nimet palautetaan `Accept-Language`n mukaan, mutta vastaus on `public, max-age=300` ilman `Vary`: jaettu välimuisti (CDN/Front Door) voi tarjota saksankieliset nimet suomenkieliselle. (`?lang=` on eri URL, ei ongelma.) Myös `Content-Language` puuttuu.
- Korjaus: `Vary: Accept-Language` (tai `private`/ei välimuistia ilman `?lang`-parametria) ja `Content-Language`.

### SEC-043 (matala-keski) Varatut ja uudelleenkäytettävät tunnukset
- Tiedostot: `intl_validation.py:17` (SLUG_RE), `routers/intl.py:165`.
- Toisto: `test_reserved_slugs_rejected`: `api`, `admin`, `www`, `embed`, `login` hyväksytään. Lisäksi tunnuksen vaihto vapauttaa vanhan heti: kuka tahansa voi ottaa vanhan slugin, jolloin tenantin sivustolle jääneet iframe-osoitteet `/embed/<vanha>` näyttävät toisen organisaation suunnittelijan ja liidit menevät sille (oman allowlistin pitää sisältää upottajan origin, joten hyökkääjä voi sen lisätä).
- Brändin kaappaus: ensimmäinen ottaa tunnuksen (esim. valmistajan tuotenimi) ja listautuu hakemistoon ilman omistajuuden vahvistusta.
- Korjaus: varattujen sanojen lista, tunnuksen vaihdon jälkeen vanha tunnus varattuna (esim. 90 pv) ja uudelleenohjaus/410, listaus hakemistoon vaatii operaattorin hyväksynnän (verified-tila).

### SEC-049 (matala-keski) Liidien henkilötietojen elinkaari
- Tiedostot: `routers/intl.py:331-373` (ei DELETE/anonymisointi), `services/embed.py:44-47` (`hash_ip`, ei suolaa), `:180-191` (liidit säilyvät, sessiot ja projektit säilyvät ikuisesti).
- Havainnot: (1) nimi, sähköposti, puhelin, viesti säilyvät ilman säilytysaikaa ja ilman poisto-/anonymisointireittiä (GDPR: poisto-oikeus, minimointi). (2) `ip_hash = sha256("embed-ip:"+ip)` on suolaamaton ja IPv4-avaruus on kokonaan läpikäytävissä, joten hash on käytännössä pseudonyymi, ei anonyymi. (3) Hyvää: audit-lokiin ei kirjata yhteystietoja (testattu), liidin näkevät vain valmistajan owner/designer (viewer/production/customer 403, vieras organisaatio 403/404; testattu).
- Korjaus: säilytysaika (esim. 12 kk, konfiguroitava) + `DELETE /api/leads/{id}` (anonymisoi, ei fyysistä audit-poistoa), HMAC-suolattu `ip_hash` (salainen avain Key Vaultissa) ja lyhyt säilytys, tietosuojaseloste-linkki suostumuksessa.

### SEC-048 (matala) Brändin esitys: `?org=` ja nimi
- Tiedostot: `apps/web/src/components/Brand.tsx:34` (`?org=<slug>` lataa minkä tahansa julkaistun brändin pääsovelluksen sivuille), `routers/intl.py:92` (brand_name vapaa teksti).
- Havainto: `https://<app>/login?org=<slug>` näyttää aidolla sovellusdomainilla hyökkääjän valitseman nimen ja logon; nimeä ei vahvisteta (ei estä "Pankki Oy"-tyyppisiä) ja bidi-/muotoilumerkit (U+202E) sallitaan (todennettu: PATCH 200). Värit ja logo ovat turvallisia (CSS-injektio ja skriptit estetty), mutta kalasteluriski on olemassa.
- Korjaus: `?org=` vain ei-kirjautumisnäkymissä pois käytöstä tai vahvistettu (verified) brändi; brand_name: hylkää Unicode-ohjaus- ja bidi-merkit (kategoriat Cf, Cc), jaettu "brändi vahvistettu" -lippu.

### BUG-046 (matala) Embed sallii `confirm_replace` / `confirm_locked`
- Tiedosto: `services/embed.py:140` (`source="ui"`, args läpi sellaisenaan), `services/projects.py:160-168`.
- Toisto: `test_embed_rejects_confirm_args`: sessiossa `create_from_template` ilman lippua -> 409 CONFIRM_REQUIRED, mutta `confirm_replace:true` -> 200 ja suunnitelma korvataan. Vaikutus on vain anonyymin oman luonnoksen sisällä (set_lock ei ole sallittu), mutta toimeksiannon mukaan embedissä näitä ei pitäisi hyväksyä (sama linja kuin AI:lla, `policy.APPROVAL_ARGS`).
- Korjaus: embed-ajossa `args` puhdistetaan `policy.denied_args`-kentistä (ARG_NOT_ALLOWED) tai `source="ai"`-tyyppinen kanava; UI:n hyväksyntäkoukku vain kirjautuneelle.

### BUG-047 (matala) Epäonnistuneet kutsut eivät kuluta kutsukattoa
- Tiedosto: `services/embed.py:138` (`sess.tool_calls += 1`), `routers/public.py:306-307` (virhe -> rollback).
- Toisto: `test_failed_tool_calls_count_against_session_cap` (6 virhekutsua kattoa 3 vastaan: kaikki 422). Minuuttiraja (60/min) kuitenkin rajaa (`test_failed_calls_still_hit_minute_rate`), joten kyse on rajatusta CPU-/lukkokuormasta (projekti FOR UPDATE + validointi), ei rajattomasta.
- Korjaus: laskuri omassa transaktiossaan (commit ennen virheen nostoa) tai erillinen virhekutsuraja.

### BUG-049 (matala) Suostumus löysästi tyypitetty
- Tiedosto: `routers/public.py:303` (`consent: bool`).
- Toisto: `test_consent_must_be_strict_boolean`: `"consent":"yes"` hyväksytään. Suostumuksen pitää olla aktiivinen `true`.
- Korjaus: `StrictBool`.

### SEC-044 (matala) Julkaisemattoman organisaation olemassaolo paljastuu
- Tiedosto: `routers/public.py:220-233`. Tuntematon slug 404, mutta olemassa oleva julkaisematon/embed-pois organisaatio 403 EMBED_DISABLED. Toisto: `test_embed_unknown_vs_unpublished_slug_indistinguishable`. Julkisia slugeja on helppo luetella; mahdollistaa julkaisemattomien asiakkaiden kartoituksen.
- Korjaus: palauta sama 404 (tai sama EMBED_DISABLED) molemmissa.

### BUG-052 (matala) Ulkoinen `logo_url` ei näy (CSP)
- Tiedosto: `apps/web/src/lib/csp.ts:16`: `img-src 'self' data: blob: <api>`, mutta API sallii `logo_url` ja `Brand.tsx` näyttää minkä tahansa https-osoitteen. Selain estää ulkoisen logon. Ei tietoturvahaitta (CSP toimii oikein), mutta ominaisuus ei toimi ja on dokumentoimatta. Toistettu koodista, ei selaimessa.
- Korjaus: joko poista `logo_url` ja käytä vain ladattua logoa (suositus: ei kolmannen osapuolen seurantapikseliä kävijöille) tai dokumentoi.

### BUG-053 (matala) NAT-/jaetun IP:n saatavuus ja rajojen yhteiskäyttö
- Tiedostot: `config.py:66-72`, `routers/public.py:32-37` (jokainen embed-reitti, myös työkalukutsu, kuluttaa 120/min julkisen rajan lisäksi sessiokohtaisen 60/min).
- Havainto: yritys-/operaattoriverkon takana 10 kävijää tunnissa täyttää sessioiden IP-rajan; yksi aktiivinen editoija (60 työkalukutsua/min + tilahaut) syö koko IP:n 120/min budjetista ja estää muut samasta IP:stä. Korjaus: erilliset ämpärit (embed-työkalut eivät kuluta `pub:`-ämpäriä), sessio-IP-raja kohtuullisemmaksi + CAPTCHA/PoW ylitykselle.

### BUG-054 (matala) Oletusportti allowlistissa
- Tiedosto: `intl_validation.py:95-109`. `check_origin("https://x.fi:443")` palauttaa `https://x.fi:443` (todennettu), eikä selain koskaan lähetä sitä Originissa. Tenantin lista näyttää oikealta mutta upotus ei toimi (fail closed, ei vuotoa). Korjaus: pudota oletusportti (https 443, http 80) normalisoinnissa; samaa origin-listaa käytetään CSP:ssä, jossa `:443` kelpaa.

### SEC-047 (info) Embed palauttaa komponenttien vähittäishinnat
- `list_components` (sallittu embedissä) palauttaa `price_eur`, `price_status`, `price_unit`; arvot ovat julkisista lähteistä (`public_retail_price_…`), ei sisäisiä kustannuksia (testi: ei cost/margin/internal-avaimia). UI-teksti ja PHASE5 kuitenkin sanovat "ei hintoja"; päätä tahallisuus (D-011-linjaus: hinnat vain `can_see_internal`). Korjaus: poista `price_*` embed-vastauksista tai kirjaa päätös.

## Tarkastettu, ei löydöksiä (testattu tai koodista varmistettu)
- Token-entropia: 43 base64url-merkkiä (256 bittiä), uniikit, vain hash kannassa; väärä/puuttuva/liian pitkä/vieraan org:n token -> 401 EMBED_SESSION_INVALID; vanhentunut -> EXPIRED (sekä tila- että liidireitillä); liidin jälkeen työkalut ja uusi liidi 409 LOCKED.
- Resurssit: työkaluskeemoissa rajat (nimi <= 100, polygon <= 64, offset/mitat rajattu, `additionalProperties:false`); runko <= 1 MiB; ikkunatulva pysähtyy päällekkäisyystarkistukseen; 300 kutsua/sessio, 60/min (vastauskokoa ei mitattu isolla mallilla).
- Origin: puuttuva Origin -> 403 sessiota luotaessa (muissa kutsuissa token on pääsyhallinta); `null`, http, loppukauttaviiva, isot kirjaimet, `:443`, aliverkkotunnus-liite, `*`, tyhjä -> 403 ilman ACAO:ta. Allowlist-validointi hylkää jokerit, polun, tunnukset, IP:t, http (paitsi localhost ei-tuotannossa).
- CORS: ei heijastusta allowlistin ulkopuolelle, ei `Allow-Credentials`, `Vary: Origin`, preflight 403 vieraalle; avoimet GET-reitit `*` ilman tunnuksia, vain GET/HEAD/OPTIONS; muut reitit vain `CORS_ORIGINS` (tuotannossa = web-URL). (Pieni huomio: `_lookup_origins` tekee kantahaun jokaisesta embed-pyynnöstä, jossa on Origin, ennen rajoitinta; kevyt, mutta ohittaa IP-rajan. Välimuisti suositeltava.)
- Julkinen tietosisältö: branding/embed/hakemisto eivät sisällä org-id:tä, sähköpostia, allekirjoitusta, verkkotunnuksen vahvistustilaa, kustannuksia (avainskannaus testattu); vahvistamaton domain ei resolvoidu (`published_by_domain`); hakemisto vain `listed` + manufacturer + slug; LIKE-jokerit escapataan, `limit <= 100`, `offset <= 10000`; asiakasorganisaatio ei pääse listalle (403).
- Brändäys: värit `#rrggbb`, CSS-injektioyritykset (`;}`, `url()`, `expression`, rivinvaihto) 422; web `sanitizeBrand`/`brandCssVars` validoi uudelleen; logo: SVG/HTML/gif hylätty, tyyppi vs. magic bytes, 200 kB, polyglot (PNG-otsake + HTML) tallentuu mutta palvelu `image/png` + `nosniff` + `Content-Security-Policy: default-src 'none'; sandbox`; julkaisun peruutus poistaa logon julkisesta (välimuistin TTL 1 h).
- frame-ancestors-proxy: slug-regex ennen hakua, `encodeURIComponent`, originit validoidaan uudelleen (`isValidOrigin`, ei `;`, välilyöntejä, jokerit), vain `enabled===true`, virhe/aikakatkaisu/tuntematon -> `'none'`; X-Frame-Options vain pois embed-reitiltä; välimuistimyrkytys slugilla ei mahdollinen (avain = slug, arvo vain API:lta; kirjainkokoerot vain täyttävät välimuistia, ks. SEC-045).
- i18n: `Content-Language` aina kiinteästä joukosta fi/sv/en/de (CRLF/NUL/pitkä/`*`/virheellinen q testattu); virheviestit staattisista katalogeista ilman parametrisubstituutiota; validointivirhe ei toista syötettä viestissä; PDF-sanaston `.format` käyttää vain kiinteitä mallipohjia.
- AI: `language_block` saa kielen vain `LANGUAGE_NAMES`-hausta ja maan staattisesta profiilista; kehoteinjektio kielikoodista ei mahdollinen. Maaprofiilin lumi/tuuli/määräykset null + missing.
- ALV: pyyntö > maaprofiili (DE 19 provisional + `VAT_RATE_PROVISIONAL`) > hinnasto; `vat_pct` -5/1000/NaN/Infinity/24.999 -> 422; `fx_rate` 0/-1/1e30/NaN -> 422.
- Migraatio 0008: CHECK-rajoitteet (kieli, maa, slug-muoto, source), uniikki slug (osittainen), `embed_sessions.token_hash` UNIQUE, liidi `session_id` UNIQUE (yksi liidi/sessio), ON DELETE -säännöt järkevät; downgrade testattu olemassa olevassa sarjassa.
- Käyttöoikeudet: leads/embed/marketplace-asetukset vain valmistajan owner/designer (editor) tai owner; viewer/production/customer 403; ristiin-organisaatio 403/404; embed-token ei kelpaa Bearer-tunnuksena eikä toisen organisaation slugille.

## Avoimet kysymykset omistajalle
1. Saako embed näyttää komponenttien julkiset vähittäishinnat (SEC-047)?
2. Liidien säilytysaika ja tietosuojaseloste (SEC-049)?
3. Tunnuksen/verkkotunnuksen vahvistusprosessi ja hakemistolistauksen hyväksyntä (SEC-042/043)?
4. CAPTCHA-palvelun valinta (EU-alue) liidille/sessiolle (SEC-046)?

## Lopullinen ajo
Koko API-sarja probeineen: 608 passed, 10 xfailed (585 lähtötaso + 23 uutta läpäisevää probea; 10 vahvistettua virhettä xfail strict). Engine: 854 passed.

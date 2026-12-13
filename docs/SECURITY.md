# Turvallisuus: salaisuudet, tunnistautuminen ja Azure-oikeudet

Omistaja: security-engineer. Koskee infraa ja julkaisua; sovellustason turvallisuus ja rakennesuunnittelun varoitukset: CLAUDE.md §14.

## Salaisuudet

- Repossa ei ole salaisuuksia, eikä niitä tallenneta lähdekoodiin (CLAUDE.md §22). `.env`-tiedostot ovat `.gitignore`-listalla.
- GitHubissa ei ole Azure-salasanoja eikä -avaimia: kirjautuminen on OIDC:llä (`azure/login@v2`, federoitu tunniste). Tunnisteet
  `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` ovat repon muuttujia (eivät salaisuuksia).
- Ainoa GitHub-salaisuus on valinnainen `ANTHROPIC_API_KEY` (myös `claude.yml` käyttää sitä). Julkaisu kopioi sen Key Vaultiin,
  ja vain API-sovellus lukee sen.
- Key Vaultiin (`kv-ll-<env>-…`) luodaan puuttuvat salaisuudet julkaisun yhteydessä: `pg-admin-password`, `jwt-secret`,
  `database-url` (+ `anthropic-api-key`). Arvot generoidaan `openssl rand`-komennolla, maskataan lokeissa (`::add-mask::`) eikä niitä
  tulosteta. Olemassa olevia ei ylikirjoiteta (poikkeus `database-url`, joka johdetaan salasanasta, ja Anthropic-avain, joka seuraa GitHubin arvoa).
- Konttikuviin ei tule salaisuuksia. Container Apps lukee ne Key Vaultista hallitulla identiteetillä salaisuusviitteinä.
- Salasanan kierto: poista salaisuus Key Vaultista ja aja julkaisu; uusi arvo generoidaan. PostgreSQL-salasana pitää vaihtaa myös palvelimelle
  (`az postgres flexible-server update --admin-password`), joten kierrä harkiten.
- Tuotannon Key Vaultissa on poistosuojaus (purge protection, 90 pv).

## Julkaisutunniste (lappilog-deployer)

- Entra ID -sovellus `lappilog-deployer`, palvelutunnus ilman salasanaa. Federoidut tunnisteet vain repolle `Lerggu/lappilog` ja
  ympäristöille `staging`, `staging-preview`, `production` (subject `repo:Lerggu/lappilog:environment:<nimi>`). Haarat, forkit ja
  muut ympäristöt eivät saa tunnistetta. PR-esikatselu (what-if) ajetaan vain saman repon PR:ille.
- Roolit **vain** resurssiryhmille `rg-lappilog-staging` ja `rg-lappilog-prod` (ei tilaukselle, ei Alyon resursseille):
  - Contributor
  - Role Based Access Control Administrator ehdolla: saa myöntää/poistaa vain roolit AcrPull ja Key Vault Secrets User
  - Key Vault Secrets Officer (salaisuuksien kirjoitus)
  Julkaisija ei siis voi korottaa itseään tai muita (ei Owner/Contributor-myöntöä) eikä koskea muihin resurssiryhmiin.
- Tilaustason toimet (palveluntarjoajien rekisteröinti, resurssiryhmien luonti) tekee omistaja kerran `infra/bootstrap/setup-azure.sh`-skriptillä.
- Tuotanto: GitHubin `production`-ympäristö vaatii hyväksyjän (Lerggu) ja sallii vain `main`-haaran; työnkulku ajetaan vain käsin.

## Sovellusidentiteetti ja verkko

- Hallittu identiteetti `id-lappilog-<env>`: AcrPull (vain tämän ympäristön rekisteri) ja Key Vault Secrets User (vain tämän ympäristön vault).
- ACR: ylläpitäjätunnus pois. Key Vault: RBAC, soft delete.
- PostgreSQL: TLS pakollinen (`sslmode=require`). Staging: julkinen pääsy vain Azure-palveluille (palomuurisääntö 0.0.0.0, koska Container
  Appsin lähtöosoitteet eivät ole kiinteitä), vahva generoitu salasana. Tuotanto: yksityinen verkko ja DNS, ei julkista osoitetta.
- Ingress vain HTTPS (`allowInsecure: false`). CORS rajattu web-sovelluksen osoitteeseen.

## Sovellustason rajat (T-010)

Toteutus `services/api/app/ratelimit.py`, `app/main.py`, `app/validation.py`, `engine/logengine/ops.py`. Arvot ympäristömuuttujista
(`app/config.py`); katselmointi: docs/SECURITY_REVIEW.md.

| Raja | Oletus | Huomio |
|---|---|---|
| Pyynnön runko `MAX_BODY_BYTES` | 1 MB → 413 | ASGI-väliohjelmisto; Content-Length tai chunked-runko luetaan rajaan asti |
| Kirjautuminen | 5 epäonnistumista / 15 min / sähköposti → lukitus 15 min; 50 / 15 min / IP → 429 | prosessikohtainen muisti; epäonnistumiset audit-lokiin (`auth.login_failed`, sähköpostin SHA-256 + IP) |
| AI-chat | 200 viestiä / org / UTC-päivä; 10 / käyttäjä / min | päiväkiintiö tietokannasta (yhteinen), minuuttiraja prosessikohtainen |
| AI-kanava | owner/designer valmistajaorganisaatiossa → internal, muuten customer | `organizations.kind` (oletus customer) |
| Raskas laskenta | 2 samanaikaista / prosessi, odotus 20 s → 503 BUSY | CP-SAT-katkaisu ja raportti-PDF |
| Rakennekatot | seinät 60, aukot 200, huoneet 40, terassit 10, seinä 30 m, ulottuma 40 m | `logengine.ops.LIMITS` |
| Optimointiparametrit | kvantisoitu (0,5 / 1 / 50 / 100 mm) | välimuistin ohitus estetty |
| OpenAPI/docs | pois kun `APP_ENV=production` | `API_DOCS` ohittaa |
| Syötteet | ei NaN/Infinity, ei ohjausmerkkejä, koordinaatit ±100 m, nimet trimmataan | yhteinen validaattori |
| Web-turvaotsikot | CSP (ilman nonceja: `'unsafe-inline'` skripteille), frame-ancestors none, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy, HSTS (prod) | `apps/web/next.config.ts` |

## Avoimet riskit

- **Prosessikohtaiset rajoittimet** (kirjautuminen, AI-minuuttiraja, laskentasemafori): usealla replikalla/työntekijällä raja on
  `replikat × raja`, ja uudelleenkäynnistys nollaa tilan. Tilin lukitus on silti riittävä MVP:lle (argon2 + 5 yritystä/15 min/replika).
  Suositus ennen julkista käyttöä: Redis tai DB-taulu yhteiseksi laskuriksi ja/tai Front Door WAF -nopeusrajoitus.
- **IP-raja ja `X-Forwarded-For` (SEC-036, korjattu):** IP-rajoissa (kirjautuminen, kutsun hyväksyntä) käytetään otsakeketjusta vain
  luotettujen proxyjen lisäämää osaa: ketjun lopusta `TRUSTED_PROXY_HOPS`:s osoite (oletus **1** = Azure Container Apps -ingress,
  joka lisää yhteyden vastapään osoitteen loppuun; asiakkaan lähettämät vasemmanpuoleiset arvot ohitetaan). `0` = otsaketta ei
  luoteta (suora yhteys; käytä, jos API on julkisesti ilman proxya). Jos ketju on lyhyempi kuin luotettu polku, käytetään suoran
  yhteyden osoitetta. Lisäkerros (Front Door tms.) → nosta arvoa vastaavasti. Sähköpostikohtainen lukitus pysyy. Tilin lukitus mahdollistaa kohdistetun "lukitse uhrin tili" -häirinnän
  (15 min kerrallaan); hyväksytty MVP-kompromissi.
- **JWT** (SEC-012): 12 h TTL, ei kumoamista eikä refresh-tokenia; token `localStorage`ssa (SEC-013). CSP vähentää XSS-riskiä,
  mutta `'unsafe-inline'` skripteille on sallittu (Next.js ilman nonceja).
- **AI-kustannus**: kiintiö laskee viestejä, ei tokeneita; `max_tokens` 16 000 ja 8 kierrosta per viesti. Suositus: Anthropicin
  konsolissa kuukausibudjetti ja hälytys.
- Staging-tietokanta on internetistä tavoitettavissa (palomuuri 0.0.0.0 päästää kaikki Azuren sisäiset lähteet), ja sovellus käyttää
  ylläpitäjätunnusta (SEC-009). Tallennettavana vain testidataa. Suositus: oma ei-superuser-sovellusrooli + VNet stagingiin.
- Key Vault ja ACR julkisessa verkossa ilman diagnostiikka-asetuksia (SEC-010); Actionit tunnistein, ei SHA-kiinnitystä,
  ei Dependabotia/CodeQL/gitleaksia (SEC-011). Omistajan päätös kustannuksista (private endpoint, Defender).
- Migraatiot ajetaan API:n käynnistyksessä: virheellinen migraatio estää käynnistyksen (hyvä: ei puolivalmista tilaa) mutta kaataa revision.
- Roolimääritysten leviäminen voi kestää minuutteja ensimmäisellä julkaisulla; työnkulku yrittää Key Vault -kirjoitusta uudelleen.
- OIDC-subject: jos organisaation tai repon OIDC-asetus käyttää numerotunnisteita, `setup-azure.sh` tarvitsee `OIDC_REPO`-arvon
  (docs/DEPLOY_AZURE.md). Muuten kirjautuminen epäonnistuu `AADSTS700213`-virheeseen.
- Bicep on käännetty mutta sitä ei ole ajettu Azurea vastaan: ensimmäinen julkaisu voi paljastaa API-versio- tai nimivirheitä.

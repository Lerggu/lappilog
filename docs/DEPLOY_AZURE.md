# Julkaisu Azureen (Lappilog / AI Log Designer)

Rakenne on sama kuin Alyossa (GitHub Actions + OIDC + Bicep + Container Apps), mutta **täysin erillään Alyosta**:
omat resurssiryhmät, omat nimet, oma sovellusrekisteröinti. Alyon resursseja, tunnisteita tai rooleja ei muuteta.

## Yleiskuva

| | staging | tuotanto |
|---|---|---|
| Resurssiryhmä | `rg-lappilog-staging` | `rg-lappilog-prod` |
| Alue | Ruotsin keskinen (EU) | Ruotsin keskinen (EU) |
| Julkaisu | automaattisesti `main`-haarasta | vain käsin (`Tuotanto`-työnkulku), GitHubin `production`-ympäristön hyväksyntä |
| GitHub-ympäristö (OIDC) | `staging` (PR:n what-if: `staging-preview`) | `production` |
| PostgreSQL | Flexible B1ms, 32 Gt, julkinen pääsy vain Azure-palveluille | Flexible B2s, 64 Gt, 35 pv varmuuskopio, yksityinen verkko (ei julkista osoitetta) |
| Container Apps | skaalautuu nollaan | api 1 kopio aina päällä, web 1–3 |
| ACR | Basic | Standard |

Resurssit (infra/main.bicep, infra/apps.bicep): Log Analytics, Container Registry (ei ylläpitäjätunnusta), hallittu identiteetti
`id-lappilog-<env>` (AcrPull + Key Vault Secrets User), Key Vault (RBAC), Container Apps -ympäristö, PostgreSQL, sovellukset
`lappilog-api` (portti 8000) ja `lappilog-web` (portti 3000). Tuotannossa lisäksi virtuaaliverkko ja yksityinen DNS tietokannalle.

Julkaisu kahdessa vaiheessa (kuten Alyossa): 1) perusta (Bicep, `deployApps=false`) → salaisuudet Key Vaultiin (vain puuttuvat) →
konttikuvat rekisteriin → 2) tietokanta ja sovellukset (Bicep, `deployApps=true`) → savutesti. Web-kuva rakennetaan vasta
vaiheen 1 jälkeen, koska selaimen `NEXT_PUBLIC_API_URL` paistetaan kuvaan ja API:n osoite (`https://lappilog-api.<ympäristön domain>`)
tunnetaan jo vaiheessa 1 (Container Apps -ympäristö luodaan perustassa).

## Työnkulut (.github/workflows)

- `ci.yml`: moottorin pytest, API:n pytest (Postgres 16 -palvelukontti), web (lint, typecheck, vitest, build), Bicep-käännös,
  konttikuvien rakennus ja savutesti (api `/openapi.json`, web `/`). Ei Azurea, ei salaisuuksia.
- `deploy-staging.yml`: PR:ssä (infra-muutokset) Bicep-käännös + what-if; `main`-pushissa julkaisu stagingiin.
- `deploy-prod.yml`: PR:ssä Bicep-käännös; käsin ajettuna julkaisu tuotantoon `production`-ympäristön hyväksynnän jälkeen.
- `_deploy.yml`: yhteinen julkaisulogiikka (uudelleenkäytettävä työnkulku).
- `claude.yml`: `@claude` issueissa/PR:issä, vain käyttäjälle Lerggu (vaatii `ANTHROPIC_API_KEY`-salaisuuden ja Claude GitHub Appin).

Azure-vaiheet ohitetaan `::notice::`-viestillä, kunnes repon muuttujat `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` ja
`AZURE_SUBSCRIPTION_ID` on asetettu.

## Kertaluonteiset vaiheet

### 1. Azure (omistaja, Cloud Shell, kerran)

Tilauksen omistajana Azure Cloud Shellissä (Bash):

```bash
cat > setup-azure.sh      # liitä infra/bootstrap/setup-azure.sh sisältö, Ctrl-D
bash setup-azure.sh
```

Skripti rekisteröi tarjoajat, luo kaksi resurssiryhmää, sovelluksen `lappilog-deployer` ja federoidut tunnisteet
(repo `Lerggu/lappilog`, ympäristöt `staging`, `staging-preview`, `production`), antaa roolit vain näille kahdelle
resurssiryhmälle ja tulostaa kolme tunnistetta sekä `gh variable set` -komennot. Idempotentti. Tilaus ja vuokraaja ovat samat kuin Alyolla,
mutta mikään Alyon resurssi ei muutu. Jos GitHubin OIDC-subject käyttää numerotunnisteita (kuten Alyossa), skripti yrittää hakea ne itse
(julkinen repo) tai aja: `OIDC_REPO='Lerggu@<omistajan-id>/lappilog@<repon-id>' bash setup-azure.sh`
(tunnisteet: `gh api repos/Lerggu/lappilog --jq '.owner.id, .id'`; subject-asetus: `gh api repos/Lerggu/lappilog/actions/oidc/customization/sub`).

### 2. GitHub (pääistunto voi tehdä `gh`:lla, kun repo on olemassa ja tunnus on kirjautunut)

```bash
R=Lerggu/lappilog
# Ympäristöt. production: pakollinen hyväksyjä ja vain main-haara.
gh api -X PUT repos/$R/environments/staging         -f 'deployment_branch_policy[protected_branches]=false' -f 'deployment_branch_policy[custom_branch_policies]=true' >/dev/null
gh api -X PUT repos/$R/environments/staging-preview >/dev/null
UID_=$(gh api users/Lerggu --jq .id)
gh api -X PUT repos/$R/environments/production --input - <<JSON
{"reviewers":[{"type":"User","id":$UID_}],"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
gh api -X POST repos/$R/environments/production/deployment-branch-policies -f name=main >/dev/null
gh api -X POST repos/$R/environments/staging/deployment-branch-policies    -f name=main >/dev/null
# Muuttujat (skriptin tulosteesta) ja valinnainen salaisuus
gh variable set AZURE_CLIENT_ID --repo $R --body <client-id>
gh variable set AZURE_TENANT_ID --repo $R --body <tenant-id>
gh variable set AZURE_SUBSCRIPTION_ID --repo $R --body <subscription-id>
gh secret set ANTHROPIC_API_KEY --repo $R        # valinnainen; ilman sitä API käyttää simulaattoria
```

Haarasuojaus (`main`: vaadi PR ja vihreä CI, estä force push) asetetaan Settings → Branches (yksityisessä repossa vaatii maksullisen GitHub-tason).
Claude GitHub App asennetaan repoon vain, jos `claude.yml` halutaan käyttöön.

### 3. Ensimmäinen julkaisu

`deploy-staging.yml` ajautuu `main`-pushista tai käsin (Actions → Staging → Run workflow). Tuotanto: Actions → Tuotanto → Run workflow
(`main`), hyväksy `production`-ympäristö. Vaihtoehto `deploy_apps=false` luo vain perustan ja salaisuudet.

## Ympäristömuuttujat (API)

`DATABASE_URL` (`postgresql+psycopg://…?sslmode=require`), `JWT_SECRET`, `ANTHROPIC_API_KEY` (valinnainen) tulevat Key Vaultista
Container Appsin salaisuusviitteinä; `APP_ENV` (`staging`/`production`), `CORS_ORIGINS` (web-osoite) ja `ANTHROPIC_MODEL`
(repon muuttuja `ANTHROPIC_MODEL`, valinnainen) ovat tavallisia arvoja. Migraatiot ajetaan API-kontin käynnistyksessä
(`alembic upgrade head`), siksi API:lla on enintään yksi kopio.

## Paikallinen ajo

`docker compose up --build` → web http://localhost:3000, API http://localhost:8000, Postgres 16.

## Erot Alyoon

- Yksi parametrisoitu Bicep (`main.bicep` + `apps.bicep`, `environmentName`) kahden päällekkäisen demo/prod-parin sijaan.
- Rekisteri ilman ylläpitäjätunnusta ja Key Vault RBAC-tilassa: kuvat haetaan ja salaisuudet luetaan hallitulla identiteetillä
  (AcrPull, Key Vault Secrets User, Bicep tekee roolimääritykset ehdollisella RBAC-oikeudella). Alyon demo käyttää ACR-ylläpitäjätunnusta
  ja Key Vaultin käyttöoikeuskäytäntöjä.
- Julkaisijan roolit rajattu kahteen resurssiryhmään (Alyolla koko tilaus). Siksi tarjoajien rekisteröinti ja resurssiryhmien luonti tehdään
  bootstrapissa, ei työnkulussa. Lisäksi Key Vault Secrets Officer resurssiryhmille (salaisuuksien kirjoitus RBAC-tilassa).
- Ei NAT Gatewayta eikä kiinteää lähtevää IP:tä (Alyolla pankin palomuuri), ei Speech/ElevenLabs-palveluita, ei erillistä tietokannan alustustyötä
  (migraatiot käynnistyksessä).
- Savutesti on HTTP-tarkistus (`/openapi.json`, `/`); selainpohjaista läpikulkutestiä ei ole vielä.

## Kustannusarvio (karkea ARVIO, kuukausi, Ruotsin keskinen, ilman liikennettä; tarkista Azuren hinnoittelulaskurilla)

- staging: PostgreSQL B1ms + 32 Gt noin 17 €, ACR Basic noin 5 €, Container Apps (skaalaus nollaan) 0–5 €, Log Analytics 0–3 € → **noin 25–30 €**
- tuotanto: PostgreSQL B2s + 64 Gt noin 35 €, ACR Standard noin 18 €, Container Apps (api + web aina päällä) noin 15–20 €, Log Analytics 5–10 € → **noin 75–85 €**
- yhteensä noin **100–115 €/kk**. Log Analytics on rajattu päiväkiintiöllä (staging 1 Gt, tuotanto 2 Gt). Tuotannon voi jättää luomatta, kunnes sitä tarvitaan.

## Ensimmäinen kirjautuminen
API luo käynnistyksessä omistajakäyttäjän `omistaja@lappilog.local` organisaatioon "Lappilog" (`app/bootstrap.py`, idempotentti) **vain kun `BOOTSTRAP_ENABLED=true`**; `infra/apps.bicep` asettaa sen vain ei-tuotantoympäristöön (tuotantoon ei luoda automaattista omistajaa, SEC-026). Olemassa olevan käyttäjän salasana vaihtuu vain, jos kontille asetetaan hetkeksi `BOOTSTRAP_ROTATE=true` (Key Vaultin nykyinen `owner-password` päivitetään kantaan). Salasana poistetaan uvicornin ympäristöstä (`env -u`) ja työnkulku maskaa sen ja antaa arvon Key Vaultiin tiedostosta. Salasana on ympäristön Key Vaultissa salaisuutena `owner-password` (Azure-portaali → resurssiryhmä → Key Vault → Secrets → owner-password → nykyinen versio → Show secret value). Stagingissa luodaan myös §17-testirakennusprojekti.

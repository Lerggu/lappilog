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

## Avoimet riskit

- Staging-tietokanta on internetistä tavoitettavissa (palomuuri 0.0.0.0 päästää kaikki Azuren sisäiset lähteet). Tallennettavana vain testidataa.
- Migraatiot ajetaan API:n käynnistyksessä: virheellinen migraatio estää käynnistyksen (hyvä: ei puolivalmista tilaa) mutta kaataa revision.
- Roolimääritysten leviäminen voi kestää minuutteja ensimmäisellä julkaisulla; työnkulku yrittää Key Vault -kirjoitusta uudelleen.
- OIDC-subject: jos organisaation tai repon OIDC-asetus käyttää numerotunnisteita, `setup-azure.sh` tarvitsee `OIDC_REPO`-arvon
  (docs/DEPLOY_AZURE.md). Muuten kirjautuminen epäonnistuu `AADSTS700213`-virheeseen.
- Bicep on käännetty mutta sitä ei ole ajettu Azurea vastaan: ensimmäinen julkaisu voi paljastaa API-versio- tai nimivirheitä.

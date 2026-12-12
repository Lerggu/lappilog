#!/usr/bin/env bash
# Kertaluonteinen: perustaa Lappilogin (AI Log Designer) Azure-puolen ja antaa GitHub Actionsille (OIDC) oikeudet
# tehdä julkaisut itse. Täysin erillään Alyosta: omat resurssiryhmät, oma sovellusrekisteröinti ja oma
# palvelutunnus. Samaa Azure-vuokraajaa ja tilausta käytetään, mutta mikään Alyon resurssi, tunniste tai rooli ei muutu.
#
# Aja kerran Azure Cloud Shellissä (Bash) tilauksen omistajana. Tallenna tiedostoksi ja aja skriptinä
# (ei suoraan komentoriville liittäen: interaktiivinen bash tulkitsee ehdon !-merkit historiaviittauksiksi,
# ja set -e sulkisi istunnon virheessä):
#   cat > setup-azure.sh      # liitä sisältö, sitten Ctrl-D
#   bash setup-azure.sh
#
# Mitä skripti tekee (kaikki idempotentisti, uudelleenajo on turvallinen):
#   1. Rekisteröi tarvittavat resurssien tarjoajat tilaukseen (Microsoft.App, ContainerRegistry, DBforPostgreSQL,
#      KeyVault, OperationalInsights, ManagedIdentity, Network, Authorization). Julkaisijalla ei ole tilaustason
#      oikeuksia, joten tämä tehdään täällä.
#   2. Luo resurssiryhmät rg-lappilog-staging ja rg-lappilog-prod (Ruotsin keskinen, EU).
#   3. Luo Entra ID -sovellusrekisteröinnin ja palvelutunnuksen "lappilog-deployer".
#   4. Luo federoidut tunnisteet (ei salasanoja eikä avaimia GitHubissa), jotka kelpaavat vain repolle
#      Lerggu/lappilog ja nimetyille GitHub-ympäristöille: staging, staging-preview, production.
#   5. Antaa oikeudet VAIN näille kahdelle resurssiryhmälle (ei koko tilaukselle):
#        - Contributor: resurssit ja niiden muutokset. Ei oikeuksien hallintaa.
#        - Role Based Access Control Administrator ehdolla: saa myöntää ja poistaa VAIN roolit AcrPull ja
#          Key Vault Secrets User (sovellusten hallitulle identiteetille). Ei Owner-, Contributor- tai muita rooleja.
#        - Key Vault Secrets Officer: julkaisu luo puuttuvat salaisuudet Lappilogin Key Vaultiin.
#      Tuotantojulkaisu vaatii lisäksi hyväksynnän GitHubin "production"-ympäristössä (.github/workflows/deploy-prod.yml).
#   6. Tulostaa kolme tunnistetta (eivät ole salaisuuksia) ja valmiit gh-komennot.
#
# Vaihtoehtoiset ympäristömuuttujat: SUB (tilaus), GH_REPO (oletus Lerggu/lappilog), LOC (oletus swedencentral),
# OIDC_REPO (jos GitHubin subject käyttää numerotunnisteita, esim. 'Lerggu@<omistajan-id>/lappilog@<repon-id>').
set +H  # ei historialaajennusta, vaikka sisältö liitettäisiin suoraan komentoriville (ehdossa on !-merkkejä)
set -euo pipefail

SUB="${SUB:-aaed3895-f6c8-4e23-be21-85281f8a3758}"
GH_REPO="${GH_REPO:-Lerggu/lappilog}"
LOC="${LOC:-swedencentral}"
APP_NAME=lappilog-deployer
RGS=(rg-lappilog-staging rg-lappilog-prod)
ENVS=(staging staging-preview production)
PROVIDERS=(Microsoft.App Microsoft.ContainerRegistry Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.OperationalInsights Microsoft.ManagedIdentity Microsoft.Network Microsoft.Authorization)
ACR_PULL=7f951dda-4ed3-4680-a7ca-43fe172d538d
KV_SECRETS_USER=4633458b-17de-408a-b874-0445c86b69e6

az account set --subscription "$SUB"
TENANT=$(az account show --query tenantId -o tsv)

# 1. Resurssien tarjoajat
for ns in "${PROVIDERS[@]}"; do
  state=$(az provider show --namespace "$ns" --query registrationState -o tsv 2>/dev/null || echo unknown)
  if [ "$state" = "Registered" ]; then echo "Tarjoaja $ns on jo rekisteröity"; else
    az provider register --namespace "$ns" --wait -o none
    echo "Rekisteröity $ns"
  fi
done

# 2. Resurssiryhmät
for rg in "${RGS[@]}"; do
  az group create --name "$rg" --location "$LOC" --tags app=lappilog -o none
  echo "Resurssiryhmä $rg valmis"
done

# 3. Sovellusrekisteröinti ja palvelutunnus (haetaan nimellä, luodaan vain jos puuttuu)
APP_ID=$(az ad app list --display-name "$APP_NAME" --query '[0].appId' -o tsv)
if [ -z "$APP_ID" ]; then
  APP_ID=$(az ad app create --display-name "$APP_NAME" --query appId -o tsv)
  echo "Sovellusrekisteröinti $APP_NAME luotu"
else echo "Sovellusrekisteröinti $APP_NAME on jo olemassa"; fi
SP=$(az ad sp show --id "$APP_ID" --query id -o tsv 2>/dev/null || true)
if [ -z "$SP" ]; then
  SP=$(az ad sp create --id "$APP_ID" --query id -o tsv)
  echo "Palvelutunnus luotu"
  sleep 20  # Entra ID:n replikointi, ennen roolimäärityksiä
fi

# 4. Federoidut tunnisteet. Kaksi subject-muotoa: perinteinen (repo:omistaja/repo) ja, jos OIDC_REPO on annettu,
# GitHubin numerotunnisteisiin perustuva muoto (Alyossa käytössä). Kumpikin kelpaa vain tälle repolle.
# Yritetään selvittää numerotunnisteet GitHubin julkisesta rajapinnasta (toimii vain julkiselle repolle; muuten OIDC_REPO käsin).
if [ -z "${OIDC_REPO:-}" ]; then
  meta=$(curl -fsS --max-time 10 "https://api.github.com/repos/$GH_REPO" 2>/dev/null || true)
  if [ -n "$meta" ]; then
    OIDC_REPO=$(echo "$meta" | jq -r '"\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"' 2>/dev/null || true)
    case "$OIDC_REPO" in *null*|*@/*) OIDC_REPO="";; esac
  fi
fi
[ -n "${OIDC_REPO:-}" ] && echo "Numerotunnisteinen subject: repo:$OIDC_REPO" || echo "Numerotunnisteita ei haettu (repo yksityinen?). Vain perinteinen subject luodaan."

existing=$(az ad app federated-credential list --id "$APP_ID" --query '[].name' -o tsv)
add_fed() { # nimi subject
  if echo "$existing" | grep -qx "$1"; then echo "Federoitu tunniste $1 on jo olemassa"; return; fi
  az ad app federated-credential create --id "$APP_ID" --parameters "{
    \"name\": \"$1\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$2\",
    \"audiences\": [\"api://AzureADTokenExchange\"]
  }" -o none
  echo "Federoitu tunniste $1 luotu"
}
for e in "${ENVS[@]}"; do
  add_fed "gh-$e" "repo:$GH_REPO:environment:$e"
  if [ -n "${OIDC_REPO:-}" ]; then add_fed "gh-id-$e" "repo:$OIDC_REPO:environment:$e"; fi
done

# 5. Roolit vain Lappilogin resurssiryhmille
COND="((!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'})) OR (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$ACR_PULL, $KV_SECRETS_USER})) AND ((!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'})) OR (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$ACR_PULL, $KV_SECRETS_USER}))"
for rg in "${RGS[@]}"; do
  scope="/subscriptions/$SUB/resourceGroups/$rg"
  has() { [ -n "$(az role assignment list --assignee "$SP" --scope "$scope" --role "$1" --query '[0].id' -o tsv 2>/dev/null)" ]; }
  for role in Contributor "Key Vault Secrets Officer"; do
    if has "$role"; then echo "$rg: $role on jo annettu"; else
      az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal \
        --role "$role" --scope "$scope" -o none
      echo "$rg: $role annettu"
    fi
  done
  if has "Role Based Access Control Administrator"; then echo "$rg: rajattu oikeuksien hallinta on jo annettu"; else
    az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal \
      --role "Role Based Access Control Administrator" --scope "$scope" \
      --condition "$COND" --condition-version "2.0" \
      --description "Lappilog: vain AcrPull ja Key Vault Secrets User" -o none
    echo "$rg: rajattu oikeuksien hallinta annettu (AcrPull, Key Vault Secrets User)"
  fi
done

# 6. Tunnisteet (eivät ole salaisuuksia)
cat <<EOF

Valmis. Anna alla olevat kolme arvoa Clauden pääistunnolle (tai aseta ne itse repon muuttujiksi):

  AZURE_CLIENT_ID=$APP_ID
  AZURE_TENANT_ID=$TENANT
  AZURE_SUBSCRIPTION_ID=$SUB

  gh variable set AZURE_CLIENT_ID       --repo $GH_REPO --body "$APP_ID"
  gh variable set AZURE_TENANT_ID       --repo $GH_REPO --body "$TENANT"
  gh variable set AZURE_SUBSCRIPTION_ID --repo $GH_REPO --body "$SUB"

Seuraavaksi (GitHubissa, ei Azuressa): luo ympäristöt staging, staging-preview ja production; production: Required reviewers
ja Deployment branches = main. Ks. docs/DEPLOY_AZURE.md.
EOF

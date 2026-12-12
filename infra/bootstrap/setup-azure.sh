#!/usr/bin/env bash
# Kertaluonteinen: perustaa Lappilogin (AI Log Designer) Azure-puolen ja antaa GitHub Actionsille (OIDC) oikeudet
# tehdä julkaisut itse. Täysin erillään Alyosta: omat resurssiryhmät, omat sovellusrekisteröinnit ja palvelutunnukset.
# Samaa Azure-vuokraajaa ja tilausta käytetään, mutta mikään Alyon resurssi, tunniste tai rooli ei muutu.
#
# Aja kerran Azure Cloud Shellissä (Bash) tilauksen omistajana. Tallenna tiedostoksi ja aja skriptinä
# (ei suoraan komentoriville liittäen: interaktiivinen bash tulkitsee ehdon !-merkit historiaviittauksiksi):
#   cat > setup-azure.sh      # liitä sisältö, sitten Ctrl-D
#   bash setup-azure.sh
#
# Mitä skripti tekee (idempotentisti, uudelleenajo on turvallinen):
#   1. Rekisteröi tarvittavat resurssien tarjoajat tilaukseen.
#   2. Luo resurssiryhmät rg-lappilog-staging ja rg-lappilog-prod (Ruotsin keskinen, EU).
#   3. Luo KAKSI erillistä sovellusrekisteröintiä ja palvelutunnusta (SEC-002):
#        lappilog-deployer-staging -> vain rg-lappilog-staging, federoitu tunniste vain GitHub-ympäristölle "staging"
#        lappilog-deployer-prod    -> vain rg-lappilog-prod, federoitu tunniste vain GitHub-ympäristölle "production"
#      Staging-julkaisu ei pääse tuotannon resursseihin eikä salaisuuksiin. PR-ajot eivät kirjaudu Azureen lainkaan.
#   4. Roolit kullekin vain omaan resurssiryhmään (ei koko tilaukselle):
#        - Contributor (ei oikeuksien hallintaa)
#        - Role Based Access Control Administrator ehdolla: VAIN AcrPull ja Key Vault Secrets User
#        - Key Vault Secrets Officer (julkaisu luo puuttuvat salaisuudet omaan Key Vaultiinsa)
#   5. Tulostaa kaksi client-id:tä (eivät ole salaisuuksia). Lähetä ne Claudelle; se kirjaa ne työnkulkuihin.
#
# Vaihtoehtoiset ympäristömuuttujat: SUB (tilaus), GH_REPO (oletus Lerggu/lappilog), LOC (oletus swedencentral),
# OIDC_REPO (GitHubin numerotunnisteinen subject; oletus Lerggu@284750201/lappilog@1493904690).
set +H
set -euo pipefail

SUB="${SUB:-aaed3895-f6c8-4e23-be21-85281f8a3758}"
GH_REPO="${GH_REPO:-Lerggu/lappilog}"
OIDC_REPO="${OIDC_REPO:-Lerggu@284750201/lappilog@1493904690}"
LOC="${LOC:-swedencentral}"
PROVIDERS=(Microsoft.App Microsoft.ContainerRegistry Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.OperationalInsights Microsoft.ManagedIdentity Microsoft.Network Microsoft.Authorization)
ACR_PULL=7f951dda-4ed3-4680-a7ca-43fe172d538d
KV_SECRETS_USER=4633458b-17de-408a-b874-0445c86b69e6
COND="((!(ActionMatches{'Microsoft.Authorization/roleAssignments/write'})) OR (@Request[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$ACR_PULL, $KV_SECRETS_USER})) AND ((!(ActionMatches{'Microsoft.Authorization/roleAssignments/delete'})) OR (@Resource[Microsoft.Authorization/roleAssignments:RoleDefinitionId] ForAnyOfAnyValues:GuidEquals {$ACR_PULL, $KV_SECRETS_USER}))"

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

APP_ID=""
SP=""
EXISTING=""
SCOPE=""

add_fed() { # nimi subject
  if echo "$EXISTING" | grep -qx "$1"; then echo "Federoitu tunniste $1 on jo olemassa"; return; fi
  az ad app federated-credential create --id "$APP_ID" --parameters "{
    \"name\": \"$1\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$2\",
    \"audiences\": [\"api://AzureADTokenExchange\"]
  }" -o none
  echo "Federoitu tunniste $1 luotu"
}

has_role() { [ -n "$(az role assignment list --assignee "$SP" --scope "$SCOPE" --role "$1" --query '[0].id' -o tsv 2>/dev/null)" ]; }

# setup_env <sovelluksen nimi> <resurssiryhmä> <GitHub-ympäristö>; jättää client-id:n muuttujaan APP_ID
setup_env() {
  local app_name="$1" rg="$2" gh_env="$3"
  az group create --name "$rg" --location "$LOC" --tags app=lappilog -o none
  echo "Resurssiryhmä $rg valmis"

  APP_ID=$(az ad app list --display-name "$app_name" --query '[0].appId' -o tsv)
  if [ -z "$APP_ID" ]; then
    APP_ID=$(az ad app create --display-name "$app_name" --query appId -o tsv)
    echo "Sovellusrekisteröinti $app_name luotu"
  else echo "Sovellusrekisteröinti $app_name on jo olemassa"; fi
  SP=$(az ad sp show --id "$APP_ID" --query id -o tsv 2>/dev/null || true)
  if [ -z "$SP" ]; then
    SP=$(az ad sp create --id "$APP_ID" --query id -o tsv)
    echo "Palvelutunnus luotu"
    sleep 20  # Entra ID:n replikointi ennen roolimäärityksiä
  fi

  EXISTING=$(az ad app federated-credential list --id "$APP_ID" --query '[].name' -o tsv)
  add_fed "gh-$gh_env" "repo:$GH_REPO:environment:$gh_env"
  add_fed "gh-id-$gh_env" "repo:$OIDC_REPO:environment:$gh_env"

  SCOPE="/subscriptions/$SUB/resourceGroups/$rg"
  for role in Contributor "Key Vault Secrets Officer"; do
    if has_role "$role"; then echo "$rg: $role on jo annettu"; else
      az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal \
        --role "$role" --scope "$SCOPE" -o none
      echo "$rg: $role annettu"
    fi
  done
  if has_role "Role Based Access Control Administrator"; then echo "$rg: rajattu oikeuksien hallinta on jo annettu"; else
    az role assignment create --assignee-object-id "$SP" --assignee-principal-type ServicePrincipal \
      --role "Role Based Access Control Administrator" --scope "$SCOPE" \
      --condition "$COND" --condition-version "2.0" \
      --description "Lappilog: vain AcrPull ja Key Vault Secrets User" -o none
    echo "$rg: rajattu oikeuksien hallinta annettu"
  fi
}

setup_env lappilog-deployer-staging rg-lappilog-staging staging
STAGING_ID="$APP_ID"
setup_env lappilog-deployer-prod rg-lappilog-prod production
PROD_ID="$APP_ID"

echo
echo "Valmis. Kopioi nämä rivit Claudelle (eivät ole salaisuuksia):"
echo
echo "  AZURE_CLIENT_ID_STAGING=$STAGING_ID"
echo "  AZURE_CLIENT_ID_PROD=$PROD_ID"
echo "  AZURE_TENANT_ID=$TENANT"
echo "  AZURE_SUBSCRIPTION_ID=$SUB"

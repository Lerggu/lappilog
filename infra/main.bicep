// AI Log Designer (Lappilog) – Azure-perusta ja Container Apps -ympäristö. Yksi malli molemmille ympäristöille:
//   environmentName=staging     → resurssiryhmä rg-lappilog-staging (julkaisu automaattisesti main-haarasta)
//   environmentName=production  → resurssiryhmä rg-lappilog-prod (vain käsin, GitHubin production-ympäristön hyväksynnällä)
// Kaksi vaihetta kuten Alyon demo.bicep/prod.bicep:
//   1) deployApps=false: lokit, konttirekisteri, hallittu identiteetti, Key Vault, roolit, (tuotanto: verkko) ja Container Apps
//      -ympäristö. Työnkulku luo puuttuvat salaisuudet Key Vaultiin ja vie konttikuvat rekisteriin. Ulostulossa ovat
//      sovellusten osoitteet, joten selaimen NEXT_PUBLIC_API_URL tiedetään jo kuvan rakennusvaiheessa.
//   2) deployApps=true: lisäksi PostgreSQL ja sovellukset (api, web) (infra/apps.bicep).
// Täysin erillään Alyosta: omat resurssiryhmät, omat nimet (lappilog / ll), oma julkaisutunniste lappilog-deployer.
// Julkaisijalla on resurssiryhmässä Contributor, ehdollinen roolien hallinta (vain AcrPull, Key Vault Secrets User) ja
// Key Vault Secrets Officer (infra/bootstrap/setup-azure.sh). Salaisuuksia ei ole repossa eikä GitHubissa (paitsi
// valinnainen ANTHROPIC_API_KEY, joka kopioidaan Key Vaultiin). Kaikki EU-alueella (resurssiryhmän alue, Ruotsin keskinen).

targetScope = 'resourceGroup'

@allowed(['staging', 'production'])
param environmentName string

@description('Alue (EU). Oletus on resurssiryhmän alue.')
param location string = resourceGroup().location

@description('PostgreSQL-palvelimen alue. Ruotsin keskisestä loppui B1ms-kapasiteetti 2026-12-12, joten staging käyttää Pohjois-Eurooppaa (EU). Tuotannossa sama kuin muut (yksityinen verkko vaatii saman alueen).')
param pgLocation string = environmentName == 'production' ? location : 'northeurope'

@description('Vaihe 2: tietokanta ja sovellukset.')
param deployApps bool = false

@description('Konttikuvien tunniste (git-commit).')
param imageTag string = 'latest'

@secure()
@description('PostgreSQL-ylläpitäjän salasana (työnkulku lukee Key Vaultista, vain vaihe 2).')
param pgAdminPassword string = ''

@description('Anthropic-avain on Key Vaultissa (työnkulku asettaa, jos GitHubin salaisuus on olemassa). Muuten sääntöpohjainen simulaattori.')
param usesClaude bool = false

@description('Claude-malli (ei salaisuus). Tyhjä = koodin oletus.')
param anthropicModel string = ''

var isProd = environmentName == 'production'
var envShort = isProd ? 'prod' : 'stg'
var suffix = take(uniqueString(resourceGroup().id, 'lappilog'), 8)
var tags = {
  app: 'lappilog'
  environment: environmentName
}

// Roolimääritysten tunnisteet (Azuren sisäänrakennetut roolit)
var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var kvSecretsUserRole = '4633458b-17de-408a-b874-0445c86b69e6'

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-lappilog-${envShort}-${suffix}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: isProd ? 90 : 30
    workspaceCapping: { dailyQuotaGb: isProd ? 2 : 1 }
  }
}

// Rekisteri: ylläpitäjätunnus pois, kuvat haetaan hallitulla identiteetillä (AcrPull).
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'crlappilog${envShort}${suffix}'
  location: location
  tags: tags
  sku: { name: isProd ? 'Standard' : 'Basic' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
  }
}

resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-lappilog-${envShort}'
  location: location
  tags: tags
}

// Key Vault käyttää Azure RBAC:ta: sovellusidentiteetti lukee (Key Vault Secrets User), julkaisija kirjoittaa
// (Key Vault Secrets Officer, annettu resurssiryhmätasolla bootstrap-skriptissä).
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-ll-${envShort}-${suffix}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: isProd ? 90 : 7
    enablePurgeProtection: isProd ? true : null
  }
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: acr
  name: guid(acr.id, appIdentity.id, acrPullRole)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource kvSecretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: kv
  name: guid(kv.id, appIdentity.id, kvSecretsUserRole)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', kvSecretsUserRole)
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// --- Verkko (vain tuotanto): Container Apps -ympäristö ja tietokanta samassa verkossa, tietokannalla ei julkista osoitetta.
// Ei NAT Gatewayta (Alyossa pankin kiinteä IP; täällä ei tarvetta), joten kustannus pysyy pienenä.
resource vnet 'Microsoft.Network/virtualNetworks@2023-11-01' = if (isProd) {
  name: 'vnet-lappilog-prod'
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: ['10.50.0.0/16'] }
    subnets: [
      {
        name: 'snet-apps'
        properties: {
          addressPrefix: '10.50.0.0/26'
          delegations: [{ name: 'apps', properties: { serviceName: 'Microsoft.App/environments' } }]
        }
      }
      {
        name: 'snet-db'
        properties: {
          addressPrefix: '10.50.1.0/28'
          delegations: [{ name: 'pg', properties: { serviceName: 'Microsoft.DBforPostgreSQL/flexibleServers' } }]
        }
      }
    ]
  }
}

resource pgDns 'Microsoft.Network/privateDnsZones@2020-06-01' = if (isProd) {
  name: 'lappilog-prod.private.postgres.database.azure.com'
  location: 'global'
  tags: tags
}

resource pgDnsLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = if (isProd) {
  parent: pgDns
  name: 'vnet-lappilog-prod'
  location: 'global'
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}

// --- Container Apps -ympäristö (vaiheessa 1, jotta osoitteet tunnetaan ennen web-kuvan rakennusta) -------------
resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-lappilog-${envShort}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    vnetConfiguration: isProd ? {
      infrastructureSubnetId: vnet!.properties.subnets[0].id
      internal: false
    } : null
    workloadProfiles: isProd ? [
      { name: 'Consumption', workloadProfileType: 'Consumption' }
    ] : null
  }
}

var apiAppName = 'lappilog-api'
var webAppName = 'lappilog-web'

module apps 'apps.bicep' = if (deployApps) {
  name: 'lappilog-${envShort}-apps'
  params: {
    location: location
    pgLocation: pgLocation
    environmentName: environmentName
    suffix: suffix
    tags: tags
    imageTag: imageTag
    acrName: acr.name
    keyVaultName: kv.name
    identityName: appIdentity.name
    environmentId: cae.id
    apiAppName: apiAppName
    webAppName: webAppName
    apiUrl: 'https://${apiAppName}.${cae.properties.defaultDomain}'
    webUrl: 'https://${webAppName}.${cae.properties.defaultDomain}'
    dbSubnetId: isProd ? vnet!.properties.subnets[1].id : ''
    pgDnsZoneId: isProd ? pgDns.id : ''
    pgAdminPassword: pgAdminPassword
    usesClaude: usesClaude
    anthropicModel: anthropicModel
  }
  dependsOn: [acrPull, kvSecretsUser, pgDnsLink]
}

output acrName string = acr.name
output acrLoginServer string = acr.properties.loginServer
output keyVaultName string = kv.name
@description('Sama nimeämissääntö kuin apps.bicep:ssä (-ne- kun Postgres eri alueella).')
output pgHost string = pgLocation == location ? 'psql-lappilog-${envShort}-${suffix}.postgres.database.azure.com' : 'psql-lappilog-${envShort}-ne-${suffix}.postgres.database.azure.com'
output pgAdminUser string = 'lappilogadmin'
output pgDatabase string = 'lappilog'
@description('Osoitteet tunnetaan jo vaiheessa 1 (ympäristön oletusdomain).')
output apiUrl string = 'https://${apiAppName}.${cae.properties.defaultDomain}'
output webUrl string = 'https://${webAppName}.${cae.properties.defaultDomain}'

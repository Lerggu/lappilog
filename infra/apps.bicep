// Tietokanta ja sovellukset (kutsutaan main.bicep-tiedostosta, deployApps=true).

param location string
@description('PostgreSQL-palvelimen alue (voi poiketa muista kapasiteetin vuoksi)')
param pgLocation string = location
param environmentName string
param suffix string
param tags object
param imageTag string
param acrName string
param keyVaultName string
param identityName string
param environmentId string
param apiAppName string
param webAppName string
param apiUrl string
param webUrl string
param dbSubnetId string
param pgDnsZoneId string

@secure()
param pgAdminPassword string

param usesClaude bool
param anthropicModel string

var isProd = environmentName == 'production'
var envShort = isProd ? 'prod' : 'stg'
var pgAdminUser = 'lappilogadmin'

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: identityName
}

// --- PostgreSQL ---------------------------------------------------------------
// Staging: pienin Burstable-koko, julkinen pääsy vain Azuren palveluista (Container Appsin lähtöosoitteet eivät ole kiinteitä).
// Tuotanto: Burstable B2s yksityisessä verkossa, 35 päivän varmuuskopiot. Yhteys aina TLS:llä.
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2022-12-01' = {
  name: pgLocation == location ? 'psql-lappilog-${envShort}-${suffix}' : 'psql-lappilog-${envShort}-ne-${suffix}'
  location: pgLocation
  tags: tags
  sku: {
    name: isProd ? 'Standard_B2s' : 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '16'
    administratorLogin: pgAdminUser
    administratorLoginPassword: pgAdminPassword
    storage: { storageSizeGB: isProd ? 64 : 32 }
    backup: {
      backupRetentionDays: isProd ? 35 : 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: { mode: 'Disabled' }
    network: isProd ? {
      delegatedSubnetResourceId: dbSubnetId
      privateDnsZoneArmResourceId: pgDnsZoneId
    } : {}
  }
}

// Laajennukset pitää sallia palvelintasolla (migraatiot voivat luoda ne).
resource pgExtensions 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2022-12-01' = {
  parent: pg
  name: 'azure.extensions'
  properties: {
    value: 'PGCRYPTO,PG_TRGM,UUID-OSSP'
    source: 'user-override'
  }
}

resource pgDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2022-12-01' = {
  parent: pg
  name: 'lappilog'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
  dependsOn: [pgExtensions]
}

resource pgAllowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2022-12-01' = if (!isProd) {
  parent: pg
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

// --- Sovellukset --------------------------------------------------------------
var identity = {
  type: 'UserAssigned'
  userAssignedIdentities: { '${appIdentity.id}': {} }
}
var registries = [
  { server: acr.properties.loginServer, identity: appIdentity.id }
]
var kvUri = kv.properties.vaultUri
var apiSecrets = concat([
  { name: 'database-url', keyVaultUrl: '${kvUri}secrets/database-url', identity: appIdentity.id }
  { name: 'jwt-secret', keyVaultUrl: '${kvUri}secrets/jwt-secret', identity: appIdentity.id }
  { name: 'owner-password', keyVaultUrl: '${kvUri}secrets/owner-password', identity: appIdentity.id }
], usesClaude ? [
  { name: 'anthropic-api-key', keyVaultUrl: '${kvUri}secrets/anthropic-api-key', identity: appIdentity.id }
] : [])
var apiEnv = concat([
  { name: 'APP_ENV', value: isProd ? 'production' : 'staging' }
  { name: 'DATABASE_URL', secretRef: 'database-url' }
  { name: 'JWT_SECRET', secretRef: 'jwt-secret' }
  { name: 'CORS_ORIGINS', value: webUrl }
  { name: 'CONFIGURATOR_PREWARM', value: 'true' }
], concat(isProd ? [] : [
  // Ensimmäinen omistajakäyttäjä (app/bootstrap.py) vain ei-tuotannossa; salasana vain Key Vaultissa.
  // Tuotantoon ei luoda automaattista omistajaa (SEC-026).
  { name: 'BOOTSTRAP_ENABLED', value: 'true' }
  { name: 'BOOTSTRAP_OWNER_EMAIL', value: 'omistaja@lappilog.local' }
  { name: 'BOOTSTRAP_OWNER_PASSWORD', secretRef: 'owner-password' }
  // Omistajan päätös 2026-12-13: staging ilman salasanaa (automaattinen kirjautuminen omistajana). API kieltää tämän tuotannossa.
  { name: 'DEMO_AUTOLOGIN', value: 'true' }
  { name: 'DEMO_AUTOLOGIN_EMAIL', value: 'omistaja@lappilog.local' }
], concat(usesClaude ? [
  { name: 'ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }
] : [], !empty(anthropicModel) ? [
  { name: 'ANTHROPIC_MODEL', value: anthropicModel }
] : [])))

// API ajaa Alembic-migraatiot käynnistyksessä, joten kopioita on yksi (ei kilpailevia migraatioita).
resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: apiAppName
  location: location
  tags: tags
  identity: identity
  properties: {
    managedEnvironmentId: environmentId
    workloadProfileName: isProd ? 'Consumption' : null
    configuration: {
      activeRevisionsMode: 'Single'
      secrets: apiSecrets
      registries: registries
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
    }
    template: {
      containers: [
        {
          name: 'api'
          image: '${acr.properties.loginServer}/lappilog-api:${imageTag}'
          env: apiEnv
          resources: { cpu: json('0.5'), memory: '1Gi' }
        }
      ]
      // Staging skaalautuu nollaan (kylmäkäynnistys kestää hetken), tuotanto pysyy päällä.
      scale: { minReplicas: isProd ? 1 : 0, maxReplicas: 1 }
    }
  }
  dependsOn: [pgDb]
}

resource web 'Microsoft.App/containerApps@2024-03-01' = {
  name: webAppName
  location: location
  tags: tags
  identity: identity
  properties: {
    managedEnvironmentId: environmentId
    workloadProfileName: isProd ? 'Consumption' : null
    configuration: {
      activeRevisionsMode: 'Single'
      registries: registries
      ingress: {
        external: true
        targetPort: 3000
        transport: 'auto'
        allowInsecure: false
      }
    }
    template: {
      containers: [
        {
          name: 'web'
          // NEXT_PUBLIC_API_URL on paistettu kuvaan rakennusvaiheessa (apiUrl), ei ajonaikainen asetus.
          image: '${acr.properties.loginServer}/lappilog-web:${imageTag}'
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
        }
      ]
      scale: { minReplicas: isProd ? 1 : 0, maxReplicas: isProd ? 3 : 1 }
    }
  }
}

// BUG-051 / SEC-049: upotussessioiden siivous ja liidien säilytysajan anonymisointi (python -m app.embed_cleanup)
// ajastettuna Container Apps Job -työnä: tunnin välein (cron UTC). Sama kuva ja identiteetti kuin API:lla, mutta vain
// tarvittavat salaisuudet (tietokanta, JWT-asetusvalidointi); ei bootstrap- eikä Claude-avaimia.
var jobSecrets = [
  { name: 'database-url', keyVaultUrl: '${kvUri}secrets/database-url', identity: appIdentity.id }
  { name: 'jwt-secret', keyVaultUrl: '${kvUri}secrets/jwt-secret', identity: appIdentity.id }
]
resource embedCleanup 'Microsoft.App/jobs@2024-03-01' = {
  name: take('cleanup-${apiAppName}', 32)
  location: location
  tags: tags
  identity: identity
  properties: {
    environmentId: environmentId
    workloadProfileName: isProd ? 'Consumption' : null
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 1
      scheduleTriggerConfig: {
        cronExpression: '17 * * * *'
        parallelism: 1
        replicaCompletionCount: 1
      }
      secrets: jobSecrets
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'embed-cleanup'
          image: '${acr.properties.loginServer}/lappilog-api:${imageTag}'
          command: ['python', '-m', 'app.embed_cleanup']
          env: [
            { name: 'APP_ENV', value: isProd ? 'production' : 'staging' }
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'JWT_SECRET', secretRef: 'jwt-secret' }
            { name: 'CORS_ORIGINS', value: webUrl }
          ]
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
        }
      ]
    }
  }
  dependsOn: [api]
}

output apiUrl string = apiUrl
output webUrl string = webUrl
output apiFqdn string = api.properties.configuration.ingress.fqdn
output webFqdn string = web.properties.configuration.ingress.fqdn

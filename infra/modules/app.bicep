// The quiz app, running in the shared Container Apps environment.
// - HTTPS ingress with a managed certificate, WebSockets supported.
// - Sticky sessions so each player stays on one copy of the app.
// - Two or more copies share game state through Redis (US-09).
// - Liveness and readiness probes on /healthz.
// - Pulls images with a managed identity (no registry password).
// - Every deployment creates a new immutable revision (K8, S5).

param environmentName string
param location string
param tags object
param managedEnvironmentId string
param registryName string
param deployApp bool
param containerImage string
param minReplicas int
param redisName string

@description('Question timer feature flag (US-13). To turn it off in production without redeploying code: az containerapp update --name ca-quiz-prod --resource-group rg-quiz-prod --set-env-vars FEATURE_QUESTION_TIMER=false')
param featureQuestionTimer bool = true

@description('Question timer length in seconds. UAT players asked for 15.')
param questionTimerSeconds int = 15

@secure()
param databaseUrl string

@secure()
param adminPasswordHash string

@secure()
param secretKey string

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

resource redisCluster 'Microsoft.Cache/redisEnterprise@2025-07-01' existing = {
  name: redisName
}

resource redisDatabase 'Microsoft.Cache/redisEnterprise/databases@2025-07-01' existing = {
  parent: redisCluster
  name: 'default'
}

// rediss:// means TLS. The key is read here, at deploy time, and only stored as an app secret.
var redisUrl = 'rediss://:${uriComponent(redisDatabase.listKeys().primaryKey)}@${redisCluster.properties.hostName}:10000/0'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-quiz-${environmentName}'
  location: location
  tags: tags
}

// Built-in "AcrPull" role: allows pulling images and nothing else (least privilege).
var acrPullRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, acrPullRoleId)
  scope: registry
  properties: {
    roleDefinitionId: acrPullRoleId
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource app 'Microsoft.App/containerApps@2024-03-01' = if (deployApp) {
  name: 'ca-quiz-${environmentName}'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identity.id}': {}
    }
  }
  dependsOn: [
    acrPull
  ]
  properties: {
    managedEnvironmentId: managedEnvironmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 5000
        transport: 'auto'
        allowInsecure: false
        stickySessions: {
          affinity: 'sticky'
        }
      }
      registries: [
        {
          server: registry.properties.loginServer
          identity: identity.id
        }
      ]
      secrets: [
        {
          name: 'database-url'
          value: databaseUrl
        }
        {
          name: 'admin-password-hash'
          value: adminPasswordHash
        }
        {
          name: 'secret-key'
          value: secretKey
        }
        {
          name: 'redis-url'
          value: redisUrl
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'quiz-app'
          image: containerImage
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: [
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'ADMIN_PASSWORD_HASH'
              secretRef: 'admin-password-hash'
            }
            {
              name: 'SECRET_KEY'
              secretRef: 'secret-key'
            }
            {
              name: 'SESSION_COOKIE_SECURE'
              value: 'true'
            }
            {
              name: 'REDIS_URL'
              secretRef: 'redis-url'
            }
            {
              name: 'FEATURE_QUESTION_TIMER'
              value: string(featureQuestionTimer)
            }
            {
              name: 'QUESTION_TIMER_SECONDS'
              value: string(questionTimerSeconds)
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/healthz'
                port: 5000
              }
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/healthz'
                port: 5000
              }
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: 3
      }
    }
  }
}

output url string = deployApp ? 'https://${app!.properties.configuration.ingress.fqdn}' : 'not deployed yet'
output id string = deployApp ? app!.id : ''

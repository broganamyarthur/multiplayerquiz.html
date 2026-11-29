// Resources shared by staging and production, in their own resource group.
//
// This subscription is limited to ONE Container Apps environment, so staging and
// production apps both run in this environment. Everything else stays separate
// per environment: app, database, registry, managed identity and secrets.
// The long-term fix is to ask Microsoft to raise the limit and give each
// environment its own Container Apps environment.

param location string
param tags object

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-quiz-shared'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource managedEnvironment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-quiz-shared'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: workspace.properties.customerId
        sharedKey: workspace.listKeys().primarySharedKey
      }
    }
  }
}

output managedEnvironmentId string = managedEnvironment.id

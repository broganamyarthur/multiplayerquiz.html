// PostgreSQL flexible server for the question bank.
// - Smallest burstable size to keep costs low.
// - Automatic backups kept for 7 days (US-12).
// - Data is encrypted at rest by Azure, and connections must use TLS.

param serverName string
param location string
param tags object

@secure()
param adminPassword string

var adminLogin = 'quizadmin'
var databaseName = 'quiz'

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: serverName
  location: location
  tags: tags
  sku: {
    name: 'Standard_B1ms'
    tier: 'Burstable'
  }
  properties: {
    version: '17'
    administratorLogin: adminLogin
    administratorLoginPassword: adminPassword
    storage: {
      storageSizeGB: 32
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: server
  name: databaseName
}

// Allow connections from Azure services (the Container App). The special
// 0.0.0.0 range means "Azure services only", not the whole internet.
resource allowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: server
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

output fqdn string = server.properties.fullyQualifiedDomainName
output adminLogin string = adminLogin
output databaseName string = databaseName

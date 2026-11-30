// Azure Managed Redis: shared game state and Socket.IO messages for every copy of the app (US-09).
//
// Azure Cache for Redis no longer allows new caches, so this uses Azure Managed Redis
// (resource type Microsoft.Cache/redisEnterprise), Microsoft's replacement.
// - Balanced_B0 is the smallest size; high availability is off to keep costs down.
//   Games only last an evening, so losing Redis means at worst restarting a quiz.
//   For a real production service, turn high availability on.
// - Only TLS connections (clientProtocol Encrypted, TLS 1.2 or later).
// - EnterpriseCluster lets the app use one normal connection, not a cluster-aware client.
// - Reached over the internet with an access key. Private networking would be safer but
//   needs a virtual network, which this small project doesn't have.

param name string
param location string
param tags object

resource cluster 'Microsoft.Cache/redisEnterprise@2025-07-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Balanced_B0'
  }
  properties: {
    highAvailability: 'Disabled'
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
  }
}

resource database 'Microsoft.Cache/redisEnterprise/databases@2025-07-01' = {
  parent: cluster
  name: 'default'
  properties: {
    clientProtocol: 'Encrypted'
    port: 10000
    clusteringPolicy: 'EnterpriseCluster'
    evictionPolicy: 'NoEviction'   // never silently drop a game that's in progress
    accessKeysAuthentication: 'Enabled'
  }
}

// Only the name is output, never the access key: outputs are visible in deployment history.
output name string = cluster.name

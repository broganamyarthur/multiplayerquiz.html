// Infrastructure for the quiz web app, deployed to one resource group.
//
// Deploy in two passes:
//   1. deployApp=false creates the registry, database, logs and app environment.
//   2. Push the Docker image to the registry, then deploy with deployApp=true.
//
// Secrets are passed in as secure parameters (from environment variables or
// GitHub secrets) and are never written into these files.

targetScope = 'resourceGroup'

@description('Azure region for every resource.')
param location string = resourceGroup().location

@description('Which environment this is. Used in resource names and tags.')
@allowed([
  'staging'
  'prod'
])
param environmentName string

@description('Region for the database. Can differ from the app if a database size is unavailable in the main region.')
param databaseLocation string = location

@description('Set to true once an image has been pushed to the registry.')
param deployApp bool = false

@description('Image to run, e.g. <registry>.azurecr.io/quiz-app:1. Only used when deployApp is true.')
param containerImage string = ''

@description('How many copies of the app to run. 1 until game state moves to Redis (US-09).')
@minValue(1)
@maxValue(3)
param minReplicas int = 1

@description('Password for the PostgreSQL admin user.')
@secure()
param postgresAdminPassword string

@description('Hash of the quiz admin password (from scripts/set_local_admin_password.py).')
@secure()
param adminPasswordHash string

@description('Flask secret key used to sign session cookies.')
@secure()
param secretKey string

// A short random suffix so globally unique names (registry, database) don't clash.
var suffix = uniqueString(resourceGroup().id)
var tags = {
  project: 'quiz-web-app'
  environment: environmentName
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    name: 'log-quiz-${environmentName}'
    location: location
    tags: tags
  }
}

module registry 'modules/registry.bicep' = {
  name: 'registry'
  params: {
    name: 'acrquiz${suffix}'
    location: location
    tags: tags
  }
}

module database 'modules/database.bicep' = {
  name: 'database'
  params: {
    serverName: 'psql-quiz-${environmentName}-${suffix}'
    location: databaseLocation
    tags: tags
    adminPassword: postgresAdminPassword
  }
}

module app 'modules/app.bicep' = {
  name: 'app'
  params: {
    environmentName: environmentName
    location: location
    tags: tags
    logAnalyticsWorkspaceName: monitoring.outputs.name
    registryName: registry.outputs.name
    deployApp: deployApp
    containerImage: containerImage
    minReplicas: minReplicas
    databaseUrl: 'postgresql+psycopg://${database.outputs.adminLogin}:${uriComponent(postgresAdminPassword)}@${database.outputs.fqdn}:5432/${database.outputs.databaseName}?sslmode=require'
    adminPasswordHash: adminPasswordHash
    secretKey: secretKey
  }
}

output registryLoginServer string = registry.outputs.loginServer
output appUrl string = app.outputs.url

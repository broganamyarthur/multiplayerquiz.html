// Parameters for a staging deployment. Secrets come from environment variables,
// so they never appear in this file or in git.
using './main.bicep'

param environmentName = 'staging'
param deployApp = bool(readEnvironmentVariable('DEPLOY_APP', 'false'))
param containerImage = readEnvironmentVariable('CONTAINER_IMAGE', '')
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param adminPasswordHash = readEnvironmentVariable('ADMIN_PASSWORD_HASH')
param secretKey = readEnvironmentVariable('SECRET_KEY')

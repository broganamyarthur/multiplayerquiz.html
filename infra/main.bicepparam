// Parameters for a deployment. ENVIRONMENT_NAME picks staging (default) or prod. Secrets come from environment variables,
// so they never appear in this file or in git.
using './main.bicep'

param environmentName = readEnvironmentVariable('ENVIRONMENT_NAME', 'staging')
// The B1ms database size is currently unavailable in UK South for this subscription,
// so the database runs in UK West (still in the UK) while the app stays in UK South.
param databaseLocation = readEnvironmentVariable('DATABASE_LOCATION', 'ukwest')
param deployApp = bool(readEnvironmentVariable('DEPLOY_APP', 'false'))
param containerImage = readEnvironmentVariable('CONTAINER_IMAGE', '')
param alertEmail = readEnvironmentVariable('ALERT_EMAIL', '')
param postgresAdminPassword = readEnvironmentVariable('POSTGRES_ADMIN_PASSWORD')
param adminPasswordHash = readEnvironmentVariable('ADMIN_PASSWORD_HASH')
param secretKey = readEnvironmentVariable('SECRET_KEY')

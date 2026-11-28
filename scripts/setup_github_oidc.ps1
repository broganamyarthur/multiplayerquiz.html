<#
.SYNOPSIS
    One-off setup so GitHub Actions can deploy to Azure without any stored passwords.

.DESCRIPTION
    Creates an Entra ID app registration for the pipeline, trusts GitHub's OIDC tokens
    from this repo's "staging" and "production" environments only, gives it the
    permissions the Bicep deployment needs, and saves the IDs as GitHub secrets.

    Run from the project folder after `az login` and `gh auth login`:
        .\scripts\setup_github_oidc.ps1

    Safe to re-run: existing items are reused rather than duplicated.
#>

$ErrorActionPreference = "Stop"

$repo = "broganamyarthur/multiplayerquiz.html"
$appName = "github-quiz-deploy"
$environments = @("staging", "production")

$subscriptionId = az account show --query id -o tsv
$tenantId = az account show --query tenantId -o tsv
Write-Host "Subscription: $subscriptionId"

# 1. App registration and service principal for the pipeline
$appId = az ad app list --display-name $appName --query "[0].appId" -o tsv
if (-not $appId) {
    $appId = az ad app create --display-name $appName --query appId -o tsv
    Write-Host "Created app registration $appName"
} else {
    Write-Host "Reusing app registration $appName"
}
$spId = az ad sp list --filter "appId eq '$appId'" --query "[0].id" -o tsv
if (-not $spId) {
    $spId = az ad sp create --id $appId --query id -o tsv
}

# 2. Federated credentials: trust GitHub tokens only for this repo's deploy environments
$existing = az ad app federated-credential list --id $appId --query "[].name" -o tsv
foreach ($envName in $environments) {
    $credName = "github-$envName"
    if ($existing -contains $credName) {
        Write-Host "Federated credential $credName already exists"
        continue
    }
    $file = New-TemporaryFile
    @{
        name      = $credName
        issuer    = "https://token.actions.githubusercontent.com"
        subject   = "repo:${repo}:environment:$envName"
        audiences = @("api://AzureADTokenExchange")
    } | ConvertTo-Json | Set-Content $file
    az ad app federated-credential create --id $appId --parameters "@$file" --output none
    Remove-Item $file
    Write-Host "Created federated credential $credName"
}

# 3. Permissions at subscription level, so the pipeline can build from scratch
$scope = "/subscriptions/$subscriptionId"
foreach ($role in @("Contributor", "Role Based Access Control Administrator")) {
    $assigned = az role assignment list --assignee $spId --role $role --scope $scope --query "[0].id" -o tsv
    if (-not $assigned) {
        az role assignment create --assignee-object-id $spId --assignee-principal-type ServicePrincipal `
            --role $role --scope $scope --output none
        Write-Host "Gave the pipeline the '$role' role"
    } else {
        Write-Host "Pipeline already has the '$role' role"
    }
}

# 4. Save the IDs as GitHub secrets (these identify, but don't unlock, the subscription)
gh secret set AZURE_CLIENT_ID --repo $repo --body $appId
gh secret set AZURE_TENANT_ID --repo $repo --body $tenantId
gh secret set AZURE_SUBSCRIPTION_ID --repo $repo --body $subscriptionId

Write-Host ""
Write-Host "Done. GitHub can now sign in to Azure from the staging and production environments."

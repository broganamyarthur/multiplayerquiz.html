<#
.SYNOPSIS
    One-off setup of the GitHub "staging" and "production" environments and their secrets.

.DESCRIPTION
    - staging: deployed automatically on every merge to main.
    - production: needs your approval before each deployment (Continuous Delivery).
    Each environment gets its own database password, secret key and admin password,
    so a leak in one can't unlock the other. Generated values are never shown.

    Run from the project folder, with the virtual environment active, after `gh auth login`:
        .\scripts\setup_github_environments.ps1
#>

$ErrorActionPreference = "Stop"
$repo = "broganamyarthur/multiplayerquiz.html"
$myUserId = gh api user --jq .id

foreach ($envName in @("staging", "production")) {
    Write-Host ""
    Write-Host "=== $envName ==="

    # Create the environment. Production requires approval from you before deploying.
    $settings = @{}
    if ($envName -eq "production") {
        $settings = @{ reviewers = @(@{ type = "User"; id = [int]$myUserId }) }
    }
    $file = New-TemporaryFile
    $settings | ConvertTo-Json -Depth 4 | Set-Content $file
    gh api --method PUT "repos/$repo/environments/$envName" --input $file --silent
    Remove-Item $file
    Write-Host "Environment ready$(if ($envName -eq 'production') { ' (needs your approval to deploy)' })"

    # Secrets for this environment only
    $postgresPassword = python -c "import secrets; print(secrets.token_urlsafe(24) + 'Aa1-')"
    $secretKey = python -c "import secrets; print(secrets.token_hex(32))"
    Write-Host "Choose the quiz admin password for $envName (it won't show as you type)."
    $adminHash = python -c "import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass.getpass('Admin password for ${envName}: ')))"

    gh secret set POSTGRES_ADMIN_PASSWORD --repo $repo --env $envName --body $postgresPassword
    gh secret set SECRET_KEY --repo $repo --env $envName --body $secretKey
    gh secret set ADMIN_PASSWORD_HASH --repo $repo --env $envName --body $adminHash
}

Write-Host ""
Write-Host "Done. Keep both admin passwords somewhere safe, such as a password manager."

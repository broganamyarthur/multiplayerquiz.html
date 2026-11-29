# Restore the local quiz database from a backup made by backup_db.ps1.
#
# Usage:  .\scripts\restore_db.ps1 -File backups\quiz-20261129-221500.dump
#
# This REPLACES the current data with the data in the backup.

param(
    [Parameter(Mandatory = $true)]
    [string]$File
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $File)) { throw "Backup file not found: $File" }

$answer = Read-Host "This replaces the local database with $File. Type yes to continue"
if ($answer -ne 'yes') {
    Write-Host "Cancelled. Nothing was changed."
    exit 0
}

$name = Split-Path $File -Leaf

docker compose cp $File "db:/tmp/$name"
if ($LASTEXITCODE -ne 0) { throw "Could not copy the backup into the container" }

# --clean --if-exists drops each table before recreating it from the backup.
docker compose exec -T db pg_restore -U quiz -d quiz --clean --if-exists "/tmp/$name"
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }

docker compose exec -T db rm "/tmp/$name"

Write-Host "Restored from $File"

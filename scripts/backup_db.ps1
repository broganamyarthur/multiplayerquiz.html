# Back up the local quiz database (the "db" service in docker-compose.yml).
#
# Usage:  .\scripts\backup_db.ps1
# Output: backups\quiz-<date>-<time>.dump  (backups\ is gitignored)
#
# pg_dump writes the file inside the container, and then we copy it out.
# Piping binary output through PowerShell can corrupt it, so we don't do that.

$ErrorActionPreference = 'Stop'

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$file = "quiz-$stamp.dump"
New-Item -ItemType Directory -Force -Path backups | Out-Null

docker compose exec -T db pg_dump -U quiz -d quiz --format=custom --file "/tmp/$file"
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed. Is the database running? Try: docker compose up -d" }

docker compose cp "db:/tmp/$file" "backups/$file"
if ($LASTEXITCODE -ne 0) { throw "Could not copy the backup out of the container" }

docker compose exec -T db rm "/tmp/$file"

Write-Host "Backup saved to backups\$file"

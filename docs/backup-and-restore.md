# Backup and restore

The quiz questions live in PostgreSQL. This is how they are backed up, and how to get them back.

## Targets

| | Target | Why |
|---|---|---|
| RPO (most data we can lose) | 24 hours locally; about 5 minutes in Azure | Questions change rarely. Azure backs up continuously. |
| RTO (time to restore) | Under 30 minutes | The quiz runs once a week, so a short outage is acceptable. |

## Local (Docker Compose)

Make a backup:

```powershell
.\scripts\backup_db.ps1
```

Restore one:

```powershell
.\scripts\restore_db.ps1 -File backups\quiz-<date>-<time>.dump
```

Backups go in `backups\`, which is gitignored because they contain data.

## Azure

Azure Database for PostgreSQL Flexible Server takes automatic backups. They are kept for 7 days (set in `infra/modules/database.bicep`). A restore creates a **new** server, so the original is never overwritten:

```powershell
az postgres flexible-server restore `
  --resource-group rg-quiz-<env> `
  --name psql-quiz-restore-test `
  --source-server <server name> `
  --restore-time "<UTC time, e.g. 2026-12-01T18:00:00Z>"
```

Afterwards, point the app's `database-url` secret at the new server, or copy the data back, and then delete the test server.

## Restore tests

Record every test here. A backup is only proven once it has been restored.

| Date | Where | What was tested | Result |
|---|---|---|---|
| 29/11/2026 | Local | Backed up 35 questions, deleted 5 (30 left), restored | Pass: back to 35 |

| 01/12/2026 | Azure (staging) | Deleted 5 of 35 questions on the admin page, then point-in-time restored to a new server from just before | Pass: restored copy had 35; restore took 6 min 5 s |

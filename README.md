# Quiz web app

A live multiplayer quiz for the team's Friday all-hands, replacing Mimeo. Players join
from their phones or laptops with a game code, answer the same question at the same
time, earn bonus points on the colouring pad, and see a leaderboard at the end. An
admin page manages the question bank.

Built with Python (Flask and Flask-SocketIO), PostgreSQL and Redis, run in Docker, and
deployed to Azure Container Apps by a GitHub Actions pipeline.

## Run it locally

You need Docker Desktop and Python 3.13.

1. Set an admin password. Only its hash is saved, in `.env`, which is never committed:
   ```
   python scripts/set_local_admin_password.py
   ```
2. Add a Grafana password to the end of `.env` (this line is only used locally):
   ```
   GRAFANA_ADMIN_PASSWORD=choose-your-own
   ```
3. Start everything:
   ```
   docker compose up --build -d
   ```

| What | Where |
|---|---|
| Quiz (copy 1) | http://localhost:5000 |
| Quiz (copy 2, sharing the same games through Redis) | http://localhost:5001 |
| Admin page | http://localhost:5000/admin |
| Grafana dashboard | http://localhost:3000 (user `admin`) |
| Prometheus alerts | http://localhost:9090/alerts |

## Run the tests

```
pip install -r requirements-dev.txt
pytest -q
```

The alert rules have their own tests:

```
docker run --rm -v "${PWD}/monitoring:/monitoring" --entrypoint promtool prom/prometheus:v3.5.0 test rules /monitoring/alerts.test.yml
```

## How changes reach production

1. Work on a feature branch and open a pull request.
2. Every pull request runs the tests (`ci.yml`) and the security scans: Safety,
   pip-audit, Bandit and Trivy (`security.yml`). `main` only accepts changes that pass.
3. Merging starts `deploy.yml`: test, build the image once, scan it, then deploy that
   same image to staging and then production. Each environment needs an approval, and
   each deploy is checked with `/healthz`.
4. Every Monday the pipeline rebuilds on the latest base image and patches. If that
   fails, it opens an issue. Dependabot opens pull requests for updates.

The Azure infrastructure is written in Bicep (`infra/`) and built from scratch by the
pipeline. GitHub signs in to Azure with OIDC, so no Azure passwords are stored.

## What's where

| Folder or file | Contents |
|---|---|
| `app.py`, `game_store.py`, `models.py`, `metrics.py`, `logging_config.py` | The app |
| `templates/`, `static/` | Web pages and images |
| `tests/` | Automated tests (pytest) |
| `Dockerfile`, `docker-compose.yml` | Container image and the local setup |
| `infra/` | Bicep for Azure |
| `.github/` | Pipeline workflows and Dependabot |
| `monitoring/` | Prometheus config, alert rules and tests, Grafana dashboard |
| `scripts/` | Backup and restore, and one-off setup scripts |
| `docs/runbook.md` | What to do when an alert fires, rolling back, turning the timer off |
| `docs/backup-and-restore.md` | Backups, restoring, and restore test results |

## Settings

| Setting | What it does |
|---|---|
| `FEATURE_QUESTION_TIMER` | `true` turns on the question timer (feature flag) |
| `QUESTION_TIMER_SECONDS` | Timer length; 15 by default |
| `REDIS_URL` | Share games between copies of the app through Redis |
| `METRICS_TOKEN` | Token Prometheus must send to read `/metrics` |
| `LOG_LEVEL` | How much to log; `INFO` by default |

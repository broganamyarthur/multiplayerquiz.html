# Quiz app runbook

What to do when something goes wrong with the quiz app. Each alert in
`monitoring/alerts.yml` links to its section here.

**Where to look first**

| | Local (Docker Compose) | Azure |
|---|---|---|
| Dashboard | http://localhost:3000, then Quiz app overview | Grafana pointed at the app's `/metrics` |
| Alerts | http://localhost:9090/alerts | |
| App logs | `docker compose logs app --tail 100` | `az containerapp logs show --name ca-quiz-<env> --resource-group rg-quiz-<env> --tail 100` |
| Health check | http://localhost:5000/healthz | `https://<app URL>/healthz` |

---

## QuizAppDown

**Severity:** critical. **Means:** Prometheus can't reach the app for over a minute, so nobody can play.

1. Open `/healthz`. If it returns `{"status": "ok"}`, the app is up and the problem is between Prometheus and the app: check the `quiz` target at http://localhost:9090/targets.
2. Check the container is running:
   - Local: `docker compose ps`. If `app` isn't running, read `docker compose logs app --tail 100`, then `docker compose start app`.
   - Azure: `az containerapp revision list --name ca-quiz-<env> --resource-group rg-quiz-<env> -o table`, and check the latest revision is running and healthy.
3. If it went down straight after a deploy, roll back (see [Rolling back](#rolling-back)).
4. If the database is the cause (errors mentioning `psycopg` or `connection refused` in the logs), check the database: `docker compose ps db`, or the PostgreSQL server in the Azure portal.

## QuizHighErrorRate

**Severity:** critical. **Means:** more than 5% of requests are failing with a 5xx server error.

1. On the dashboard, find which page is failing in *Requests per second, by page*.
2. Read the app logs for errors (`Traceback` or `ERROR`).
3. If it started after a deploy, roll back.
4. If the errors mention the database, see step 4 of QuizAppDown.

## QuizSlowResponses

**Severity:** warning. **Means:** the slowest 5% of requests have taken over 1 second for 5 minutes.

1. Check the dashboard: is traffic much higher than usual (for example, during the Friday quiz)?
2. Azure: check CPU and memory for `ca-quiz-<env>` in the portal (Metrics). If they're near the limit, raise `minReplicas` or the CPU and memory in `infra/modules/app.bicep`, and deploy.
3. Check the database isn't overloaded (PostgreSQL server, Metrics, CPU percent).

## QuizAdminLockout

**Severity:** warning. **Means:** an IP address got the admin password wrong 5 times and is locked out for 15 minutes. This might be someone forgetting the password, or someone guessing it.

1. Ask the admin whether it was them.
2. If not, check *Failed admin sign-ins* on the dashboard. Repeated lockouts point to password guessing.
3. If you think the password is known, change it: run `scripts/set_local_admin_password.py` locally, and update the `ADMIN_PASSWORD_HASH` secret in GitHub for Azure, then redeploy.

---

## Turning the question timer off or on

The 15-second question timer (US-13) is behind the `FEATURE_QUESTION_TIMER` feature flag.
Each game reads it when it is created, so a change applies from the next game; games
already running keep their timer.

- **Azure**, with no code redeploy. This makes a new revision using the same image:
  ```powershell
  az containerapp update --name ca-quiz-<env> --resource-group rg-quiz-<env> --set-env-vars FEATURE_QUESTION_TIMER=false
  ```
  Use `true` to turn it back on, or `QUESTION_TIMER_SECONDS=20` to change the length.
  The next pipeline deploy resets it to the value in `infra/modules/app.bicep`, so change
  it there too if the change should stay.
- **Locally:** change `FEATURE_QUESTION_TIMER` in `docker-compose.yml`, then `docker compose up -d`.

---

## Rolling back

Every deploy builds a new image tagged with the commit, so an older version can be put back.

1. Find the last good image in the environment's registry:
   ```powershell
   az acr repository show-tags --name <registry name> --repository quiz-app --orderby time_desc -o table
   ```
2. Point the app back at it. This creates a new revision with the old image:
   ```powershell
   az containerapp update --name ca-quiz-<env> --resource-group rg-quiz-<env> --image <registry>.azurecr.io/quiz-app:<good tag>
   ```
3. Check `/healthz` and the dashboard.
4. Fix the problem on a branch, and let the pipeline deploy the fix as normal.

Locally, roll back by checking out the last good commit and running `docker compose up --build -d`.

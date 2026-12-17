# Deploying on Embarko

UptimeGuard runs as a single Python service. FastAPI serves the React build, and the same process runs due checks and delivers local notifications. Startup applies database migrations before it accepts traffic.

## Prepare the upload

From the repository root, run:

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run python scripts/prepare_embarko.py
```

Upload `.tools/uptimeguard-embarko.zip` as a Python app in the Embarko dashboard. The archive contains `main.py`, pinned requirements, migrations, and the web assets. It excludes local secrets, databases, and dependency directories. Embarko provides `PORT` and a persistent `DATA_DIR`. [Embarko deploy requirements](https://embarko.ai/docs/deploy) · [Embarko persistent data](https://embarko.ai/docs/data)

## Configure the app

Set these in the Embarko environment and apply them.

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_URL` | The app's complete public HTTPS origin. |
| `APP_SECRET` | A stable random value of at least 32 characters. |
| `REGISTRATION_ENABLED` | Set to `true` for initial signup. Set to `false` afterward to close registration if needed. |

Generate a secret with `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"`. Leave `DATABASE_URL` unset to use SQLite under `DATA_DIR`. PostgreSQL remains available through an explicit `DATABASE_URL`. Keep private target settings at their defaults for public signup. Add an exact hostname to `TRUSTED_HOSTS` only if needed for a platform health check.

Open `/api/ready` after deploy, sign in, and confirm a check runs even after closing the dashboard. UptimeGuard stores due times and pending notifications durably. While the host process is stopped or suspended, it cannot check targets. Expired leases become eligible after restart. Use a continuously running service for continuous monitoring. [Embarko app limits](https://embarko.ai/docs/app-limits)

For M91, add the channel settings in [Notification providers](docs/NOTIFICATION_PROVIDERS.md#m91-team-alerting) to the Embarko environment. The upload archive contains no send link.

## Other environment variables

| Variables | Purpose |
| --- | --- |
| `ALLOWED_ORIGINS`, `FORWARDED_ALLOW_IPS` | Extra CORS origins and trusted proxy addresses. Same-origin deployment needs no extra CORS origin. |
| `MIN_INTERVAL`, `DEFAULT_INTERVAL`, `DEFAULT_TIMEOUT`, `MAX_MONITORS` | Monitor limits and defaults. |
| `WORKER_CONCURRENCY`, `WORKER_POLL` | Checks per worker process and polling delay in seconds. |
| `ALLOWED_TARGET_PORTS`, `PRIVATE_TARGET_CIDRS` | Explicit outbound port and private-network policy. |
| `NOTIFICATION_PROVIDER`, `DEMO_ENABLED` | Provider selection and demo availability. |
| `LOG_LEVEL`, `RETENTION_DAYS` | Logging and retention for checks and completed notifications. |
| `FRONTEND_DIST`, `FRONTEND_URL`, `BACKEND_URL` | Web asset override and deployment reference URLs. |
| `VITE_API_URL`, `API_PROXY_TARGET` | Optional API override for a custom build or development. |
| `PORT`, `HOST`, `DATA_DIR` | Listener and persistent storage settings. Embarko supplies `PORT` and `DATA_DIR`. |

Protect your database backups and retain the matching `APP_SECRET` separately. Use SQLite's online backup command or PostgreSQL's `pg_dump -Fc`. Restore into a separate environment and check readiness and monitor history before replacing a live database. Redact heartbeat URL paths from any proxy request logs.

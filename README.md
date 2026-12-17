# UptimeGuard

**Detect downtime. Alert instantly.**

[Open live UptimeGuard](https://uptimeguard-supportpilot.embarko.app/) · Sign in with your UptimeGuard account.

UptimeGuard is a self-hosted monitoring platform for developers and infrastructure teams. It periodically checks websites, APIs, TLS certificates, and scheduled jobs, records their history, and opens incidents when services breach configured thresholds. The worker keeps checking while the dashboard is closed.

![UptimeGuard overview with simulated service history](docs/screenshots/overview.png)

[Mobile screenshot](docs/screenshots/overview-mobile.png) · [Deployment](DEPLOYMENT.md) · [Architecture](docs/ARCHITECTURE.md) · [REST API](docs/API.md) · [Notification providers](docs/NOTIFICATION_PROVIDERS.md)

## Features

- Searchable HTTP, REST API, keyword, exact response, TLS, and heartbeat monitors.
- Availability timelines, measured response times, 24-hour, 7-day and 30-day analytics, and separate indicators for missing data and failed checks.
- Incident acknowledgement, investigation, assignment, notes, and automatic recovery. Pending notifications survive restarts and the local provider records delivery in the notification center.
- Opt-in public service status with redacted history, account isolation, encrypted request configuration, and a separate simulation workspace.
- React and TypeScript with Vite, Tailwind CSS, Lucide, and Recharts. FastAPI, SQLAlchemy, Alembic, HTTPX, SQLite, and PostgreSQL.

## Local quickstart

Install Python 3.12, [uv](https://docs.astral.sh/uv/), and Node.js 22. Run these commands from the repository root.

```sh
uv sync --locked
uv run python scripts/local_setup.py
npm --prefix frontend ci
npm --prefix frontend run build
uv run python main.py
```

Open [UptimeGuard](http://localhost:8000) or [the API reference](http://localhost:8000/api/docs). Create a local account and enable demo mode under Settings to explore simulated services. For hot reload, run `npm --prefix frontend run dev` and open [Vite](http://localhost:5173) while the Python process is running.

## Embarko

Run `uv run python scripts/prepare_embarko.py` after building the frontend. It creates an upload archive with the app, web assets, locked requirements, and migrations. Follow the [deployment guide](DEPLOYMENT.md) for the environment settings.

## Architecture

```mermaid
flowchart LR
    Browser["React dashboard / public status"] --> API["FastAPI"]
    Jobs["Scheduled jobs"] --> API
    API --> DB[("SQLite or PostgreSQL")]
    Worker["Monitoring worker"] --> Targets["Allowed HTTP and TLS targets"]
    Worker --> DB
    DB --> Dispatcher["Outbox dispatcher"]
    Dispatcher --> Local["Local notification provider"]
```

## API example

Use a session cookie and the CSRF token returned by login. Adjust `BASE` and supply credentials through your shell environment.

```sh
BASE=http://localhost:8000
curl -c session.cookies -H 'Content-Type: application/json' \
  --data '{"email":"you@example.com","password":"REPLACE_ME"}' "$BASE/api/auth/login"
# Copy the csrf field from the response into the CSRF environment variable.
curl -b session.cookies -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
  --data @examples/http-monitor.json "$BASE/api/monitors"
```

## Security and operations

Production uses HTTPS and HTTP-only cookies with SQLite on persistent storage or PostgreSQL. Monitor requests resolve and validate destinations before opening a connection to an approved IP. Redirects remain unfollowed. Request settings are encrypted with `APP_SECRET`. Give only trusted administrators access to private destination overrides. Use network egress controls and protect database backups, session cookies and heartbeat URLs. See [deployment and backup instructions](DEPLOYMENT.md), the [SSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), and [SECURITY.md](SECURITY.md).

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and release contributions. Proposed license terms appear in [LICENSE](LICENSE).

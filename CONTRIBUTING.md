# Contributing

Start with the local quickstart in the README. Keep changes focused and use migrations for schema changes. Use the controlled loopback fixture for integration tests instead of making test runs depend on public services.

```sh
uv run ruff check uptimeguard migrations scripts tests
uv run ruff format --check uptimeguard migrations scripts tests
uv run pytest
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

Run `npm --prefix frontend run test:e2e` against a built app and worker at `http://localhost:8000` with an isolated database. The runner uses local Chrome by default. To include the live worker test, start `python tests/controlled_target.py`, configure `ALLOWED_TARGET_PORTS=80,443,8765` and `PRIVATE_TARGET_CIDRS=127.0.0.1/32` on the isolated dev instance, and set `CONTROLLED_TARGET=http://127.0.0.1:8765` for Playwright. Use a fresh test database to avoid the signup rate limit from prior runs.

Please include reproduction details and verification results with pull requests. Keep credentials and internal URLs out of issues, screenshots, and logs.

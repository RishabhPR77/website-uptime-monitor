# Architecture

The API owns account, monitor, incident, and status-page operations. SQLAlchemy models use Alembic migrations on SQLite or PostgreSQL. The frontend is a polling client of the API. It renders recorded data and leaves scheduling and recovery to the worker.

## Checks and incidents

- Each monitor carries an indexed due time and a lease token. Workers atomically claim eligible rows and commit before network I/O. A fenced update permits only the current lease owner to record the check. An expired lease makes an interrupted task eligible again.
- The HTTP checker validates the complete DNS answer and connects to a selected literal IP, preserving the hostname for HTTP authority and TLS SNI. Redirects remain unfollowed. A wall-clock deadline covers resolution, connect and response verification. Body matching reads at most 256 KiB of identity-encoded data.
- The TLS checker uses verified TLS handshakes and records certificate metadata and warnings. When the first observation is a failed verification, certificate metadata may be unavailable. Previously verified metadata remains visible alongside the failure.
- An incident uses a stable UUID and a database uniqueness constraint for the one active incident slot per monitor. Check recording, streak updates, incident transitions, and event enqueueing share one database transaction.
- Recovery requires the configured consecutive successes. Acknowledgement and investigation affect only the incident. Downtime begins at the first failed sample in the incident streak and ends at the first successful sample in the confirmed recovery streak.
- Heartbeat tokens are hashed. New heartbeat monitors stay pending until a validated ping or a missed deadline. Recovery counts distinct pings. Rotating a URL invalidates the old token immediately.
- Uptime is the proportion of successful recorded checks for the selected range. Aggregates are check-weighted, so monitors running more often contribute more samples. Empty buckets remain unknown. A scheduler outage or an inherently uneven sampling interval can make check-based uptime differ from elapsed availability.

## Authentication and deployments

Argon2id hashes passwords. Random session tokens have stored hashes and a fixed expiration. Cookie-authenticated write requests require the session CSRF value and allowed origin. Ownership is checked in private queries. The status endpoint selects public names and coarse state and omits target addresses, credentials, notes, and raw errors. Dedicated demo records are excluded from real scheduling and public status, and their events always use local delivery.

The default entry point runs the API and its worker together. A self-managed PostgreSQL deployment can run separate API and worker processes using the same settings. The outbox's delivery lease and idempotency keys allow at-least-once delivery across process crashes. Stateful providers must make repeated sends safe. Available outbound slots scale with the number of workers.

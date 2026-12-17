# REST API

The running application exposes interactive documentation at `/api/docs` and OpenAPI JSON at `/api/openapi.json`. API timestamps are Unix seconds. Management endpoints use an HTTP-only session cookie and require `X-CSRF-Token` on writes. Sign in to obtain the token, or issue `GET /api/auth/me` for a current session. IDs are opaque. Invalid input returns 422, unauthorized requests return 401 or 403, and absent or unowned resources return 404.

| Method and path | Operation |
| --- | --- |
| POST /api/auth/register, /api/auth/login | Create an account or start a session |
| GET /api/auth/me | Read account settings and the session CSRF token |
| POST /api/auth/logout | Revoke the session |
| GET /api/dashboard?period=24h | Activity, stats, and timelines. Period also accepts 7d and 30d |
| GET /api/monitors | List monitors with q, status, kind, sort, page, and size |
| POST /api/monitors | Create a monitor |
| GET, PUT, DELETE /api/monitors/{id} | Inspect, update, or delete an owned monitor |
| POST /api/monitors/{id}/check | Schedule an immediate check |
| POST /api/monitors/{id}/pause, /resume | Pause or resume scheduled checks |
| POST /api/monitors/{id}/rotate-heartbeat | Issue a replacement heartbeat URL |
| POST /api/heartbeat/{token} | Record a job success using the bearer URL |
| GET /api/incidents | List account incidents with state and page |
| GET /api/incidents/{id} | Read the incident and its audit entries |
| POST /api/incidents/{id}/actions | Acknowledge, investigate, assign, add a note, take ownership or escalate |
| GET /api/notifications | Read the outbox and delivery history with status and page |
| POST /api/notifications/{id}/acknowledge, /retry | Acknowledge a notification or requeue a failed delivery |
| PUT /api/settings | Save account profile and workspace preferences |
| POST /api/settings/test-provider | Test the configured provider |
| POST /api/demo/{monitor_id}/{scenario} | Simulate a named scenario in the demo workspace |
| GET /api/status/{slug} | Public service summaries and redacted incidents |
| GET /api/health, /api/ready | Process and migration readiness |

Monitor patches use PUT with optional fields and retain existing sensitive values when omitted. Replace headers with an empty object to clear them, or send a null request body to clear it. Creating a heartbeat monitor or rotating its token returns the secret URL once. Monitor listings include the hostname, without request paths, query parameters, request bodies, or headers. See the [examples](../examples) for monitor configurations.

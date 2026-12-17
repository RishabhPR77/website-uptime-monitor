# Notification providers

Monitoring and incident transactions insert structured events into the persistent `notifications` outbox. The dispatcher leases pending jobs, persists delivery outcomes, and retries with exponential backoff. Six attempts exhaust the automatic budget. An authenticated operator can requeue a failed job from the notification center.

Each event has an ID, type, timestamp, incident and monitor references, monitor display name, severity, title, sanitized description, suggested actions, and event-specific metadata. Credential-bearing request details and responder notes remain private.

Event types include `monitor.down`, `monitor.recovered`, `monitor.slow_response`, `monitor.ssl_expiring`, `monitor.ssl_expired`, `monitor.heartbeat_missing`, `incident.created`, `incident.acknowledged`, and `incident.resolved`.

## M91 team alerting

Create the trusted UptimeGuard account before assigning it as the monitor owner. In your backend environment or Embarko secrets, set `NOTIFICATION_PROVIDER=m91`, `M91_CHANNEL` to the exact team channel name, `M91_OWNER_EMAIL` to the existing account's email, and `M91_SEND_LINK` to the channel's send link. Keep the link in a secret store or the ignored local `.env`. Restart UptimeGuard and use **Settings → Test connectivity** while signed in as the real monitor owner. The button checks the channel name without paging the team.

SupportPilot members must install M91 and accept their channel invites. An outage, expired certificate, or missed heartbeat pages the team once the configured failure threshold is met. A sustained slow response uses medium severity. **I'll handle it** moves the incident to Investigating, and **Seen** adds a timeline entry. Confirmed recovery, pausing, disabling notifications, and deleting the monitor close the M91 alert. A confirmed failure after resuming can page again. Closing the alert does not change the monitor's health.

Certificate expiry warnings and routine incident updates stay in the notification center. Demo events and other accounts use local delivery. For a live test, coordinate one planned alert with the team and check that a response appears in the incident timeline. [M91 API](https://m91-api.msg91.com/api/public/api.md) · [App Store](https://apps.apple.com/app/id6759090472) · [Google Play](https://play.google.com/store/apps/details?id=com.msg91.m91)

## Implement an adapter

Subclass `uptimeguard.providers.NotificationProvider` and register your class under the PyPI package entry point group.

```toml
[project.entry-points."uptimeguard.notification_providers"]
my_provider = "my_package.adapter:Provider"
```

- `send(event, idempotency_key, alert_id)` returns a `Delivery` with a delivery ID and optional incident alert ID. Use the event ID for durable deduplication and reuse the supplied alert ID for incident updates.
- `status(alert_id)` retrieves the provider's alert status.
- `responses(alert_id, cursor)` retrieves a page of human responses and the next cursor. Wire inbound response collection and authorization when integrating a remote provider. Call the same authorized incident transitions the management UI uses.
- `close(alert_id, idempotency_key)` closes an alert after confirmed recovery. The dispatcher calls it with a stable closing key.
- `test()` returns connectivity and `delivery_error(exc)` returns a safe normalized error. `retry(...)` defaults to calling `send` with the original event key.

Install the adapter into the backend runtime image or environment. Set `NOTIFICATION_PROVIDER=my_provider` for the API and worker and restart both. Existing jobs retain their provider selection. Provider calls must use bounded network deadlines shorter than the 120-second delivery lease. Treat incident identity and responder identity as separate concepts. Delivery to the local notification center needs no provider credentials. Demo events always use the local provider.

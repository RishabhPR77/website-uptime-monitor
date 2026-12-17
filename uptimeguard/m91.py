import re

import httpx

from .config import settings
from .providers import Delivery, NotificationProvider

LINK = re.compile(r"https://m91-api\.msg91\.com/s/sk_[A-Za-z0-9_-]+")
TAKE_OWNERSHIP = "I'll handle it"
SEEN = "Seen"
REASONS = {
    "heartbeat_missing": "Scheduled job missed its heartbeat",
    "slow_response": "Service is responding too slowly",
    "ssl_expired": "TLS certificate has expired",
}


class M91Error(Exception):
    def __init__(self, code, retry_after=None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class M91NotificationProvider(NotificationProvider):
    def __init__(self, transport=None):
        self.link = settings.m91_send_link.get_secret_value().strip()
        self.channel = settings.m91_channel.strip()
        self.transport = transport
        if not LINK.fullmatch(self.link) or not self.channel:
            raise M91Error("provider_unavailable")

    def request(self, method, path="", payload=None):
        try:
            with httpx.Client(
                timeout=8, trust_env=False, follow_redirects=False, transport=self.transport
            ) as client:
                response = client.request(
                    method, self.link + path, json=payload, headers={"Accept": "application/json"}
                )
        except httpx.TimeoutException:
            raise M91Error("provider_timeout") from None
        except httpx.HTTPError:
            raise M91Error("provider_delivery_failed") from None
        if response.status_code == 429:
            seconds = response.headers.get("Retry-After", "")
            retry_after = (
                max(60, min(int(seconds), 3600))
                if seconds.isascii() and seconds.isdecimal() and len(seconds) < 8
                else 60
            )
            raise M91Error("provider_rate_limited", retry_after)
        try:
            result = response.json()
        except ValueError:
            result = None
        if not isinstance(result, dict):
            raise M91Error("provider_delivery_failed")
        error = result.get("error")
        if method == "POST" and path == "/close" and isinstance(error, dict):
            if response.status_code == 404 and error.get("code") == "NOT_FOUND":
                return {}
            if response.status_code == 403 and error.get("message") == "already_resolved":
                return {}
        if response.status_code == 409 and isinstance(error, dict) and error.get("code") == "CHANNEL_EMPTY":
            raise M91Error("provider_no_recipients")
        if response.is_error or response.is_redirect:
            raise M91Error("provider_rejected" if response.is_client_error else "provider_delivery_failed")
        data = result.get("data")
        if result.get("success") is not True or not isinstance(data, dict):
            raise M91Error("provider_delivery_failed")
        return data

    def checked_channel(self):
        channel = self.request("GET").get("channel")
        if not isinstance(channel, dict) or channel.get("name") != self.channel:
            raise M91Error("provider_channel_mismatch")
        return self.channel

    def test(self):
        return self.checked_channel() == self.channel

    def send(self, event, idempotency_key, alert_id):
        if event["type"] != "incident.created":
            return Delivery(idempotency_key)
        self.checked_channel()
        reason = REASONS.get(event.get("metadata", {}).get("reason"), "Service unavailable")
        description = f"Review the incident in UptimeGuard and take ownership if you can investigate. UptimeGuard incident {event['incident_id']}."
        if settings.app_url.startswith("https://"):
            description += f" {settings.app_url.rstrip('/')}/incidents/{event['incident_id']}"
        data = self.request(
            "POST",
            payload={
                "title": reason,
                "description": description,
                "severity": "MEDIUM" if event["severity"] == "warning" else "HIGH",
                "customId": condition_id(event["monitor_id"]),
                "responseOptions": [
                    {"label": TAKE_OWNERSHIP, "effect": "SHARED"},
                    {"label": SEEN, "effect": "PERSONAL"},
                ],
                "isAutoClose": False,
                "other": False,
            },
        )
        if data.get("delivered", 0) == 0 and not data.get("deduplicated"):
            self.request("POST", "/close", {"customId": condition_id(event["monitor_id"])})
            raise M91Error("provider_no_recipients")
        external_id = data.get("_id")
        if not isinstance(external_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", external_id):
            raise M91Error("provider_delivery_failed")
        return Delivery(external_id, external_id)

    def alert(self, alert_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", alert_id):
            raise M91Error("provider_rejected")
        return self.request("GET", f"/alerts/{alert_id}")

    def status(self, alert_id):
        return str(self.alert(alert_id).get("status", "unknown"))

    def responses(self, alert_id, cursor):
        data = self.alert(alert_id)
        decision = data.get("decision")
        responses = data.get("responses")
        normalized = []
        if (
            isinstance(decision, dict)
            and decision.get("effect") == "SHARED"
            and decision.get("label") == TAKE_OWNERSHIP
        ):
            normalized.append({"action": "handle"})
        if isinstance(responses, list) and any(
            isinstance(response, dict)
            and response.get("effect") == "PERSONAL"
            and response.get("label") == SEEN
            for response in responses
        ):
            normalized.append({"action": "seen"})
        return normalized, cursor

    def close(self, alert_id, idempotency_key):
        self.checked_channel()
        field = "customId" if alert_id.startswith("uptimeguard-monitor-") else "alertId"
        self.request("POST", "/close", {field: alert_id})

    def delivery_error(self, exc):
        return exc.code if isinstance(exc, M91Error) else "provider_delivery_failed"


def condition_id(monitor_id):
    return f"uptimeguard-monitor-{monitor_id}"

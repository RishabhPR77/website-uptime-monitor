import httpx
import pytest
from conftest import register
from pydantic import SecretStr
from sqlalchemy import select
from test_api import create

from uptimeguard import m91_lifecycle, notifications
from uptimeguard.checkers import Result
from uptimeguard.config import settings
from uptimeguard.db import Session, now
from uptimeguard.incidents import record_check
from uptimeguard.m91 import M91Error, M91NotificationProvider, condition_id
from uptimeguard.models import Incident, IncidentEntry, M91Retirement, Monitor, Notification
from uptimeguard.providers import LocalNotificationProvider

FAKE_LINK = "https://m91-api.msg91.com/s/sk_test_only"


@pytest.fixture
def remote(monkeypatch):
    monkeypatch.setattr(settings, "notification_provider", "m91")
    monkeypatch.setattr(settings, "m91_send_link", SecretStr(FAKE_LINK))
    monkeypatch.setattr(settings, "m91_channel", "Test team")
    monkeypatch.setattr(settings, "m91_owner_email", "owner@example.com")
    state = {
        "pages": [],
        "closes": [],
        "decision": None,
        "seen": False,
        "delivered": 2,
        "channel": "Test team",
    }

    def handler(request):
        import json

        assert request.url.host == "m91-api.msg91.com" and not request.url.query
        if request.method == "GET" and str(request.url) == FAKE_LINK:
            data = {"channel": {"name": state["channel"]}}
        elif request.method == "GET":
            data = {
                "status": "OPEN",
                "decision": state["decision"],
                "responses": [{"label": "Seen", "effect": "PERSONAL"}] if state["seen"] else [],
            }
        elif request.url.path.endswith("/close"):
            state["closes"].append(json.loads(request.content))
            data = {"status": "RESOLVED"}
        else:
            state["pages"].append(json.loads(request.content))
            data = {"_id": "external-alert", "delivered": state["delivered"]}
        return httpx.Response(200, json={"success": True, "data": data})

    provider = M91NotificationProvider(httpx.MockTransport(handler))

    def factory(name):
        return provider if name == "m91" else LocalNotificationProvider()

    monkeypatch.setattr(notifications, "provider_named", factory)
    monkeypatch.setattr(m91_lifecycle, "provider_named", factory)
    return state, provider


def drain():
    for _ in range(30):
        if not notifications.dispatch_one():
            return
    pytest.fail("Notification queue did not drain")


def result(monitor_id, ok, reason=None):
    with Session.begin() as db:
        monitor = db.get(Monitor, monitor_id)
        record_check(db, monitor, Result(ok, error=reason), now())


def test_outage_seen_claim_recovery_and_recurrence(client, remote):
    state, _ = remote
    user = register(client)
    monitor = create(client, user["csrf"], failure_threshold=2)
    monitor_id = monitor["id"]
    result(monitor_id, False, "heartbeat_missing")
    drain()
    assert not state["pages"]
    result(monitor_id, False, "heartbeat_missing")
    result(monitor_id, False, "heartbeat_missing")
    drain()
    assert len(state["pages"]) == 1
    page = state["pages"][0]
    assert page["customId"] == condition_id(monitor_id)
    assert page["severity"] == "HIGH" and page["title"] == "Scheduled job missed its heartbeat"
    assert "example.com" not in str(page)
    assert [option["effect"] for option in page["responseOptions"]] == ["SHARED", "PERSONAL"]
    state["seen"] = True
    m91_lifecycle.sync_m91()
    with Session() as db:
        incident = db.scalar(select(Incident))
        assert incident.state == "open" and incident.acknowledged_at is None
    state["decision"] = {"effect": "SHARED", "label": "I'll handle it"}
    m91_lifecycle.sync_m91()
    m91_lifecycle.sync_m91()
    with Session() as db:
        incident = db.scalar(select(Incident))
        assert incident.state == "investigating" and incident.assignee == "M91 responder"
        assert db.get(Monitor, monitor_id).status == "down"
        assert list(db.scalars(select(IncidentEntry.action))).count("m91_claimed") == 1
    result(monitor_id, True)
    drain()
    assert state["closes"] == [{"customId": condition_id(monitor_id)}]
    result(monitor_id, False, "slow_response")
    result(monitor_id, False, "slow_response")
    drain()
    assert len(state["pages"]) == 2 and state["pages"][1]["customId"] == page["customId"]
    assert state["pages"][1]["severity"] == "MEDIUM"


def test_stale_outage_and_unapproved_account_do_not_page(client, remote):
    state, _ = remote
    user = register(client, "other@example.com")
    monitor = create(client, user["csrf"], failure_threshold=1)
    result(monitor["id"], False)
    drain()
    assert not state["pages"]
    user = register(client)
    monitor = create(client, user["csrf"], failure_threshold=1)
    result(monitor["id"], False)
    result(monitor["id"], True)
    drain()
    assert not state["pages"]
    with Session() as db:
        assert (
            db.scalar(
                select(Notification.status).where(
                    Notification.monitor_id == monitor["id"],
                    Notification.event_type == "incident.created",
                )
            )
            == "skipped"
        )


def test_delete_preserves_remote_cleanup_and_pause_can_rearm(client, remote):
    state, provider = remote
    user = register(client)
    headers = {"X-CSRF-Token": user["csrf"]}
    monitor_id = create(client, user["csrf"], failure_threshold=1)["id"]
    path = "/api/monitors/" + monitor_id
    result(monitor_id, False)
    drain()
    assert client.post(path + "/pause", headers=headers).status_code == 200
    drain()
    assert len(state["closes"]) == 1
    assert client.post(path + "/resume", headers=headers).status_code == 200
    result(monitor_id, False)
    drain()
    assert len(state["pages"]) == 2
    assert client.delete(path, headers=headers).status_code == 204
    with Session.begin() as db:
        job = db.get(M91Retirement, monitor_id)
        job.next_attempt = now()
    m91_lifecycle.retire_due_page(provider)
    assert len(state["closes"]) == 2
    with Session() as db:
        assert db.get(M91Retirement, monitor_id) is None


def test_channel_mismatch_and_zero_recipients(client, remote):
    state, provider = remote
    event = {
        "type": "incident.created",
        "monitor_id": "monitor",
        "incident_id": "incident",
        "severity": "critical",
    }
    state["channel"] = "Wrong team"
    with pytest.raises(M91Error, match="provider_channel_mismatch"):
        provider.send(event, "event", None)
    assert not state["pages"]
    state["channel"] = "Test team"
    state["delivered"] = 0
    with pytest.raises(M91Error, match="provider_no_recipients"):
        provider.send(event, "event", None)


def test_send_link_cannot_include_alert_query(monkeypatch):
    monkeypatch.setattr(settings, "m91_send_link", SecretStr(FAKE_LINK + "?title=unsafe"))
    monkeypatch.setattr(settings, "m91_channel", "Test team")
    with pytest.raises(M91Error, match="provider_unavailable"):
        M91NotificationProvider()


def test_demo_and_rate_limited_deliveries(client, remote):
    state, _ = remote
    user = register(client)
    headers = {"X-CSRF-Token": user["csrf"]}
    assert client.put("/api/settings", json={"demo": True}, headers=headers).status_code == 200
    monitors = client.get("/api/monitors").json()["items"]
    website = next(item for item in monitors if item["kind"] == "http")
    assert client.post(f"/api/demo/{website['id']}/http_500", headers=headers).status_code == 200
    drain()
    assert not state["pages"]
    with Session() as db:
        assert "m91" not in set(db.scalars(select(Notification.provider)))

    transport = httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "85"}))
    provider = M91NotificationProvider(transport)
    with pytest.raises(M91Error, match="provider_rate_limited") as error:
        provider.test()
    assert error.value.retry_after == 85

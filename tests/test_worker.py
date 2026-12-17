import asyncio
import socket
import ssl

import httpx
from conftest import register
from sqlalchemy import select, update
from test_api import create

from uptimeguard import checkers, notifications, worker
from uptimeguard.analytics import metrics
from uptimeguard.checkers import Result, network_check
from uptimeguard.db import Session, now
from uptimeguard.incidents import record_check
from uptimeguard.models import Incident, Monitor, Notification
from uptimeguard.providers import LocalNotificationProvider
from uptimeguard.schemas import MonitorInput


def test_lifecycle_and_empty_analytics(client):
    user = register(client)
    monitor_id = create(client, user["csrf"], recovery_threshold=2)["id"]
    start = now() - 9
    with Session.begin() as db:
        assert metrics(db, [monitor_id], "24h")["uptime"] is None
        monitor = db.get(Monitor, monitor_id)
        for index in range(3):
            record_check(db, monitor, Result(False, 500, 40, "unexpected_http_status"), start + index)
        active = db.scalars(select(Incident)).all()
        assert len(active) == 1 and monitor.status == "down"
        record_check(db, monitor, Result(True, 200, 20), start + 3)
        assert active[0].state == "open"
        record_check(db, monitor, Result(True, 200, 20), start + 4)
        assert monitor.status == "healthy" and active[0].state == "resolved"
        assert active[0].recovery_started_at - active[0].started_at == 3
        data = metrics(db, [monitor_id], "24h")
        assert data["uptime"] == 40 and data["latency_ms"] == 32
        assert any(point["uptime"] is None for point in data["series"])


def test_checker_status_timeout_and_pinned_destination(monkeypatch):
    async def resolve(host, port):
        assert host == "example.com" and port == 443
        return "93.184.215.14"

    monkeypatch.setattr(checkers, "resolve", resolve)
    config = MonitorInput(name="Site", url="https://example.com", expected_codes=[200]).model_dump()
    secret = {"url": "https://example.com/ready", "expected_text": "ok"}

    def respond(request, code=200):
        assert request.url.host == "93.184.215.14"
        assert request.url.path == "/ready"
        assert request.headers["Host"] == "example.com"
        assert request.extensions["sni_hostname"] == "example.com"
        return httpx.Response(code, stream=httpx.ByteStream(b"ok"))

    def run(handler, kind="http"):
        return asyncio.run(network_check(kind, config, secret, transport=httpx.MockTransport(handler)))

    assert run(respond, "body").ok
    assert run(lambda request: respond(request, 500)).status_code == 500
    assert (
        run(lambda request: httpx.Response(302, headers={"Location": "https://example.org/"})).error
        == "unexpected_http_status"
    )

    def timeout(_):
        raise httpx.ReadTimeout("private URL should not leak")

    assert run(timeout).error == "request_timeout"


def test_ssrf_checks_all_dns_answers(monkeypatch):
    async def records(*args, **kwargs):
        return [
            (socket.AF_INET, 1, 6, "", ("93.184.215.14", 443)),
            (socket.AF_INET, 1, 6, "", ("127.0.0.1", 443)),
        ]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", records)
    # The resolver also handles mixed answers on the Windows proactor event loop.
    monkeypatch.setattr(type(asyncio.new_event_loop()), "getaddrinfo", records)
    config = MonitorInput(name="Site", url="https://example.com").model_dump()
    result = asyncio.run(network_check("http", config, {"url": "https://example.com"}))
    assert result.error == "blocked_destination"
    assert not checkers.safe_address("::ffff:127.0.0.1", [])
    assert not checkers.safe_address("169.254.169.254", [])
    assert not checkers.safe_address("224.0.0.2", [])


def test_ssl_expiry(monkeypatch):
    async def address(*_):
        return "93.184.215.14"

    async def expired(*_):
        exc = ssl.SSLCertVerificationError("certificate expired")
        exc.verify_code = 10
        raise exc

    monkeypatch.setattr(checkers, "resolve", address)
    monkeypatch.setattr(checkers, "tls_check", expired)
    cfg = MonitorInput(name="TLS", kind="ssl", url="https://example.com").model_dump()
    assert asyncio.run(network_check("ssl", cfg, {"url": "https://example.com"})).error == "ssl_expired"


def test_heartbeat_expiration_and_distinct_recovery(client, monkeypatch):
    user = register(client)
    entry = create(client, user["csrf"], kind="heartbeat", failure_threshold=1, recovery_threshold=2, grace=0)
    monitor_id = entry["id"]
    url = entry["heartbeat_url"].split("/api", 1)[1]
    with Session.begin() as db:
        db.execute(update(Monitor).where(Monitor.id == monitor_id).values(created_at=now() - 300))
    asyncio.run(worker.run_check(worker.claim()))
    with Session() as db:
        assert db.get(Monitor, monitor_id).status == "down"
    assert client.post("/api" + url).status_code == 204
    assert client.post("/api" + url).status_code == 204
    with Session() as db:
        assert db.get(Monitor, monitor_id).status == "down"
    monkeypatch.setattr("uptimeguard.monitors.now", lambda: now() + 3)
    assert client.post("/api" + url).status_code == 204
    with Session() as db:
        assert db.get(Monitor, monitor_id).status == "healthy"
        assert db.scalar(select(Incident)).state == "resolved"


def test_persistent_claim_and_outbox_retry_identity(client, monkeypatch):
    user = register(client)
    monitor_id = create(client, user["csrf"], failure_threshold=1)["id"]
    claimed = worker.claim()
    assert claimed.id == monitor_id and worker.claim() is None
    with Session.begin() as db:
        monitor = db.get(Monitor, monitor_id)
        monitor.lease_until = now() - 1
        record_check(db, monitor, Result(False, 500, error="unexpected_http_status"), now())
    assert worker.claim().id == monitor_id

    class Flaky(LocalNotificationProvider):
        def __init__(self):
            self.keys = []

        def send(self, event, idempotency_key, alert_id):
            self.keys.append(idempotency_key)
            if len(self.keys) == 1:
                raise OSError("provider secret")
            return super().send(event, idempotency_key, alert_id)

    provider = Flaky()
    monkeypatch.setattr(notifications, "provider_named", lambda _: provider)
    assert notifications.dispatch_one()
    assert not notifications.dispatch_one()
    with Session.begin() as db:
        item = db.get(Notification, provider.keys[0])
        assert item.status == "pending" and item.error == "provider_delivery_failed"
        item.next_attempt = now()
    assert notifications.dispatch_one()
    assert provider.keys[0] == provider.keys[1]
    assert notifications.dispatch_one()
    assert not notifications.dispatch_one()
    with Session() as db:
        assert all(item.status == "delivered" for item in db.scalars(select(Notification)))

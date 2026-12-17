from conftest import register
from fastapi.testclient import TestClient

from uptimeguard.config import settings
from uptimeguard.main import app


def create(client, csrf, **options):
    payload = {"name": "Main site", "url": "https://example.com", **options}
    response = client.post("/api/monitors", json=payload, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 201, response.text
    return response.json()


def test_authentication_csrf_and_login(client):
    assert client.get("/api/monitors").status_code == 401
    user = register(client)
    assert (
        "httponly"
        in client.post("/api/auth/login", json={"email": user["email"], "password": "testing-password"})
        .headers["set-cookie"]
        .lower()
    )
    assert client.get("/api/auth/me").json()["email"] == user["email"]
    assert client.post("/api/auth/logout").status_code == 403
    csrf = client.get("/api/auth/me").json()["csrf"]
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_monitor_validation_isolation_and_public_redaction(client):
    user = register(client)
    csrf = user["csrf"]
    headers = {"X-CSRF-Token": csrf}
    invalid = client.post("/api/monitors", json={"name": "Bad", "url": "file:///tmp/data"}, headers=headers)
    assert invalid.status_code == 422
    monitor = create(
        client,
        csrf,
        public=True,
        url="https://example.com/?api_key=secret-123",
        headers={"Authorization": "Bearer private-token"},
    )
    assert monitor["target_host"] == "example.com"
    path = f"/api/monitors/{monitor['id']}"
    assert "secret-123" not in client.get(path).text
    assert "private-token" not in client.get(path).text
    assert client.put(path, json={"name": "Renamed"}, headers=headers).json()["name"] == "Renamed"
    public = client.get(f"/api/status/{user['slug']}")
    assert public.json()["services"][0]["name"] == "Renamed"
    assert "example.com" not in public.text
    with TestClient(app) as outsider:
        other = register(outsider, "other@example.com")
        assert outsider.get(path).status_code == 404
        assert outsider.delete(path, headers={"X-CSRF-Token": other["csrf"]}).status_code == 404


def test_login_rate_limit(client):
    payload = {"email": "missing@example.com", "password": "testing-password"}
    statuses = [client.post("/api/auth/login", json=payload).status_code for _ in range(11)]
    assert statuses == [401] * 10 + [429]


def test_demo_isolation_and_incident_actions(client):
    user = register(client)
    headers = {"X-CSRF-Token": user["csrf"]}
    real = create(client, user["csrf"], name="Real")
    body = {"demo": True, "default_interval": settings.default_interval}
    assert client.put("/api/settings", json=body, headers=headers).status_code == 200
    monitors = client.get("/api/monitors").json()["items"]
    assert len(monitors) == 6 and all(monitor["demo"] for monitor in monitors)
    assert client.post(f"/api/monitors/{real['id']}/check", headers=headers).status_code == 409
    website = next(item for item in monitors if item["kind"] == "http")
    monitor_id = website["id"]
    assert client.post(f"/api/demo/{monitor_id}/http_500", headers=headers).json()["status"] == "down"
    incident = next(
        item for item in client.get("/api/incidents").json()["items"] if item["monitor_id"] == monitor_id
    )
    path = f"/api/incidents/{incident['id']}"
    assert (
        client.post(path + "/actions", json={"action": "acknowledge"}, headers=headers).json()["state"]
        == "acknowledged"
    )
    assert client.get(f"/api/monitors/{monitor_id}").json()["status"] == "down"
    assert client.post(f"/api/demo/{monitor_id}/recover", headers=headers).json()["status"] == "healthy"
    assert client.get(path).json()["state"] == "resolved"
    notices = client.get("/api/notifications")
    assert notices.status_code == 200
    assert any(event["type"] == "monitor.recovered" for event in notices.json()["items"])
    assert client.put("/api/settings", json={**body, "demo": False}, headers=headers).status_code == 200
    assert [item["id"] for item in client.get("/api/monitors").json()["items"]] == [real["id"]]

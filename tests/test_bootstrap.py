from pydantic import SecretStr
from sqlalchemy import select

from uptimeguard.auth import passwords
from uptimeguard.bootstrap import provision
from uptimeguard.config import settings
from uptimeguard.db import Session
from uptimeguard.models import Monitor, User


def test_existing_account_can_sign_in_with_registration_closed(client, monkeypatch):
    email = "initial@example.com"
    password = "unit-test-only-password"
    monkeypatch.setattr(settings, "registration_enabled", False)
    monkeypatch.setattr(settings, "bootstrap_email", email)
    monkeypatch.setattr(settings, "bootstrap_password_hash", SecretStr(passwords.hash(password)))
    monkeypatch.setattr(settings, "bootstrap_monitor_url", "https://example.com/health")

    provision()
    provision()

    assert client.get("/api/auth/options").json() == {"registration_enabled": False}
    assert client.post("/api/auth/register", json={"email": email, "password": password}).status_code == 403
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    assert client.get("/api/dashboard").json()["counts"]["total"] == 1
    with Session() as db:
        user = db.scalars(select(User)).one()
        monitor = db.scalars(select(Monitor)).one()
        assert monitor.user_id == user.id and not monitor.config["notify"]

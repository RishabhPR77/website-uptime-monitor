import secrets

import pytest
from fastapi.testclient import TestClient

from uptimeguard.config import settings
from uptimeguard.db import Base, Session, engine, make_engine
from uptimeguard.main import app


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "app_secret", secrets.token_urlsafe(48))
    test_engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(test_engine)
    Session.configure(bind=test_engine)
    yield test_engine
    Session.configure(bind=engine)
    test_engine.dispose()


@pytest.fixture
def client(database):
    with TestClient(app) as test:
        yield test


def register(client, email="owner@example.com"):
    response = client.post("/api/auth/register", json={"email": email, "password": "testing-password"})
    assert response.status_code == 201, response.text
    return response.json()

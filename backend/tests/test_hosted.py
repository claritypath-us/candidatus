"""Running behind claritypath.us, with a reader that is started when there is work."""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import make_url

from candidatus import hosted, worker
from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.models import Document

PUBLIC = "https://claritypath.us"
API = "/candidatus/api/v1"


@pytest.fixture
def settings(app, monkeypatch):
    """The test database with the public address of the hosted app."""
    settings = get_settings()
    server = settings.server.model_copy(update={"public_url": PUBLIC})
    settings = settings.model_copy(update={"server": server})
    for module in ("candidatus.hosted", "candidatus.routers.auth"):
        monkeypatch.setattr(f"{module}.get_settings", lambda: settings)
    return settings


@pytest.fixture
def started():
    return threading.Event()


@pytest.fixture
def client(settings, started, monkeypatch):
    """A browser whose requests arrive under the host's own name."""
    monkeypatch.setattr(hosted, "_PAUSE", 0.05)
    with TestClient(hosted.create_app(started.set), base_url="https://x.modal.run") as client:
        yield client


def test_requests_count_as_sent_to_the_public_address(client, monkeypatch):
    body = {"token": "x" * 43}
    there = client.post(f"{API}/auth/link", json=body, headers={"Origin": PUBLIC})
    assert there.status_code != 403
    for origin in ("https://x.modal.run", "https://evil.example"):
        reply = client.post(f"{API}/auth/link", json=body, headers={"Origin": origin})
        assert (reply.status_code, reply.json()["detail"]) == (
            403,
            "This request came from another website.",
        )
    # Google sign-in goes on instead of sending the browser to the same address again and again.
    monkeypatch.setattr("candidatus.services.google.start_url", lambda _: "https://google.example/")
    reply = client.get(f"{API}/auth/google", follow_redirects=False)
    assert reply.headers["location"] == "https://google.example/"


def test_the_reader_starts_only_when_something_waits(client, started, admin, upload):
    assert not started.wait(0.3)
    upload()
    client.get(f"{API}/auth/options")
    assert not started.wait(0.3)  # Looking at pages changes nothing.
    client.post(f"{API}/auth/sign-out", headers={"Origin": PUBLIC})
    assert started.wait(3)


def test_draining_reads_everything_and_stops(admin, upload, model, db, monkeypatch):
    monkeypatch.setattr(worker, "_PAUSE", 0.05)
    upload()
    assert worker.waiting()
    began = time.monotonic()
    worker.drain(20)
    assert time.monotonic() - began < 15
    assert not worker.waiting()
    assert [row.status for row in db.query(Document)] == ["review"]
    worker.drain(20)  # With nothing to do it stops at once.


def test_database_addresses_as_hosts_write_them(settings, monkeypatch):
    address = "postgresql://me:pw@ep-x.neon.tech/db?sslmode=require"
    database = settings.database.model_copy(update={"url": address, "password_file": None})
    monkeypatch.setattr(
        "candidatus.db.get_settings", lambda: settings.model_copy(update={"database": database})
    )
    engine = get_engine.__wrapped__()
    assert engine.url == make_url(address.replace("postgresql:", "postgresql+psycopg:"))


def test_the_hosted_settings_are_valid(monkeypatch):
    monkeypatch.setenv("CANDIDATUS_ENV", "modal")
    monkeypatch.setenv("CANDIDATUS_DATABASE_URL", "postgresql://x/y")
    settings = get_settings.__wrapped__()
    assert settings.auth.cookie_secure
    assert not settings.server.api_docs
    assert not settings.resumes.worker
    assert settings.server.public_url == PUBLIC

"""Tests run against a real PostgreSQL database, ``candidatus_test``."""

import os
import re

# Each parallel worker gets its own schema, so tests cannot disturb each other.
SCHEMA = f"test_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
SERVER = os.environ.get(
    "CANDIDATUS_TEST_DATABASE_URL",
    "postgresql+psycopg://candidatus@127.0.0.1:5432/candidatus_test",
)
os.environ["CANDIDATUS_ENV"] = "local"
os.environ["CANDIDATUS_DATABASE_URL"] = (
    f"{SERVER}?options=-csearch_path%3D{SCHEMA},public%20-csynchronous_commit%3Doff"
)

import pytest
import samples
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from candidatus import worker
from candidatus.cli import migrate
from candidatus.db import get_engine
from candidatus.enums import Role
from candidatus.main import create_app
from candidatus.models import Base
from candidatus.schemas import UserCreate
from candidatus.services import ai, auth

BASE = "http://testserver/candidatus/api/v1"
TEXT = samples.TEXT.encode()
PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def app():
    # Tests empty every table, so refuse to touch anything but a test database.
    assert re.search(r"_test$", get_engine().url.database or "")
    with get_engine().begin() as connection:
        connection.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        connection.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    migrate()
    with get_engine().begin() as connection:
        connection.execute(text("CREATE TABLE starting_terms AS SELECT id FROM terms"))
    # Real password hashing is slow on purpose; tests only need the same format.
    auth._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    return create_app()


@pytest.fixture(autouse=True)
def _clean(app):
    yield
    # Deleting is much quicker than TRUNCATE for a handful of rows.
    with get_engine().begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name != "terms":
                connection.execute(table.delete())
        connection.execute(
            text("DELETE FROM terms WHERE id NOT IN (SELECT id FROM starting_terms)")
        )


@pytest.fixture
def db():
    with Session(get_engine()) as session:
        yield session


@pytest.fixture
def join(app):
    """Create a person with a role, and return their signed-in browser."""

    def make(role="admin", email=None):
        email = email or f"{role}@example.com"
        with Session(get_engine()) as session, session.begin():
            user = auth.create_user(
                session, None, UserCreate(email=email, name=role.title(), role=Role(role))
            )
            token, _ = auth.create_link(session, None, user)
        client = TestClient(app, base_url=BASE)
        reply = client.post("/auth/password-link", json={"token": token, "new_password": PASSWORD})
        assert reply.status_code == 200, reply.text
        client.user_id = reply.json()["id"]
        return client

    return make


@pytest.fixture
def admin(join):
    return join("admin")


@pytest.fixture
def add(admin):
    """Add a candidate and return the profile."""

    def make(client=admin, **fields):
        reply = client.post(
            "/candidates", json={"first_name": "Ana", "last_name": "Ruiz", **fields}
        )
        assert reply.status_code == 201, reply.text
        return reply.json()

    return make


@pytest.fixture
def term(admin):
    """Look up a category id by list and name."""
    ids = {(t["kind"], t["name"]): t["id"] for t in admin.get("/terms").json()}
    return lambda kind, name: ids[kind, name]


@pytest.fixture
def find(admin):
    """Search, and return the names found."""

    def search(client=admin, **filters):
        reply = client.get("/candidates", params=filters)
        assert reply.status_code == 200, reply.text
        return [row["display_name"] for row in reply.json()["items"]]

    return search


@pytest.fixture
def model(monkeypatch):
    """Stand in for the AI model: queue answers, and see what was asked."""

    class Model:
        def __init__(self):
            self.answers, self.asked = [], []

        def ask(self, choice, system, content, schema):
            self.asked.append(
                {"choice": choice, "system": system, "content": content, "schema": schema}
            )
            reply = self.answers.pop(0) if self.answers else samples.answer_json()
            if isinstance(reply, Exception):
                raise reply
            return ai.Answer(reply, 900, 600, 1000)

    stand_in = Model()
    monkeypatch.setattr(ai, "ask", stand_in.ask)
    return stand_in


@pytest.fixture
def upload(admin):
    def make(content=TEXT, name="Jane Roe.txt", client=admin, **form):
        reply = client.post("/documents", files={"file": (name, content)}, data=form)
        assert reply.status_code == 201, reply.text
        return reply.json()

    return make


@pytest.fixture
def scan(admin, upload, model):
    """Upload a resume, read it, and return it ready for review."""

    def make(*args, **kwargs):
        document = upload(*args, **kwargs)["document"]
        assert worker.run_one()
        return admin.get(f"/documents/{document['id']}").json()

    return make

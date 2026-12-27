"""Signing in, sessions, roles and people."""

import base64
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update

from candidatus.config import get_settings
from candidatus.errors import AppError
from candidatus.models import LoginSession, User
from candidatus.routers import auth as auth_router
from candidatus.services import auth, google

from .conftest import BASE


def test_every_endpoint_needs_a_session(app):
    client = TestClient(app, base_url="http://testserver")
    public = {"/options", "/google", "/google/callback", "/link", "/sign-out"}
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if "/api/v1" not in path or path.rpartition("/auth")[2] in public:
            continue
        url = path.replace("{", "").replace("}", "")
        for word in (
            "candidate_id",
            "position_id",
            "education_id",
            "note_id",
            "user_id",
            "term_id",
            "tag_id",
            "interaction_id",
        ):
            url = url.replace(word, "00000000-0000-0000-0000-000000000000")
        for method in methods:
            reply = client.request(method.upper(), url)
            assert reply.status_code == 401, (method, path)
            checked += 1
    assert checked > 30


class Google:
    """Stands in for Google's sign-in servers."""

    def __init__(self, monkeypatch):
        self.claims = {
            "iss": "https://accounts.google.com",
            "aud": "client",
            "sub": "g-1",
            "email": "Admin@gmail.com",
            "email_verified": True,
        }
        self.sent = None
        settings = get_settings()
        google_settings = settings.auth.google.model_copy(
            update={"client_id": "client", "client_secret": SecretStr("hush")}
        )
        settings = settings.model_copy(
            update={
                "server": settings.server.model_copy(update={"public_url": "http://testserver"}),
                "auth": settings.auth.model_copy(update={"google": google_settings}),
            }
        )
        for module in (google, auth_router):
            monkeypatch.setattr(module, "get_settings", lambda: settings)
        monkeypatch.setattr(google.httpx, "post", self.post)
        google._missing.clear()

    def post(self, url, data, timeout):  # noqa: ARG002
        self.sent = data
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(data["code_verifier"].encode()).digest()
        )
        assert challenge.rstrip(b"=").decode() == self.query["code_challenge"]
        body = {"exp": time.time() + 3600, "nonce": self.query["nonce"], **self.claims}
        token = base64.urlsafe_b64encode(json.dumps(body).encode()).rstrip(b"=").decode()
        request = httpx.Request("POST", url)
        return httpx.Response(200, json={"id_token": f"x.{token}.x"}, request=request)

    def start(self, client):
        reply = client.get("/auth/google", follow_redirects=False)
        assert reply.headers["location"].startswith("https://accounts.google.com/")
        self.query = dict(parse_qsl(urlsplit(reply.headers["location"]).query))
        return reply

    def sign_in(self, client, **changes):
        self.start(client)
        params = {"state": self.query["state"], "code": "abc", **changes}
        reply = client.get("/auth/google/callback", params=params, follow_redirects=False)
        assert reply.status_code == 303
        return reply.headers["location"].rpartition("/")[2]


@pytest.fixture
def google_server(app, monkeypatch):
    return Google(monkeypatch)


@pytest.fixture
def browser(app):
    return TestClient(app, base_url=BASE)


def test_signing_in_with_google(browser, join, google_server, db):
    invited = join("admin", email="admin@gmail.com")
    start = google_server.start(browser)
    cookie = start.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert google_server.query["redirect_uri"] == f"{BASE}/auth/google/callback"

    assert google_server.sign_in(browser) == ""
    assert browser.get("/auth/me").json()["id"] == invited.user_id
    assert "candidatus_google" not in browser.cookies
    assert google_server.sent["client_secret"] == "hush"
    assert db.scalar(select(LoginSession.token_hash)) != browser.cookies["candidatus_session"]
    # From now on Google's id counts, so a new address on the account changes nothing.
    google_server.claims["email"] = "renamed@gmail.com"
    assert google_server.sign_in(browser) == ""
    browser.post("/auth/sign-out")
    assert browser.get("/auth/me").status_code == 401


def test_a_recycled_address_does_not_open_someone_elses_account(browser, join, google_server):
    join("admin", email="admin@gmail.com")
    assert google_server.sign_in(browser) == ""
    google_server.claims["sub"] = "g-2"
    browser.cookies.clear()
    assert google_server.sign_in(browser) == "not_invited"
    assert browser.get("/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("claims", "problem"),
    [
        ({"email": "stranger@gmail.com"}, "not_invited"),
        ({"email": "admin@gmail.com", "email_verified": False}, "address"),
        ({"email": "admin@other.test"}, "address"),
        ({"aud": "another app"}, "failed"),
        ({"iss": "https://evil.test"}, "failed"),
        ({"nonce": "replayed"}, "failed"),
        ({"exp": 1}, "failed"),
        ({"sub": ""}, "failed"),
    ],
)
def test_google_accounts_that_are_refused(browser, join, google_server, claims, problem):
    join("admin", email="admin@gmail.com")
    join("recruiter", email="admin@other.test")
    google_server.claims |= claims
    assert google_server.sign_in(browser) == problem
    assert browser.get("/auth/me").status_code == 401


def test_workspace_addresses_are_accepted(browser, join, google_server):
    join("recruiter", email="r@firm.test")
    google_server.claims |= {"email": "r@firm.test", "hd": "firm.test"}
    assert google_server.sign_in(browser) == ""


def test_a_sign_in_must_end_in_the_browser_that_began_it(app, browser, join, google_server):
    join("admin", email="admin@gmail.com")
    assert google_server.sign_in(browser, state="forged") == "failed"
    assert google_server.sign_in(browser, code="") == "cancelled"
    google_server.start(browser)
    victim = TestClient(app, base_url=BASE)
    params = {"state": google_server.query["state"], "code": "abc"}
    reply = victim.get("/auth/google/callback", params=params, follow_redirects=False)
    assert reply.headers["location"].endswith("/failed")
    assert victim.get("/auth/me").status_code == 401


def test_the_public_address_is_used_for_google(app, google_server):
    elsewhere = TestClient(app, base_url=BASE.replace("testserver", "localhost"))
    reply = elsewhere.get("/auth/google", follow_redirects=False)
    assert reply.headers["location"] == f"{BASE}/auth/google"


def test_without_a_google_key_the_page_says_so(browser, monkeypatch):
    def missing(_):
        raise AppError("no vault")

    monkeypatch.setattr(google.vault, "read", missing)
    google._missing.clear()
    assert browser.get("/auth/options").json() == {"google": False}
    reply = browser.get(
        BASE.replace("testserver", "127.0.0.1:8021") + "/auth/google", follow_redirects=False
    )
    assert reply.headers["location"].endswith("#/sign-in/not_set_up")


def test_sign_in_links_work_once(app, admin, browser, db):
    user = db.get(User, UUID(admin.user_id))
    token, _ = auth.create_link(db, user)
    db.commit()
    use = lambda client: client.post("/auth/link", json={"token": token}).status_code
    assert use(browser) == 200
    assert browser.get("/auth/me").json()["name"] == "Admin"
    assert use(TestClient(app, base_url=BASE)) == 401


@pytest.mark.parametrize(("column", "age"), [("last_seen_at", 13), ("created_at", 24 * 8)])
def test_sessions_expire(admin, db, column, age):
    db.execute(update(LoginSession).values({column: datetime.now(UTC) - timedelta(hours=age)}))
    db.commit()
    assert admin.get("/auth/me").status_code == 401


def test_switching_off_an_account_ends_its_sessions(admin, join):
    recruiter = join("recruiter")
    admin.patch(f"/users/{recruiter.user_id}", json={"is_active": False})
    assert recruiter.get("/auth/me").status_code == 401


def test_switched_off_accounts_cannot_use_google(browser, admin, join, google_server):
    recruiter = join("recruiter", email="admin@gmail.com")
    admin.patch(f"/users/{recruiter.user_id}", json={"is_active": False})
    assert google_server.sign_in(browser) == "off"


def test_admin_cannot_lock_themselves_out(admin):
    for change in ({"role": "recruiter"}, {"is_active": False}):
        assert admin.patch(f"/users/{admin.user_id}", json=change).status_code == 409


def test_other_websites_cannot_send_changes(admin):
    reply = admin.post(
        "/candidates", json={"last_name": "X"}, headers={"origin": "https://evil.test"}
    )
    assert reply.status_code == 403
    same = admin.post(
        "/candidates", json={"last_name": "X"}, headers={"origin": "http://testserver"}
    )
    assert same.status_code == 201


def test_roles(admin, join, share_all, add):
    person = add()
    path = f"/candidates/{person['id']}"
    recruiter, researcher, reader = join("recruiter"), join("researcher"), join("read_only")
    export = {"format": "csv", "fields": ["name"]}
    term = {"kind": "industry", "name": "Aerospace"}
    for client, edit, archive, erase, exports, lists, people in [
        (reader, 403, 403, 403, 403, 403, 403),
        (researcher, 200, 403, 403, 403, 403, 403),
        (recruiter, 200, 200, 403, 200, 201, 403),
        (admin, 200, 200, 204, 200, 409, 200),
    ]:
        assert client.get(path).status_code == 200
        assert client.patch(path, json={"suffix": "Jr"}).status_code == edit
        assert client.post(f"{path}/archive").status_code == archive
        assert client.post("/reports/search-results", json=export).status_code == exports
        assert client.post("/terms", json=term).status_code == lists
        assert client.get("/users").status_code == people
        assert client.delete(path).status_code == erase


def test_restricted_notes_stay_hidden(admin, join, share_all, add, find):
    path = f"/candidates/{add()['id']}"
    admin.post(
        f"{path}/notes", json={"content": "Wants to leave quietly", "note_type": "confidential"}
    )
    admin.post(f"{path}/notes", json={"content": "Loves sailing"})
    recruiter, researcher = join("recruiter"), join("researcher")

    assert len(recruiter.get(f"{path}/notes").json()) == 2
    assert [n["content"] for n in researcher.get(f"{path}/notes").json()] == ["Loves sailing"]
    # Neither the history, the search nor the note's own address gives it away.
    history = researcher.get(f"{path}/history").json()
    assert len(history["notes"]) == 1
    assert sum(change["entity"] == "note" for change in history["changes"]) == 1
    assert find(q="quietly") == ["Ana Ruiz"]
    assert find(researcher, q="quietly") == []
    assert find(researcher, q="sailing") == ["Ana Ruiz"]
    secret = admin.get(f"{path}/notes").json()[1]
    assert secret["visibility"] == "restricted"
    assert researcher.put(f"/notes/{secret['id']}", json={"content": "x"}).status_code == 404
    hidden = {"content": "x", "visibility": "restricted"}
    assert researcher.post(f"{path}/notes", json=hidden).status_code == 403

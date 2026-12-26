"""Signing in, sessions, roles and people."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from candidatus.models import LoginSession, User

from .conftest import BASE, PASSWORD


def sign_in(app, email="admin@example.com", password=PASSWORD):
    client = TestClient(app, base_url=BASE)
    return client, client.post("/auth/sign-in", json={"email": email, "password": password})


def test_every_endpoint_needs_a_session(app):
    client = TestClient(app, base_url="http://testserver")
    public = {"/sign-in", "/sign-out", "/password-link"}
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


def test_sign_in_and_out(app, admin):
    client, reply = sign_in(app, email=" ADMIN@example.com ")
    assert reply.status_code == 200
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert client.get("/auth/me").json()["role"] == "admin"
    client.post("/auth/sign-out")
    assert client.get("/auth/me").status_code == 401


def test_stored_secrets_are_hashed(admin, db):
    assert db.scalar(select(User.password_hash)).startswith("$argon2id$")
    assert db.scalar(select(LoginSession.token_hash)) != admin.cookies["candidatus_session"]


def test_wrong_passwords_are_limited(app, admin):
    for _ in range(8):
        assert sign_in(app, password="wrong")[1].status_code == 401
    assert sign_in(app)[1].status_code == 429


def test_unknown_email_gets_the_same_answer(app, admin):
    unknown = sign_in(app, email="nobody@example.com")[1]
    wrong = sign_in(app, password="wrong")[1]
    assert unknown.json() == wrong.json()


@pytest.mark.parametrize(("column", "age"), [("last_seen_at", 13), ("created_at", 24 * 8)])
def test_sessions_expire(admin, db, column, age):
    db.execute(update(LoginSession).values({column: datetime.now(UTC) - timedelta(hours=age)}))
    db.commit()
    assert admin.get("/auth/me").status_code == 401


def test_password_link_works_once(app, admin):
    user = admin.post(
        "/users", json={"email": "new@example.com", "name": "New", "role": "recruiter"}
    ).json()
    assert user["has_password"] is False
    token = admin.post(f"/users/{user['id']}/password-link").json()["token"]
    client = TestClient(app, base_url=BASE)
    use = lambda password: client.post(
        "/auth/password-link", json={"token": token, "new_password": password}
    )
    assert use("short").status_code == 400
    assert use(PASSWORD).status_code == 200
    assert use(PASSWORD).status_code == 400
    assert client.get("/auth/me").json()["name"] == "New"


def test_changing_password_ends_other_sessions(app, admin):
    other, _ = sign_in(app)
    body = {"current_password": "wrong", "new_password": "another long password"}
    assert admin.post("/auth/password", json=body).status_code == 400
    assert admin.post("/auth/password", json={**body, "current_password": PASSWORD}).is_success
    assert admin.get("/auth/me").status_code == 200
    assert other.get("/auth/me").status_code == 401


def test_switching_off_an_account_ends_its_sessions(app, admin, join):
    recruiter = join("recruiter")
    admin.patch(f"/users/{recruiter.user_id}", json={"is_active": False})
    assert recruiter.get("/auth/me").status_code == 401
    assert sign_in(app, email="recruiter@example.com")[1].status_code == 401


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


def test_roles(admin, join, add):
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


def test_restricted_notes_stay_hidden(admin, join, add, find):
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

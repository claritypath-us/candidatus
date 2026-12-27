"""Owners, sharing, and keeping private candidates private in every place they could show up."""

import pytest
import samples

from candidatus import worker

NOBODY = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def ann(join):
    return join("recruiter", email="ann@example.com")


@pytest.fixture
def ben(join):
    return join("recruiter", email="ben@example.com")


def share(client, person, sharing):
    reply = client.put(f"/candidates/{person['id']}/sharing", json={"sharing": sharing})
    assert reply.status_code == 200, reply.text
    return reply.json()


EMAIL = [{"kind": "email", "value": "secret@example.com"}]


def test_a_new_candidate_is_private_to_whoever_added_it(ann, ben, admin, add):
    person = add(ann)
    assert (person["sharing"], person["is_mine"], person["can_edit"]) == ("private", True, True)
    assert person["owner"]["id"] == ann.user_id
    path = f"/candidates/{person['id']}"
    job = {"employer": "A", "title": "B"}
    for other in (ben, admin):
        for method, url, body in [
            ("GET", path, None),
            ("PATCH", path, {"suffix": "Jr"}),
            ("DELETE", path, None),
            ("PUT", f"{path}/sharing", {"sharing": "edit"}),
            ("PUT", f"{path}/owner", {"owner_id": other.user_id}),
            ("POST", f"{path}/archive", None),
            ("POST", f"{path}/verify", None),
            ("POST", f"{path}/merge", {"candidate_id": NOBODY}),
            ("POST", f"{path}/positions", job),
            ("POST", f"{path}/education", {"degree": "MBA"}),
            ("GET", f"{path}/history", None),
            ("GET", f"{path}/notes", None),
            ("POST", f"{path}/notes", {"content": "x"}),
            ("POST", f"{path}/interactions", {"interaction_type": "call", "occurred_on": "2020-01-01"}),
            ("GET", f"{path}/documents", None),
        ]:  # fmt: skip
            assert other.request(method, url, json=body).status_code == 404, (method, url)
    assert ann.get(path).json()["suffix"] is None


def test_private_candidates_show_up_nowhere_for_others(ann, ben, admin, add, find):
    person = add(ann, tags=["Project Falcon"], contacts=EMAIL, current_title="CFO")
    ann.get(f"/candidates/{person['id']}")
    export = {"format": "csv", "fields": ["name", "email"]}
    for other in (ben, admin):
        assert find(other) == []
        assert find(other, q="cfo") == []
        assert find(other, q="ruiz") == []
        assert find(other, owner=ann.user_id) == []
        assert other.get("/tags").json() == []
        assert b"Ruiz" not in other.post("/reports/search-results", json=export).content
        board = other.get("/dashboard").json()
        assert (board["total"], board["activity"], board["recently_viewed"]) == (0, [], [])
    assert find(ann, scope="mine") == ["Ana Ruiz"]
    assert find(ann, scope="shared") == []


def test_matches_with_private_candidates_are_not_mentioned(ann, ben, add, upload, model):
    contacts = [{"kind": "email", "value": "jane.roe@example.com"}]
    hers = add(ann, first_name="Jane", last_name="Roe", contacts=contacts)
    document = upload(client=ben)["document"]
    assert worker.run_one()
    assert ben.get(f"/documents/{document['id']}").json()["matches"] == []
    his = add(ben, first_name="Jane", last_name="Roe", contacts=contacts)
    assert ben.get("/duplicates").json()["total"] == 0
    assert ann.get("/duplicates").json()["total"] == 0
    pair = {"first_id": hers["id"], "second_id": his["id"]}
    assert ben.post("/duplicates/different", json=pair).status_code == 404

    # Once she shares hers, it is offered, but only the owner of both could merge them.
    share(ann, hers, "view")
    match = {row["id"]: row for row in ben.get(f"/documents/{document['id']}").json()["matches"]}[
        hers["id"]
    ]
    assert (match["owner"], match["can_edit"]) == ("Recruiter", False)
    found = ben.get("/duplicates").json()["items"][0]
    assert found["can_merge"] is False
    merge = {"candidate_id": hers["id"]}
    assert ben.post(f"/candidates/{his['id']}/merge", json=merge).status_code == 403


def test_two_people_can_hold_the_same_file(ann, ben, upload, model):
    first, second = upload(client=ann), upload(client=ben)
    assert (first["duplicate"], second["duplicate"]) == (False, False)
    assert first["document"]["id"] != second["document"]["id"]
    assert upload(client=ben)["duplicate"] is True
    path = f"/documents/{first['document']['id']}"
    for method, url in [
        ("GET", path),
        ("GET", f"{path}/file"),
        ("DELETE", path),
        ("POST", f"{path}/retry"),
    ]:
        assert ben.request(method, url).status_code == 404
    assert len(ben.get("/documents").json()["items"]) == 1
    assert ben.get("/dashboard").json()["resumes_waiting"] == 1


def test_a_copy_of_a_resume_on_a_shared_candidate_is_recognised(ann, ben, scan, upload):
    document = scan(client=ann)
    body = samples.approval(document)
    person = ann.post(f"/documents/{document['id']}/approve", json=body).json()
    assert ben.get(f"/documents/{document['id']}/file").status_code == 404
    share(ann, person, "view")
    assert ben.get(f"/documents/{document['id']}/file").status_code == 200
    assert upload(client=ben)["duplicate"] is True
    assert ben.delete(f"/documents/{document['id']}").status_code == 403


def test_batches_are_private(ann, ben):
    batch = ann.post("/imports", json={"name": "Spring"}).json()
    assert ben.get("/imports").json() == []
    assert ben.get(f"/imports/{batch['id']}").status_code == 404
    assert ben.post(f"/imports/{batch['id']}/cancel").status_code == 404


def test_sharing_for_viewing_and_for_editing(ann, ben, join, add, find):
    person = add(ann, tags=["Falcon"])
    path = f"/candidates/{person['id']}"
    share(ann, person, "view")
    seen = ben.get(path).json()
    assert (seen["is_mine"], seen["can_edit"]) == (False, False)
    assert find(ben, scope="shared") == ["Ana Ruiz"]
    row = ben.get("/candidates").json()["items"][0]
    assert (row["owner"], row["sharing"], row["is_mine"]) == ("Recruiter", "view", False)
    refused = ben.patch(path, json={"suffix": "Jr"})
    assert refused.status_code == 403
    assert "viewing only" in refused.json()["detail"]
    assert ben.post(f"{path}/notes", json={"content": "x"}).status_code == 403
    assert ben.delete(f"/tags/{person['tags'][0]['id']}").status_code == 403

    share(ann, person, "edit")
    assert ben.patch(path, json={"suffix": "Jr"}).json()["suffix"] == "Jr"
    assert ben.post(f"{path}/notes", json={"content": "Spoke to her"}).status_code == 204
    # Sharing does not raise anyone's role, and ownership stays with the owner.
    assert join("read_only").patch(path, json={"suffix": "Sr"}).status_code == 403
    assert ben.put(f"{path}/sharing", json={"sharing": "private"}).status_code == 403
    assert ben.delete(path).status_code == 403

    share(ann, person, "private")
    note = ann.get(f"{path}/notes").json()[0]
    assert ben.put(f"/notes/{note['id']}", json={"content": "y"}).status_code == 404
    history = ann.get(f"{path}/history").json()["changes"]
    assert [row["changes"]["sharing"] for row in history if "sharing" in row["changes"]][:2] == [
        ["edit", "private"],
        ["view", "edit"],
    ]


def test_everyone_chooses_how_new_candidates_are_shared(ann, ben, add, find):
    assert ann.get("/auth/me").json()["default_sharing"] == "private"
    ann.patch("/auth/me", json={"default_sharing": "view"})
    assert add(ann)["sharing"] == "view"
    assert find(ben) == ["Ana Ruiz"]


def test_giving_a_candidate_away(ann, ben, join, add):
    person = add(ann)
    path = f"/candidates/{person['id']}"
    reader = join("read_only")
    for bad in (NOBODY, reader.user_id):
        assert ann.put(f"{path}/owner", json={"owner_id": bad}).status_code == 400
    assert ann.put(f"{path}/owner", json={"owner_id": ben.user_id}).status_code == 204
    assert ann.get(path).status_code == 404
    assert ben.get(path).json()["is_mine"] is True


def test_merged_records_change_owner_together(ann, ben, add):
    kept, other = add(ann), add(ann)
    ann.post(f"/candidates/{kept['id']}/merge", json={"candidate_id": other["id"]})
    ann.put(f"/candidates/{kept['id']}/owner", json={"owner_id": ben.user_id})
    merge = ben.get(f"/candidates/{kept['id']}").json()["merges"][0]
    assert ann.post(f"/merges/{merge['id']}/undo").status_code == 404
    assert ben.post(f"/merges/{merge['id']}/undo").json()["is_mine"] is True


def test_handing_over_when_someone_leaves(ann, ben, admin, add, upload, find):  # noqa: PLR0917
    add(ann)
    share(ann, add(ann, last_name="Lee"), "view")
    upload(client=ann)
    ann.post("/imports", json={"name": "Spring"})
    row = next(u for u in admin.get("/users").json() if u["id"] == ann.user_id)
    assert (row["candidates"], row["private_candidates"]) == (2, 1)
    path, body = f"/users/{ann.user_id}/hand-over", {"owner_id": ben.user_id}
    assert ben.post(path, json=body).status_code == 403
    assert admin.post(path, json=body).status_code == 409  # She still works here.
    admin.patch(f"/users/{ann.user_id}", json={"is_active": False})
    assert admin.post(path, json=body).json() == {"candidates": 2}
    assert sorted(find(ben, scope="mine")) == ["Ana Lee", "Ana Ruiz"]
    assert len(ben.get("/documents").json()["items"]) == 1
    assert len(ben.get("/imports").json()) == 1
    assert find(admin) == ["Ana Lee"]


def test_owners_can_erase_their_own(ann, join, add):
    assert ann.delete(f"/candidates/{add(ann)['id']}").status_code == 204

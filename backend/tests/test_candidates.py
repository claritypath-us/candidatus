"""Candidate records, history and lists."""

import pytest
from sqlalchemy import select

from candidatus.models import AuditEntry

JOB = {"employer": "Acme", "title": "CFO", "start_date": "2015-03", "is_current": True}


def changes(client, person, entity="candidate"):
    rows = client.get(f"/candidates/{person['id']}/history").json()["changes"]
    return [row for row in rows if row["entity"] == entity]


def test_create_with_everything(admin, add, term):
    person = add(
        first_name="Robert", preferred_name="Bob", last_name="Núñez", suffix="Jr",
        relocation="maybe", career_status="employed", source="Referral",
        contacts=[
            {"kind": "email", "value": "bob@example.com"},
            {"kind": "email", "value": "BOB@example.com"},
            {"kind": "phone", "value": "+1 (404) 555-0100"},
            {"kind": "linkedin", "value": "linkedin.com/in/bob"},
        ],
        tags=["Board ready", "board  READY"], skills=["Treasury", "treasury"],
        term_ids=[term("industry", "Healthcare")], note="Met at a conference",
    )  # fmt: skip
    assert person["display_name"] == "Bob Núñez Jr"
    assert person["relationship_status"] == "new"
    assert person["owner"]["id"] == admin.user_id
    assert [c["value"] for c in person["contacts"]] == [
        "bob@example.com", "+1 (404) 555-0100", "https://linkedin.com/in/bob",
    ]  # fmt: skip
    assert [t["name"] for t in person["tags"]] == ["Board ready"]
    assert [t["name"] for t in person["terms"]] == ["Healthcare", "Treasury"]
    assert (
        admin.get(f"/candidates/{person['id']}/notes").json()[0]["content"] == "Met at a conference"
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"first_name": " ", "last_name": None},
        {"contacts": [{"kind": "email", "value": "nope"}]},
        {"contacts": [{"kind": "website", "value": "javascript:alert(1)"}]},
        {"relationship_status": "archived"},
        {"term_ids": ["00000000-0000-0000-0000-000000000000"]},
        {"nickname": "unknown field"},
    ],
)
def test_bad_input_is_refused_with_a_reason(admin, bad):
    reply = admin.post("/candidates", json={"first_name": "Ana", **bad})
    assert reply.status_code in {400, 422}
    assert reply.json()["detail"]
    assert admin.get("/candidates").json()["total"] == 0


def test_edits_change_only_what_was_sent_and_are_logged(admin, add):
    person = add(current_title="CFO", tags=["a"], source="Referral")
    path = f"/candidates/{person['id']}"
    after = admin.patch(path, json={"current_title": "CEO", "tags": ["b"]}).json()
    assert (after["current_title"], after["source"]) == ("CEO", "Referral")
    entry = changes(admin, person)[0]
    assert entry["changes"] == {"current_title": ["CFO", "CEO"], "tags": [["a"], ["b"]]}
    assert (entry["user"], entry["source"], entry["action"]) == ("Admin", "manual", "updated")
    admin.patch(path, json={"current_title": "CEO"})
    assert len(changes(admin, person)) == 2  # Saving without a change logs nothing.
    assert admin.patch(path, json={"source": ""}).json()["source"] is None
    assert admin.patch(path, json={"first_name": None, "last_name": None}).status_code == 400
    assert admin.patch(path, json={"tags": None}).status_code == 422


def test_career_history(admin, add, term):
    person = add()
    path = f"/candidates/{person['id']}/positions"
    industry = term("industry", "Healthcare")
    after = admin.post(path, json={**JOB, "industry_id": industry}).json()
    assert (after["current_title"], after["current_employer"]) == ("CFO", "Acme")
    old = {"employer": "Old Co", "title": "Controller", "start_date": "2009", "end_date": "2015-03"}
    after = admin.post(path, json=old).json()
    assert [job["employer"] for job in after["positions"]] == ["Acme", "Old Co"]
    assert after["current_title"] == "CFO"

    entry = next(
        c for c in changes(admin, person, "position") if c["changes"]["employer"][1] == "Acme"
    )
    assert entry["changes"]["industry"] == [None, "Healthcare"]

    job = after["positions"][1]["id"]
    assert admin.put(f"{path}/{job}", json={**old, "title": "VP Finance"}).status_code == 200
    after = admin.delete(f"{path}/{job}").json()
    assert len(after["positions"]) == 1
    assert changes(admin, person, "position")[0]["changes"]["title"] == ["VP Finance", None]
    other = add()
    mine = after["positions"][0]["id"]
    assert admin.delete(f"/candidates/{other['id']}/positions/{mine}").status_code == 404


@pytest.mark.parametrize(
    "bad",
    [
        {"end_date": "2016"},
        {"is_current": False, "end_date": "2014"},
        {"start_date": "03/2015"},
        {"start_date": "2015-13"},
        {"function_id": "industry"},
    ],
)
def test_bad_jobs_are_refused(admin, add, term, bad):
    if "function_id" in bad:
        bad = {"function_id": term("industry", "Healthcare")}  # From the wrong list.
    reply = admin.post(f"/candidates/{add()['id']}/positions", json={**JOB, **bad})
    assert reply.status_code in {400, 422}


def test_education(admin, add):
    path = f"/candidates/{add()['id']}/education"
    assert admin.post(path, json={"graduation_year": 1999}).status_code == 422
    row = admin.post(path, json={"institution": "Emory", "degree": "MBA"}).json()["education"][0]
    after = admin.put(f"{path}/{row['id']}", json={"institution": "Emory", "graduation_year": 1999})
    assert after.json()["education"][0]["degree"] is None
    assert admin.delete(f"{path}/{row['id']}").json()["education"] == []


def test_archive_keeps_everything(admin, add, find):
    person = add(relationship_status="passive", tags=["a"])
    path = f"/candidates/{person['id']}"
    archived = admin.post(f"{path}/archive").json()
    assert archived["archived_at"]
    assert (archived["relationship_status"], len(archived["tags"])) == ("passive", 1)
    assert find() == ["Ana Ruiz"]
    assert find(hide_archived=True) == []
    assert admin.post(f"{path}/restore").json()["archived_at"] is None


def test_erase_removes_personal_data_but_not_the_fact(admin, add, db):
    person = add(current_title="Secret title")
    admin.post(f"/candidates/{person['id']}/notes", json={"content": "x"})
    assert admin.delete(f"/candidates/{person['id']}").status_code == 204
    assert admin.get(f"/candidates/{person['id']}").status_code == 404
    entries = db.scalars(select(AuditEntry).where(AuditEntry.candidate_id == person["id"])).all()
    assert "erased" in {entry.action for entry in entries}
    assert all(entry.changes == {} for entry in entries)


def test_notes_belong_to_their_author(admin, join, share_all, add):
    path = f"/candidates/{add()['id']}/notes"
    recruiter, researcher = join("recruiter"), join("researcher")
    researcher.post(path, json={"content": "First"})
    note = f"/notes/{admin.get(path).json()[0]['id']}"
    assert recruiter.put(note, json={"content": "x"}).status_code == 403
    assert researcher.put(note, json={"content": "Second"}).status_code == 204
    row = admin.get(path).json()[0]
    assert (row["content"], bool(row["updated_at"])) == ("Second", True)
    assert admin.delete(note).status_code == 204
    assert admin.get(path).json() == []


def test_audit_log_never_holds_note_text(admin, add, db):
    admin.post(f"/candidates/{add()['id']}/notes", json={"content": "sensitive words"})
    assert all("sensitive" not in str(e.changes) for e in db.scalars(select(AuditEntry)))


def test_interactions_set_last_contact(admin, add):
    path = f"/candidates/{add()['id']}"
    log = lambda kind, day: (
        admin.post(
            f"{path}/interactions", json={"interaction_type": kind, "occurred_on": day}
        ).status_code
    )
    assert log("call", "2020-05-01") == 204
    assert log("resume_received", "2021-05-01") == 204
    assert log("call", "2999-01-01") == 422
    assert admin.get(path).json()["last_contact_on"] == "2020-05-01"


def test_lists(admin, add, term, find):
    sciences = term("industry", "Life Sciences")
    assert admin.post("/terms", json={"kind": "industry", "name": "healthcare"}).status_code == 409
    child = {"kind": "industry", "name": "Genomics", "parent_id": sciences}
    created = admin.post("/terms", json=child).json()
    add(term_ids=[created["id"]])
    assert (
        admin.post(
            "/terms", json={**child, "name": "Deeper", "parent_id": created["id"]}
        ).status_code
        == 400
    )
    admin.patch(f"/terms/{created['id']}", json={"name": "Proteomics", "is_active": False})
    assert find(q="proteomics") == ["Ana Ruiz"]
    assert find(q="genomics") == []


def test_deleting_a_tag(admin, add, find):
    person = add(tags=["Alpha"])
    admin.delete(f"/tags/{person['tags'][0]['id']}")
    assert admin.get(f"/candidates/{person['id']}").json()["tags"] == []
    assert find(q="alpha") == []


def test_tags_count_only_what_this_person_can_open(admin, join, add):
    ann = join("recruiter", email="ann@example.com")
    mine = add(tags=["Python", "Go"])
    add(last_name="Lee", tags=["python"])
    add(ann, last_name="Ray", tags=["Python"])

    def counts(client):
        return {tag["name"]: tag["candidates"] for tag in client.get("/tags").json()}

    assert counts(admin) == {"Go": 1, "Python": 2}
    assert counts(ann) == {"Python": 1}
    admin.put(f"/candidates/{mine['id']}/sharing", json={"sharing": "view"})
    assert counts(ann) == {"Go": 1, "Python": 2}
    # What someone who left tagged stays out of the number, as it does out of ordinary lists.
    admin.patch(f"/users/{ann.user_id}", json={"is_active": False})
    assert counts(admin) == {"Go": 1, "Python": 2}


def test_a_candidate_takes_hundreds_of_tags(admin, add):
    person = add(tags=[f"Tag {number}" for number in range(400)])
    assert len(person["tags"]) == 400
    assert len(admin.get("/tags").json()) == 400


def test_tagging_many_at_once(admin, join, add, find):
    ann = join("recruiter", email="ann@example.com")
    ids = [add(tags=["Go"])["id"], add(last_name="Lee")["id"]]
    theirs = add(ann, last_name="Ray")

    def tag(tags, *, remove=False, client=admin, **chosen):
        return client.post("/candidates/tags", json={"tags": tags, "remove": remove, **chosen})

    assert tag(["Python", "go"], candidate_ids=ids).json() == {"candidates": 2}
    assert tag(["python"], candidate_ids=ids).json() == {"candidates": 0}
    assert sorted(find(q="python")) == ["Ana Lee", "Ana Ruiz"]
    changes = admin.get(f"/candidates/{ids[0]}/history").json()["changes"]
    assert changes[0]["changes"]["tags"] == [["Go"], ["Go", "Python"]]
    assert tag(["Go", "Unknown"], remove=True, filters={"scope": "mine"}).json() == {
        "candidates": 2
    }
    assert [tag["name"] for tag in admin.get("/tags").json()] == ["Python"]
    # Neither someone else's private candidate nor one shared for editing.
    assert tag(["X"], candidate_ids=[theirs["id"]]).status_code == 404
    ann.put(f"/candidates/{theirs['id']}/sharing", json={"sharing": "edit"})
    assert tag(["X"], candidate_ids=[theirs["id"]]).status_code == 403
    assert tag([], candidate_ids=ids).status_code == 422
    reader = join("read_only")
    assert tag(["X"], client=reader, candidate_ids=ids).status_code == 403


def test_dashboard(admin, join, add):
    first, second = add(), add(last_name="Lee", relationship_status="active")
    admin.post(f"/candidates/{second['id']}/archive")
    admin.get(f"/candidates/{first['id']}")
    result = admin.get("/dashboard").json()
    assert (result["total"], result["needs_review"], result["archived"]) == (2, 1, 1)
    assert [row["display_name"] for row in result["recently_viewed"]] == ["Ana Ruiz"]
    assert result["activity"][0]["action"] == "archived"
    assert join("read_only").get("/dashboard").json()["recently_viewed"] == []

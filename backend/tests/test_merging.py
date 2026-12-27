import samples
from samples import approval
from sqlalchemy import select

from candidatus import worker
from candidatus.models import AuditEntry, CandidateMerge, IdentityKey

JOB = {"title": "CFO", "employer": "MedCo", "start_date": "2015"}


def merge(client, kept, other, **more):
    return client.post(
        f"/candidates/{kept['id']}/merge", json={"candidate_id": other["id"], **more}
    )


def pair(admin, add, term):
    """Two records of one person, each with something the other lacks."""
    kept = add(
        last_name="Ruiz",
        current_title="CFO",
        contacts=[{"kind": "email", "value": "ana@example.com"}],
        tags=["Board ready"],
        skills=["Treasury"],
    )
    other = add(
        last_name="Ruiz",
        current_title="Chief Financial Officer",
        location_city="Atlanta",
        contacts=[
            {"kind": "email", "value": "ANA@example.com"},
            {"kind": "phone", "value": "404 555 0100"},
        ],
        tags=["board ready", "Speaker"],
        skills=["treasury", "Tax"],
        term_ids=[term("industry", "Life Sciences")],
    )
    admin.post(f"/candidates/{kept['id']}/positions", json=JOB)
    admin.post(
        f"/candidates/{other['id']}/positions", json={**JOB, "achievements": "Sold a division"}
    )
    admin.post(
        f"/candidates/{other['id']}/positions", json={"title": "Controller", "employer": "Acme"}
    )
    admin.post(f"/candidates/{other['id']}/education", json={"degree": "MBA"})
    admin.post(f"/candidates/{other['id']}/notes", json={"content": "Likes sailing"})
    admin.post(
        f"/candidates/{other['id']}/interactions",
        json={"interaction_type": "call", "occurred_on": "2024-05-01"},
    )
    return [admin.get(f"/candidates/{one['id']}").json() for one in (kept, other)]


def details(person):
    """Everything about a person except ids and times."""
    drop = {"id", "updated_at", "created_at", "merges"}

    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key not in drop}
        return sorted(map(clean, value), key=str) if isinstance(value, list) else value

    return clean(person)


def test_merging_keeps_everything_and_can_be_undone(admin, add, term, find):
    kept, other = pair(admin, add, term)
    reply = merge(admin, kept, other)
    assert reply.status_code == 200, reply.text
    one = reply.json()
    assert one["id"] == kept["id"]
    assert (one["current_title"], one["location_city"]) == ("CFO", "Atlanta")
    assert [row["value"] for row in one["contacts"]] == ["ana@example.com", "404 555 0100"]
    assert {row["name"] for row in one["tags"]} == {"Board ready", "Speaker"}
    assert {row["name"] for row in one["terms"]} == {"Treasury", "Tax", "Life Sciences"}
    assert sorted(row["title"] for row in one["positions"]) == ["CFO", "Controller"]
    [cfo] = [row for row in one["positions"] if row["title"] == "CFO"]
    assert cfo["achievements"] == "Sold a division"
    assert one["education"][0]["degree"] == "MBA"
    assert one["last_contact_on"] == "2024-05-01"
    assert (one["merges"][0]["name"], one["merges"][0]["can_undo"]) == ("Ana Ruiz", True)

    # There is one person now; old links lead there, and nothing can be added to the old record.
    assert find() == ["Ana Ruiz"]
    assert find(q="sailing") == ["Ana Ruiz"]
    assert admin.get("/dashboard").json()["total"] == 1
    assert admin.get("/duplicates").json()["total"] == 0
    assert admin.get(f"/candidates/{other['id']}").json()["id"] == kept["id"]
    changed = admin.patch(f"/candidates/{other['id']}", json={"suffix": "Jr"})
    assert changed.status_code == 409
    noted = admin.post(f"/candidates/{other['id']}/notes", json={"content": "x"})
    assert noted.status_code == 409
    history = admin.get(f"/candidates/{kept['id']}/history").json()
    assert [note["content"] for note in history["notes"]] == ["Likes sailing"]
    assert sum(row["action"] == "created" for row in history["changes"]) == 2
    assert "merged" in {row["action"] for row in history["changes"]}

    # A note added after the merge stays; everything else goes back where it came from.
    admin.post(f"/candidates/{kept['id']}/notes", json={"content": "Added later"})
    undone = admin.post(f"/merges/{one['merges'][0]['id']}/undo")
    assert undone.status_code == 200, undone.text
    assert details(undone.json()) == details(other)
    assert details(admin.get(f"/candidates/{kept['id']}").json()) == details(kept)
    notes = admin.get(f"/candidates/{kept['id']}/notes").json()
    assert [note["content"] for note in notes] == ["Added later"]
    assert len(find()) == 2
    assert find(q="sailing") == ["Ana Ruiz"]
    assert admin.post(f"/merges/{one['merges'][0]['id']}/undo").status_code == 409


def test_chosen_values_replace_and_later_edits_survive_undo(admin, add):
    kept = add(current_title="CFO", location_city="Boston")
    other = add(current_title="COO", location_city="Atlanta", current_employer="Acme")
    one = merge(admin, kept, other, take=["current_title"]).json()
    assert (one["current_title"], one["location_city"]) == ("COO", "Boston")
    admin.patch(f"/candidates/{kept['id']}", json={"current_employer": "Borealis"})
    admin.post(f"/merges/{one['merges'][0]['id']}/undo")
    after = admin.get(f"/candidates/{kept['id']}").json()
    assert (after["current_title"], after["current_employer"]) == ("CFO", "Borealis")


def test_do_not_contact_always_wins(admin, add):
    blocked = add(relationship_status="do_not_contact")
    active = add(relationship_status="active")
    third = add(relationship_status="active")
    one = merge(admin, blocked, active, take=["relationship_status"]).json()
    assert one["relationship_status"] == "do_not_contact"
    assert merge(admin, third, blocked).json()["relationship_status"] == "do_not_contact"


def test_merges_are_undone_in_reverse(admin, add, find):
    first, second, third, last = (add(first_name=name) for name in ("A", "B", "C", "D"))
    merge(admin, first, second)
    one = merge(admin, first, third).json()
    newest, oldest = one["merges"]
    assert (newest["can_undo"], oldest["can_undo"]) == (True, False)
    assert admin.post(f"/merges/{oldest['id']}/undo").status_code == 409
    # A chain: the record that holds two others is itself merged.
    assert merge(admin, last, first).status_code == 200
    assert admin.get(f"/candidates/{second['id']}").json()["id"] == last["id"]
    assert admin.post(f"/merges/{newest['id']}/undo").status_code == 409
    assert merge(admin, last, first).status_code == 409
    assert find() == ["D Ruiz"]


def test_who_may_merge(add, join):
    recruiter, researcher = join("recruiter"), join("researcher")
    kept, other = add(recruiter), add(recruiter)
    assert merge(recruiter, kept, kept).status_code == 400
    assert merge(researcher, add(researcher), add(researcher)).status_code == 403
    assert join("read_only").get("/duplicates").status_code == 403
    done = merge(recruiter, kept, other)
    assert done.status_code == 200
    undo = f"/merges/{done.json()['merges'][0]['id']}/undo"
    assert join("researcher", "r2@example.com").post(undo).status_code == 403


def test_erasing_removes_merged_records_and_their_traces(admin, add, term, db):
    kept, other = pair(admin, add, term)
    merge(admin, kept, other)
    assert admin.delete(f"/candidates/{kept['id']}").status_code == 204
    assert admin.get(f"/candidates/{other['id']}").status_code == 404
    entries = db.scalars(select(AuditEntry).where(AuditEntry.candidate_id.is_not(None))).all()
    assert entries
    assert all(row.changes == {} for row in entries)
    assert db.scalars(select(CandidateMerge)).all() == []
    assert db.scalars(select(IdentityKey)).all() == []


def test_erasing_after_undo_clears_the_other_log(admin, add, db):
    kept, other = add(), add(current_title="Secret title")
    one = merge(admin, kept, other).json()
    admin.post(f"/merges/{one['merges'][0]['id']}/undo")
    admin.delete(f"/candidates/{other['id']}")
    logged = [row.changes for row in db.scalars(select(AuditEntry))]
    assert "Secret title" not in str(logged)


def test_possible_duplicates_are_listed_until_someone_decides(admin, add):
    one = add(contacts=[{"kind": "phone", "value": "+1 (404) 555-0100"}])
    two = add(first_name="A.", contacts=[{"kind": "phone", "value": "404-555-0100"}])
    add(first_name="Ana", last_name="Other")
    three = add(first_name="Anita", preferred_name="Ana", last_name="RUÍZ")
    found = admin.get("/duplicates").json()
    assert found["total"] == 2
    assert [row["reason"] for row in found["items"]] == ["Same phone", "Same name"]
    assert {found["items"][0][side]["id"] for side in ("first", "second")} == {
        one["id"],
        two["id"],
    }
    body = {"first_id": three["id"], "second_id": one["id"]}
    assert admin.post("/duplicates/different", json=body).status_code == 204
    assert admin.post("/duplicates/different", json=body).status_code == 204
    assert admin.get("/duplicates").json()["total"] == 1
    # The list follows edits.
    admin.patch(f"/candidates/{two['id']}", json={"contacts": []})
    assert admin.get("/duplicates").json()["total"] == 0


def test_resumes_move_with_a_merge(admin, add, scan, model, upload):
    document = scan()
    jane = admin.post(f"/documents/{document['id']}/approve", json=approval(document)).json()
    kept = add(first_name="Jane", last_name="Roe")
    waiting = upload(b"Another version", "v2.txt", candidate_id=jane["id"])["document"]
    one = merge(admin, kept, jane).json()
    assert len(admin.get(f"/candidates/{kept['id']}/documents").json()) == 1
    worker.run_one()
    assert admin.get(f"/documents/{waiting['id']}").json()["target_id"] == kept["id"]
    # Two waiting resumes and old links agree on who this is.
    match = scan(f"{samples.TEXT}\nUpdated 2025".encode(), "v3.txt")["matches"]
    assert [row["id"] for row in match] == [kept["id"]]
    admin.post(f"/merges/{one['merges'][0]['id']}/undo")
    assert admin.get(f"/candidates/{kept['id']}/documents").json() == []
    assert len(admin.get(f"/candidates/{jane['id']}/documents").json()) == 1

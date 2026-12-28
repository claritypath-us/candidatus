"""Projects, slates and files, and keeping what is private out of all of them."""

import pytest

FILE = ("Ana Ruiz reference.docx", b"PK anything at all")


@pytest.fixture
def ann(join):
    return join("recruiter", email="ann@example.com")


@pytest.fixture
def ben(join):
    return join("recruiter", email="ben@example.com")


def ok(reply, status=None):
    assert reply.status_code == status if status else reply.is_success, reply.text
    return reply.json() if reply.content else None


def project(who, **fields):
    return ok(who.post("/projects", json={"name": "Acme leadership", **fields}), 201)


def slate(client, within, **fields):
    body = {"title": "CFO", **fields}
    return ok(client.post(f"/projects/{within['id']}/slates", json=body), 201)


def put_on(client, on, *people):
    ids = [person["id"] for person in people]
    return ok(client.post(f"/slates/{on['id']}/candidates", json={"candidate_ids": ids}))


def look(client, on):
    return ok(client.get(f"/slates/{on['id']}"))


def share(client, within, sharing, group=None):
    body = {"sharing": sharing, "group_id": group}
    return ok(client.put(f"/projects/{within['id']}/sharing", json=body))


def attach(client, parent, parent_id, file=FILE):
    form = {"parent": parent, "parent_id": parent_id}
    return client.post("/attachments", files={"file": file}, data=form)


def test_a_project_from_start_to_finish(ann):
    made = project(ann, client="Acme", starts_on="2027-01-10")
    assert (made["finishes_on"], made["is_mine"], made["sharing"]) == (None, True, "private")
    path = f"/projects/{made['id']}"
    bad = {"name": "X", "starts_on": "2027-02-01", "finishes_on": "2027-01-01"}
    assert "finish date" in ann.put(path, json=bad).json()["detail"]
    changed = ok(ann.put(path, json={"name": "Acme 2027", "finishes_on": "2027-06-30"}))
    assert (changed["name"], changed["client"], changed["starts_on"]) == ("Acme 2027", None, None)

    cfo = slate(ann, made, role="Finance lead", job_description="Run finance")
    ok(ann.put(f"/slates/{cfo['id']}", json={"title": "Group CFO"}))
    assert [row["title"] for row in ok(ann.get(path))["slates"]] == ["Group CFO"]

    assert ok(ann.post(f"{path}/close"))["closed_at"]
    newer = project(ann, name="Newer")
    assert [row["name"] for row in ok(ann.get("/projects"))] == ["Newer", "Acme 2027"]
    assert ok(ann.post(f"{path}/reopen"))["closed_at"] is None
    ok(ann.delete(f"/projects/{newer['id']}"))
    ok(ann.delete(f"/slates/{cfo['id']}"))
    assert ok(ann.get(path))["slates"] == []


def test_a_private_project_does_not_exist_for_others(ann, ben, admin, add):
    made = project(ann)
    cfo = slate(ann, made)
    put_on(ann, cfo, add(ann))
    entry = look(ann, cfo)["candidates"][0]["id"]
    note = ok(ann.post(f"/slates/{cfo['id']}/notes", json={"content": "x"}), 201)["id"]
    file = ok(attach(ann, "slate_id", cfo["id"]), 201)["id"]
    path = f"/projects/{made['id']}"
    for other in (ben, admin):
        assert ok(other.get("/projects")) == []
        for method, url, body in [
            ("GET", path, None),
            ("PUT", path, {"name": "x"}),
            ("DELETE", path, None),
            ("POST", f"{path}/close", None),
            ("PUT", f"{path}/sharing", {"sharing": "edit"}),
            ("PUT", f"{path}/owner", {"owner_id": other.user_id}),
            ("POST", f"{path}/slates", {"title": "x"}),
            ("GET", f"/slates/{cfo['id']}", None),
            ("PUT", f"/slates/{cfo['id']}", {"title": "x"}),
            ("DELETE", f"/slates/{cfo['id']}", None),
            ("POST", f"/slates/{cfo['id']}/candidates", {"candidate_ids": [made["id"]]}),
            ("POST", f"/slates/{cfo['id']}/notes", {"content": "x"}),
            ("PATCH", f"/slate-candidates/{entry}", {"stage": "offer"}),
            ("DELETE", f"/slate-candidates/{entry}", None),
            ("POST", f"/slate-candidates/{entry}/share", None),
            ("PUT", f"/slate-notes/{note}", {"content": "x"}),
            ("DELETE", f"/slate-notes/{note}", None),
            ("GET", f"/attachments/{file}/file", None),
            ("DELETE", f"/attachments/{file}", None),
        ]:
            assert other.request(method, url, json=body).status_code == 404, (method, url)
        assert attach(other, "slate_id", cfo["id"]).status_code == 404


def test_sharing_a_project_to_look_or_to_edit(ann, ben, admin):
    made = project(ann)
    cfo = slate(ann, made)
    share(ann, made, "view")
    seen = ok(ben.get(f"/projects/{made['id']}"))
    assert (seen["can_edit"], seen["is_mine"]) == (False, False)
    assert ben.put(f"/slates/{cfo['id']}", json={"title": "x"}).status_code == 403
    share(ann, made, "edit")
    ok(ben.put(f"/slates/{cfo['id']}", json={"title": "COO"}))
    assert ben.delete(f"/projects/{made['id']}").status_code == 403
    share(ann, made, "private")
    pool = ok(
        admin.post("/groups", json={"name": "Pool", "member_ids": [ann.user_id, ben.user_id]})
    )
    out = share(ann, made, "view", pool["id"])
    assert [row["name"] for row in out["shares"]] == ["Pool"]
    assert ok(ben.get(f"/projects/{made['id']}"))["shares"] == []
    assert ok(admin.get("/projects")) == []
    share(ann, made, "private", pool["id"])
    assert ok(ben.get("/projects")) == []


def test_only_those_who_may_edit_can_make_projects(join):
    reader = join("read_only")
    assert reader.post("/projects", json={"name": "x"}).status_code == 403


def test_a_candidate_on_several_slates(ann, add, find):
    person = add(ann)
    made = project(ann)
    cfo, coo = slate(ann, made), slate(ann, made, title="COO")
    assert put_on(ann, cfo, person) == {"candidates": 1}
    assert put_on(ann, cfo, person) == {"candidates": 0}
    put_on(ann, coo, person)
    row = look(ann, cfo)["candidates"][0]
    assert (row["stage"], [ref["title"] for ref in row["elsewhere"]]) == ("considering", ["COO"])
    ok(ann.patch(f"/slate-candidates/{row['id']}", json={"stage": "interviewing"}))
    # The stage and the notes belong to one slate only.
    note = {"content": "Wants equity", "entry_id": row["id"]}
    ok(ann.post(f"/slates/{cfo['id']}/notes", json=note), 201)
    assert look(ann, cfo)["candidates"][0]["notes"][0]["content"] == "Wants equity"
    other = look(ann, coo)["candidates"][0]
    assert (other["stage"], other["notes"]) == ("considering", [])
    wrong = {"content": "x", "entry_id": other["id"]}
    assert ann.post(f"/slates/{cfo['id']}/notes", json=wrong).status_code == 404

    refs = ok(ann.get(f"/candidates/{person['id']}"))["slates"]
    assert {(ref["title"], ref["stage"]) for ref in refs} == {
        ("CFO", "interviewing"),
        ("COO", "considering"),
    }
    assert len(ok(ann.get("/candidates"))["items"][0]["slates"]) == 2
    assert ok(ann.delete(f"/slate-candidates/{row['id']}"))["candidates"] == []
    assert find(ann) == ["Ana Ruiz"]


def test_private_candidates_are_left_out_and_their_owner_is_warned(ann, ben, add):
    made = project(ann)
    cfo = slate(ann, made)
    person = add(ann, first_name="Secret")
    put_on(ann, cfo, person, add(ann, first_name="Open"))
    entries = {row["display_name"]: row for row in look(ann, cfo)["candidates"]}
    assert entries["Secret Ruiz"]["hidden_from"] == 0  # Nobody else can open the project yet.
    entry = entries["Secret Ruiz"]["id"]
    note = {"content": "About Secret", "entry_id": entry}
    note_id = ok(ann.post(f"/slates/{cfo['id']}/notes", json=note), 201)["id"]
    file = ok(attach(ann, "slate_note_id", note_id), 201)["id"]
    share(ann, made, "edit")
    rows = look(ann, cfo)["candidates"]
    assert [row["hidden_from"] for row in rows] == [2, 2]  # Ben and the administrator.
    shown = ben.get(f"/slates/{cfo['id']}")
    assert (shown.json()["candidates"], shown.json()["notes"]) == ([], [])
    assert "Secret" not in shown.text
    assert ok(ben.get("/projects"))[0]["slates"][0]["candidates"] == 0
    for method, url, body in [
        ("PATCH", f"/slate-candidates/{entry}", {"stage": "offer"}),
        ("DELETE", f"/slate-candidates/{entry}", None),
        ("DELETE", f"/slate-notes/{note_id}", None),
        ("GET", f"/attachments/{file}/file", None),
    ]:
        assert ben.request(method, url, json=body).status_code == 404, (method, url)
    theirs = {"candidate_ids": [person["id"]]}
    assert ben.post(f"/slates/{cfo['id']}/candidates", json=theirs).status_code == 404

    # One click shares the candidate with whoever can open the project, to look only.
    after = ok(ann.post(f"/slate-candidates/{entry}/share"))
    assert {row["display_name"]: row["hidden_from"] for row in after["candidates"]} == {
        "Secret Ruiz": 0,
        "Open Ruiz": 2,
    }
    row = look(ben, cfo)["candidates"][0]
    assert (row["display_name"], row["hidden_from"]) == ("Secret Ruiz", 0)
    assert ok(ben.get(f"/candidates/{person['id']}"))["can_edit"] is False
    assert ben.post(f"/slate-candidates/{entry}/share").status_code == 403


def test_sharing_a_candidate_with_a_projects_group_keeps_more_access(ann, ben, admin, add):
    pool = ok(
        admin.post("/groups", json={"name": "Pool", "member_ids": [ann.user_id, ben.user_id]})
    )
    made = project(ann)
    cfo = slate(ann, made)
    one, two = add(ann, first_name="One"), add(ann, first_name="Two")
    edit = {"sharing": "edit", "group_id": pool["id"]}
    ok(ann.put(f"/candidates/{two['id']}/sharing", json=edit))
    put_on(ann, cfo, one, two)
    share(ann, made, "view", pool["id"])
    for row in look(ann, cfo)["candidates"]:
        assert row["hidden_from"] == (1 if row["display_name"] == "One Ruiz" else 0)
        ok(ann.post(f"/slate-candidates/{row['id']}/share"))
    access = [
        ok(ann.get(f"/candidates/{person['id']}"))["shares"][0]["access"] for person in (one, two)
    ]
    assert access == ["view", "edit"]
    assert admin.get(f"/candidates/{one['id']}").status_code == 404


def test_a_private_project_is_not_hinted_at_on_a_shared_candidate(ann, ben, add):
    person = add(ann)
    ok(ann.put(f"/candidates/{person['id']}/sharing", json={"sharing": "edit"}))
    cfo = slate(ann, project(ann, name="Project Falcon"), title="Falcon CFO")
    put_on(ann, cfo, person)
    row = look(ann, cfo)["candidates"][0]
    note = {"content": "Falcon note", "entry_id": row["id"]}
    ok(ann.post(f"/slates/{cfo['id']}/notes", json=note), 201)
    his = slate(ben, project(ben, name="Bens"), title="Bens CFO")
    put_on(ben, his, person)
    path = f"/candidates/{person['id']}"
    pages = [path, f"{path}/history", f"{path}/notes", "/candidates", "/dashboard"]
    for url in [*pages, f"/slates/{his['id']}", "/projects"]:
        assert "Falcon" not in ben.get(url).text, url
    assert ok(ben.get("/candidates", params={"q": "falcon"}))["total"] == 0
    assert look(ben, his)["candidates"][0]["elsewhere"] == []
    history = ok(ben.get(f"{path}/history"))["changes"]
    assert not [row for row in history if row["entity"].startswith("slate")]


def test_restricted_slate_notes(admin, join):
    made = project(admin)
    cfo = slate(admin, made)
    share(admin, made, "edit")
    secret = {"content": "Pay is 900", "visibility": "restricted"}
    note = ok(admin.post(f"/slates/{cfo['id']}/notes", json=secret), 201)["id"]
    file = ok(attach(admin, "slate_note_id", note), 201)["id"]
    researcher = join("researcher")
    assert look(researcher, cfo)["notes"] == []
    assert researcher.get(f"/attachments/{file}/file").status_code == 404
    assert researcher.delete(f"/slate-notes/{note}").status_code == 404
    assert researcher.post(f"/slates/{cfo['id']}/notes", json=secret).status_code == 403
    own = ok(researcher.post(f"/slates/{cfo['id']}/notes", json={"content": "Mine"}), 201)["id"]
    ok(researcher.put(f"/slate-notes/{own}", json={"content": "Mine, changed"}))
    recruiter = join("recruiter")
    assert recruiter.put(f"/slate-notes/{own}", json={"content": "x"}).status_code == 403
    assert len(look(recruiter, cfo)["notes"]) == 2


def test_files_on_notes_and_calls(admin, join, add, share_all):
    person = add()
    path = f"/candidates/{person['id']}"
    study = {"note_type": "case_study", "content": "The turnaround"}
    note = ok(admin.post(f"{path}/notes", json=study), 201)["id"]
    call = {"interaction_type": "call", "occurred_on": "2026-01-05"}
    contact = ok(admin.post(f"{path}/interactions", json=call), 201)["id"]
    hidden = {"note_type": "confidential", "content": "x"}
    secret = ok(admin.post(f"{path}/notes", json=hidden), 201)["id"]
    file = ok(attach(admin, "note_id", note), 201)
    assert (file["filename"], file["file_size"]) == (FILE[0], len(FILE[1]))
    pdf = ok(attach(admin, "interaction_id", contact, ("../a/b.html", b"%PDF-1.7")), 201)
    hidden_file = ok(attach(admin, "note_id", secret), 201)["id"]
    history = ok(admin.get(f"{path}/history"))
    assert history["interactions"][0]["files"][0]["filename"] == "b.html"
    assert "Ana Ruiz reference" not in str(history["changes"])

    got = admin.get(f"/attachments/{file['id']}/file")
    assert got.content == FILE[1]
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment")
    shown = admin.get(f"/attachments/{pdf['id']}/file")
    assert shown.headers["content-type"] == "application/pdf"

    researcher = join("researcher")
    seen = ok(researcher.get(f"{path}/history"))
    assert [row["note_type"] for row in seen["notes"]] == ["case_study"]
    assert len([row for row in seen["changes"] if row["entity"] == "file"]) == 2
    assert researcher.get(f"/attachments/{hidden_file}/file").status_code == 404
    assert researcher.delete(f"/attachments/{file['id']}").status_code == 403
    assert attach(researcher, "note_id", note).status_code == 403

    ok(admin.delete(f"/attachments/{file['id']}"))
    ok(admin.delete(f"/notes/{secret}"))
    for gone in (file["id"], hidden_file):
        assert admin.get(f"/attachments/{gone}/file").status_code == 404


def test_files_that_are_refused(admin, monkeypatch):
    cfo = slate(admin, project(admin))
    assert attach(admin, "slate_id", cfo["id"], ("a.pdf", b"")).status_code == 400
    big = ("a.bin", b"x" * (15 * 1024 * 1024 + 1))
    assert "larger" in attach(admin, "slate_id", cfo["id"], big).json()["detail"]
    assert attach(admin, "candidate_id", cfo["id"]).status_code == 422


def test_erasing_a_candidate_clears_them_from_slates(ann, add):
    person = add(ann)
    cfo = slate(ann, project(ann))
    put_on(ann, cfo, person)
    entry = look(ann, cfo)["candidates"][0]["id"]
    note = {"content": "x", "entry_id": entry}
    note_id = ok(ann.post(f"/slates/{cfo['id']}/notes", json=note), 201)["id"]
    file = ok(attach(ann, "slate_note_id", note_id), 201)["id"]
    ok(ann.delete(f"/candidates/{person['id']}"))
    assert look(ann, cfo)["candidates"] == []
    assert ann.get(f"/attachments/{file}/file").status_code == 404


def test_merging_moves_slates_and_undoing_gives_them_back(ann, add):
    kept, other = add(ann, first_name="Bob"), add(ann, first_name="Robert")
    made = project(ann)
    both, only = slate(ann, made, title="Both"), slate(ann, made, title="Only")
    put_on(ann, both, kept, other)
    put_on(ann, only, other)
    entry = next(row for row in look(ann, both)["candidates"] if row["candidate_id"] == other["id"])
    note = {"content": "About Robert", "entry_id": entry["id"]}
    ok(ann.post(f"/slates/{both['id']}/notes", json=note), 201)
    body = {"candidate_id": other["id"]}
    merged = ok(ann.post(f"/candidates/{kept['id']}/merge", json=body))
    assert {ref["title"] for ref in merged["slates"]} == {"Both", "Only"}
    rows = look(ann, both)["candidates"]
    assert [(row["candidate_id"], len(row["notes"])) for row in rows] == [(kept["id"], 1)]

    ok(ann.post(f"/merges/{merged['merges'][0]['id']}/undo"))
    notes = {row["candidate_id"]: len(row["notes"]) for row in look(ann, both)["candidates"]}
    assert notes == {kept["id"]: 0, other["id"]: 1}
    assert [row["candidate_id"] for row in look(ann, only)["candidates"]] == [other["id"]]


def test_projects_of_someone_who_leaves(ann, ben, admin, add):
    made = project(ann)
    cfo = slate(ann, made)
    put_on(ann, cfo, add(ann))
    share(ann, made, "edit")
    ok(admin.patch(f"/users/{ann.user_id}", json={"is_active": False}))
    assert ok(ben.get("/projects")) == []
    assert ben.get(f"/slates/{cfo['id']}").status_code == 404
    assert ok(admin.get("/projects")) == []
    assert ben.get("/projects", params={"held": True}).status_code == 403
    assert [row["id"] for row in ok(admin.get("/projects", params={"held": True}))] == [made["id"]]
    assert ok(admin.get("/holding"))[0]["projects"] == 1
    assert len(look(admin, cfo)["candidates"]) == 1
    ok(admin.post(f"/users/{ann.user_id}/hand-over", json={"owner_id": ben.user_id}))
    assert ok(ben.get("/projects"))[0]["is_mine"] is True


def test_giving_a_project_away(ann, ben):
    made = project(ann)
    ok(ann.put(f"/projects/{made['id']}/owner", json={"owner_id": ben.user_id}))
    assert ann.get(f"/projects/{made['id']}").status_code == 404
    assert ok(ben.get(f"/projects/{made['id']}"))["is_mine"] is True

import io
import threading
import time
import zipfile

import pytest
import samples
from alembic import command
from alembic.config import Config
from openpyxl import Workbook
from samples import approval
from sqlalchemy import func, select, text

from candidatus import cli, worker
from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.enums import DocumentStatus
from candidatus.errors import AppError
from candidatus.models import Document, IdentityKey, ImportItem
from candidatus.services import ai, candidates, identity, imports


def person(number, extra=""):
    """An invented resume, different for each number."""
    words = " ".join(f"word{number}x{place}" for place in range(40))
    return f"Person {number}\nperson{number}@example.com\n{words}\n{extra}".encode()


def answer(number):
    return samples.answer_json(
        first_name="Person",
        last_name=str(number),
        emails=[f"person{number}@example.com"],
        phones=[],
        linkedin=None,
        jobs=[],
        education=[],
    )


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as made:
        for name, content in files.items():
            made.writestr(name, content)
    return out.getvalue()


@pytest.fixture
def batch(admin):
    """Start a batch and add files to it."""

    def make(files, name="Old resumes"):
        made = admin.post("/imports", json={"name": name}).json()
        for filename, content in files.items():
            reply = admin.post(f"/imports/{made['id']}/files", files={"file": (filename, content)})
            assert reply.status_code == 201, reply.text
        return made["id"]

    return make


def counts(admin, key):
    return admin.get(f"/imports/{key}").json()["counts"]


def items(admin, key, **query):
    return admin.get(f"/imports/{key}/items", params=query).json()["items"]


# --- Resumes ---------------------------------------------------------------------


def test_a_zip_is_unpacked_and_problems_are_listed(admin, batch, upload, model):
    upload(person(1), "earlier.txt")
    files = {
        "2015/Ana.txt": person(1),
        "2016/Ben.txt": person(2),
        "2016/Ben copy.txt": person(2),
        "2016/": b"",
        "__MACOSX/2016/._Ben.txt": b"junk",
        ".DS_Store": b"junk",
        "photo.gif": b"GIF89a",
        "empty.txt": b"",
        "more.zip": archive({"x.txt": b"x"}),
    }
    key = batch({"All.zip": archive(files), "Cy.txt": person(3)})
    assert counts(admin, key) == {"waiting": 2, "duplicate": 2, "refused": 3}
    rows = items(admin, key)
    assert [row["name"] for row in rows] == [
        "2015/Ana.txt",
        "2016/Ben.txt",
        "2016/Ben copy.txt",
        "photo.gif",
        "empty.txt",
        "more.zip",
        "Cy.txt",
    ]
    assert rows[2]["document_id"] == rows[1]["document_id"]
    assert "Choose a PDF" in rows[3]["error"]
    # The single upload is read first, although the batch holds the same person.
    model.answers = [answer(1), answer(2), answer(3)]
    worker.run_one()
    assert counts(admin, key)["waiting"] == 2
    worker.run_one()
    worker.run_one()
    assert not worker.run_one()
    assert counts(admin, key) == {"review": 2, "duplicate": 2, "refused": 3}
    [ben, _] = items(admin, key, status="review")
    assert (ben["person"], ben["matches"], ben["similar"]) == ("Person 2", [], [])
    # Resumes in a batch are listed there, not with the single ones.
    assert [row["filename"] for row in admin.get("/documents").json()["items"]] == ["earlier.txt"]
    assert admin.get("/dashboard").json()["resumes_waiting"] == 3
    [listed] = admin.get("/imports").json()
    assert (listed["total"], listed["created_by"], listed["is_list"]) == (7, "Admin", False)


def test_archives_that_cannot_be_used(admin, batch, monkeypatch):
    key = batch({})
    send = lambda content: admin.post(f"/imports/{key}/files", files={"file": ("a.zip", content)})
    assert "no files" in send(archive({})).json()["detail"]
    good = archive({"a.txt": b"hello"})
    assert "damaged" in send(good[: len(good) // 2]).json()["detail"]
    monkeypatch.setattr(
        type(get_settings().imports), "max_files", property(lambda _: 1), raising=False
    )
    locked = bytearray(good)
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        locked[locked.index(signature) + offset] |= 1
    assert send(bytes(locked)).json() == {"added": 0, "duplicates": 0, "refused": 1}
    assert "password" in items(admin, key)[0]["error"]
    broken = good.replace(b"hello", b"jello")
    assert send(broken).json()["refused"] == 1
    # A Word file is a ZIP archive too, but it is one resume.
    reply = admin.post(f"/imports/{key}/files", files={"file": ("cv.docx", samples.docx())})
    assert reply.json() == {"added": 1, "duplicates": 0, "refused": 0}


def test_a_file_that_unpacks_to_too_much_is_refused(admin, batch):
    key = batch({"a.zip": archive({"big.txt": b"a" * (16 * 1024 * 1024)})})
    assert "larger than 15 MB" in items(admin, key)[0]["error"]


def test_five_hundred_files(admin, batch, db):
    key = batch({"all.zip": archive({f"{n}.txt": person(n) for n in range(500)})})
    batch_now = admin.get(f"/imports/{key}").json()
    assert (batch_now["total"], batch_now["counts"]) == (500, {"waiting": 500})
    page = admin.get(f"/imports/{key}/items", params={"page": 10}).json()
    assert (page["total"], page["items"][-1]["name"]) == (500, "499.txt")


def test_pause_cancel_and_retry(admin, batch, model):
    key = batch({f"{n}.txt": person(n) for n in range(4)})
    assert admin.post(f"/imports/{key}/pause").json()["state"] == "paused"
    assert not worker.run_one()
    assert admin.post(f"/imports/{key}/resume").json()["state"] == "running"
    model.answers = [answer(0), AppError("The AI is off.")]
    worker.run_one()
    worker.run_one()
    assert counts(admin, key) == {"review": 1, "failed": 1, "waiting": 2}
    [failed] = items(admin, key, status="failed")
    assert failed["error"] == "The AI is off."
    assert admin.post(f"/imports/{key}/retry").json()["counts"] == {"review": 1, "waiting": 3}

    # One file is also in a second batch, so cancelling the first must not delete it there.
    other = batch({"same.txt": person(3)}, "Second")
    done = admin.post(f"/imports/{key}/cancel").json()
    assert (done["state"], done["counts"]) == (
        "cancelled",
        {"review": 1, "cancelled": 2, "waiting": 1},
    )
    assert counts(admin, other) == {"duplicate": 1}
    assert items(admin, other)[0]["document_id"]
    model.answers = [answer(3)]
    assert worker.run_one()
    assert not worker.run_one()
    for action in ("pause", "resume", "retry"):
        assert admin.post(f"/imports/{key}/{action}").status_code == 409
    late = admin.post(f"/imports/{key}/files", files={"file": ("x.txt", b"x")})
    assert late.status_code == 409


def test_trying_one_file_again_does_not_wait_for_the_batch(admin, batch, model):
    key = batch({"a.txt": person(1), "b.txt": person(2)})
    model.answers = [AppError("The AI is off.")]
    worker.run_one()
    admin.post(f"/imports/{key}/pause")
    [failed] = items(admin, key, status="failed")
    admin.post(f"/documents/{failed['document_id']}/retry")
    model.answers = [answer(1)]
    assert worker.run_one()
    assert not worker.run_one()
    assert counts(admin, key) == {"review": 1, "waiting": 1}


def test_the_same_person_twice_in_a_batch(admin, batch, model, add):
    known = add(contacts=[{"kind": "email", "value": "person1@example.com"}])
    key = batch(
        {
            "one.txt": person(1),
            "two.txt": person(2),
            "two newer.txt": person(2, "Promoted in 2025"),
            "three.txt": person(3),
        }
    )
    model.answers = [answer(1), answer(2), answer(2), answer(3)]
    while worker.run_one():
        pass
    assert admin.get(f"/imports/{key}").json()["possible_duplicates"] == 3
    one, two, newer = items(admin, key, possible_duplicates=True)
    assert [(row["id"], row["reason"]) for row in one["matches"]] == [(known["id"], "Same email")]
    assert [row["filename"] for row in two["similar"]] == ["two newer.txt"]
    # Once the first is saved, the second is offered that person.
    document = admin.get(f"/documents/{two['document_id']}").json()
    assert document["similar"][0]["id"] == newer["document_id"]
    saved = admin.post(f"/documents/{document['id']}/approve", json=approval(document)).json()
    again = admin.get(f"/documents/{newer['document_id']}").json()
    assert ([row["id"] for row in again["matches"]], again["similar"]) == ([saved["id"]], [])
    done = items(admin, key, status="done")
    assert [(row["person"], row["candidate_id"]) for row in done] == [("Person 2", saved["id"])]


def test_several_resumes_are_read_at_once(admin, batch, model, monkeypatch):
    key = batch({f"{n}.txt": person(n) for n in range(8)})
    lock, now, most = threading.Lock(), [0], [0]
    seen = []

    def ask(choice, system, content, schema):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
            seen.append(content)
        time.sleep(0.2)
        with lock:
            now[0] -= 1
        return ai.Answer(samples.answer_json(jobs=[], education=[]), 1, 1, 1)

    monkeypatch.setattr(ai, "ask", ask)
    monkeypatch.setattr(worker, "_wanted", lambda: 3)
    monkeypatch.setattr(worker, "_PAUSE", 0.05)
    monkeypatch.setattr(worker, "_PAUSE_WHEN_SPARE", 0.05)
    with worker.running():
        deadline = time.monotonic() + 20
        while counts(admin, key) != {"review": 8} and time.monotonic() < deadline:
            time.sleep(0.05)
    for thread in threading.enumerate():
        if thread.name.startswith("resume-reader"):
            thread.join(10)
    assert counts(admin, key) == {"review": 8}
    assert (most[0], len(seen), len(set(seen))) == (3, 8, 8)


def test_nearly_the_same_text_is_noticed_without_a_name(admin, batch, model, db):
    long = " ".join(f"phrase{n} about{n % 7} finance{n % 11}" for n in range(200))
    unknown = samples.answer_json(
        first_name=None, last_name=None, emails=[], phones=[], linkedin=None, jobs=[], education=[]
    )
    key = batch(
        {
            "a.txt": long.encode(),
            "b.txt": f"{long} Updated in 2025".encode(),
            "c.txt": " ".join(f"other{n} text{n % 5}" for n in range(300)).encode(),
        }
    )
    model.answers = [unknown] * 3
    while worker.run_one():
        pass
    first, second, third = items(admin, key)
    assert [row["reason"] for row in first["similar"]] == ["Almost the same resume"]
    assert [row["filename"] for row in second["similar"]] == ["a.txt"]
    assert third["similar"] == []


def test_fingerprints_need_enough_text():
    assert identity.text_keys("Too short to say") == set()
    assert identity.text_keys(samples.TEXT) == identity.text_keys(samples.TEXT.lower())


def test_erasing_someone_removes_their_file_from_the_batch(admin, batch, model, db):
    key = batch({"Person 1.txt": person(1), "b.txt": person(2)})
    model.answers = [answer(1)]
    worker.run_one()
    [row] = items(admin, key, status="review")
    document = admin.get(f"/documents/{row['document_id']}").json()
    saved = admin.post(f"/documents/{document['id']}/approve", json=approval(document)).json()
    admin.delete(f"/candidates/{saved['id']}")
    assert [row["name"] for row in items(admin, key)] == ["b.txt"]


def test_only_editors_see_batches(admin, batch, join):
    key = batch({"a.txt": person(1)})
    reader = join("read_only")
    for path in ("/imports", f"/imports/{key}", f"/imports/{key}/items"):
        assert reader.get(path).status_code == 403
    assert reader.post("/imports", json={"name": "x"}).status_code == 403
    assert reader.post(f"/imports/{key}/cancel").status_code == 403
    csv = {"file": ("a.csv", b"Name\nAna")}
    assert reader.post("/imports/lists/preview", files=csv).status_code == 403
    assert reader.post("/imports/lists", files=csv, data={"fields": ["note"]}).status_code == 403


# --- Spreadsheets ------------------------------------------------------------------

LIST = (
    "Full Name,Title,Company,Email,Mobile,City,Industry,Status,Tags,Desired pay\n"
    '"Roe, Jane Q.",CFO,MedCo,jane@example.com; bad address,404 555 0100,Atlanta,'
    "Life Sciences; Zoology,Do not contact,Board ready; Speaker,$400k\n"
    "\n"
    "Ludwig van der Berg PhD,COO,Acme,ludwig@example.com,,,,,,\n"
    ",CEO,Nameless Inc,,,,,,,\n"
)


@pytest.fixture
def add_list(admin):
    """Import a spreadsheet with the guessed columns, and add its rows."""

    def make(content, name="people.csv", run=True, **changes):
        content = content.encode() if isinstance(content, str) else content
        found = admin.post("/imports/lists/preview", files={"file": (name, content)}).json()
        fields = [changes.get(column["name"], column["field"]) for column in found["columns"]]
        reply = admin.post(
            "/imports/lists", files={"file": (name, content)}, data={"fields": fields}
        )
        assert reply.status_code == 201, reply.text
        while run and imports.add_waiting_rows():
            pass
        return reply.json()["id"]

    return make


def test_a_list_shows_its_columns_first(admin, find):
    reply = admin.post("/imports/lists/preview", files={"file": ("people.csv", LIST.encode())})
    found = reply.json()
    assert (found["rows"], found["sheets"]) == (3, 1)
    assert {column["name"]: column["field"] for column in found["columns"]} == {
        "Full Name": "full_name",
        "Title": "current_title",
        "Company": "current_employer",
        "Email": "email",
        "Mobile": "phone",
        "City": "location_city",
        "Industry": "industry",
        "Status": "relationship_status",
        "Tags": "tags",
        "Desired pay": "note",
    }
    assert found["columns"][1]["samples"] == ["CFO", "COO", "CEO"]
    assert find() == []


def test_rows_become_candidates_and_nothing_is_lost(admin, add_list, find):
    key = add_list(LIST)
    assert counts(admin, key) == {"done": 2, "refused": 1}
    jane_row, ludwig_row, nameless = items(admin, key)
    assert (nameless["name"], nameless["error"]) == ("Row 5", "There is no name in this row.")
    jane = admin.get(f"/candidates/{jane_row['candidate_id']}").json()
    assert (jane["first_name"], jane["middle_name"], jane["last_name"]) == ("Jane", "Q.", "Roe")
    assert jane["relationship_status"] == "do_not_contact"
    assert [row["value"] for row in jane["contacts"]] == ["jane@example.com", "404 555 0100"]
    assert {row["verification"] for row in jane["contacts"]} == {"unverified"}
    assert [row["name"] for row in jane["terms"]] == ["Life Sciences"]
    assert [row["name"] for row in jane["tags"]] == ["Board ready", "Speaker"]
    [note] = admin.get(f"/candidates/{jane['id']}/notes").json()
    assert note["content"] == "Email: bad, address\nIndustry: Zoology\nDesired pay: $400k"
    history = admin.get(f"/candidates/{jane['id']}/history").json()["changes"]
    assert {row["source"] for row in history} == {"import"}
    ludwig = admin.get(f"/candidates/{ludwig_row['candidate_id']}").json()
    assert (ludwig["last_name"], ludwig["suffix"]) == ("van der Berg", "PhD")
    assert ludwig["relationship_status"] == "unreviewed"
    assert find(q="medco") == ["Jane Roe"]


def test_someone_already_here_waits_for_a_decision(admin, add_list, add, find):
    ana = add(contacts=[{"kind": "email", "value": "ana@example.com"}], current_title="CFO")
    rows = (
        "First,Last,Email,Title,City,Notes\n"
        "Anne,Ruiz,ANA@example.com,COO,Boston,Met in 2019\n"
        "Bo,Lee,bo@example.com,,,\n"
        "Bo,Lee,bo@example.com,,,\n"
        "Bo,Lee,,CTO,,\n"
    )
    key = add_list(rows)
    assert counts(admin, key) == {"done": 1, "review": 3}
    assert admin.get(f"/imports/{key}").json()["possible_duplicates"] == 3
    first, second, third = items(admin, key, status="review")
    assert (first["person"], first["detail"]) == ("Anne Ruiz", "COO")
    assert [(row["id"], row["reason"]) for row in first["matches"]] == [(ana["id"], "Same email")]
    save = f"/import-items/{first['id']}/save"
    assert admin.post(save, json={"candidate_id": ana["id"]}).status_code == 204
    assert admin.post(save, json={}).status_code == 409
    after = admin.get(f"/candidates/{ana['id']}").json()
    assert (after["current_title"], after["location_city"]) == ("CFO", "Boston")
    assert after["first_name"] == "Ana"
    assert admin.get(f"/candidates/{ana['id']}/notes").json()[0]["content"] == "Notes: Met in 2019"
    assert admin.post(f"/import-items/{second['id']}/skip").status_code == 204
    assert admin.post(f"/import-items/{third['id']}/save", json={}).status_code == 204
    assert sorted(find()) == ["Ana Ruiz", "Bo Lee", "Bo Lee"]
    assert counts(admin, key) == {"done": 3, "skipped": 1}
    # The same list again adds nobody, and can be left out in one go.
    again = add_list(rows)
    assert counts(admin, again) == {"review": 4}
    assert admin.post(f"/imports/{again}/skip").json()["counts"] == {"skipped": 4}
    assert len(find()) == 3


def test_row_details_are_deleted_once_decided(admin, add_list, db):
    add_list(LIST)
    assert db.scalar(select(func.count()).where(ImportItem.data.is_not(None))) == 0


def test_excel_files(admin, add_list, find):
    book = Workbook()
    sheet = book.active
    sheet.append([])
    sheet.append(["Name", "Phone", "Email"])
    sheet.append(["Ana Ruiz", 4045550100, "ana@example.com"])
    book.create_sheet("Other").append(["Name"])
    out = io.BytesIO()
    book.save(out)
    found = admin.post(
        "/imports/lists/preview", files={"file": ("people.xlsx", out.getvalue())}
    ).json()
    assert (found["sheet"], found["sheets"], found["rows"]) == ("Sheet", 2, 1)
    add_list(out.getvalue(), "people.xlsx")
    assert find(q="4045550100") == ["Ana Ruiz"]


def test_our_own_export_can_be_imported(admin, add, add_list, find):
    add(
        current_title="=CFO",
        contacts=[{"kind": "phone", "value": "+1 404 555 0100"}],
        tags=["Board ready"],
        relationship_status="passive",
    )
    fields = ["name", "title", "phone", "status", "tags", "added", "archived"]
    exported = admin.post("/reports/search-results", json={"format": "csv", "fields": fields})
    admin.delete(f"/candidates/{admin.get('/candidates').json()['items'][0]['id']}")
    add_list(exported.content)
    [row] = admin.get("/candidates").json()["items"]
    person = admin.get(f"/candidates/{row['id']}").json()
    assert person["current_title"] == "=CFO"
    assert person["relationship_status"] == "passive"
    assert person["contacts"][0]["value"] == "+1 404 555 0100"
    assert admin.get(f"/candidates/{row['id']}/notes").json() == []


def test_lists_from_other_countries(admin, add_list, find):
    add_list("Name;Company\r\nJosé Peña;Caf\xe9".encode("cp1252"))
    add_list("Name\tCompany\r\nZoë Åberg\tÄkta".encode("utf-16"))
    assert sorted(find()) == ["José Peña", "Zoë Åberg"]


@pytest.mark.parametrize(
    ("name", "content", "words"),
    [
        ("a.csv", b"", "empty"),
        ("a.csv", b"Name,Email\n", "headings"),
        ("a.pdf", b"%PDF-1.7", "Choose a CSV"),
        ("a.xls", b"\xd0\xcf\x11\xe0rest", "Older Excel"),
        ("a.xlsx", b"PK\x03\x04nonsense", "could not be opened"),
        ("a.docx", samples.docx(), "Choose a CSV"),
    ],
)
def test_lists_that_cannot_be_read(admin, name, content, words):
    reply = admin.post("/imports/lists/preview", files={"file": (name, content)})
    assert (reply.status_code, words in reply.json()["detail"]) == (400, True)


def test_columns_must_fit_and_hold_a_name(admin):
    def send(*fields):
        file = {"file": ("a.csv", b"Name,Email\nAna,ana@example.com")}
        return admin.post("/imports/lists", files=file, data={"fields": list(fields)})

    assert "do not match" in send("full_name").json()["detail"]
    assert "holds the name" in send("note", "email").json()["detail"]
    assert send("full_name", "nonsense").status_code == 422


def test_a_paused_or_cancelled_list_adds_nobody(admin, add_list, find):
    key = add_list("Name\nAna Ruiz\nBo Lee", run=False)
    admin.post(f"/imports/{key}/pause")
    assert not imports.add_waiting_rows()
    assert admin.post(f"/imports/{key}/cancel").json()["counts"] == {"cancelled": 2}
    assert not imports.add_waiting_rows()
    assert find() == []


def test_a_row_that_crashes_can_be_tried_again(admin, add_list, find, monkeypatch):
    real = candidates.create

    def crash(db, actor, data):
        if data.last_name == "Lee":
            raise RuntimeError("boom")
        return real(db, actor, data)

    monkeypatch.setattr(candidates, "create", crash)
    key = add_list("Name\nAna Ruiz\nBo Lee\nCy Orr")
    assert counts(admin, key) == {"done": 2, "failed": 1}
    monkeypatch.setattr(candidates, "create", real)
    admin.post(f"/imports/{key}/retry")
    imports.add_waiting_rows()
    assert counts(admin, key) == {"done": 3}


# --- Upgrading -----------------------------------------------------------------------


def test_the_migration_gives_existing_records_their_keys(admin, add, scan, db):
    add(preferred_name="Annie", contacts=[{"kind": "phone", "value": "+1 404 555 0100"}])
    scan()
    keys = select(
        IdentityKey.candidate_id, IdentityKey.document_id, IdentityKey.kind, IdentityKey.value
    )
    before = set(map(tuple, db.execute(keys)))
    assert len(before) > 5
    db.commit()
    config = Config()
    config.set_main_option("script_location", f"{cli.Path(cli.__file__).parent}/migrations")
    get_engine().dispose()
    try:
        command.downgrade(config, "0002")
    finally:
        cli.migrate()
    assert set(map(tuple, db.execute(keys))) == before
    assert db.scalar(select(func.count()).where(Document.status == DocumentStatus.REVIEW)) == 1
    assert db.execute(text("SELECT 1")).scalar() == 1

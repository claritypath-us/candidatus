"""Boolean search, search by meaning, reasons, questions, saved searches, companies and schools."""

import json
import re
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select, update

from candidatus.models import DIMENSIONS, Candidate, Passage
from candidatus.services import meaning, words
from candidatus.services.index import catch_up
from candidatus.text import organization_key


@pytest.fixture
def people(add):
    add(first_name="Ann", last_name="Lee", current_title="CFO", skills=["Treasury", "SAP"])
    add(first_name="Bob", last_name="Orr", current_title="Chief Financial Officer", skills=["M&A"])
    add(first_name="Cat", last_name="Poe", current_title="Coordinator", skills=["Treasury"])


@pytest.mark.parametrize(
    ("typed", "names"),
    [
        ("treasury", ["Ann Lee", "Cat Poe"]),
        ("treasury AND sap", ["Ann Lee"]),
        ("sap OR m&a", ["Ann Lee", "Bob Orr"]),
        ("(sap OR m&a) AND cfo", ["Ann Lee", "Bob Orr"]),
        ("treasury NOT sap", ["Cat Poe"]),
        ("treasury -sap", ["Cat Poe"]),
        ("treasury AND NOT (sap OR m&a)", ["Cat Poe"]),
        ('"chief financial officer"', ["Ann Lee", "Bob Orr"]),
        ("“chief financial” sap", []),
        ("treas*", ["Ann Lee", "Cat Poe"]),
        ("CFO", ["Ann Lee", "Bob Orr"]),
        ("coord", ["Cat Poe"][:0]),
        ("oe", ["Cat Poe"]),
        ("...", []),
    ],
)
def test_boolean_search(people, find, typed, names):
    assert sorted(find(q=typed)) == names


@pytest.mark.parametrize(
    "typed", ["(cfo", "cfo)", "cfo AND", "OR cfo", "cfo OR OR ceo", "NOT", "() cfo"]
)
def test_a_broken_query_is_explained(admin, typed):
    reply = admin.get("/candidates", params={"q": typed})
    assert reply.status_code == 400
    assert re.search("without a|is missing", reply.json()["detail"])


def test_titles_and_states_match_in_every_form(add, find):
    add(current_title="COO", location_city="Austin", location_state="TX")
    add(last_name="Lee", current_title="Coordinator", location_state="Texas")
    add(last_name="Poe", current_title="Chief Operating Officer", location_state="New Mexico")
    assert sorted(find(title="COO")) == ["Ana Poe", "Ana Ruiz"]
    assert sorted(find(title="chief operating officer")) == ["Ana Poe", "Ana Ruiz"]
    assert sorted(find(location="texas")) == ["Ana Lee", "Ana Ruiz"]
    assert sorted(find(location="tx")) == ["Ana Lee", "Ana Ruiz"]
    assert find(location="austin") == ["Ana Ruiz"]


def quotes(client, **filters):
    reply = client.get("/candidates", params=filters)
    assert reply.status_code == 200, reply.text
    return {
        row["display_name"]: [
            (one["where"], "".join(f"[{p['text']}]" if p["match"] else p["text"] for p in one["pieces"]))
            for one in row["evidence"]
        ]
        for row in reply.json()["items"]
    }  # fmt: skip


def test_results_show_why_they_match(admin, join, share_all, add):
    person = add()
    path = f"/candidates/{person['id']}"
    job = {
        "employer": "Acme", "title": "VP Finance", "start_date": "2015",
        "achievements": "Cut costs by 10%.\nManaged the IPO of the parent company.",
    }  # fmt: skip
    admin.post(f"{path}/positions", json=job)
    note = {"content": "Hates managing people. Likes boats.", "visibility": "restricted"}
    admin.post(f"{path}/notes", json=note)
    found = quotes(admin, q="managed")["Ana Ruiz"]
    assert ("VP Finance at Acme", "[Managed] the IPO of the parent company.") in found
    assert ("Note", "Hates [managing] people.") in found
    assert all(where != "Note" for where, _ in quotes(join("researcher"), q="managed")["Ana Ruiz"])
    assert quotes(admin, q='"initial public offering" -boats') == {}
    assert quotes(admin)["Ana Ruiz"] == []


def test_marking_handles_plurals_ampersands_and_long_lines():
    node = words.parse('("due diligence" OR m&a) AND NOT secret')
    assert [leaf.text for leaf in words.wanted(node)] == ["due diligence", "m&a"]
    patterns = [words.pattern(leaf) for leaf in words.wanted(node)]
    marked = [
        text for text, hit in words.mark("M & A work, due-diligence, secret", patterns) if hit
    ]
    assert marked == ["M & A", "due-diligence"]


# --- Meaning -------------------------------------------------------------------

TOPICS = {"public": 0, "ipo": 0, "listing": 0, "sail": 1, "boats": 1, "hospital": 2}


def fake_vector(text):
    vector = [0.0] * DIMENSIONS
    vector[10] = 0.2
    for word, place in TOPICS.items():
        if word in text.lower():
            vector[place] = 1.0
    return vector


@pytest.fixture
def embedder(monkeypatch):
    """Stand in for the model that makes vectors, and remember what it was sent."""
    sent = []

    def post(url, json, headers, timeout):
        sent.extend(json["input"])
        rows = [{"index": i, "embedding": fake_vector(t)} for i, t in enumerate(json["input"])]
        return httpx.Response(200, json={"data": rows[::-1]}, request=httpx.Request("POST", url))

    provider = SimpleNamespace(embeddings_url="https://ai.test/embeddings", key="KEY")
    monkeypatch.setattr(meaning, "_provider", lambda _: provider)
    monkeypatch.setattr(meaning.vault, "read", lambda _: "secret")
    monkeypatch.setattr(meaning.httpx, "post", post)
    meaning._of_words.cache_clear()
    return sent


def read_all():
    while meaning.run_some():
        pass


def test_finding_by_meaning(admin, ann_and_ben, embedder, find):
    ann, ben, add = ann_and_ben
    add(ann, last_name="Lee", profile_summary="Led the listing on Nasdaq", location_state="TX")
    add(ann, last_name="Poe", profile_summary="Runs a hospital")
    secret = add(ben, last_name="Orr", profile_summary="Did an IPO")
    assert find(ann, about="took a company public") == []  # Nothing has been read yet.
    assert ann.get("/search/meaning").json()["waiting"] == 3
    read_all()
    assert ann.get("/search/meaning").json()["waiting"] == 0
    assert find(ann, about="took a company public") == ["Ana Lee"]
    assert find(ann, about="took a company public", location="Ohio") == []
    assert find(ben, about="took a company public") == ["Ana Orr"]
    assert quotes(ann, about="took a company public")["Ana Lee"] == [
        ("", "Led the listing on Nasdaq")
    ]

    # Only what changed is sent again.
    embedder.clear()
    ben.patch(f"/candidates/{secret['id']}", json={"suffix": "Jr"})
    read_all()
    assert embedder == []
    ben.patch(f"/candidates/{secret['id']}", json={"profile_summary": "Sails boats"})
    read_all()
    assert len(embedder) == 1
    assert find(ben, about="took a company public") == []


@pytest.fixture
def ann_and_ben(join, add):
    return (
        join("recruiter", email="ann@example.com"),
        join("recruiter", email="ben@example.com"),
        add,
    )


def test_notes_names_and_contacts_are_not_sent_for_search(admin, add, embedder):
    contacts = [{"kind": "email", "value": "ana@example.com"}]
    person = add(current_title="CFO", contacts=contacts, note="Is ill")
    admin.post(f"/candidates/{person['id']}/education", json={"degree": "MBA"})
    read_all()
    assert sorted(embedder) == ["CFO\n", "Education\nMBA"]


def test_meaning_is_off_while_resumes_stay_here(admin, add, find):
    add(current_title="CFO")
    assert admin.get("/search/meaning").json()["on"] is False
    assert meaning.run_some() is False
    reply = admin.get("/candidates", params={"about": "boats"})
    assert reply.status_code == 400
    assert "Settings" in reply.json()["detail"]
    assert find(q="cfo") == ["Ana Ruiz"]


def test_an_outage_only_stops_search_by_meaning(admin, add, embedder, monkeypatch):
    add(current_title="CFO")
    read_all()

    def fail(*_, **__):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(meaning.httpx, "post", fail)
    reply = admin.get("/candidates", params={"about": "something new"})
    assert reply.status_code == 400
    assert "words still works" in reply.json()["detail"]


# --- Questions -----------------------------------------------------------------


def test_a_question_becomes_filters(admin, model, embedder, term):
    model.answers = [
        json.dumps({
            "title": "CFO", "employer": "Acme", "location": "Texas", "min_years": 15, "ma": False,
            "industries": ["Healthcare", "Made up"], "about": "took a company public",
        })
    ]  # fmt: skip
    question = "CFOs in TX from healthcare with 15 years who took a company public"
    result = admin.post("/search/understand", json={"question": question}).json()
    filters = result["filters"]
    assert (filters["title"], filters["location"], filters["min_years"]) == ("CFO", "Texas", 15)
    assert filters["employer"] is None  # The question never mentions it.
    assert filters["term"] == [term("industry", "Healthcare")]
    assert (filters["about"], result["left_out"]) == ("took a company public", None)
    assert question in model.asked[0]["content"]


def test_questions_without_search_by_meaning(admin, model):
    model.answers = [json.dumps({"title": "CFO", "about": "likes boats"}), "{}", "not json"]
    ask = lambda text: admin.post("/search/understand", json={"question": text})
    first = ask("CFO who likes boats").json()
    assert (first["filters"]["about"], first["left_out"]) == (None, "likes boats")
    assert ask("anyone nice").json()["left_out"] == "anyone nice"
    assert ask("CFO").status_code == 400


def test_a_question_gets_only_the_filters_it_states(admin, model):
    # What a real model answered: one job title four times over, and M&A for selling a division.
    model.answers = [
        json.dumps({
            "title": "CFO", "location": "Georgia", "ma": True, "board": True,
            "functions": ["Finance / CFO"], "executive_levels": ["CFO"], "leadership": ["M&A"],
            "industries": ["Healthcare", "Manufacturing"], "about": "sold a division",
        })
    ]  # fmt: skip
    question = "CFO in Georgia healthcare who sold a division"
    filters = admin.post("/search/understand", json={"question": question}).json()["filters"]
    healthcare = [row["id"] for row in admin.get("/terms").json() if row["name"] == "Healthcare"]
    assert (filters["title"], filters["location"]) == ("CFO", "Georgia")
    assert (filters["ma"], filters["board"]) == (False, False)
    assert filters["term"] == healthcare


# --- Saved searches ------------------------------------------------------------


def test_saved_searches(ann_and_ben):
    ann, ben, add = ann_and_ben
    add(ann, current_title="CFO")
    body = {"name": "Finance", "filters": {"title": "CFO", "hide_archived": True}}
    saved = ann.post("/searches", json=body).json()
    assert saved["new"] == 0
    add(ann, current_title="CFO")
    add(ben, current_title="CFO")  # Private to Ben, so it is not counted.
    row = ann.get("/searches").json()[0]
    assert (row["name"], row["new"], row["filters"]["title"]) == ("Finance", 1, "CFO")
    assert ben.get("/searches").json() == []
    for path, method in ((f"/searches/{saved['id']}/opened", "POST"), (f"/searches/{saved['id']}", "DELETE")):  # fmt: skip
        assert ben.request(method, path).status_code == 404
    ann.post(f"/searches/{saved['id']}/opened")
    assert ann.get("/searches").json()[0]["new"] == 0
    assert ann.delete(f"/searches/{saved['id']}").status_code == 204
    assert ann.get("/searches").json() == []


# --- Companies and schools -----------------------------------------------------


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("The Acme Company, Inc.", "ACME"),
        ("Johnson & Johnson", "Johnson & Johnson LLC"),
        ("I.B.M.", "IBM Corp"),
        ("Macy's", "Macys"),
        ("Univ. of Georgia", "The University of Georgia"),
        ("Nestlé S.A.", "Nestle"),
    ],
)
def test_spellings_of_one_name(one, two):
    assert organization_key(one) == organization_key(two)


def test_different_names_stay_apart():
    assert organization_key("Delta Air Lines") != organization_key("Delta Dental")
    assert organization_key("The Company") == "company"


def companies(client, **params):
    return client.get("/organizations", params={"kind": "company", **params}).json()


def test_joining_companies(admin, add, find):
    add(last_name="Lee", current_employer="IBM")
    person = add(last_name="Poe")
    job = {"employer": "International Business Machines, Inc.", "title": "CFO"}
    admin.post(f"/candidates/{person['id']}/positions", json=job)
    assert find(employer="IBM Corp") == ["Ana Lee"]
    listed = {row["names"][0]: row["id"] for row in companies(admin)["items"]}
    pair = {"first_id": listed["IBM"], "second_id": listed["International Business Machines, Inc."]}
    assert admin.post("/organizations/join", json=pair).status_code == 204
    assert sorted(find(employer="IBM")) == ["Ana Lee", "Ana Poe"]
    row = companies(admin)["items"][0]
    assert (row["candidates"], row["distinct"], len(row["names"])) == (2, 2, 2)
    # New candidates join in, and profiles keep their own wording.
    add(last_name="Orr", current_employer="International Business Machines")
    assert len(find(employer="IBM")) == 3
    assert admin.post(f"/organizations/{row['id']}/separate").status_code == 204
    assert find(employer="IBM") == ["Ana Lee"]
    assert sorted(find(employer="International Business Machines Corp")) == ["Ana Orr", "Ana Poe"]


def test_similar_names_are_suggested_until_checked(admin, add):
    add(current_employer="Borealis Devices")
    add(current_employer="Borealis Device Group")
    add(current_employer="MedCo")
    pair = companies(admin)["alike"][0]
    names = {pair["first"]["names"][0], pair["second"]["names"][0]}
    assert names == {"Borealis Devices", "Borealis Device Group"}
    body = {"first_id": pair["first"]["id"], "second_id": pair["second"]["id"]}
    assert admin.post("/organizations/different", json=body).status_code == 204
    assert companies(admin)["alike"] == []


def test_companies_of_private_candidates_are_not_listed(ann_and_ben, join):
    ann, ben, add = ann_and_ben
    add(ann, current_employer="Stealth Startup")
    mine = companies(ann)["items"][0]
    assert companies(ben)["items"] == []
    add(ben, current_employer="MedCo")
    his = companies(ben)["items"][0]
    pair = {"first_id": his["id"], "second_id": mine["id"]}
    assert ben.post("/organizations/join", json=pair).status_code == 404
    assert ben.post(f"/organizations/{mine['id']}/separate").status_code == 404
    assert join("researcher").get("/organizations?kind=company").status_code == 403


def test_schools_match_by_any_spelling(admin, add, find):
    person = add()
    entry = {"institution": "Univ. of Georgia", "degree": "MBA"}
    admin.post(f"/candidates/{person['id']}/education", json=entry)
    assert find(education="The University of Georgia") == ["Ana Ruiz"]
    row = admin.get("/organizations?kind=school").json()["items"][0]
    assert row["names"] == ["Univ. of Georgia"]


def test_older_candidates_are_indexed_after_an_update(add, db, find):
    add(current_title="CFO", current_employer="Acme Inc")
    db.execute(Passage.__table__.delete())
    db.execute(update(Candidate).values(current_company_id=None))
    assert catch_up(db) == 1
    assert catch_up(db) == 0
    db.commit()
    assert db.scalar(select(Candidate.current_company_id))

"""Search words, filters, sorting, paging and export."""

import csv
import io

import pytest
from openpyxl import load_workbook

from candidatus.enums import ContactKind
from candidatus.text import fold, normalize_contact


@pytest.fixture
def people(admin, add, term):
    """Three different candidates."""
    ana = add(
        first_name="Ana", last_name="Núñez", current_title="CEO", location_city="Atlanta",
        location_country="United States", tags=["Board ready"], skills=["Treasury", "M&A"],
        relationship_status="active", term_ids=[term("industry", "Biotechnology")],
    )  # fmt: skip
    ben = add(
        first_name="Ben", last_name="Adler", current_title="COO", skills=["Treasury"],
        term_ids=[term("industry", "Healthcare")], location_country="Canada",
    )  # fmt: skip
    cy = add(first_name="Cy", last_name="Brook", profile_summary="Healthcare turnaround leader")
    job = {"employer": "MedCo", "title": "Chief Financial Officer", "start_date": "2001",
           "end_date": "2012", "achievements": "Led a $500M private equity exit", "ma_experience": True}  # fmt: skip
    admin.post(f"/candidates/{ana['id']}/positions", json=job)
    admin.post(f"/candidates/{ben['id']}/education", json={"institution": "Emory", "degree": "MBA"})
    admin.post(
        f"/candidates/{cy['id']}/interactions",
        json={"interaction_type": "call", "occurred_on": "2020-01-15"},
    )
    return {"ana": ana, "ben": ben, "cy": cy}


ANA, BEN, CY = "Ana Núñez", "Ben Adler", "Cy Brook"


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"q": "nunez"}, [ANA]),
        ({"q": "Núñ"}, [ANA]),
        ({"q": "ben adl"}, [BEN]),
        ({"q": "healthcare"}, [BEN, CY]),
        ({"q": '"private equity"'}, [ANA]),
        ({"q": '"equity private"'}, []),
        ({"q": "M&A"}, [ANA]),
        ({"q": "treasury -emory"}, [ANA]),
        ({"q": "turnaround OR emory"}, [BEN, CY]),
        ({"q": "medco treasury"}, [ANA]),
        ({"q": "100%"}, []),
        ({"q": "' ) & | !"}, []),
        ({"title": "financial officer"}, [ANA]),
        ({"title": "financial officer", "past_titles": False}, []),
        ({"title": "%"}, []),
        ({"employer": "medco"}, [ANA]),
        ({"location": "canada"}, [BEN]),
        ({"location": "atlanta, united"}, [ANA]),
        ({"education": "emory"}, [BEN]),
        ({"status": ["active"]}, [ANA]),
        ({"status": ["active", "new"]}, [ANA, BEN, CY]),
        ({"min_years": 11}, [ANA]),
        ({"min_years": 12}, []),
        ({"ma": True}, [ANA]),
        ({"board": True}, []),
        ({"contacted_since": "2020-01-15"}, [CY]),
        ({"not_contacted_since": "2020-01-15"}, [ANA, BEN]),
        ({"not_contacted_since": "2020-01-16"}, [ANA, BEN, CY]),
        ({"added_from": "2999-01-01"}, []),
        ({"term": ["00000000-0000-0000-0000-000000000000"]}, []),
    ],
)
def test_filters(find, people, filters, expected):
    assert sorted(find(**filters)) == expected


def test_categories(find, people, term, admin):
    skill = {t["name"]: t["id"] for t in admin.get("/terms").json() if t["kind"] == "skill"}
    health, sciences = term("industry", "Healthcare"), term("industry", "Life Sciences")
    assert find(term=[sciences]) == [ANA]  # A parent includes its children.
    assert sorted(find(term=[health, sciences])) == [ANA, BEN]  # Any industry.
    assert sorted(find(term=[skill["Treasury"]])) == [ANA, BEN]
    assert find(term=[skill["Treasury"], skill["M&A"]]) == [ANA]  # Every skill.
    assert find(term=[skill["Treasury"], health]) == [BEN]
    assert find(tag=[people["ana"]["tags"][0]["id"]]) == [ANA]


def test_sorting(find, people):
    assert find(sort="name") == [BEN, CY, ANA]
    assert find(sort="title") == [ANA, BEN, CY]
    assert find(sort="last_contact")[0] == CY
    assert find() == [CY, BEN, ANA]
    assert find(q="healthcare") == [BEN, CY]  # A category outranks a mention in passing.


def test_paging(admin, add):
    for number in range(27):
        add(last_name=f"Person {number:02}")
    first, second = (admin.get("/candidates", params={"page": p}).json() for p in (1, 2))
    assert (first["total"], len(first["items"]), len(second["items"])) == (27, 25, 2)
    assert not {r["id"] for r in first["items"]} & {r["id"] for r in second["items"]}


def test_unknown_filter_is_refused(admin):
    assert admin.get("/candidates", params={"titel": "x"}).status_code == 422


def test_csv_export(admin, people, add, db):
    add(first_name="=1+1", last_name="", contacts=[{"kind": "phone", "value": "+1 404 555 0100"}])
    body = {"format": "csv", "fields": ["phone", "name", "skills"], "sort": "added"}
    reply = admin.post("/reports/search-results", json=body)
    rows = list(csv.reader(io.StringIO(reply.content.decode("utf-8-sig"))))
    assert rows[0] == ["Name", "Phone", "Skills"]
    assert rows[1] == ["'=1+1", "+1 404 555 0100", ""]
    assert rows[-1] == [ANA, "", "M&A; Treasury"]
    assert "attachment" in reply.headers["content-disposition"]


def test_excel_export_uses_the_filters(admin, people):
    body = {"format": "xlsx", "fields": ["name", "industries"], "q": "treasury", "sort": "name"}
    reply = admin.post("/reports/search-results", json=body)
    rows = list(load_workbook(io.BytesIO(reply.content)).active.values)
    assert rows == [("Name", "Industries"), (BEN, "Healthcare"), (ANA, "Biotechnology")]


def test_text_cleanup():
    assert fold("M&A and R & D, José") == "MandA and RandD, Jose"
    assert normalize_contact(ContactKind.PHONE, "+1 (404) 555-0100") == "14045550100"
    link = "https://www.LinkedIn.com/in/ana/?trk=x"
    assert normalize_contact(ContactKind.LINKEDIN, link) == "linkedin.com/in/ana"

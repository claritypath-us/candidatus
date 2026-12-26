"""Invented resumes in every format, and the answer a good model would give for them."""

import io
import json
import zipfile

import pypdfium2 as pdfium
from fpdf import FPDF

LINES = [
    "JANE Q. ROE",
    "Atlanta, GA | jane.roe@example.com | (404) 555-0142 | linkedin.com/in/janeroe",
    "SUMMARY",
    "Finance leader with 20 years in medical devices and private equity-backed companies.",
    "EXPERIENCE",
    "MedCo Holdings, Atlanta, GA",
    "Chief Financial Officer, March 2019 - Present",
    "- Lead a finance team of 45 across North America and report to the board every quarter on",
    "the results of all divisions",
    "- Led the $500M sale of the diagnostics division",
    "Borealis Devices, Boston, MA",
    "Vice President, Finance, 2012 - 2019",
    "- Owned planning and reporting",
    "EDUCATION",
    "MBA, Emory University, 2006",
    "SKILLS",
    "Treasury, M&A, SAP",
]
TEXT = "\n".join(LINES)


def pdf(lines=LINES):
    page = FPDF()
    page.add_page()
    page.set_font("Helvetica", size=11)
    for line in lines:
        page.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(page.output())


def picture(kind="PNG", lines=LINES):
    with pdfium.PdfDocument(pdf(lines)) as document:
        image = document[0].render(scale=200 / 72).to_pil().convert("RGB")
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def scan():
    """A PDF whose only page is a picture."""
    page = FPDF()
    page.add_page()
    page.image(io.BytesIO(picture()), 0, 0, 210)
    return bytes(page.output())


def docx(body=None):
    space = (
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    )
    escaped = [line.replace("&", "&amp;") for line in LINES]
    body = body or "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in escaped)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "word/document.xml", f"<w:document {space}><w:body>{body}</w:body></w:document>"
        )
    return out.getvalue()


def answer(**changes):
    """What the model sends back. Line numbers are after wrapped lines are joined."""
    job = {
        "function": None, "industry": None, "ownership": None, "company_revenue_millions": None,
        "company_employees": None, "team_size": None, "pnl_responsibility": None,
        "geographic_scope": None, "board_experience": False, "ma_experience": False,
    }  # fmt: skip
    return {
        "first_name": "JANE", "middle_name": "Q.", "last_name": "ROE", "preferred_name": None, "suffix": None,
        "emails": ["jane.roe@example.com"], "phones": ["(404) 555-0142"],
        "linkedin": "linkedin.com/in/janeroe", "website": None,
        "city": "Atlanta", "state": "GA", "country": None, "summary_lines": [4],
        "jobs": [
            {**job, "line": 6, "employer": "MedCo Holdings", "title": "Chief Financial Officer",
             "location": "Atlanta, GA", "start_date": "2019-03", "end_date": None, "is_current": True,
             "responsibility_lines": [8], "achievement_lines": [9], "team_size": 45,
             "function": "Finance / CFO", "ma_experience": True},
            {**job, "line": 10, "employer": "Borealis Devices", "title": "Vice President, Finance",
             "location": "Boston, MA", "start_date": "2012", "end_date": "2019", "is_current": False,
             "responsibility_lines": [12], "achievement_lines": []},
        ],
        "education": [{"line": 14, "is_certification": False, "institution": "Emory University",
                       "degree": "MBA", "field_of_study": None, "graduation_year": 2006}],
        "skills": ["Treasury", "M&A", "SAP"], "industries": ["Medical Devices"],
        "functions": ["Finance / CFO"], "executive_levels": ["CFO"], "leadership": [],
        **changes,
    }  # fmt: skip


def answer_json(**changes):
    return json.dumps(answer(**changes))


def approval(document, **changes):
    """What the review page sends when nothing is corrected."""
    draft = document["draft"]

    def entry(row):
        return {key: value for key, value in row.items() if key not in {"source", "doubts"}}

    return {
        "candidate": {key: value for key, value in draft["candidate"].items() if key != "owner_id"},
        "positions": [entry(row) for row in draft["positions"]],
        "education": [entry(row) for row in draft["education"]],
        **changes,
    }

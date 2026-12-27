import io
import zipfile

import pytest
import samples

from candidatus.enums import TextMethod
from candidatus.errors import AppError
from candidatus.services import reading
from candidatus.services.parsing import split_lines


def read(name, content):
    kind = reading.detect(name, content)
    return kind, reading.read(kind, content)


@pytest.mark.parametrize(
    ("content", "kind", "method"),
    [
        (samples.pdf, reading.PDF, TextMethod.EMBEDDED),
        (samples.scan, reading.PDF, TextMethod.OCR),
        (samples.docx, reading.DOCX, TextMethod.EMBEDDED),
        (samples.TEXT.encode, reading.TXT, TextMethod.EMBEDDED),
        (lambda: samples.TEXT.encode("utf-16"), reading.TXT, TextMethod.EMBEDDED),
        (samples.picture, reading.PNG, TextMethod.OCR),
        (lambda: samples.picture("JPEG"), reading.JPEG, TextMethod.OCR),
    ],
    ids=["pdf", "scanned-pdf", "docx", "txt", "utf16", "png", "jpeg"],
)
def test_every_format(content, kind, method):
    found, result = read("resume.txt", content())
    assert (found, result.method) == (kind, method)
    text = result.pages[0]
    for fact in (
        "jane.roe@example.com",
        "Chief Financial Officer, March 2019",
        "(404) 555-0142",
        "$500M sale",
        "Emory University, 2006",
    ):
        assert fact in text


def test_word_tables_boxes_and_deleted_text():
    body = (
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>In a table</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>A bullet</w:t></w:r></w:p>"
        "<w:p><w:r><mc:AlternateContent><mc:Choice><w:txbxContent><w:p><w:r><w:t>In a box</w:t></w:r></w:p>"
        "</w:txbxContent></mc:Choice><mc:Fallback><w:txbxContent><w:p><w:r><w:t>In a box again</w:t></w:r></w:p>"
        "</w:txbxContent></mc:Fallback></mc:AlternateContent></w:r></w:p>"
        "<w:p><w:del><w:r><w:t>Taken out</w:t></w:r></w:del><w:r><w:t>Kept</w:t></w:r></w:p>"
    )
    _, result = read("a.docx", samples.docx(body))
    assert result.pages == ["In a table\n- A bullet\nIn a box\nKept"]


def not_word():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.txt", "x")
    return out.getvalue()


@pytest.mark.parametrize(
    ("name", "content", "words"),
    [
        ("a.pdf", b"%PDF-1.7 broken", "damaged"),
        ("a.doc", b"\xd0\xcf\x11\xe0old", "Older Word"),
        ("a.zip", not_word(), "Choose a PDF"),
        ("a.docx", b"PK broken", "damaged"),
        ("a.docx", samples.docx("<w:p>"), "damaged"),
        ("a.exe", b"MZ", "Choose a PDF"),
        ("a.png", b"\x89PNG\r\n\x1a\nbroken", "damaged"),
        ("a.txt", b"  \n ", "No text"),
    ],
)
def test_bad_files_are_explained(name, content, words):
    with pytest.raises(AppError, match=words):
        read(name, content)


def test_a_word_file_cannot_load_outside_text():
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr(
            "word/document.xml", '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>'
        )
    with pytest.raises(AppError, match="damaged"):
        read("a.docx", bad.getvalue())


def test_a_heading_is_not_part_of_the_bullet_above():
    wide = (
        "- Presented results for every one of the divisions, brands and regions to the full board"
    )
    page = f"{wide}\n- Reduced supply cost by 12% through a national purchasing program\nTerraFirma Medical, Nashville\n{wide}\nTERRAFIRMA MEDICAL"
    assert len(split_lines([page])) == 5


def test_wrapped_bullets_are_joined():
    lines = [line.text for line in split_lines([samples.TEXT])]
    assert len(lines) == len(samples.LINES) - 1
    assert lines[7].endswith("every quarter on the results of all divisions")
    assert [line.text for line in split_lines(["•\nSold a unit\nMedCo", "Page two"])] == [
        "- Sold a unit",
        "MedCo",
        "Page two",
    ]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        # The bullet's sentence is over, so a heading or a date starts a new line.
        (
            [
                "- Led a $40M refinancing and built a team of 25.",
                "Sample Foods Corp. - Vice President, Finance",
                "2010 - 2018",
            ],
            3,
        ),
        # Without a full stop, the dates give the heading away: on the next line, or on its own.
        (
            [
                "- Led a $40M refinancing and built a team of 25",
                "Sample Foods Corp. - Vice President, Finance",
                "2010 \u2013 2018",
            ],
            3,
        ),
        (
            [
                "- Led a $40M refinancing and built a team of 25",
                "Sample Foods Corp., Finance, Jan 2018 to Present",
            ],
            2,
        ),
        (
            [
                "- Led a $40M refinancing and built a team of 25",
                "Sample Foods Corp. - Vice President, Finance",
                "Jan 2010 - Mar 2018",
            ],
            3,
        ),
        # Real wraps are still joined, also after an abbreviation or before a year or a name.
        (
            [
                "- Led the sale of the diagnostics division to Acme Inc.",
                "and moved 40 people to the buyer",
            ],
            1,
        ),
        (
            [
                "- Led the sale of the whole diagnostics division in",
                "2018 to a private equity buyer",
            ],
            1,
        ),
        (["- Led the sale of the whole diagnostics division to", "Borealis Devices"], 1),
        (
            [
                "- Ran planning for every one of the divisions from",
                "2010 - 2018 across North America",
            ],
            1,
        ),
    ],
)
def test_a_job_heading_is_not_joined_to_the_bullet_above(rows, expected):
    assert len(split_lines(["\n".join(rows)])) == expected

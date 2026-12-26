"""Reading candidate lists from CSV and Excel files."""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import PurePath
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import ContactKind, ItemStatus, ListField, Relationship, TermKind
from candidatus.errors import AppError
from candidatus.models import Term
from candidatus.schemas import CandidateCreate, ContactIn, ImportOut, ListColumn, ListPreview
from candidatus.services import imports, parsing
from candidatus.text import normalize

_MEGABYTE = 1024 * 1024
_MAX_UNPACKED = 200 * _MEGABYTE
_MAX_COLUMNS = 200
_SAMPLES = 3
_SAMPLE_LENGTH = 80
_MAX_NOTE = 20_000

# Headings as people write them, after lower-casing and removing punctuation.
_HEADINGS: dict[ListField, str] = {
    ListField.FULL_NAME: "name|full name|candidate|candidate name|contact|contact name|person",
    ListField.FIRST_NAME: "first name|first|given name|firstname|forename",
    ListField.MIDDLE_NAME: "middle name|middle|middle initial",
    ListField.LAST_NAME: "last name|last|surname|family name|lastname",
    ListField.PREFERRED_NAME: "preferred name|nickname|goes by|known as",
    ListField.SUFFIX: "suffix",
    ListField.CURRENT_TITLE: "title|job title|current title|position|current position|role",
    ListField.CURRENT_EMPLOYER: "employer|current employer|company|current company|organization|"
    "organisation|firm|company name|account name",
    ListField.EMAIL: "email|e mail|email address|e mail address|work email|personal email|email 1|"
    "email 2|emails",
    ListField.PHONE: "phone|phone number|mobile|mobile phone|cell|cell phone|telephone|tel|"
    "work phone|home phone|business phone|phones",
    ListField.LINKEDIN: "linkedin|linkedin url|linkedin profile|linkedin link|url",
    ListField.WEBSITE: "website|web site|web page|homepage",
    ListField.LOCATION: "location|current location|address|city state",
    ListField.LOCATION_CITY: "city|town",
    ListField.LOCATION_STATE: "state|region|province|state region|state province",
    ListField.LOCATION_COUNTRY: "country",
    ListField.RELATIONSHIP_STATUS: "status|relationship|relationship status|candidate status",
    ListField.INDUSTRY: "industry|industries|sector|sectors",
    ListField.FUNCTION: "function|functions|department|discipline",
    ListField.EXECUTIVE_LEVEL: "level|levels|seniority|executive level",
    ListField.LEADERSHIP: "leadership|leadership experience",
    ListField.SKILL: "skill|skills|expertise|keywords",
    ListField.TAGS: "tag|tags|label|labels|category|categories",
    ListField.PROFILE_SUMMARY: "summary|profile|bio|biography|about",
    ListField.SOURCE: "source|lead source|candidate source|origin",
    ListField.NOTE: "note|notes|comment|comments|remarks",
}
_FIELD_OF = {
    heading: field for field, headings in _HEADINGS.items() for heading in headings.split("|")
}
# CANDIDATUS's own exports have these too; they say nothing about the person.
_IGNORED = {"id", "row", "no", "number", "owner", "last contact", "added", "archived"}

_NAMES = {ListField.FULL_NAME, ListField.FIRST_NAME, ListField.LAST_NAME}
_CONTACTS = {
    ListField.EMAIL: ContactKind.EMAIL,
    ListField.PHONE: ContactKind.PHONE,
    ListField.LINKEDIN: ContactKind.LINKEDIN,
    ListField.WEBSITE: ContactKind.WEBSITE,
}
_TERMS = {
    ListField.INDUSTRY: TermKind.INDUSTRY,
    ListField.FUNCTION: TermKind.FUNCTION,
    ListField.EXECUTIVE_LEVEL: TermKind.EXECUTIVE_LEVEL,
    ListField.LEADERSHIP: TermKind.LEADERSHIP,
}
_STATUSES = {
    **{status.value.replace("_", " "): status for status in Relationship},
    "active relationship": Relationship.ACTIVE,
    "passive candidate": Relationship.PASSIVE,
    "dnc": Relationship.DO_NOT_CONTACT,
}
_CREDENTIALS = {
    "jr", "sr", "ii", "iii", "iv", "phd", "md", "mba", "cpa", "cfa", "esq", "jd", "pe", "pmp",
}  # fmt: skip
_PARTICLES = {
    "al", "bin", "da", "das", "de", "del", "della", "den", "der", "di", "dos", "du", "el", "ibn",
    "la", "las", "le", "los", "st", "ten", "ter", "van", "von", "y",
}  # fmt: skip


@dataclass(frozen=True)
class Table:
    """The first sheet of a file. Rows are numbered as in the spreadsheet."""

    sheet: str | None
    sheets: int
    headings: list[str]
    rows: list[tuple[int, list[str]]]


# --- Opening files ------------------------------------------------------------


def _text(value: object) -> str:
    """Turn a cell into text, without the marks that spreadsheets add."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date() if not (value.hour or value.minute) else value
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # A phone number that Excel took for a number.
    text = str(value).replace("\0", "").strip()
    # Our own exports put a quote before text that could run as a formula.
    return text[1:] if re.match(r"'[=@+\-]", text) else text


def _decode(content: bytes) -> str:
    """Read text in the encodings that spreadsheet programs write."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _csv_rows(content: bytes) -> Iterator[list[str]]:
    """Read a CSV file separated by commas, semicolons or tabs."""
    text = _decode(content)
    first = next((line for line in text.splitlines() if line.strip()), "")
    separator = max(",;\t", key=first.count)
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=separator):
            yield [_text(cell) for cell in row]
    except csv.Error as error:
        raise AppError("This CSV file is damaged. Try saving it again.") from error


def _read(filename: str, content: bytes) -> Table:
    """Read the first sheet, stopping at the row limit."""
    limits = get_settings()
    if not content:
        raise AppError("This file is empty.")
    if len(content) > limits.resumes.max_megabytes * _MEGABYTE:
        raise AppError(f"This file is larger than {limits.resumes.max_megabytes} MB.")
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise AppError("Older Excel files (.xls) are not supported. Save it as XLSX or CSV first.")
    if not content.startswith(b"PK"):
        if PurePath(filename).suffix.lower() not in {".csv", ".tsv", ".txt"}:
            raise AppError("Choose a CSV or Excel (XLSX) file.")
        return _table(None, 1, _csv_rows(content))
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if "xl/workbook.xml" not in archive.namelist():
                raise AppError("Choose a CSV or Excel (XLSX) file.")
            if sum(entry.file_size for entry in archive.infolist()) > _MAX_UNPACKED:
                raise AppError("This spreadsheet is too large. Split it into parts.")
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        cells = ([_text(cell) for cell in row] for row in sheet.iter_rows(values_only=True))
        return _table(sheet.title, len(book.worksheets), cells)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, IndexError) as error:
        raise AppError("This spreadsheet could not be opened. Try saving it again.") from error


def _table(sheet: str | None, sheets: int, lines: Iterable[list[str]]) -> Table:
    """Split lines into headings and rows, leaving out empty ones."""
    most = get_settings().imports.max_rows
    headings: list[str] = []
    rows: list[tuple[int, list[str]]] = []
    for number, line in enumerate(lines, start=1):
        if not any(line):
            continue
        if not headings:
            headings = line
            while headings and not headings[-1]:
                headings.pop()
            if len(headings) > _MAX_COLUMNS:
                raise AppError(f"This spreadsheet has more than {_MAX_COLUMNS} columns.")
            continue
        if len(rows) >= most:
            raise AppError(f"This spreadsheet has more than {most:,} rows. Split it into parts.")
        rows.append((number, (line + [""] * len(headings))[: len(headings)]))
    if not rows:
        raise AppError("This file needs a row of headings with at least one person below it.")
    return Table(sheet, sheets, headings, rows)


def _guess(heading: str) -> ListField:
    """Work out where a column goes from its heading."""
    plain = " ".join(re.findall(r"[a-z0-9]+", normalize(heading)))
    if not plain or plain in _IGNORED:
        return ListField.IGNORE
    # Nothing is dropped without being asked, so an unknown column is kept as a note.
    return _FIELD_OF.get(plain, ListField.NOTE)


def preview(actor: Actor, filename: str, content: bytes) -> ListPreview:
    """Show what a spreadsheet holds, without saving anything.

    Args:
        actor: The signed-in person.
        filename: The file's name.
        content: The whole file.

    Returns:
        Its columns, with examples and the best guess of where each one goes.
    """
    actor.require(Permission.EDIT)
    table = _read(filename, content)
    columns = []
    for place, heading in enumerate(table.headings):
        values = (row[place] for _, row in table.rows)
        samples = [value[:_SAMPLE_LENGTH] for value in dict.fromkeys(values) if value]
        columns.append(
            ListColumn(
                name=heading or f"Column {place + 1}",
                samples=samples[:_SAMPLES],
                field=_guess(heading) if samples else ListField.IGNORE,
            )
        )
    return ListPreview(
        sheet=table.sheet, sheets=table.sheets, rows=len(table.rows), columns=columns
    )


# --- From cells to people -----------------------------------------------------


def _split_name(full: str) -> dict[str, str]:
    """Split a full name written as "First Last" or "Last, First"."""
    before, _, after = (part.strip() for part in full.partition(","))
    suffixes = [word for word in re.split(r"[\s,]+", after) if word]
    if after and any(word.lower().replace(".", "") not in _CREDENTIALS for word in suffixes):
        words, last = after.split(), before
        found = {"first_name": words[0], "middle_name": " ".join(words[1:]), "last_name": last}
        return {name: value for name, value in found.items() if value}
    words = before.split()
    ending = suffixes
    while len(words) > 1 and words[-1].lower().replace(".", "") in _CREDENTIALS:
        ending = [words.pop(), *ending]
    if len(words) == 1:
        return {"last_name": words[0]}
    start = len(words) - 1
    while start > 1 and words[start - 1].lower() in _PARTICLES:
        start -= 1
    found = {
        "first_name": words[0],
        "middle_name": " ".join(words[1:start]),
        "last_name": " ".join(words[start:]),
        "suffix": " ".join(ending),
    }
    return {name: value for name, value in found.items() if value}


class _Row:
    """Collects the cells of one row into a candidate."""

    def __init__(self, terms: dict[tuple[TermKind, str], Term]) -> None:
        """Start empty.

        Args:
            terms: Categories by list and normalized name.
        """
        self._terms = terms
        self.values: dict[str, Any] = {
            "contacts": [], "tags": [], "skills": [], "term_ids": [],
            "relationship_status": Relationship.UNREVIEWED,
        }  # fmt: skip
        self.notes: list[str] = []

    def add(self, field: ListField, heading: str, cell: str) -> None:
        """Put one cell where it belongs. Whatever does not fit is kept as a note.

        Args:
            field: Where the column goes.
            heading: The column's heading.
            cell: What the cell says.
        """
        if not cell or field is ListField.IGNORE:
            return
        rest = cell
        if field in _CONTACTS:
            rest = self._contacts(_CONTACTS[field], cell)
        elif field in _TERMS:
            rest = self._categories(_TERMS[field], cell)
        elif field in {ListField.SKILL, ListField.TAGS}:
            name = "skills" if field is ListField.SKILL else "tags"
            self.values[name] += [
                part for part in map(str.strip, re.split(r"[;,|\n]", cell)) if part
            ]
            rest = ""
        elif field is ListField.RELATIONSHIP_STATUS:
            status = _STATUSES.get(normalize(cell))
            if status:
                self.values["relationship_status"], rest = status, ""
        elif field is not ListField.NOTE:
            rest = self._simple(field, cell)
        if rest:
            self.notes.append(f"{heading}: {rest}")

    def _simple(self, field: ListField, cell: str) -> str:
        """Fill text boxes. A box that is already filled is not overwritten."""
        if field is ListField.FULL_NAME:
            parts = _split_name(cell)
        elif field is ListField.LOCATION:
            names = ("location_city", "location_state", "location_country")
            places = [part.strip() for part in cell.split(",") if part.strip()]
            if len(places) > len(names):
                return cell
            parts = dict(zip(names, places, strict=False))
        else:
            parts = {field.value: cell}
        free = {name: value for name, value in parts.items() if name not in self.values}
        self.values |= free
        # A separate first-name column repeats the full name; that is not worth a note.
        if field is ListField.FULL_NAME or free.keys() == parts.keys():
            return ""
        return "" if all(self.values[name] == value for name, value in parts.items()) else cell

    def _contacts(self, kind: ContactKind, cell: str) -> str:
        """Add contact details, and return the ones that are not valid."""
        pattern = r"[;,\s]+" if kind is not ContactKind.PHONE else r"[;,\n|]|\s/\s"
        wrong = []
        for part in filter(None, map(str.strip, re.split(pattern, cell))):
            try:
                self.values["contacts"].append(ContactIn(kind=kind, value=part))
            except ValidationError:
                wrong.append(part)
        return ", ".join(wrong)

    def _categories(self, kind: TermKind, cell: str) -> str:
        """Add categories from the lists in Settings, and return the names that are not there."""
        whole = self._terms.get((kind, normalize(cell)))
        parts = [cell] if whole else [part.strip() for part in re.split(r"[;,|\n]", cell)]
        missing = []
        for part in filter(None, parts):
            term = self._terms.get((kind, normalize(part)))
            if term is None:
                missing.append(part)
            elif term.id not in self.values["term_ids"]:
                self.values["term_ids"].append(term.id)
        return ", ".join(missing)

    def build(self) -> CandidateCreate:
        """Check the row.

        Returns:
            The candidate to add.

        Raises:
            AppError: If something in the row cannot be saved.
        """
        named = any(self.values.get(name) for name in ("first_name", "last_name", "preferred_name"))
        if not named:
            raise AppError("There is no name in this row.")
        note = "\n".join(self.notes)[:_MAX_NOTE] or None
        try:
            return CandidateCreate(**self.values, note=note)
        except ValidationError as error:
            first = error.errors()[0]
            field = str(first["loc"][0]).replace("_", " ") if first["loc"] else "row"
            message = str(first["msg"]).removeprefix("Value error, ")
            raise AppError(f"{field.capitalize()}: {message}") from error


def add(
    db: Session, actor: Actor, filename: str, content: bytes, fields: list[ListField]
) -> ImportOut:
    """Put every row of a spreadsheet in line to become a candidate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        filename: The file's name.
        content: The whole file.
        fields: Where each column goes, in the order of the columns.

    Returns:
        The new batch.

    Raises:
        AppError: If the columns do not fit the file, or none of them holds a name.
    """
    actor.require(Permission.EDIT)
    table = _read(filename, content)
    if len(fields) != len(table.headings):
        raise AppError("The columns do not match this file. Choose it again.")
    if not _NAMES & set(fields):
        raise AppError("Choose which column holds the name.")
    terms = {(term.kind, term.normalized_name): term for term in parsing.load_terms(db)}
    rows: list[dict[str, Any]] = []
    for number, cells in table.rows:
        row = _Row(terms)
        # Separate name columns are more exact than a full name, so they go first.
        for place in sorted(range(len(fields)), key=lambda at: fields[at] is ListField.FULL_NAME):
            row.add(fields[place], table.headings[place] or f"Column {place + 1}", cells[place])
        item: dict[str, Any] = {"position": number, "filename": f"Row {number}"}
        try:
            data = row.build().model_dump(mode="json", exclude_unset=True)
            item |= {"status": ItemStatus.WAITING, "data": data}
        except AppError as error:
            item |= {"status": ItemStatus.REFUSED, "error": str(error)}
        rows.append(item)
    return imports.add_rows(db, actor, PurePath(filename.replace("\\", "/")).name, rows)

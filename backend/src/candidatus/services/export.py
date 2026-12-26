"""Exporting a candidate list to CSV or Excel."""

import codecs
import csv
import re
from collections.abc import Iterator
from datetime import UTC, date
from tempfile import SpooledTemporaryFile
from typing import IO, cast, get_args

from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import ContactKind, TermKind
from candidatus.errors import AppError
from candidatus.models import Candidate, CandidateTerm
from candidatus.schemas import CandidateFilters, ExportField, ExportRequest
from candidatus.services import audit
from candidatus.services.search import build, last_contact

_BATCH = 500
_IN_MEMORY = 5_000_000
_TERMS = {
    "industries": TermKind.INDUSTRY,
    "functions": TermKind.FUNCTION,
    "levels": TermKind.EXECUTIVE_LEVEL,
    "leadership": TermKind.LEADERSHIP,
    "skills": TermKind.SKILL,
}
_CONTACTS = {
    "email": ContactKind.EMAIL,
    "phone": ContactKind.PHONE,
    "linkedin": ContactKind.LINKEDIN,
}


def _safe(value: str) -> str:
    """Stop spreadsheet programs from running text as a formula.

    Phone numbers such as +1 404 555 0100 stay as they are.
    """
    risky = value.startswith(("=", "@", "\t", "\r", "+", "-"))
    return f"'{value}" if risky and not re.fullmatch(r"[+-][\d\s().-]*", value) else value


def _cells(person: Candidate, contacted: date | None) -> dict[str, str]:
    """Collect every exportable value for one candidate."""
    values: dict[str, str | None] = {
        "name": person.display_name,
        "title": person.current_title,
        "employer": person.current_employer,
        "city": person.location_city,
        "state": person.location_state,
        "country": person.location_country,
        "status": person.relationship_status.replace("_", " ").capitalize(),
        "education": "; ".join(
            ", ".join(part for part in (row.degree, row.field_of_study, row.institution) if part)
            for row in person.education
        ),
        "tags": "; ".join(tag.name for tag in person.tags),
        "owner": person.owner.name if person.owner else None,
        "source": person.source,
        "last_contact": contacted.isoformat() if contacted else None,
        "added": person.created_at.astimezone(UTC).date().isoformat(),
        "archived": "Yes" if person.archived_at else "No",
    }
    for field, kind in _CONTACTS.items():
        values[field] = "; ".join(row.value for row in person.contacts if row.kind == kind)
    for field, term_kind in _TERMS.items():
        names = (link.term.name for link in person.terms if link.term.kind == term_kind)
        values[field] = "; ".join(sorted(names))
    return {field: _safe(value or "") for field, value in values.items()}


def _rows(db: Session, actor: Actor, request: ExportRequest) -> Iterator[list[str]]:
    """Read the list a batch at a time, starting with the headings."""
    fields = [name for name in get_args(ExportField) if name in request.fields]
    yield [name.replace("_", " ").capitalize() for name in fields]
    query = build(db, actor, request)
    limit = get_settings().export.max_rows
    if (db.scalar(select(func.count()).select_from(query.subquery())) or 0) > limit:
        raise AppError(f"That is more than {limit:,} candidates. Add filters and try again.")
    query = query.add_columns(last_contact()).options(
        joinedload(Candidate.owner),
        selectinload(Candidate.contacts),
        selectinload(Candidate.education),
        selectinload(Candidate.terms).joinedload(CandidateTerm.term),
        selectinload(Candidate.tags),
    )
    for batch in db.execute(query.execution_options(yield_per=_BATCH)).partitions():
        for row in batch:
            person, contacted = cast(tuple[Candidate, date | None], row)
            cells = _cells(person, contacted)
            yield [cells[field] for field in fields]


def write(db: Session, actor: Actor, request: ExportRequest) -> IO[bytes]:
    """Export the candidates that match some filters.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        request: Filters, columns and file format.

    Returns:
        An open file, ready to read from the start.
    """
    actor.require(Permission.EXPORT)
    file = SpooledTemporaryFile(max_size=_IN_MEMORY)  # noqa: SIM115 - the response closes it
    count = -1  # The headings are not a candidate.
    if request.format == "xlsx":
        book = Workbook(write_only=True)
        sheet = book.create_sheet("Candidates")
        sheet.freeze_panes = "A2"
        for count, row in enumerate(_rows(db, actor, request)):  # noqa: B007
            sheet.append(row)
        book.save(file)
    else:
        file.write(codecs.BOM_UTF8)  # Without it, Excel misreads accents.
        text = codecs.getwriter("utf-8")(file)
        writer = csv.writer(text)
        for count, row in enumerate(_rows(db, actor, request)):  # noqa: B007
            writer.writerow(row)
    used = request.model_dump(
        mode="json", exclude_defaults=True, include=set(CandidateFilters.model_fields)
    )
    changes = {"candidates": count, "format": request.format, "filters": sorted(used)}
    audit.record(db, actor, "exported", "candidate_list", changes=changes)
    file.seek(0)
    return file

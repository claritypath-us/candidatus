"""Keeping the search text in step with each candidate."""

from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from sqlalchemy import ColumnElement, cast, delete, func, literal_column, select
from sqlalchemy.dialects.postgresql import REGCONFIG, insert
from sqlalchemy.orm import Session, selectinload

from candidatus.config import get_settings
from candidatus.enums import Visibility
from candidatus.models import (
    Candidate,
    CandidateSearch,
    CandidateTerm,
    Document,
    Note,
    Term,
)
from candidatus.services import identity
from candidatus.text import fold

_BATCH = 200


def _vector(parts: Iterable[str | None], weight: Literal["A", "B", "C", "D"]) -> ColumnElement[str]:
    """Build a weighted search vector from pieces of text."""
    text = fold("\n".join(part for part in parts if part))
    language = cast(get_settings().search.language, REGCONFIG)
    return func.setweight(func.to_tsvector(language, text), literal_column(f"'{weight}'"))


def reindex(db: Session, candidate_ids: Iterable[UUID]) -> None:
    """Rebuild the search text for some candidates.

    Call this after every change to a candidate, in the same transaction.

    Args:
        db: The current transaction.
        candidate_ids: Whose text to rebuild.
    """
    ids = list(candidate_ids)
    for start in range(0, len(ids), _BATCH):
        _reindex_batch(db, ids[start : start + _BATCH])


def _reindex_batch(db: Session, ids: list[UUID]) -> None:
    """Rebuild the search text for a few candidates."""
    db.flush()
    candidates = db.scalars(
        select(Candidate)
        .where(Candidate.id.in_(ids))
        .options(
            selectinload(Candidate.contacts),
            selectinload(Candidate.positions),
            selectinload(Candidate.education),
            selectinload(Candidate.terms).joinedload(CandidateTerm.term),
            selectinload(Candidate.tags),
        )
        .execution_options(populate_existing=True)
    ).all()
    # A record that was merged into another is kept, but must not be found.
    hidden = [person.id for person in candidates if person.merged_into_id]
    db.execute(delete(CandidateSearch).where(CandidateSearch.candidate_id.in_(hidden)))
    candidates = [person for person in candidates if not person.merged_into_id]
    identity.save_candidates(db, ids, candidates)
    notes: dict[UUID, list[Note]] = {}
    for note in db.scalars(select(Note).where(Note.candidate_id.in_(ids))):
        notes.setdefault(note.candidate_id, []).append(note)
    resumes: dict[UUID, list[str]] = {}
    texts = select(Document.candidate_id, Document.text).where(Document.candidate_id.in_(ids))
    for candidate_id, text in db.execute(texts):
        if candidate_id and text:
            resumes.setdefault(candidate_id, []).append(text)
    job_terms = {
        term_id
        for candidate in candidates
        for job in candidate.positions
        for term_id in (job.industry_id, job.function_id)
        if term_id
    }
    names = {term.id: term.name for term in db.scalars(select(Term).where(Term.id.in_(job_terms)))}
    for candidate in candidates:
        _write(db, candidate, notes.get(candidate.id, []), resumes.get(candidate.id, []), names)


def _write(
    db: Session,
    person: Candidate,
    notes: list[Note],
    resumes: list[str],
    names: dict[UUID, str],
) -> None:
    """Store one candidate's search text."""
    jobs = person.positions
    identity = [
        person.first_name, person.middle_name, person.last_name, person.preferred_name,
        person.current_title, person.current_employer,
        *(contact.value for contact in person.contacts),
    ]  # fmt: skip
    career = [
        *(text for job in jobs for text in (job.title, job.employer)),
        *(names[key] for job in jobs for key in (job.industry_id, job.function_id) if key),
        *(link.term.name for link in person.terms),
        *(tag.name for tag in person.tags),
    ]
    detail = [
        person.profile_summary, person.source, person.location_city, person.location_state,
        person.location_country, person.preferred_location,
    ]  # fmt: skip
    for job in jobs:
        detail += [
            job.responsibilities, job.achievements, job.location,
            job.pnl_responsibility, job.geographic_scope,
        ]  # fmt: skip
    for entry in person.education:
        detail += [entry.institution, entry.degree, entry.field_of_study]
    team = [note.content for note in notes if note.visibility == Visibility.TEAM]
    restricted = [note.content for note in notes if note.visibility != Visibility.TEAM]
    values = {
        "team_text": _vector(identity, "A")
        .op("||")(_vector(career, "B"))
        .op("||")(_vector(detail, "C"))
        .op("||")(_vector([*team, *resumes], "D")),
        "restricted_text": _vector(restricted, "D"),
    }
    db.execute(
        insert(CandidateSearch)
        .values(candidate_id=person.id, **values)
        .on_conflict_do_update(index_elements=[CandidateSearch.candidate_id], set_=values)
    )

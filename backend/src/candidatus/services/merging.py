"""Joining two records of one person, and separating them again.

The other record stays in the database exactly as it was, hidden behind the one that is kept. Its
details are copied; its notes, logged contact and resumes move.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from candidatus.access import Actor, Permission
from candidatus.enums import ChangeSource
from candidatus.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from candidatus.models import (
    Candidate,
    CandidateMerge,
    Document,
    Education,
    ImportItem,
    Interaction,
    Note,
    Position,
)
from candidatus.schemas import CandidateUpdate, EducationIn, PositionIn
from candidatus.services import audit, candidates, slates
from candidatus.services.index import reindex
from candidatus.text import normalize

Entry = Position | Education

_ENTRIES: dict[str, type[Entry]] = {"positions": Position, "education": Education}
_MOVES: dict[str, InstrumentedAttribute[UUID] | InstrumentedAttribute[UUID | None]] = {
    "notes": Note.candidate_id,
    "interactions": Interaction.candidate_id,
    "documents": Document.candidate_id,
    "waiting_documents": Document.target_id,
    "import_items": ImportItem.candidate_id,
}
_LISTS = ("contacts", "tags", "skills", "term_ids")
_DATES = ("start_date", "end_date", "is_current")


def _lock(db: Session, ids: Sequence[UUID]) -> None:
    """Make other merges of the same people wait their turn."""
    db.execute(
        select(Candidate.id).where(Candidate.id.in_(ids)).order_by(Candidate.id).with_for_update()
    )


def merge(db: Session, actor: Actor, kept_id: UUID, merged_id: UUID, take: set[str]) -> None:
    """Merge one record into another, which keeps its id. Only the owner of both may.

    Otherwise a merge could hide a colleague's record, or show private details to everyone.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        kept_id: The record to keep.
        merged_id: The record that becomes part of it.
        take: Fields for which the other record's value is better.

    Raises:
        AppError: If both ids are the same.
        ForbiddenError: If one of them belongs to someone else.
    """
    actor.require(Permission.ARCHIVE)
    if kept_id == merged_id:
        raise AppError("Choose two different profiles.")
    _lock(db, [kept_id, merged_id])
    merger = replace(actor, source=ChangeSource.MERGE)
    other = candidates.get(db, actor, merged_id)
    kept = candidates.get(db, actor, kept_id)
    for person in (other, kept):
        if not actor.owns(person):
            raise ForbiddenError(
                f"{person.display_name} belongs to {person.owner.name}. "
                "Only someone who owns both profiles can merge them."
            )
    found = candidates.as_update(other)
    before = candidates.as_update(kept).model_dump(mode="json")
    changed = candidates.fill(kept, found, take)
    after = changed.model_dump(mode="json", include=set(changed.model_fields_set))
    if changed.model_fields_set:
        candidates.change(db, merger, kept_id, changed)
        kept = candidates.get(db, actor, kept_id)
        _keep_origins(kept, other)

    record: dict[str, Any] = {
        "fields": {name: [before[name], after[name]] for name in after if name not in _LISTS},
        "lists": {
            name: [value for value in after[name] if value not in before[name]]
            for name in after
            if name in _LISTS
        },
        "added": {
            "positions": _copy(db, kept_id, kept.positions, other.positions),
            "education": _copy(db, kept_id, kept.education, other.education),
        },
        "filled": _fill_entries(kept.positions, other.positions)
        | _fill_entries(kept.education, other.education),
        "moved": {name: _move(db, name, merged_id, kept_id) for name in _MOVES},
        "slates": slates.merge(db, kept_id, merged_id),
    }
    other.merged_into_id = kept_id
    kept.updated_at = datetime.now(UTC)
    joined = CandidateMerge(
        kept_id=kept_id,
        merged_id=merged_id,
        record=record,
        merged_by=actor.user.id,
        request_id=actor.request_id,
    )
    db.add(joined)
    db.flush()
    counts = {
        **{name: [None, len(ids)] for name, ids in record["added"].items() if ids},
        **{
            name: [None, len(record["moved"][name])]
            for name in ("interactions", "documents")  # A count of notes could reveal hidden ones.
            if record["moved"][name]
        },
    }
    audit.record(
        db, merger, "merged", "candidate",
        entity_id=merged_id, candidate_id=kept_id,
        changes={"merged_record": [None, other.display_name], **counts},
    )  # fmt: skip
    reindex(db, [kept_id, merged_id])


def _keep_origins(kept: Candidate, other: Candidate) -> None:
    """Copy where each new contact detail and category came from, not just its value."""
    contacts = {(row.kind, row.value): row for row in other.contacts}
    for contact in kept.contacts:
        origin = contacts.get((contact.kind, contact.value))
        if origin and contact.source == ChangeSource.MERGE:
            contact.source, contact.verification = origin.source, origin.verification
    terms = {link.term_id: link for link in other.terms}
    for link in kept.terms:
        source = terms.get(link.term_id)
        if source and link.source == ChangeSource.MERGE:
            link.source, link.verification = source.source, source.verification


def _same(one: Entry, two: Entry) -> bool:
    """Say whether two entries describe the same job or qualification."""
    if isinstance(one, Position) and isinstance(two, Position):
        years = {row.start_date[:4] for row in (one, two) if row.start_date}
        same_job = normalize(one.title) == normalize(two.title) and normalize(
            one.employer
        ) == normalize(two.employer)
        return same_job and len(years) <= 1
    if isinstance(one, Education) and isinstance(two, Education):
        return all(
            normalize(getattr(one, name) or "") == normalize(getattr(two, name) or "")
            for name in ("degree", "institution")
        )
    return False


def _copy(db: Session, kept_id: UUID, mine: Sequence[Entry], theirs: Sequence[Entry]) -> list[str]:
    """Copy the entries that the kept record does not have yet."""
    copies = []
    for row in theirs:
        if any(_same(row, own) for own in mine):
            continue
        values = {column.key: getattr(row, column.key) for column in type(row).__table__.columns}
        copy = type(row)(**{**values, "id": uuid4(), "candidate_id": kept_id})
        db.add(copy)
        copies.append(str(copy.id))
    return copies


def _fill_entries(mine: Sequence[Entry], theirs: Sequence[Entry]) -> dict[str, Any]:
    """Fill gaps in entries that both records have. Dates are only taken together."""
    filled: dict[str, Any] = {}
    for own in mine:
        twin = next((row for row in theirs if _same(row, own)), None)
        if twin is None:
            continue
        schema = PositionIn if isinstance(own, Position) else EducationIn
        undated = not any(getattr(own, name, None) for name in _DATES)
        changes: dict[str, Any] = {}
        for name in schema.model_fields:
            old, new = getattr(own, name), getattr(twin, name)
            if new and not old and (undated or name not in _DATES):
                changes[name] = [old, str(new) if isinstance(new, UUID) else new]
                setattr(own, name, new)
        if changes:
            filled[str(own.id)] = changes
    return filled


def _move(db: Session, name: str, source: UUID, target: UUID) -> list[str]:
    """Hand everything of one kind to the other record."""
    column = _MOVES[name]
    table = column.class_
    moved = db.scalars(
        update(table).where(column == source).values({column: target}).returning(table.id)
    )
    return [str(row) for row in moved]


def undo(db: Session, actor: Actor, merge_id: UUID) -> UUID:
    """Separate two records again.

    What came from the other record goes back; anything changed or added since stays.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        merge_id: Which merge.

    Returns:
        The id of the record that was merged.

    Raises:
        NotFoundError: If there is no such merge.
        ForbiddenError: If the profile belongs to someone else.
        ConflictError: If it was undone already, or a later merge must be undone first.
    """
    actor.require(Permission.ARCHIVE)
    joined = db.get(CandidateMerge, merge_id)
    if joined is None:
        raise NotFoundError("That merge does not exist.")
    kept_id, merged_id = joined.kept_id, joined.merged_id
    _lock(db, [kept_id, merged_id])
    db.refresh(joined)
    if joined.undone_at:
        raise ConflictError("This merge has already been undone.")
    kept = candidates.get(db, actor, kept_id)
    if not actor.owns(kept):
        raise ForbiddenError(f"Only {kept.owner.name}, who owns this profile, can do this.")
    latest = db.scalar(
        select(CandidateMerge.id)
        .where(CandidateMerge.kept_id == kept_id, CandidateMerge.undone_at.is_(None))
        .order_by(CandidateMerge.merged_at.desc())
        .limit(1)
    )
    if latest != merge_id:
        raise ConflictError("Another profile was merged in later. Undo that merge first.")

    merger = replace(actor, source=ChangeSource.MERGE)
    record = joined.record
    other = db.get_one(Candidate, merged_id)
    other.merged_into_id = None
    _restore_entries(db, record)
    for name, ids in record["moved"].items():
        column = _MOVES[name]
        db.execute(
            update(column.class_)
            .where(column.class_.id.in_([UUID(one) for one in ids]), column == kept_id)
            .values({column: merged_id})
        )
    if "slates" in record:  # Merges from before there were slates have none.
        slates.separate(db, kept_id, merged_id, record["slates"])
    changed = _without(kept, record)
    if changed.model_fields_set:
        candidates.change(db, merger, kept_id, changed)
    joined.undone_at = datetime.now(UTC)
    joined.undo_request_id = actor.request_id
    for one, two in ((kept_id, merged_id), (merged_id, kept_id)):
        audit.record(db, merger, "separated", "candidate", entity_id=two, candidate_id=one)
    reindex(db, [kept_id, merged_id])
    return merged_id


def _restore_entries(db: Session, record: dict[str, Any]) -> None:
    """Remove copied jobs and education, and empty the gaps that were filled."""
    for name, ids in record["added"].items():
        model = _ENTRIES[name]
        db.execute(delete(model).where(model.id.in_([UUID(one) for one in ids])))
    for row_id, changes in record["filled"].items():
        row = db.get(Position, UUID(row_id)) or db.get(Education, UUID(row_id))
        for field, (old, new) in changes.items() if row else ():
            now = getattr(row, field)
            if (str(now) if isinstance(now, UUID) else now) == new:
                setattr(row, field, old)


def _without(kept: Candidate, record: dict[str, Any]) -> CandidateUpdate:
    """Work out the kept record's values without the other record."""
    now = candidates.as_update(kept)
    plain = now.model_dump(mode="json")
    result: dict[str, Any] = {
        name: old for name, (old, new) in record["fields"].items() if plain[name] == new
    }
    for name, added in record["lists"].items():
        left = [value for value in plain[name] if value not in added]
        if left != plain[name]:
            result[name] = left
    return CandidateUpdate.model_validate(result)

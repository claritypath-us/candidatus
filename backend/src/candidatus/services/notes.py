"""Notes, logged contact and the history of a candidate."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from candidatus.access import Actor, Permission
from candidatus.enums import Role, Visibility
from candidatus.errors import ForbiddenError, NotFoundError
from candidatus.models import AuditEntry, Candidate, Interaction, Note
from candidatus.schemas import (
    ChangeOut,
    History,
    InteractionIn,
    InteractionOut,
    NoteIn,
    NoteOut,
)
from candidatus.services import audit, identity, related
from candidatus.services.index import reindex

_MAX_CHANGES = 500


def _check_visibility(actor: Actor, visibility: Visibility) -> None:
    """Let only people who can read restricted notes write them."""
    if visibility == Visibility.RESTRICTED:
        actor.require(Permission.RESTRICTED_NOTES)


def add(db: Session, actor: Actor, candidate_id: UUID, data: NoteIn) -> UUID:
    """Add a note.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who it is about.
        data: The note.

    Returns:
        The note's id.
    """
    actor.require(Permission.EDIT)
    _check_visibility(actor, data.visibility)
    actor.allow(db.get(Candidate, candidate_id), edit=True)
    note = Note(candidate_id=candidate_id, created_by=actor.user.id, **data.model_dump())
    db.add(note)
    db.flush()
    _record(db, actor, note, "added")
    return note.id


def edit(db: Session, actor: Actor, note_id: UUID, data: NoteIn) -> None:
    """Change a note. Only its author or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        note_id: Which note.
        data: The new content.
    """
    note = _own_note(db, actor, note_id)
    _check_visibility(actor, data.visibility)
    was_restricted = note.visibility == Visibility.RESTRICTED
    for field, value in data.model_dump().items():
        setattr(note, field, value)
    note.updated_at = datetime.now(UTC)
    _record(db, actor, note, "updated", restricted=was_restricted)


def remove(db: Session, actor: Actor, note_id: UUID) -> None:
    """Delete a note. Only its author or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        note_id: Which note.
    """
    note = _own_note(db, actor, note_id)
    db.delete(note)
    _record(db, actor, note, "removed")


def _own_note(db: Session, actor: Actor, note_id: UUID) -> Note:
    """Find a note this person may change."""
    actor.require(Permission.EDIT)
    note = db.get(Note, note_id)
    hidden = note is not None and (
        note.visibility == Visibility.RESTRICTED and not actor.can(Permission.RESTRICTED_NOTES)
    )
    if note is None or hidden:
        raise NotFoundError("That note does not exist.")
    actor.allow(db.get(Candidate, note.candidate_id), edit=True)
    if note.created_by != actor.user.id and actor.user.role != Role.ADMIN:
        raise ForbiddenError("Only the author can change this note.")
    return note


def _record(
    db: Session, actor: Actor, note: Note, action: str, *, restricted: bool = False
) -> None:
    """Log that a note changed, without its text, and update the search text."""
    audit.record(
        db, actor, action, "note",
        entity_id=note.id, candidate_id=note.candidate_id,
        restricted=restricted or note.visibility == Visibility.RESTRICTED,
    )  # fmt: skip
    reindex(db, [note.candidate_id])


def log_interaction(db: Session, actor: Actor, candidate_id: UUID, data: InteractionIn) -> UUID:
    """Log a call, email, meeting or other contact.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who it was with.
        data: What happened.

    Returns:
        The entry's id.
    """
    actor.allow(db.get(Candidate, candidate_id), edit=True)
    row = Interaction(candidate_id=candidate_id, created_by=actor.user.id, **data.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, actor, "logged", "interaction", entity_id=row.id, candidate_id=candidate_id)
    return row.id


def remove_interaction(db: Session, actor: Actor, interaction_id: UUID) -> None:
    """Delete a logged contact. Only the person who logged it or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        interaction_id: Which one.

    Raises:
        NotFoundError: If there is none.
        ForbiddenError: If someone else logged it.
    """
    actor.require(Permission.EDIT)
    row = db.get(Interaction, interaction_id)
    if row is None:
        raise NotFoundError("That entry does not exist.")
    actor.allow(db.get(Candidate, row.candidate_id), edit=True)
    if row.created_by != actor.user.id and actor.user.role != Role.ADMIN:
        raise ForbiddenError("Only the person who logged this can remove it.")
    db.delete(row)
    audit.record(
        db, actor, "removed", "interaction", entity_id=row.id, candidate_id=row.candidate_id
    )


def visible_notes(db: Session, actor: Actor, candidate_id: UUID) -> list[NoteOut]:
    """List the notes this person may read, newest first.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Whose notes.

    Returns:
        The notes.
    """
    actor.allow(db.get(Candidate, candidate_id))
    query = select(Note).where(Note.candidate_id == candidate_id).options(joinedload(Note.author))
    if not actor.can(Permission.RESTRICTED_NOTES):
        query = query.where(Note.visibility == Visibility.TEAM)
    notes = [
        NoteOut.model_validate(note) for note in db.scalars(query.order_by(Note.created_at.desc()))
    ]
    files = related.files(db, "note_id", [note.id for note in notes])
    for note in notes:
        note.files = files.get(note.id, [])
    return notes


def history(db: Session, actor: Actor, candidate_id: UUID) -> History:
    """Collect notes, contact and changes for a candidate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Whose history.

    Returns:
        Everything this person may see; only the latest changes if there are very many.
    """
    actor.allow(db.get(Candidate, candidate_id))
    contact = [
        InteractionOut.model_validate(row)
        for row in db.scalars(
            select(Interaction)
            .where(Interaction.candidate_id == candidate_id)
            .options(joinedload(Interaction.author))
            .order_by(Interaction.occurred_on.desc(), Interaction.created_at.desc())
        )
    ]
    files = related.files(db, "interaction_id", [row.id for row in contact])
    for entry in contact:
        entry.files = files.get(entry.id, [])
    query = (
        select(AuditEntry)
        .where(AuditEntry.candidate_id.in_(identity.family(db, candidate_id)))
        .options(joinedload(AuditEntry.user))
        .order_by(AuditEntry.at.desc())
        .limit(_MAX_CHANGES)
    )
    if not actor.can(Permission.RESTRICTED_NOTES):
        query = query.where(AuditEntry.restricted.is_(False))
    return History(
        notes=visible_notes(db, actor, candidate_id),
        interactions=contact,
        changes=[
            ChangeOut(
                id=row.id,
                at=row.at,
                user=row.user.name if row.user else None,
                entity=row.entity,
                action=row.action,
                source=row.source,
                changes=row.changes,
            )
            for row in db.scalars(query)
        ],
    )

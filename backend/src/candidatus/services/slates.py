"""Slates: a position to fill, the candidates considered for it, and notes that stay with it.

A candidate on a slate is shown only to people who may open both the project and the candidate.
Nothing here is logged in a candidate's own history, because people who may open the candidate may
not know about the project.
"""

from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload, selectinload

from candidatus.access import Actor, Permission
from candidatus.enums import Role, Sharing, Stage, Visibility
from candidatus.errors import ForbiddenError, NotFoundError
from candidatus.models import (
    Candidate,
    CandidateShare,
    Project,
    Slate,
    SlateCandidate,
    SlateNote,
    User,
)
from candidatus.schemas import (
    Selection,
    SharingIn,
    SlateCandidateOut,
    SlateIn,
    SlateNoteIn,
    SlateNoteOut,
    SlateOut,
)
from candidatus.services import audit, projects, related, sharing

_ORDER = {stage: place for place, stage in enumerate(Stage)}


def find(db: Session, actor: Actor, slate_id: UUID, *, edit: bool = False) -> Slate:
    """Find a slate in a project that this person may open.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        slate_id: Which slate.
        edit: True if they want to change it or anything on it.

    Returns:
        The slate.

    Raises:
        NotFoundError: If there is none, or its project is private to someone else.
    """
    slate = db.get(Slate, slate_id)
    if slate is None:
        raise NotFoundError("That slate does not exist.")
    try:
        projects.find(db, actor, slate.project_id, edit=edit)
    except NotFoundError as error:
        raise NotFoundError("That slate does not exist.") from error
    return slate


def _find_entry(db: Session, actor: Actor, entry_id: UUID, *, edit: bool = False) -> SlateCandidate:
    """Find a candidate on a slate, if this person may open both."""
    entry = db.get(SlateCandidate, entry_id)
    if entry is None:
        raise NotFoundError("That candidate is not on this slate.")
    candidate = db.get_one(Candidate, entry.candidate_id)
    if candidate.merged_into_id or not actor.may_open(candidate):
        raise NotFoundError("That candidate is not on this slate.")
    find(db, actor, entry.slate_id, edit=edit)
    return entry


def _audience(record: Candidate | Project, users: Sequence[User]) -> set[UUID]:
    """Work out who may open a record while its owner is here."""
    if not record.owner.is_active:
        return set()
    groups = {share.group_id for share in record.shares}
    return {
        user.id
        for user in users
        if user.id == record.owner_id
        or record.sharing != Sharing.PRIVATE
        or any(group.id in groups for group in user.groups)
    }


def detail(db: Session, actor: Actor, slate_id: UUID) -> SlateOut:
    """Read a slate with its candidates, notes and files.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        slate_id: Which slate.

    Returns:
        Everything on it that this person may see.
    """
    db.flush()
    slate = find(db, actor, slate_id)
    project = projects.find(db, actor, slate.project_id)
    rows = db.execute(
        select(SlateCandidate, Candidate)
        .join(Candidate, Candidate.id == SlateCandidate.candidate_id)
        .where(
            SlateCandidate.slate_id == slate.id, Candidate.merged_into_id.is_(None), actor.sees()
        )
        .options(joinedload(Candidate.owner), selectinload(Candidate.shares))
        .execution_options(populate_existing=True)
    ).all()
    notes = _notes(db, actor, slate.id)
    elsewhere = related.slates(db, actor, [person.id for _, person in rows])
    users = db.scalars(
        select(User).where(User.is_active.is_(True)).options(selectinload(User.groups))
    ).all()
    audience = _audience(project, users)
    entries = [
        SlateCandidateOut(
            id=entry.id,
            candidate_id=person.id,
            display_name=person.display_name,
            current_title=person.current_title,
            current_employer=person.current_employer,
            relationship_status=person.relationship_status,
            stage=entry.stage,
            added_at=entry.added_at,
            is_mine=actor.owns(person),
            hidden_from=len(audience - _audience(person, users)) if actor.owns(person) else 0,
            elsewhere=[ref for ref in elsewhere.get(person.id, []) if ref.slate_id != slate.id],
            notes=notes.get(entry.id, []),
        )
        for entry, person in rows
    ]
    return SlateOut(
        id=slate.id,
        title=slate.title,
        role=slate.role,
        job_description=slate.job_description,
        project_id=project.id,
        project=project.name,
        is_closed=project.closed_at is not None,
        can_edit=actor.may_edit(project),
        files=related.files(db, "slate_id", [slate.id]).get(slate.id, []),
        notes=notes.get(None, []),
        candidates=sorted(
            entries, key=lambda one: (_ORDER[one.stage], one.display_name.casefold())
        ),
    )


def _notes(db: Session, actor: Actor, slate_id: UUID) -> dict[UUID | None, list[SlateNoteOut]]:
    """List the notes this person may read, by candidate on the slate, newest first."""
    query = (
        select(SlateNote)
        .where(SlateNote.slate_id == slate_id)
        .options(joinedload(SlateNote.author))
        .order_by(SlateNote.created_at.desc(), SlateNote.id)
    )
    if not actor.can(Permission.RESTRICTED_NOTES):
        query = query.where(SlateNote.visibility == Visibility.TEAM)
    rows = db.scalars(query).all()
    files = related.files(db, "slate_note_id", [row.id for row in rows])
    found: dict[UUID | None, list[SlateNoteOut]] = {}
    for row in rows:
        note = SlateNoteOut.model_validate(row)
        note.files = files.get(row.id, [])
        found.setdefault(row.slate_candidate_id, []).append(note)
    return found


def save(
    db: Session,
    actor: Actor,
    data: SlateIn,
    *,
    project_id: UUID | None = None,
    slate_id: UUID | None = None,
) -> UUID:
    """Create a slate in a project, or replace the details of one.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: The position.
        project_id: Where to create it.
        slate_id: Which slate to change instead.

    Returns:
        The slate's id.
    """
    values = data.model_dump()
    before: dict[str, Any] = {}
    if slate_id:
        slate = find(db, actor, slate_id, edit=True)
        before = {name: getattr(slate, name) for name in values}
        for name, value in values.items():
            setattr(slate, name, value)
    elif project_id:
        slate = Slate(**values, project_id=projects.find(db, actor, project_id, edit=True).id)
        db.add(slate)
    else:
        raise NotFoundError("That project does not exist.")
    db.flush()
    changes = audit.difference(before, values)
    if changes:
        action = "updated" if slate_id else "created"
        audit.record(db, actor, action, "slate", entity_id=slate.id, changes=changes)
    return slate.id


def remove(db: Session, actor: Actor, slate_id: UUID) -> None:
    """Delete a slate with its notes and files. Candidates stay.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        slate_id: Which slate.
    """
    slate = find(db, actor, slate_id, edit=True)
    title = slate.title
    db.delete(slate)
    audit.record(
        db, actor, "removed", "slate", entity_id=slate_id, changes={"title": [title, None]}
    )


# --- Candidates on a slate -----------------------------------------------------


def add(db: Session, actor: Actor, slate_id: UUID, candidates: Collection[UUID]) -> int:
    """Put candidates on a slate. Those already on it stay as they are.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        slate_id: Which slate.
        candidates: Candidates that they may open.

    Returns:
        How many were added.

    Raises:
        NotFoundError: If one of them does not exist or is private to someone else.
    """
    slate = find(db, actor, slate_id, edit=True)
    wanted = set(candidates)
    seen = db.scalar(
        select(func.count())
        .select_from(Candidate)
        .where(Candidate.id.in_(wanted), Candidate.merged_into_id.is_(None), actor.sees())
    )
    if seen != len(wanted):
        raise NotFoundError("That candidate does not exist.")
    added = db.scalars(
        insert(SlateCandidate)
        .values(
            [
                {"slate_id": slate.id, "candidate_id": one, "added_by": actor.user.id}
                for one in sorted(wanted)
            ]
        )
        .on_conflict_do_nothing()
        .returning(SlateCandidate.id)
    ).all()
    for entry in added:
        audit.record(db, actor, "added", "slate_candidate", entity_id=entry)
    return len(added)


def set_stage(db: Session, actor: Actor, entry_id: UUID, stage: Stage) -> UUID:
    """Change how far a candidate is on a slate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        entry_id: Which candidate on which slate.
        stage: The new stage.

    Returns:
        The slate's id.
    """
    entry = _find_entry(db, actor, entry_id, edit=True)
    if entry.stage != stage:
        changes = {"stage": [entry.stage, stage]}
        entry.stage = stage
        audit.record(db, actor, "updated", "slate_candidate", entity_id=entry.id, changes=changes)
    return entry.slate_id


def take_off(db: Session, actor: Actor, entry_id: UUID) -> UUID:
    """Take a candidate off a slate, with the notes about them there.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        entry_id: Which candidate on which slate.

    Returns:
        The slate's id.
    """
    entry = _find_entry(db, actor, entry_id, edit=True)
    slate_id = entry.slate_id
    db.delete(entry)
    audit.record(db, actor, "removed", "slate_candidate", entity_id=entry_id)
    return slate_id


def share_candidate(db: Session, actor: Actor, entry_id: UUID) -> UUID:
    """Let the people a project is shared with look at one of its candidates.

    Args:
        db: The current transaction.
        actor: The candidate's owner.
        entry_id: Which candidate on which slate.

    Returns:
        The slate's id.

    Raises:
        ForbiddenError: If the candidate belongs to someone else.
    """
    entry = _find_entry(db, actor, entry_id)
    person = db.scalars(
        select(Candidate)
        .where(Candidate.id == entry.candidate_id)
        .options(
            joinedload(Candidate.owner),
            selectinload(Candidate.shares).joinedload(CandidateShare.group),
        )
    ).one()
    if not actor.owns(person):
        raise ForbiddenError(f"Only {person.owner.name}, who owns this profile, can share it.")
    project = projects.find(db, actor, db.get_one(Slate, entry.slate_id).project_id)
    chosen = Selection(candidate_ids=[person.id])
    # An access level that is already there is never lowered.
    if project.sharing != Sharing.PRIVATE and person.sharing == Sharing.PRIVATE:
        sharing.share(db, actor, chosen, SharingIn(sharing=Sharing.VIEW))
    have = {row.group_id for row in person.shares}
    for row in project.shares:
        if row.group_id in actor.groups and row.group_id not in have:
            wanted = SharingIn(sharing=Sharing.VIEW, group_id=row.group_id)
            sharing.share(db, actor, chosen, wanted)
    return entry.slate_id


# --- Notes ---------------------------------------------------------------------


def _check_visibility(actor: Actor, visibility: Visibility) -> None:
    """Let only people who can read restricted notes write them."""
    if visibility == Visibility.RESTRICTED:
        actor.require(Permission.RESTRICTED_NOTES)


def add_note(
    db: Session, actor: Actor, data: SlateNoteIn, *, slate_id: UUID, entry_id: UUID | None = None
) -> UUID:
    """Write a note on a slate, or about one candidate there.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: The note.
        slate_id: Which slate.
        entry_id: Which candidate on it, if the note is about one.

    Returns:
        The note's id.

    Raises:
        NotFoundError: If the candidate is not on this slate.
    """
    slate = find(db, actor, slate_id, edit=True)
    _check_visibility(actor, data.visibility)
    if entry_id and _find_entry(db, actor, entry_id, edit=True).slate_id != slate.id:
        raise NotFoundError("That candidate is not on this slate.")
    note = SlateNote(
        **data.model_dump(),
        slate_id=slate.id,
        slate_candidate_id=entry_id,
        created_by=actor.user.id,
    )
    db.add(note)
    db.flush()
    _record(db, actor, note, "added")
    return note.id


def find_note(db: Session, actor: Actor, note_id: UUID, *, edit: bool = False) -> SlateNote:
    """Find a slate's note that this person may read, or change.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        note_id: Which note.
        edit: True to change it, which only its author or an administrator may.

    Returns:
        The note.

    Raises:
        NotFoundError: If there is none, or this person may not know about it.
        ForbiddenError: If someone else wrote it.
    """
    note = db.get(SlateNote, note_id)
    if note is None or (
        note.visibility == Visibility.RESTRICTED and not actor.can(Permission.RESTRICTED_NOTES)
    ):
        raise NotFoundError("That note does not exist.")
    if note.slate_candidate_id:
        _find_entry(db, actor, note.slate_candidate_id, edit=edit)
    else:
        find(db, actor, note.slate_id, edit=edit)
    if edit and note.created_by != actor.user.id and actor.user.role != Role.ADMIN:
        raise ForbiddenError("Only the author can change this note.")
    return note


def edit_note(db: Session, actor: Actor, note_id: UUID, data: SlateNoteIn) -> None:
    """Change a note. Only its author or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        note_id: Which note.
        data: The new content.
    """
    note = find_note(db, actor, note_id, edit=True)
    _check_visibility(actor, data.visibility)
    note.content, note.visibility = data.content, data.visibility
    note.updated_at = datetime.now(UTC)
    _record(db, actor, note, "updated")


def remove_note(db: Session, actor: Actor, note_id: UUID) -> None:
    """Delete a note and its files. Only its author or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        note_id: Which note.
    """
    note = find_note(db, actor, note_id, edit=True)
    db.delete(note)
    _record(db, actor, note, "removed")


def _record(db: Session, actor: Actor, note: SlateNote, action: str) -> None:
    """Log that a note changed, without its text."""
    audit.record(
        db, actor, action, "slate_note",
        entity_id=note.id, restricted=note.visibility == Visibility.RESTRICTED,
    )  # fmt: skip


# --- Merging two records of one person -----------------------------------------


def merge(db: Session, kept_id: UUID, merged_id: UUID) -> dict[str, Any]:
    """Hand a merged record's places on slates to the record that is kept.

    Where both are on one slate, the kept record's place stays and gets the other's notes.

    Args:
        db: The current transaction.
        kept_id: The record to keep.
        merged_id: The record that becomes part of it.

    Returns:
        What :func:`separate` needs to undo it.
    """
    places = {
        row.slate_id: row
        for row in db.scalars(select(SlateCandidate).where(SlateCandidate.candidate_id == kept_id))
    }
    moved: list[str] = []
    notes: list[list[str]] = []
    for row in db.scalars(select(SlateCandidate).where(SlateCandidate.candidate_id == merged_id)):
        place = places.get(row.slate_id)
        if place is None:
            row.candidate_id = kept_id
            moved.append(str(row.id))
            continue
        ids = db.scalars(
            update(SlateNote)
            .where(SlateNote.slate_candidate_id == row.id)
            .values(slate_candidate_id=place.id)
            .returning(SlateNote.id)
        )
        notes.extend([str(note), str(place.id), str(row.id)] for note in ids)
    db.flush()
    return {"places": moved, "notes": notes}


def separate(db: Session, kept_id: UUID, merged_id: UUID, record: dict[str, Any]) -> None:
    """Give places and notes back when a merge is undone.

    Args:
        db: The current transaction.
        kept_id: The record that was kept.
        merged_id: The record that becomes separate again.
        record: What :func:`merge` returned.
    """
    db.execute(
        update(SlateCandidate)
        .where(
            SlateCandidate.id.in_([UUID(one) for one in record["places"]]),
            SlateCandidate.candidate_id == kept_id,
        )
        .values(candidate_id=merged_id)
    )
    for note, now, before in record["notes"]:
        db.execute(
            update(SlateNote)
            .where(SlateNote.id == UUID(note), SlateNote.slate_candidate_id == UUID(now))
            .values(slate_candidate_id=UUID(before))
        )

"""Creating, changing and reading candidate records."""

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload, selectinload

from candidatus.access import Actor, Permission
from candidatus.enums import (
    CareerStatus,
    ChangeSource,
    ContactKind,
    InteractionType,
    Relationship,
    Relocation,
    Sharing,
    TermKind,
    Verification,
)
from candidatus.errors import AppError, NotFoundError
from candidatus.models import (
    AuditEntry,
    Candidate,
    CandidateMerge,
    CandidateShare,
    CandidateTerm,
    CandidateView,
    Contact,
    Education,
    Interaction,
    Position,
    Term,
)
from candidatus.schemas import (
    CandidateCreate,
    CandidateOut,
    CandidateUpdate,
    ContactIn,
    ContactOut,
    EducationIn,
    EducationOut,
    MergeOut,
    NoteIn,
    Person,
    PositionIn,
    PositionOut,
    ShareOut,
    TagOut,
    TermOut,
)
from candidatus.services import audit, identity, notes, related, terms
from candidatus.services.index import reindex
from candidatus.text import normalize, normalize_contact

_LISTS = {"contacts", "tags", "term_ids", "skills", "note"}
_CODES: dict[str, type[StrEnum]] = {
    "career_status": CareerStatus,
    "relocation": Relocation,
    "relationship_status": Relationship,
}
_REQUIRED = {"relationship_status", "contacts", "tags", "term_ids", "skills"}


def _origin(actor: Actor) -> dict[str, Any]:
    """Say where a fact came from. Someone checked each one, except those from a spreadsheet."""
    copied = actor.source is ChangeSource.IMPORT
    return {
        "source": actor.source,
        "verification": Verification.UNVERIFIED if copied else Verification.VERIFIED,
    }


def get(db: Session, actor: Actor, candidate_id: UUID, *, edit: bool = False) -> Candidate:
    """Find a candidate that this person may open.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: The candidate's id.
        edit: True if they want to change it.

    Returns:
        The candidate with everything on the profile loaded.
    """
    candidate = db.scalar(
        select(Candidate)
        .where(Candidate.id == candidate_id)
        .options(
            joinedload(Candidate.owner),
            joinedload(Candidate.creator),
            selectinload(Candidate.shares).joinedload(CandidateShare.group),
            selectinload(Candidate.contacts),
            selectinload(Candidate.positions),
            selectinload(Candidate.education),
            selectinload(Candidate.terms).joinedload(CandidateTerm.term),
            selectinload(Candidate.tags),
        )
        .execution_options(populate_existing=True)
    )
    return actor.allow(candidate, edit=edit)


def profile(db: Session, actor: Actor, candidate_id: UUID) -> CandidateOut:
    """Read a complete profile.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: The candidate's id.

    Returns:
        The profile as the API sends it.
    """
    db.flush()
    person = get(db, actor, candidate_id)
    simple = {
        name: getattr(person, name)
        for name in CandidateOut.model_fields
        if name in Candidate.__table__.columns
    }
    return CandidateOut(
        **simple,
        owner=Person.model_validate(person.owner),
        shares=[
            ShareOut(group_id=row.group_id, name=row.group.name, access=row.access)
            for row in sorted(person.shares, key=lambda row: row.group.name.casefold())
        ]
        if actor.owns(person) or actor.holds(person)
        else [],
        is_mine=actor.owns(person),
        is_held=not person.owner.is_active,
        can_edit=actor.may_edit(person),
        creator=Person.model_validate(person.creator) if person.creator else None,
        contacts=[ContactOut.model_validate(row) for row in person.contacts],
        positions=[PositionOut.model_validate(row) for row in person.positions],
        education=[EducationOut.model_validate(row) for row in person.education],
        terms=sorted(
            (TermOut.model_validate(link.term) for link in person.terms),
            key=lambda term: term.name.casefold(),
        ),
        tags=[TagOut.model_validate(tag) for tag in person.tags],
        last_contact_on=_last_contact(db, person.id),
        merges=_merges(db, person.id),
        slates=related.slates(db, actor, [person.id]).get(person.id, []),
    )


def _merges(db: Session, candidate_id: UUID) -> list[MergeOut]:
    """List the records that are merged into this one now, latest first."""
    rows = db.scalars(
        select(CandidateMerge)
        .where(CandidateMerge.kept_id == candidate_id, CandidateMerge.undone_at.is_(None))
        .options(joinedload(CandidateMerge.author), joinedload(CandidateMerge.merged))
        .order_by(CandidateMerge.merged_at.desc())
    )
    return [
        MergeOut(
            id=row.id,
            name=row.merged.display_name,
            merged_at=row.merged_at,
            merged_by=row.author.name,
            can_undo=place == 0,
        )
        for place, row in enumerate(rows)
    ]


def _last_contact(db: Session, candidate_id: UUID) -> date | None:
    """Find the date of the latest contact, not counting resumes received."""
    return db.scalar(
        select(func.max(Interaction.occurred_on)).where(
            Interaction.candidate_id == candidate_id,
            Interaction.interaction_type != InteractionType.RESUME_RECEIVED,
        )
    )


def _contact_key(item: ContactIn | Contact) -> tuple[str, str]:
    """Reduce a contact detail to what identifies it."""
    kind = ContactKind(item.kind)
    return kind.value, normalize_contact(kind, item.value)


def as_update(person: Candidate) -> CandidateUpdate:
    """Copy a saved record into the form that :func:`fill` takes.

    Args:
        person: A candidate with contacts, categories and tags loaded.

    Returns:
        Every value they have.
    """
    simple = {name: getattr(person, name) for name in CandidateUpdate.model_fields.keys() - _LISTS}
    for name, code in _CODES.items():
        simple[name] = code(simple[name]) if simple[name] else None
    return CandidateUpdate.model_construct(
        **simple,
        contacts=[
            ContactIn.model_construct(kind=ContactKind(row.kind), value=row.value)
            for row in person.contacts
        ],
        tags=[tag.name for tag in person.tags],
        term_ids=[link.term_id for link in person.terms if link.term.kind != TermKind.SKILL],
        skills=[link.term.name for link in person.terms if link.term.kind == TermKind.SKILL],
    )


def fill(person: Candidate, found: CandidateUpdate, take: Iterable[str] = ()) -> CandidateUpdate:
    """Work out what another source adds to a candidate.

    Gaps are filled and lists are extended. A saved value is replaced only when asked, except that
    "do not contact" always wins.

    Args:
        person: The saved candidate, with contacts, categories and tags loaded.
        found: What the other source says.
        take: Fields to use from the other source even if the candidate has a value.

    Returns:
        Only the fields that change, for :func:`change`.
    """
    mine = as_update(person)
    result: dict[str, Any] = {}
    for name in CandidateUpdate.model_fields.keys() - _LISTS - {"relationship_status"}:
        new = getattr(found, name)
        if new is not None and (name in take or getattr(mine, name) is None):
            result[name] = new
    if found.relationship_status == Relationship.DO_NOT_CONTACT or (
        "relationship_status" in take and mine.relationship_status != Relationship.DO_NOT_CONTACT
    ):
        result["relationship_status"] = found.relationship_status
    known = {_contact_key(item) for item in mine.contacts}
    added = [item for item in found.contacts if _contact_key(item) not in known]
    if added:
        result["contacts"] = [*mine.contacts, *added]
    for name in ("tags", "skills"):
        have = {normalize(value) for value in getattr(mine, name)}
        extra = [value for value in getattr(found, name) if normalize(value) not in have]
        if extra:
            result[name] = [*getattr(mine, name), *extra]
    if extra_terms := set(found.term_ids) - set(mine.term_ids):
        result["term_ids"] = [*mine.term_ids, *extra_terms]
    return CandidateUpdate.model_construct(set(result), **result)


def note_view(db: Session, actor: Actor, candidate_id: UUID) -> None:
    """Remember that this person opened this candidate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who they opened.
    """
    statement = insert(CandidateView).values(user_id=actor.user.id, candidate_id=candidate_id)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[CandidateView.user_id, CandidateView.candidate_id],
            set_={"viewed_at": func.now()},
        )
    )


def create(db: Session, actor: Actor, data: CandidateCreate) -> UUID:
    """Add a candidate. It belongs to the person who adds it.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: The new record.

    Returns:
        The candidate's permanent id.
    """
    actor.require(Permission.EDIT)
    values = data.model_dump(exclude=_LISTS)
    group = actor.user.default_group_id
    level = Sharing(actor.user.default_sharing)
    values |= {"owner_id": actor.user.id, "sharing": Sharing.PRIVATE if group else level}
    candidate = Candidate(**values, created_by=actor.user.id, display_name="", normalized_name="")
    _set_names(candidate)
    if group in actor.groups and level != Sharing.PRIVATE:
        candidate.shares = [CandidateShare(group_id=group, access=level)]
    db.add(candidate)
    db.flush()
    changes = audit.difference({}, values)
    changes |= _save_lists(db, actor, candidate, data, set(_LISTS))
    audit.record(
        db, actor, "created", "candidate",
        entity_id=candidate.id, candidate_id=candidate.id, changes=changes,
    )  # fmt: skip
    if data.note:
        notes.add(db, actor, candidate.id, NoteIn(content=data.note))
    reindex(db, [candidate.id])
    return candidate.id


def change(db: Session, actor: Actor, candidate_id: UUID, data: CandidateUpdate) -> None:
    """Change some fields of a candidate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who to change.
        data: Only the fields that were sent are changed.

    Raises:
        AppError: If a required field is cleared.
    """
    actor.require(Permission.EDIT)
    candidate = get(db, actor, candidate_id, edit=True)
    sent = data.model_fields_set
    for field in sent & _REQUIRED:
        if getattr(data, field) is None:
            raise AppError(f"{field} cannot be empty.")
    after = {field: getattr(data, field) for field in sent - _LISTS}
    before = {field: getattr(candidate, field) for field in after}
    for field, value in after.items():
        setattr(candidate, field, value)
    _set_names(candidate)
    changes = audit.difference(before, after) | _save_lists(db, actor, candidate, data, sent)
    if changes:
        _finish(db, actor, candidate, "updated", changes=changes)


def _set_names(candidate: Candidate) -> None:
    """Work out the name to show and the name to search by."""
    first = candidate.preferred_name or candidate.first_name
    if not (first or candidate.last_name):
        raise AppError("Enter a first or last name.")
    shown = [first, candidate.last_name, candidate.suffix]
    every = [
        candidate.first_name, candidate.preferred_name, candidate.middle_name, candidate.last_name,
    ]  # fmt: skip
    candidate.display_name = " ".join(part for part in shown if part)
    candidate.normalized_name = normalize(" ".join(part for part in every if part))


def _save_lists(
    db: Session, actor: Actor, candidate: Candidate, data: CandidateUpdate, sent: set[str]
) -> dict[str, list[Any]]:
    """Replace the contacts, tags, categories and skills that were sent."""
    changes: dict[str, list[Any]] = {}
    if "contacts" in sent:
        changes |= _save_contacts(db, actor, candidate, data.contacts)
    if "tags" in sent:
        before = sorted(tag.name for tag in candidate.tags)
        candidate.tags = terms.find_or_create_tags(db, data.tags)
        changes |= audit.difference(
            {"tags": before}, {"tags": sorted(tag.name for tag in candidate.tags)}
        )
    if "term_ids" in sent:
        wanted = set(data.term_ids)
        chosen = list(db.scalars(select(Term).where(Term.id.in_(wanted))))
        if len(chosen) != len(wanted) or any(term.kind == TermKind.SKILL for term in chosen):
            raise AppError("One of the chosen categories does not exist. Reload and try again.")
        changes |= _save_terms(actor, candidate, chosen, skills=False)
    if "skills" in sent:
        chosen = terms.find_or_create_skills(db, data.skills)
        changes |= _save_terms(actor, candidate, chosen, skills=True)
    return changes


def _save_contacts(
    db: Session, actor: Actor, candidate: Candidate, contacts: list[ContactIn]
) -> dict[str, list[Any]]:
    """Replace the contact list, keeping rows that did not change."""
    before = [f"{row.kind}: {row.value}" for row in candidate.contacts]
    existing = {(row.kind, row.value): row for row in candidate.contacts}
    seen: set[tuple[str, str]] = set()
    kept: list[Contact] = []
    for item in contacts:
        key = (item.kind.value, normalize_contact(item.kind, item.value))
        if key in seen:
            continue
        seen.add(key)
        row = existing.get((item.kind, item.value)) or Contact(
            kind=item.kind, value=item.value, normalized_value=key[1], **_origin(actor)
        )
        row.position = len(kept)
        kept.append(row)
    candidate.contacts = kept
    db.flush()
    return audit.difference(
        {"contacts": before}, {"contacts": [f"{row.kind}: {row.value}" for row in kept]}
    )


def _save_terms(
    actor: Actor, candidate: Candidate, chosen: list[Term], *, skills: bool
) -> dict[str, list[Any]]:
    """Replace either the skills or every other category."""
    current = {
        link.term_id: link
        for link in candidate.terms
        if (link.term.kind == TermKind.SKILL) == skills
    }
    wanted = {term.id: term for term in chosen}
    before = sorted(link.term.name for link in current.values())
    for term_id, link in current.items():
        if term_id not in wanted:
            candidate.terms.remove(link)
    for term_id, term in wanted.items():
        if term_id not in current:
            candidate.terms.append(CandidateTerm(term=term, term_id=term_id, **_origin(actor)))
    field = "skills" if skills else "categories"
    return audit.difference({field: before}, {field: sorted(term.name for term in chosen)})


def _finish(
    db: Session,
    actor: Actor,
    candidate: Candidate,
    action: str,
    *,
    entity: str = "candidate",
    entity_id: UUID | None = None,
    changes: dict[str, Any] | None = None,
) -> None:
    """Stamp, record and reindex after a change."""
    candidate.updated_at = datetime.now(UTC)
    audit.record(
        db, actor, action, entity,
        entity_id=entity_id or candidate.id, candidate_id=candidate.id, changes=changes,
    )  # fmt: skip
    reindex(db, [candidate.id])


def set_archived(db: Session, actor: Actor, candidate_id: UUID, *, archived: bool) -> None:
    """Archive a candidate, or bring one back. Nothing is removed.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who.
        archived: True to archive.
    """
    actor.require(Permission.ARCHIVE)
    candidate = get(db, actor, candidate_id, edit=True)
    if bool(candidate.archived_at) == archived:
        return
    candidate.archived_at = datetime.now(UTC) if archived else None
    action = "archived" if archived else "restored"
    _finish(db, actor, candidate, action)


def mark_verified(db: Session, actor: Actor, candidate_id: UUID) -> None:
    """Record that a person has just checked this profile.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who.
    """
    actor.require(Permission.EDIT)
    candidate = get(db, actor, candidate_id, edit=True)
    candidate.last_verified_at = datetime.now(UTC)
    _finish(db, actor, candidate, "verified")


def erase(db: Session, actor: Actor, candidate_id: UUID) -> None:
    """Permanently delete a candidate, for a privacy request.

    The log keeps the fact of the deletion but loses every personal value.

    Args:
        db: The current transaction.
        actor: The owner, or an administrator who can open it.
        candidate_id: Who.
    """
    if not actor.owns(get(db, actor, candidate_id)):
        actor.require(Permission.DELETE)
    everyone = identity.family(db, candidate_id)
    # A merge that was undone copied values into the other person's log.
    merges = db.scalars(
        select(CandidateMerge).where(
            or_(CandidateMerge.kept_id.in_(everyone), CandidateMerge.merged_id.in_(everyone))
        )
    )
    requests = {name for row in merges for name in (row.request_id, row.undo_request_id) if name}
    db.execute(
        update(AuditEntry)
        .where(or_(AuditEntry.candidate_id.in_(everyone), AuditEntry.request_id.in_(requests)))
        .values(changes={})
    )
    db.execute(delete(Candidate).where(Candidate.id == candidate_id))
    audit.record(
        db, actor, "erased", "candidate", entity_id=candidate_id, candidate_id=candidate_id
    )


# --- Career history and education --------------------------------------------

_TERM_FIELDS = {
    "function_id": TermKind.FUNCTION,
    "industry_id": TermKind.INDUSTRY,
    "ownership_id": TermKind.OWNERSHIP,
}


def _check_position_terms(db: Session, data: PositionIn) -> None:
    """Make sure each chosen category comes from the right list."""
    for field, kind in _TERM_FIELDS.items():
        term_id = getattr(data, field)
        term = db.get(Term, term_id) if term_id else None
        if term_id and (term is None or term.kind != kind):
            raise AppError("One of the chosen categories does not exist. Reload and try again.")


def _readable(db: Session, values: Mapping[str, Any]) -> dict[str, Any]:
    """Replace category ids with names, so the change log can be read."""
    result = dict(values)
    for field in _TERM_FIELDS.keys() & values.keys():
        term = db.get(Term, values[field]) if values[field] else None
        result[field.removesuffix("_id")] = term.name if term else None
        del result[field]
    return result


def save_entry(
    db: Session,
    actor: Actor,
    candidate_id: UUID,
    data: PositionIn | EducationIn,
    entry_id: UUID | None = None,
    *,
    sync_current: bool = True,
) -> None:
    """Add or replace a job or an education entry.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who it belongs to.
        data: The entry.
        entry_id: The entry to replace, or None to add one.
        sync_current: Whether a current job also becomes the candidate's current title
            and employer.
    """
    actor.require(Permission.EDIT)
    candidate = get(db, actor, candidate_id, edit=True)
    values = data.model_dump()
    row: Position | Education
    model: type[Position] | type[Education] = Education
    entity = "education"
    if isinstance(data, PositionIn):
        _check_position_terms(db, data)
        model, entity = Position, "position"
    before: dict[str, Any] = {}
    if entry_id is None:
        row = model(candidate_id=candidate_id, **values, **_origin(actor))
        db.add(row)
    else:
        row = _find_entry(db, model, candidate_id, entry_id)
        before = {field: getattr(row, field) for field in values}
        for field, value in {**values, **_origin(actor)}.items():
            setattr(row, field, value)
    db.flush()
    changes = audit.difference(_readable(db, before), _readable(db, values))
    if not changes:
        return
    if isinstance(data, PositionIn) and data.is_current and sync_current:
        current = {"current_title": data.title, "current_employer": data.employer}
        changes |= audit.difference({f: getattr(candidate, f) for f in current}, current)
        candidate.current_title, candidate.current_employer = data.title, data.employer
    action = "updated" if entry_id else "added"
    _finish(db, actor, candidate, action, entity=entity, entity_id=row.id, changes=changes)


def remove_entry(
    db: Session,
    actor: Actor,
    candidate_id: UUID,
    model: type[Position] | type[Education],
    entry_id: UUID,
) -> None:
    """Remove a job or an education entry. The change log keeps its contents.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Who it belongs to.
        model: Which kind of entry.
        entry_id: The entry to remove.
    """
    actor.require(Permission.EDIT)
    candidate = get(db, actor, candidate_id, edit=True)
    row = _find_entry(db, model, candidate_id, entry_id)
    schema = PositionIn if model is Position else EducationIn
    values = {field: getattr(row, field) for field in schema.model_fields}
    db.delete(row)
    db.flush()
    entity = "position" if model is Position else "education"
    changes = audit.difference(_readable(db, values), {})
    _finish(db, actor, candidate, "removed", entity=entity, entity_id=entry_id, changes=changes)


def _find_entry(
    db: Session,
    model: type[Position] | type[Education],
    candidate_id: UUID,
    entry_id: UUID,
) -> Position | Education:
    """Find an entry, checking that it belongs to this candidate."""
    row = db.get(model, entry_id)
    if not isinstance(row, Position | Education) or row.candidate_id != candidate_id:
        raise NotFoundError("That entry does not exist.")
    return row

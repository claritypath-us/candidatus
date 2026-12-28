"""Who owns a candidate, who else may open it, and what happens when its owner leaves."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from candidatus.access import PERMISSIONS, Actor, Permission
from candidatus.enums import DocumentStatus, Role, Sharing
from candidatus.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from candidatus.models import Candidate, CandidateShare, Document, Group, ImportBatch, Project, User
from candidatus.schemas import DocumentOut, Held, Person, Selection, SharingIn
from candidatus.services import audit, auth, identity, search

_MOST = 10_000


def pick(db: Session, actor: Actor, chosen: Selection) -> list[Candidate]:
    """Find the candidates someone chose, all of which must be theirs, or held for them."""
    wanted = set(chosen.candidate_ids)
    query = select(Candidate).options(
        joinedload(Candidate.owner), selectinload(Candidate.shares).joinedload(CandidateShare.group)
    )
    if chosen.filters:
        # A search may also find what others share. Only this person's own part of it is meant.
        found = search.build(db, actor, chosen.filters).order_by(None).subquery()
        query = query.where(Candidate.id.in_(select(found.c.id)))
        if chosen.filters.scope != "held":
            query = query.where(Candidate.owner_id == actor.user.id)
    else:
        query = query.where(
            Candidate.id.in_(wanted), Candidate.merged_into_id.is_(None), actor.sees()
        )
    people = list(
        db.scalars(
            query.order_by(Candidate.id)
            .limit(_MOST + 1)
            .with_for_update(of=Candidate)
            .execution_options(populate_existing=True)
        )
    )
    if len(people) > _MOST:
        raise AppError(f"That is more than {_MOST:,} candidates. Choose fewer at a time.")
    if wanted and len(people) != len(wanted):
        raise NotFoundError("That candidate does not exist.")
    for person in people:
        if not (actor.owns(person) or actor.holds(person)):
            raise ForbiddenError(f"Only {person.owner.name}, who owns this profile, can do this.")
    return people


def share(db: Session, actor: Actor, chosen: Selection, wanted: SharingIn) -> int:
    """Let a group, or everyone who can sign in, see or edit candidates, or stop that.

    Args:
        db: The current transaction.
        actor: The owner.
        chosen: Which candidates.
        wanted: The group, if not everyone, and what they may do.

    Returns:
        How many candidates changed.

    Raises:
        ForbiddenError: If the owner is not in the group, or has left.
        NotFoundError: If the group does not exist.
    """
    actor.require(Permission.EDIT)
    people = pick(db, actor, chosen)
    if any(not actor.owns(person) for person in people):
        raise ForbiddenError("Give this candidate to someone first. Its owner has left.")
    group = db.get(Group, wanted.group_id) if wanted.group_id else None
    # Taking a group away again works even for someone who has left it.
    if wanted.group_id and (
        group is None or (group.id not in actor.groups and wanted.sharing != Sharing.PRIVATE)
    ):
        raise NotFoundError("You are not in that group.")
    changed = 0
    for person in people:
        if group:
            changed += _share_with(db, actor, person, group, wanted.sharing)
        elif person.sharing != wanted.sharing:
            changes = {"sharing": [person.sharing, wanted.sharing]}
            person.sharing = wanted.sharing
            _record(db, actor, "updated", person.id, changes)
            changed += 1
    db.flush()
    return changed


def _share_with(
    db: Session, actor: Actor, person: Candidate, group: Group, access: Sharing
) -> bool:
    """Set what one group may do with one candidate. Says whether that changed anything."""
    row = next((row for row in person.shares if row.group_id == group.id), None)
    before = row.access if row else Sharing.PRIVATE
    if before == access:
        return False
    if access == Sharing.PRIVATE and row:
        person.shares.remove(row)
    elif row:
        row.access = access
    else:
        person.shares.append(CandidateShare(group_id=group.id, access=access))
    _record(db, actor, "updated", person.id, {f"sharing with {group.name}": [before, access]})
    return True


def _record(
    db: Session,
    actor: Actor,
    action: str,
    candidate_id: UUID,
    changes: Mapping[str, Sequence[object]],
) -> None:
    """Log a change on a candidate's own history."""
    audit.record(
        db, actor, action, "candidate",
        entity_id=candidate_id, candidate_id=candidate_id, changes=dict(changes),
    )  # fmt: skip


def new_owner(db: Session, user_id: UUID) -> User:
    """Find someone who can look after candidates and projects.

    Args:
        db: The current transaction.
        user_id: Who was chosen.

    Returns:
        The person.

    Raises:
        AppError: If they cannot sign in or edit.
    """
    user = db.get(User, user_id)
    if user is None or not user.is_active or Permission.EDIT not in PERMISSIONS[Role(user.role)]:
        raise AppError("Choose someone who can sign in and edit candidates.")
    return user


def transfer(db: Session, actor: Actor, chosen: Selection, user_id: UUID) -> int:
    """Make someone else the owner. Groups the candidates are shared with keep their access.

    Owners can give away their own candidates, and administrators those in the holding area.

    Args:
        db: The current transaction.
        actor: The owner until now, or an administrator.
        chosen: Which candidates.
        user_id: The new owner.

    Returns:
        How many candidates changed owner.
    """
    actor.require(Permission.EDIT)
    owner = new_owner(db, user_id)
    people = [person for person in pick(db, actor, chosen) if person.owner_id != owner.id]
    return _give(db, actor, people, owner)


def _give(db: Session, actor: Actor, people: Iterable[Candidate], owner: User) -> int:
    """Change the owner of candidates and of everything merged into them."""
    names = {person.id: person.owner.name for person in people}
    family = {key for person in names for key in identity.family(db, person)}
    db.execute(update(Candidate).where(Candidate.id.in_(family)).values(owner_id=owner.id))
    for person, before in names.items():
        _record(db, actor, "transferred", person, {"owner": [before, owner.name]})
    return len(names)


# --- The holding area ----------------------------------------------------------


def _count(db: Session, person: Any, rows: Select[UUID]) -> dict[UUID, int]:  # noqa: ANN401
    """Count rows per person."""
    found = db.execute(rows.add_columns(func.count()).group_by(person))
    return {row[0]: row[1] for row in found}


def holding(db: Session, actor: Actor) -> list[Held]:
    """List what people whose access is off still own.

    Args:
        db: The current transaction.
        actor: The administrator.

    Returns:
        One entry per person who left something behind, by name.
    """
    actor.require(Permission.MANAGE_USERS)
    owned = _count(
        db, Candidate.owner_id, select(Candidate.owner_id).where(Candidate.merged_into_id.is_(None))
    )
    batches = _count(db, ImportBatch.created_by, select(ImportBatch.created_by))
    projects = _count(db, Project.owner_id, select(Project.owner_id))
    result = []
    for user in db.scalars(select(User).where(User.is_active.is_(False)).order_by(User.name)):
        waiting = db.scalars(
            select(Document)
            .where(Document.uploaded_by == user.id, Document.status != DocumentStatus.DONE)
            .order_by(Document.uploaded_at.desc())
        )
        held = Held(
            owner=Person.model_validate(user),
            candidates=owned.get(user.id, 0),
            projects=projects.get(user.id, 0),
            imports=batches.get(user.id, 0),
            documents=[DocumentOut.model_validate(row) for row in waiting],
        )
        if held.candidates or held.projects or held.imports or held.documents:
            result.append(held)
    return result


def hand_over(db: Session, actor: Actor, from_id: UUID, to_id: UUID) -> int:
    """Give everything that belongs to someone who has left to someone else.

    Args:
        db: The current transaction.
        actor: The administrator.
        from_id: Who has left.
        to_id: Who looks after the candidates, projects, waiting resumes and imports from now on.

    Returns:
        How many candidates were handed over.

    Raises:
        ConflictError: If the person can still sign in.
    """
    actor.require(Permission.MANAGE_USERS)
    leaver = auth.get_user(db, from_id)
    if leaver.is_active:
        raise ConflictError(f"Turn off {leaver.name}'s access first.")
    owner = new_owner(db, to_id)
    people = db.scalars(
        select(Candidate)
        .where(Candidate.owner_id == from_id, Candidate.merged_into_id.is_(None))
        .options(joinedload(Candidate.owner))
        .with_for_update(of=Candidate)
    ).all()
    count = _give(db, actor, people, owner)
    db.execute(
        update(Document)
        .where(Document.uploaded_by == from_id, Document.status != DocumentStatus.DONE)
        .values(uploaded_by=to_id)
    )
    db.execute(
        update(ImportBatch).where(ImportBatch.created_by == from_id).values(created_by=to_id)
    )
    db.execute(update(Project).where(Project.owner_id == from_id).values(owner_id=to_id))
    audit.record(
        db, actor, "handed_over", "user", entity_id=from_id,
        changes={"owner": [leaver.name, owner.name], "candidates": [None, count]},
    )  # fmt: skip
    return count

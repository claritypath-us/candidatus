"""Who owns a candidate, and who else may open it."""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from candidatus.access import PERMISSIONS, Actor, Permission
from candidatus.enums import DocumentStatus, Role, Sharing
from candidatus.errors import AppError, ConflictError, ForbiddenError
from candidatus.models import Candidate, Document, ImportBatch, User
from candidatus.services import audit, auth, candidates, identity


def _own(db: Session, actor: Actor, candidate_id: UUID) -> Candidate:
    """Find a candidate that belongs to this person."""
    candidate = candidates.get(db, actor, candidate_id)
    if not actor.owns(candidate):
        raise ForbiddenError(f"Only {candidate.owner.name}, who owns this profile, can do this.")
    return candidate


def share(db: Session, actor: Actor, candidate_id: UUID, sharing: Sharing) -> None:
    """Let everyone who can sign in see or edit a candidate, or make it private again.

    Args:
        db: The current transaction.
        actor: The owner.
        candidate_id: Which candidate.
        sharing: Who else may open it.
    """
    candidate = _own(db, actor, candidate_id)
    changes = audit.difference({"sharing": candidate.sharing}, {"sharing": sharing})
    if changes:
        candidate.sharing = sharing
        audit.record(
            db, actor, "updated", "candidate",
            entity_id=candidate_id, candidate_id=candidate_id, changes=changes,
        )  # fmt: skip


def _new_owner(db: Session, user_id: UUID) -> User:
    """Find someone who can look after candidates."""
    user = db.get(User, user_id)
    if user is None or not user.is_active or Permission.EDIT not in PERMISSIONS[Role(user.role)]:
        raise AppError("Choose someone who can sign in and edit candidates.")
    return user


def give(db: Session, actor: Actor, candidate_id: UUID, user_id: UUID) -> None:
    """Make someone else the owner. If the candidate is private, the giver can no longer open it.

    Args:
        db: The current transaction.
        actor: The owner until now.
        candidate_id: Which candidate.
        user_id: The new owner.
    """
    candidate = _own(db, actor, candidate_id)
    owner = _new_owner(db, user_id)
    if owner.id == candidate.owner_id:
        return
    changes = {"owner": [candidate.owner.name, owner.name]}
    db.execute(
        update(Candidate)
        .where(Candidate.id.in_(identity.family(db, candidate_id)))
        .values(owner_id=owner.id)
    )
    audit.record(
        db, actor, "updated", "candidate",
        entity_id=candidate_id, candidate_id=candidate_id, changes=changes,
    )  # fmt: skip


def hand_over(db: Session, actor: Actor, from_id: UUID, to_id: UUID) -> int:
    """Give everything that belongs to someone who has left to someone else.

    Administrators cannot open private candidates, so this works only once the person's access is
    turned off, and it is logged on every candidate.

    Args:
        db: The current transaction.
        actor: The administrator.
        from_id: Who has left.
        to_id: Who looks after the candidates from now on.

    Returns:
        How many candidates were handed over.

    Raises:
        ConflictError: If the person can still sign in.
    """
    actor.require(Permission.MANAGE_USERS)
    leaver = auth.get_user(db, from_id)
    if leaver.is_active:
        raise ConflictError(f"Turn off {leaver.name}'s access first.")
    owner = _new_owner(db, to_id)
    moved = db.execute(
        update(Candidate)
        .where(Candidate.owner_id == from_id)
        .values(owner_id=to_id)
        .returning(Candidate.id, Candidate.merged_into_id)
    ).all()
    for candidate_id, merged_into in moved:
        if merged_into is None:
            audit.record(
                db, actor, "updated", "candidate",
                entity_id=candidate_id, candidate_id=candidate_id,
                changes={"owner": [leaver.name, owner.name]},
            )  # fmt: skip
    db.execute(
        update(Document)
        .where(Document.uploaded_by == from_id, Document.status != DocumentStatus.DONE)
        .values(uploaded_by=to_id)
    )
    db.execute(
        update(ImportBatch).where(ImportBatch.created_by == from_id).values(created_by=to_id)
    )
    count = sum(merged_into is None for _, merged_into in moved)
    audit.record(
        db, actor, "handed_over", "user", entity_id=from_id,
        changes={"owner": [leaver.name, owner.name], "candidates": [None, count]},
    )  # fmt: skip
    return count

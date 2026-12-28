"""Looking up what belongs to things a person may already see: their files, and their slates."""

from collections.abc import Collection
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from candidatus.access import Actor
from candidatus.models import Attachment, Project, Slate, SlateCandidate
from candidatus.schemas import AttachmentOut, SlateRef

Parent = Literal["note_id", "interaction_id", "slate_id", "slate_note_id"]


def files(db: Session, parent: Parent, ids: Collection[UUID]) -> dict[UUID, list[AttachmentOut]]:
    """List the files of things that this person may already see.

    Args:
        db: The current transaction.
        parent: What the files belong to.
        ids: Which ones.

    Returns:
        The files of each, oldest first. Things without files are left out.
    """
    found: dict[UUID, list[AttachmentOut]] = {}
    if not ids:
        return found
    column = getattr(Attachment, parent)
    rows = db.scalars(
        select(Attachment)
        .where(column.in_(ids))
        .order_by(Attachment.uploaded_at, Attachment.filename, Attachment.id)
    )
    for row in rows:
        found.setdefault(getattr(row, parent), []).append(AttachmentOut.model_validate(row))
    return found


def slates(db: Session, actor: Actor, candidates: Collection[UUID]) -> dict[UUID, list[SlateRef]]:
    """Say which slates candidates are on, leaving out projects this person may not open.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidates: Candidates they may open.

    Returns:
        The slates of each candidate, the latest first. Candidates on none are left out.
    """
    found: dict[UUID, list[SlateRef]] = {}
    if not candidates:
        return found
    rows = db.execute(
        select(SlateCandidate, Slate, Project)
        .join(Slate, Slate.id == SlateCandidate.slate_id)
        .join(Project, Project.id == Slate.project_id)
        .where(SlateCandidate.candidate_id.in_(candidates), actor.sees_project(held=False))
        .order_by(SlateCandidate.added_at.desc(), SlateCandidate.id)
    )
    for entry, slate, project in rows:
        found.setdefault(entry.candidate_id, []).append(
            SlateRef(
                slate_id=slate.id,
                title=slate.title,
                project_id=project.id,
                project=project.name,
                stage=entry.stage,
                is_closed=project.closed_at is not None,
            )
        )
    return found

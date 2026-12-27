"""Numbers and lists for the first screen."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from candidatus.access import Actor, Permission
from candidatus.enums import DocumentStatus, Relationship
from candidatus.models import AuditEntry, Candidate, CandidateView, Document
from candidatus.schemas import Activity, Dashboard, RecentCandidate

_LIST_SIZE = 8


def summary(db: Session, actor: Actor) -> Dashboard:
    """Collect the dashboard for one person.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        Totals, their recently opened candidates and the latest changes.
    """
    live = Candidate.archived_at.is_(None)
    review = Candidate.relationship_status.in_([Relationship.NEW, Relationship.UNREVIEWED])
    month_ago = datetime.now(UTC) - timedelta(days=30)
    total, needs_review, added, archived = db.execute(
        select(
            func.count(),
            func.count().filter(live, review),
            func.count().filter(Candidate.created_at >= month_ago),
            func.count().filter(Candidate.archived_at.is_not(None)),
        )
        .select_from(Candidate)
        .where(Candidate.merged_into_id.is_(None), actor.sees(held=False))
    ).one()
    waiting = db.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.status != DocumentStatus.DONE, Document.uploaded_by == actor.user.id)
    )
    viewed = db.execute(
        select(Candidate, CandidateView.viewed_at)
        .join(CandidateView, CandidateView.candidate_id == Candidate.id)
        .where(
            CandidateView.user_id == actor.user.id,
            Candidate.merged_into_id.is_(None),
            actor.sees(held=False),
        )
        .order_by(CandidateView.viewed_at.desc())
        .limit(_LIST_SIZE)
    )
    changes = (
        select(AuditEntry, Candidate.display_name)
        .join(Candidate, Candidate.id == AuditEntry.candidate_id)
        .where(actor.sees(held=False))
        .options(joinedload(AuditEntry.user))
        .order_by(AuditEntry.at.desc())
        .limit(_LIST_SIZE)
    )
    if not actor.can(Permission.RESTRICTED_NOTES):
        changes = changes.where(AuditEntry.restricted.is_(False))
    return Dashboard(
        total=total,
        needs_review=needs_review,
        added_last_30_days=added,
        archived=archived,
        resumes_waiting=(waiting or 0) if actor.can(Permission.EDIT) else 0,
        recently_viewed=[
            RecentCandidate(
                id=person.id,
                display_name=person.display_name,
                current_title=person.current_title,
                current_employer=person.current_employer,
                viewed_at=viewed_at,
            )
            for person, viewed_at in viewed
        ],
        activity=[
            Activity(
                id=entry.id,
                at=entry.at,
                user=entry.user.name if entry.user else None,
                candidate_id=entry.candidate_id,
                candidate_name=name,
                entity=entry.entity,
                action=entry.action,
            )
            for entry, name in db.execute(changes)
            if entry.candidate_id
        ],
    )

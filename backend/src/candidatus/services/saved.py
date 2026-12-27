"""Searches that people want to repeat. Each person sees only their own."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from candidatus.access import Actor
from candidatus.errors import AppError, NotFoundError
from candidatus.models import Candidate, SavedSearch
from candidatus.schemas import CandidateFilters, SavedSearchIn, SavedSearchOut
from candidatus.services import search

_MOST = 50


def listed(db: Session, actor: Actor) -> list[SavedSearchOut]:
    """List your saved searches by name, with how many candidates are new in each.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        The searches.
    """
    rows = db.scalars(
        select(SavedSearch)
        .where(SavedSearch.user_id == actor.user.id)
        .order_by(func.lower(SavedSearch.name), SavedSearch.id)
    ).all()
    return [_describe(db, actor, row) for row in rows]


def _describe(db: Session, actor: Actor, row: SavedSearch) -> SavedSearchOut:
    """Describe a saved search and count what was added since it was last opened."""
    filters = CandidateFilters.model_validate(row.filters)
    fresh = None
    if not filters.about:  # Counting by meaning would ask the AI every time the page opens.
        query = search.build(db, actor, filters).where(Candidate.created_at > row.opened_at)
        fresh = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    return SavedSearchOut(id=row.id, name=row.name, filters=filters, new=fresh)


def add(db: Session, actor: Actor, data: SavedSearchIn) -> SavedSearchOut:
    """Save a search.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: Its name and filters.

    Returns:
        The saved search.

    Raises:
        AppError: If there are too many already.
    """
    count = select(func.count()).where(SavedSearch.user_id == actor.user.id)
    if (db.scalar(count) or 0) >= _MOST:
        raise AppError(f"You can save {_MOST} searches. Delete one first.")
    filters = data.filters.model_dump(mode="json", exclude_defaults=True)
    row = SavedSearch(user_id=actor.user.id, name=data.name, filters=filters)
    db.add(row)
    db.flush()
    db.refresh(row)
    return _describe(db, actor, row)


def _own(db: Session, actor: Actor, search_id: UUID) -> SavedSearch:
    """Find one of this person's searches."""
    row = db.get(SavedSearch, search_id)
    if row is None or row.user_id != actor.user.id:
        raise NotFoundError("That saved search does not exist.")
    return row


def opened(db: Session, actor: Actor, search_id: UUID) -> None:
    """Start counting new candidates from now.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        search_id: Which search.
    """
    _own(db, actor, search_id).opened_at = datetime.now(UTC)


def remove(db: Session, actor: Actor, search_id: UUID) -> None:
    """Delete a saved search.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        search_id: Which search.
    """
    db.delete(_own(db, actor, search_id))

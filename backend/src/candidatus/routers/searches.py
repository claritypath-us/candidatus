"""Questions in plain language, saved searches, and the names of companies and schools."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from candidatus import schemas
from candidatus.deps import Db, Me
from candidatus.enums import OrganizationKind
from candidatus.services import meaning, organizations, questions, saved

router = APIRouter(tags=["Searching"])


@router.get("/search/meaning")
def get_meaning(db: Db, _: Me) -> schemas.MeaningStatus:
    """Whether searching by meaning is on, and which model does it."""
    return meaning.status(db)


@router.post("/search/understand")
def understand(db: Db, _: Me, data: schemas.Question) -> schemas.Understood:
    """Turn a question into filters. Nothing is searched yet."""
    return questions.understand(db, data.question)


@router.get("/searches")
def list_searches(db: Db, actor: Me) -> list[schemas.SavedSearchOut]:
    """Your saved searches, with how many candidates are new in each."""
    return saved.listed(db, actor)


@router.post("/searches", status_code=201)
def save_search(db: Db, actor: Me, data: schemas.SavedSearchIn) -> schemas.SavedSearchOut:
    """Save a search under a name."""
    return saved.add(db, actor, data)


@router.post("/searches/{search_id}/opened", status_code=204)
def open_search(db: Db, actor: Me, search_id: UUID) -> None:
    """Record that you looked, so new candidates are counted from now."""
    saved.opened(db, actor, search_id)


@router.delete("/searches/{search_id}", status_code=204)
def remove_search(db: Db, actor: Me, search_id: UUID) -> None:
    """Delete one of your saved searches."""
    saved.remove(db, actor, search_id)


@router.get("/organizations")
def list_organizations(
    db: Db,
    actor: Me,
    kind: OrganizationKind,
    q: Annotated[str | None, Query(max_length=300)] = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
) -> schemas.OrganizationPage:
    """Companies or schools of candidates you may open, and names that may be the same."""
    return organizations.page(db, actor, kind, q, page)


@router.post("/organizations/different", status_code=204)
def mark_organizations_different(db: Db, actor: Me, data: schemas.TwoOrganizations) -> None:
    """Record that two similar names are different, so they are not suggested again."""
    organizations.mark_different(db, actor, data.first_id, data.second_id)


@router.post("/organizations/join", status_code=204)
def join_organizations(db: Db, actor: Me, data: schemas.TwoOrganizations) -> None:
    """Treat two names as one company or school in searches. Profiles keep their wording."""
    organizations.join(db, actor, data.first_id, data.second_id)


@router.post("/organizations/{organization_id}/separate", status_code=204)
def separate_organization(db: Db, actor: Me, organization_id: UUID) -> None:
    """Undo joining: every name stands for itself again."""
    organizations.separate(db, actor, organization_id)

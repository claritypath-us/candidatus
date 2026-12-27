"""Categories, skills and tags."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from candidatus import schemas
from candidatus.deps import Db, Me
from candidatus.models import Term
from candidatus.services import terms

router = APIRouter(tags=["Lists"])


@router.get("/terms")
def list_terms(db: Db, _: Me) -> list[schemas.TermOut]:
    """List every category and skill, including hidden ones."""
    query = select(Term).order_by(Term.kind, func.lower(Term.name))
    return [schemas.TermOut.model_validate(term) for term in db.scalars(query)]


@router.post("/terms", status_code=201)
def create_term(db: Db, actor: Me, data: schemas.TermCreate) -> schemas.TermOut:
    """Add an entry to a list."""
    return schemas.TermOut.model_validate(terms.create(db, actor, data))


@router.patch("/terms/{term_id}")
def update_term(db: Db, actor: Me, term_id: UUID, data: schemas.TermUpdate) -> schemas.TermOut:
    """Rename an entry, or hide it from new choices. Candidates that have it keep it."""
    return schemas.TermOut.model_validate(terms.update(db, actor, term_id, data))


@router.get("/tags")
def list_tags(db: Db, actor: Me) -> list[schemas.TagOut]:
    """List the tags on candidates that you may open."""
    return [schemas.TagOut.model_validate(tag) for tag in terms.visible_tags(db, actor)]


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(db: Db, actor: Me, tag_id: UUID) -> None:
    """Remove a tag from every candidate that you may change."""
    terms.delete_tag(db, actor, tag_id)

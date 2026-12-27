"""People who can sign in."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from candidatus import schemas
from candidatus.access import Permission
from candidatus.deps import Db, Me
from candidatus.models import User
from candidatus.services import auth, sharing

router = APIRouter(tags=["People"])


@router.get("/people")
def list_people(db: Db, _: Me) -> list[schemas.Person]:
    """List names, for choosing an owner."""
    return [schemas.Person.model_validate(u) for u in db.scalars(select(User).order_by(User.name))]


@router.get("/users")
def list_users(db: Db, actor: Me) -> list[schemas.UserOut]:
    """List accounts. Administrators only."""
    actor.require(Permission.MANAGE_USERS)
    return auth.people(db)


@router.post("/users", status_code=201)
def create_user(db: Db, actor: Me, data: schemas.UserCreate) -> schemas.UserOut:
    """Invite a person. They sign in with the Google account that has this address."""
    actor.require(Permission.MANAGE_USERS)
    return auth.person(db, auth.create_user(db, actor, data).id)


@router.patch("/users/{user_id}")
def update_user(db: Db, actor: Me, user_id: UUID, data: schemas.UserUpdate) -> schemas.UserOut:
    """Change a person's name or role, or turn their account on or off."""
    return auth.person(db, auth.update_user(db, actor, user_id, data).id)


@router.post("/users/{user_id}/hand-over")
def hand_over(db: Db, actor: Me, user_id: UUID, data: schemas.OwnerIn) -> schemas.HandedOver:
    """Give all candidates of someone whose access is off to someone else."""
    return schemas.HandedOver(candidates=sharing.hand_over(db, actor, user_id, data.owner_id))

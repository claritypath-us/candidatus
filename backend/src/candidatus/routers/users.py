"""People who can sign in."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from candidatus import schemas
from candidatus.access import Permission
from candidatus.deps import Db, Me
from candidatus.models import User
from candidatus.services import auth

router = APIRouter(tags=["People"])


def _out(user: User) -> schemas.UserOut:
    """Describe a person to an administrator."""
    return schemas.UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        has_password=user.password_hash is not None,
    )


@router.get("/people")
def list_people(db: Db, _: Me) -> list[schemas.Person]:
    """List names, for choosing an owner."""
    return [schemas.Person.model_validate(u) for u in db.scalars(select(User).order_by(User.name))]


@router.get("/users")
def list_users(db: Db, actor: Me) -> list[schemas.UserOut]:
    """List accounts. Administrators only."""
    actor.require(Permission.MANAGE_USERS)
    return [_out(user) for user in db.scalars(select(User).order_by(User.name))]


@router.post("/users", status_code=201)
def create_user(db: Db, actor: Me, data: schemas.UserCreate) -> schemas.UserOut:
    """Add a person. Make them a password link next, so they can sign in."""
    actor.require(Permission.MANAGE_USERS)
    return _out(auth.create_user(db, actor, data))


@router.patch("/users/{user_id}")
def update_user(db: Db, actor: Me, user_id: UUID, data: schemas.UserUpdate) -> schemas.UserOut:
    """Change a person's name or role, or turn their account on or off."""
    return _out(auth.update_user(db, actor, user_id, data))


@router.post("/users/{user_id}/password-link", status_code=201)
def create_password_link(db: Db, actor: Me, user_id: UUID) -> schemas.PasswordLinkOut:
    """Make a one-time link for choosing a password. It replaces any earlier link."""
    actor.require(Permission.MANAGE_USERS)
    token, expires = auth.create_link(db, actor, auth.get_user(db, user_id))
    return schemas.PasswordLinkOut(token=token, expires_at=expires)

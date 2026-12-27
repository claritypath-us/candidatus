"""People who can sign in."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from candidatus import schemas
from candidatus.access import Permission
from candidatus.deps import Db, Me
from candidatus.models import User
from candidatus.services import auth, groups, sharing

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
def hand_over(db: Db, actor: Me, user_id: UUID, data: schemas.OwnerIn) -> schemas.Changed:
    """Give all candidates of someone whose access is off to someone else."""
    return schemas.Changed(candidates=sharing.hand_over(db, actor, user_id, data.owner_id))


@router.get("/holding")
def get_holding(db: Db, actor: Me) -> list[schemas.Held]:
    """What people whose access is off still own. Administrators only."""
    return sharing.holding(db, actor)


@router.get("/groups")
def list_groups(db: Db, actor: Me) -> list[schemas.GroupOut]:
    """Your groups and who is in them; every group for administrators."""
    return groups.listed(db, actor)


@router.post("/groups", status_code=201)
def create_group(db: Db, actor: Me, data: schemas.GroupIn) -> schemas.GroupOut:
    """Create a group. Administrators only."""
    return groups.save(db, actor, data)


@router.put("/groups/{group_id}")
def update_group(db: Db, actor: Me, group_id: UUID, data: schemas.GroupIn) -> schemas.GroupOut:
    """Replace the name and members of a group. Administrators only."""
    return groups.save(db, actor, data, group_id)


@router.delete("/groups/{group_id}", status_code=204)
def remove_group(db: Db, actor: Me, group_id: UUID) -> None:
    """Delete a group. Candidates stay with their owners. Administrators only."""
    groups.remove(db, actor, group_id)

"""Groups of people who share candidates with each other. Administrators manage them."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from candidatus.access import Actor, Permission
from candidatus.errors import AppError, ConflictError, NotFoundError
from candidatus.models import Group, User
from candidatus.schemas import GroupIn, GroupOut
from candidatus.services import audit


def listed(db: Session, actor: Actor) -> list[GroupOut]:
    """List your groups by name, or every group for administrators.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        The groups and who is in them.
    """
    query = select(Group).options(selectinload(Group.members)).order_by(func.lower(Group.name))
    if not actor.can(Permission.MANAGE_USERS):
        query = query.where(Group.id.in_(actor.groups))
    rows = db.scalars(query.execution_options(populate_existing=True))
    return [GroupOut.model_validate(row) for row in rows]


def _find(db: Session, actor: Actor, group_id: UUID) -> Group:
    """Find a group to change."""
    actor.require(Permission.MANAGE_USERS)
    group = db.get(Group, group_id, with_for_update=True)
    if group is None:
        raise NotFoundError("That group does not exist.")
    return group


def save(db: Session, actor: Actor, data: GroupIn, group_id: UUID | None = None) -> GroupOut:
    """Create a group, or replace its name and members.

    Args:
        db: The current transaction.
        actor: The administrator.
        data: The name and everyone in it.
        group_id: Which group to change; a new one if left out.

    Returns:
        The group.

    Raises:
        AppError: If a member does not exist.
        ConflictError: If another group has the name.
    """
    actor.require(Permission.MANAGE_USERS)
    group = _find(db, actor, group_id) if group_id else None
    same = db.scalar(select(Group.id).where(func.lower(Group.name) == data.name.lower()))
    if same and same != group_id:
        raise ConflictError("There is already a group with that name.")
    wanted = set(data.member_ids)
    members = list(db.scalars(select(User).where(User.id.in_(wanted)).order_by(User.name)))
    if len(members) != len(wanted):
        raise AppError("One of these people does not exist. Reload to see the current list.")
    before: dict[str, object] = {}
    if group is None:
        group = Group(name=data.name)
        db.add(group)
    else:
        before = {"name": group.name, "members": sorted(user.name for user in group.members)}
    group.name = data.name
    group.members = members
    db.flush()
    after = {"name": data.name, "members": sorted(user.name for user in members)}
    changes = audit.difference(before, after)
    if changes:
        action = "updated" if group_id else "created"
        audit.record(db, actor, action, "group", entity_id=group.id, changes=changes)
    return GroupOut.model_validate(group)


def remove(db: Session, actor: Actor, group_id: UUID) -> None:
    """Delete a group. Its candidates stay with their owners, and are no longer shared through it.

    Args:
        db: The current transaction.
        actor: The administrator.
        group_id: Which group.
    """
    group = _find(db, actor, group_id)
    name = group.name
    db.delete(group)
    audit.record(db, actor, "removed", "group", entity_id=group_id, changes={"name": [name, None]})

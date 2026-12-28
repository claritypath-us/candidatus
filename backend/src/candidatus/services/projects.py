"""Projects: work to hire executives. Each has an owner and is shared like a candidate."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from candidatus.access import Actor, Permission
from candidatus.enums import Sharing
from candidatus.errors import ForbiddenError, NotFoundError
from candidatus.models import Candidate, Group, Project, ProjectShare, Slate, SlateCandidate
from candidatus.schemas import (
    Person,
    ProjectIn,
    ProjectOut,
    ProjectRow,
    ShareOut,
    SharingIn,
    SlateRow,
)
from candidatus.services import audit, sharing


def find(db: Session, actor: Actor, project_id: UUID, *, edit: bool = False) -> Project:
    """Find a project that this person may open.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        project_id: Which project.
        edit: True if they want to change it.

    Returns:
        The project with its owner and shares.
    """
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            joinedload(Project.owner),
            selectinload(Project.shares).joinedload(ProjectShare.group),
        )
        .execution_options(populate_existing=True)
    )
    return actor.allow_project(project, edit=edit)


def _find_own(db: Session, actor: Actor, project_id: UUID) -> Project:
    """Find a project that this person owns, or that waits for them after its owner left."""
    actor.require(Permission.EDIT)
    project = find(db, actor, project_id)
    if not (actor.owns(project) or actor.holds(project)):
        raise ForbiddenError(f"Only {project.owner.name}, who owns this project, can do this.")
    return project


def _slates(db: Session, actor: Actor, projects: list[UUID]) -> dict[UUID, list[SlateRow]]:
    """List the slates of some projects, counting only candidates this person may open."""
    count = (
        select(func.count())
        .select_from(SlateCandidate)
        .join(Candidate, Candidate.id == SlateCandidate.candidate_id)
        .where(
            SlateCandidate.slate_id == Slate.id, Candidate.merged_into_id.is_(None), actor.sees()
        )
        .scalar_subquery()
    )
    found: dict[UUID, list[SlateRow]] = {project: [] for project in projects}
    rows = db.execute(
        select(Slate, count)
        .where(Slate.project_id.in_(projects))
        .order_by(Slate.created_at, Slate.id)
    )
    for slate, candidates in rows:
        found[slate.project_id].append(
            SlateRow(id=slate.id, title=slate.title, role=slate.role, candidates=candidates)
        )
    return found


def _row(actor: Actor, project: Project, slates: list[SlateRow]) -> ProjectRow:
    """Build a list entry."""
    return ProjectRow(
        id=project.id,
        name=project.name,
        client=project.client,
        description=project.description,
        starts_on=project.starts_on,
        finishes_on=project.finishes_on,
        closed_at=project.closed_at,
        owner=Person.model_validate(project.owner),
        is_mine=actor.owns(project),
        is_held=not project.owner.is_active,
        is_shared=project.sharing != Sharing.PRIVATE or bool(project.shares),
        can_edit=actor.may_edit(project),
        slates=slates,
    )


def listed(db: Session, actor: Actor, *, held: bool = False) -> list[ProjectRow]:
    """List projects, open ones first and the newest at the top.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        held: True for the projects of people who left. Administrators only.

    Returns:
        The projects with their slates.
    """
    if held:
        actor.require(Permission.MANAGE_USERS)
    projects = [
        project
        for project in db.scalars(
            select(Project)
            .where(actor.sees_project(held=held))
            .options(joinedload(Project.owner), selectinload(Project.shares))
            .order_by(Project.closed_at.desc().nulls_first(), Project.created_at.desc(), Project.id)
            .execution_options(populate_existing=True)
        )
        if not held or not project.owner.is_active
    ]
    slates = _slates(db, actor, [project.id for project in projects])
    return [_row(actor, project, slates[project.id]) for project in projects]


def detail(db: Session, actor: Actor, project_id: UUID) -> ProjectOut:
    """Read one project with its slates.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        project_id: Which project.

    Returns:
        The project. Only its owner sees which groups it is shared with.
    """
    db.flush()
    project = find(db, actor, project_id)
    row = _row(actor, project, _slates(db, actor, [project.id])[project.id])
    shown = project.shares if actor.owns(project) or actor.holds(project) else []
    return ProjectOut(
        **dict(row),
        sharing=project.sharing,
        shares=[
            ShareOut(group_id=share.group_id, name=share.group.name, access=share.access)
            for share in sorted(shown, key=lambda share: share.group.name.casefold())
        ],
    )


def save(db: Session, actor: Actor, data: ProjectIn, project_id: UUID | None = None) -> UUID:
    """Create a project, or replace its details. A new one is private to whoever creates it.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: The details.
        project_id: Which project to change; a new one if left out.

    Returns:
        The project's id.
    """
    actor.require(Permission.EDIT)
    values = data.model_dump()
    if project_id:
        project = find(db, actor, project_id, edit=True)
        before = {name: getattr(project, name) for name in values}
        for name, value in values.items():
            setattr(project, name, value)
    else:
        before = {}
        project = Project(**values, owner_id=actor.user.id)
        db.add(project)
    db.flush()
    changes = audit.difference(before, values)
    if changes:
        action = "updated" if project_id else "created"
        audit.record(db, actor, action, "project", entity_id=project.id, changes=changes)
    return project.id


def set_closed(db: Session, actor: Actor, project_id: UUID, *, closed: bool) -> None:
    """Close a project that is finished, or open it again. Nothing is removed.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        project_id: Which project.
        closed: True to close it.
    """
    project = find(db, actor, project_id, edit=True)
    if bool(project.closed_at) != closed:
        project.closed_at = datetime.now(UTC) if closed else None
        action = "closed" if closed else "reopened"
        audit.record(db, actor, action, "project", entity_id=project.id)


def remove(db: Session, actor: Actor, project_id: UUID) -> None:
    """Delete a project with its slates, their notes and files. Candidates stay.

    Args:
        db: The current transaction.
        actor: The owner, or an administrator if the owner has left.
        project_id: Which project.
    """
    project = _find_own(db, actor, project_id)
    name = project.name
    db.delete(project)
    audit.record(
        db, actor, "removed", "project", entity_id=project_id, changes={"name": [name, None]}
    )


def share(db: Session, actor: Actor, project_id: UUID, wanted: SharingIn) -> None:
    """Let a group, or everyone who can sign in, open a project, or stop that.

    This never opens the candidates on its slates to anyone.

    Args:
        db: The current transaction.
        actor: The owner.
        project_id: Which project.
        wanted: The group, if not everyone, and what they may do.

    Raises:
        ForbiddenError: If the owner has left.
        NotFoundError: If the owner is not in the group.
    """
    project = _find_own(db, actor, project_id)
    if not actor.owns(project):
        raise ForbiddenError("Give this project to someone first. Its owner has left.")
    if wanted.group_id is None:
        before, who = project.sharing, "sharing"
        project.sharing = wanted.sharing
    else:
        group = db.get(Group, wanted.group_id)
        if group is None or (group.id not in actor.groups and wanted.sharing != Sharing.PRIVATE):
            raise NotFoundError("You are not in that group.")
        row = next((row for row in project.shares if row.group_id == group.id), None)
        before, who = row.access if row else Sharing.PRIVATE, f"sharing with {group.name}"
        if row and wanted.sharing == Sharing.PRIVATE:
            project.shares.remove(row)
        elif row:
            row.access = wanted.sharing
        elif wanted.sharing != Sharing.PRIVATE:
            project.shares.append(ProjectShare(group_id=group.id, access=wanted.sharing))
    db.flush()
    if before != wanted.sharing:
        changes = {who: [before, wanted.sharing]}
        audit.record(db, actor, "updated", "project", entity_id=project.id, changes=changes)


def transfer(db: Session, actor: Actor, project_id: UUID, user_id: UUID) -> None:
    """Make someone else the owner. The candidates on its slates keep theirs.

    Args:
        db: The current transaction.
        actor: The owner until now, or an administrator if they have left.
        project_id: Which project.
        user_id: The new owner.
    """
    project = _find_own(db, actor, project_id)
    owner = sharing.new_owner(db, user_id)
    if owner.id == project.owner_id:
        return
    changes = {"owner": [project.owner.name, owner.name]}
    project.owner_id = owner.id
    audit.record(db, actor, "transferred", "project", entity_id=project.id, changes=changes)

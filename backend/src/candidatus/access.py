"""Who is acting, what their role may do, and which records they may open."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, or_, select

from candidatus.enums import ChangeSource, Role, Sharing
from candidatus.errors import ConflictError, ForbiddenError, NotFoundError
from candidatus.models import (
    Candidate,
    CandidateShare,
    Document,
    GroupMember,
    Project,
    ProjectShare,
    User,
)


class Permission(StrEnum):
    """An ability that a role can have."""

    EDIT = "edit"
    RESTRICTED_NOTES = "restricted_notes"
    EXPORT = "export"
    ARCHIVE = "archive"
    DELETE = "delete"
    MANAGE_LISTS = "manage_lists"
    MANAGE_USERS = "manage_users"
    MANAGE_AI = "manage_ai"


PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.RECRUITER: frozenset(Permission)
    - {Permission.DELETE, Permission.MANAGE_USERS, Permission.MANAGE_AI},
    Role.RESEARCHER: frozenset({Permission.EDIT}),
    Role.READ_ONLY: frozenset(),
}


@dataclass(frozen=True)
class Actor:
    """The signed-in person, the request they are making, and where its facts come from."""

    user: User
    request_id: str
    source: ChangeSource = ChangeSource.MANUAL

    def can(self, permission: Permission) -> bool:
        """Say whether this person has a permission.

        Args:
            permission: The ability to check.

        Returns:
            True if their role includes it.
        """
        return permission in PERMISSIONS[Role(self.user.role)]

    def require(self, permission: Permission) -> None:
        """Stop unless this person has a permission.

        Args:
            permission: The ability to check.

        Raises:
            ForbiddenError: If their role does not include it.
        """
        if not self.can(permission):
            raise ForbiddenError("Your role does not allow this. Ask an administrator.")

    @property
    def groups(self) -> frozenset[UUID]:
        """The groups this person is in."""
        return frozenset(group.id for group in self.user.groups)

    def owns(self, record: Candidate | Project) -> bool:
        """Say whether a candidate or project belongs to this person.

        Args:
            record: The candidate or project.

        Returns:
            True if they are its owner.
        """
        return record.owner_id == self.user.id

    def holds(self, record: Candidate | Project) -> bool:
        """Say whether a record waits for this administrator, because its owner has left.

        Args:
            record: The candidate or project.

        Returns:
            True for administrators, while the owner's access is off.
        """
        return self.can(Permission.MANAGE_USERS) and not record.owner.is_active

    def _access(self, record: Candidate | Project) -> Sharing:
        """Work out how far a record is open to this person, whatever their role."""
        if self.owns(record) or self.holds(record):
            return Sharing.EDIT
        if not record.owner.is_active:
            return Sharing.PRIVATE  # Held for administrators, however it was shared before.
        groups = self.groups
        levels = {record.sharing, *(s.access for s in record.shares if s.group_id in groups)}
        for level in (Sharing.EDIT, Sharing.VIEW):
            if level in levels:
                return level
        return Sharing.PRIVATE

    def may_open(self, record: Candidate | Project) -> bool:
        """Say whether this person may see a record. Administrators see only what is held.

        Args:
            record: The candidate or project.

        Returns:
            True for the owner, and for whoever it is shared with.
        """
        return self._access(record) != Sharing.PRIVATE

    def may_edit(self, record: Candidate | Project) -> bool:
        """Say whether this person may change a record.

        Args:
            record: The candidate or project.

        Returns:
            True if their role can edit, and they own it or it is shared with them for editing.
        """
        return self.can(Permission.EDIT) and self._access(record) == Sharing.EDIT

    def allow(self, candidate: Candidate | None, *, edit: bool = False) -> Candidate:
        """Stop unless this person may open, or change, a candidate.

        Args:
            candidate: The record that was looked up, if there is one.
            edit: True if they want to change it.

        Returns:
            The same record.

        Raises:
            NotFoundError: If there is none, or it is private to someone else.
            ForbiddenError: If they may only look at it.
            ConflictError: If it was merged into another record.
        """
        if candidate is None or not self.may_open(candidate):
            raise NotFoundError("That candidate does not exist.")
        if candidate.merged_into_id:
            raise ConflictError("This profile was merged into another one. Reload to see it.")
        if edit:
            self.require(Permission.EDIT)
            if not self.may_edit(candidate):
                raise ForbiddenError(
                    f"{candidate.owner.name} shares this profile for viewing only. "
                    "Ask them if it needs a change."
                )
        return candidate

    def allow_project(self, project: Project | None, *, edit: bool = False) -> Project:
        """Stop unless this person may open, or change, a project.

        Args:
            project: The project that was looked up, if there is one.
            edit: True if they want to change it or anything in it.

        Returns:
            The same project.

        Raises:
            NotFoundError: If there is none, or it is private to someone else.
            ForbiddenError: If they may only look at it.
        """
        if project is None or not self.may_open(project):
            raise NotFoundError("That project does not exist.")
        if edit:
            self.require(Permission.EDIT)
            if not self.may_edit(project):
                raise ForbiddenError(f"{project.owner.name} shares this project for viewing only.")
        return project

    def sees_project(self, *, held: bool = True) -> ColumnElement[bool]:
        """Build :meth:`may_open` as a condition for queries on ``Project``.

        Args:
            held: False to leave out projects of people who left, also for administrators.

        Returns:
            The condition. Every query that lists or counts projects or slates needs it.
        """
        through_group = (
            select(ProjectShare.project_id)
            .join(GroupMember, GroupMember.group_id == ProjectShare.group_id)
            .where(GroupMember.user_id == self.user.id)
        )
        left = Project.owner_id.in_(_gone())
        shared = or_(Project.sharing != Sharing.PRIVATE, Project.id.in_(through_group))
        mine = or_(Project.owner_id == self.user.id, and_(shared, ~left))
        return or_(mine, left) if held and self.can(Permission.MANAGE_USERS) else mine

    def _open_to_me(self, *levels: Sharing) -> ColumnElement[bool]:
        """Match this person's own candidates, and those shared with them at one of these levels."""
        through_group = (
            select(CandidateShare.candidate_id)
            .join(GroupMember, GroupMember.group_id == CandidateShare.group_id)
            .where(GroupMember.user_id == self.user.id, CandidateShare.access.in_(levels))
        )
        return or_(
            Candidate.owner_id == self.user.id,
            and_(
                or_(Candidate.sharing.in_(levels), Candidate.id.in_(through_group)),
                ~is_held(),
            ),
        )

    def sees(self, *, held: bool = True) -> ColumnElement[bool]:
        """Build :meth:`may_open` as a condition for queries on ``Candidate``.

        Args:
            held: False to leave out what waits in the holding area, also for administrators.

        Returns:
            The condition. Every query that lists or counts candidates needs it.
        """
        mine = self._open_to_me(Sharing.VIEW, Sharing.EDIT)
        return or_(mine, is_held()) if held and self.can(Permission.MANAGE_USERS) else mine

    def edits(self) -> ColumnElement[bool]:
        """Build :meth:`may_edit` as a condition, for someone whose role can edit.

        Returns:
            The condition.
        """
        mine = self._open_to_me(Sharing.EDIT)
        return or_(mine, is_held()) if self.can(Permission.MANAGE_USERS) else mine

    def sees_document(self) -> ColumnElement[bool]:
        """Build a condition for queries on ``Document``.

        Returns:
            Matches resumes on candidates this person may open, and waiting ones that are their own
            or, for administrators, held.
        """
        waiting = Document.uploaded_by == self.user.id
        if self.can(Permission.MANAGE_USERS):
            waiting = or_(waiting, Document.uploaded_by.in_(_gone()))
        return or_(
            and_(Document.candidate_id.is_(None), waiting),
            Document.candidate_id.in_(select(Candidate.id).where(self.sees())),
        )


def _gone() -> Select[UUID]:
    """Find people whose access is off."""
    return select(User.id).where(User.is_active.is_(False))


def is_held() -> ColumnElement[bool]:
    """Match candidates in the holding area: their owner's access is off.

    Returns:
        A condition for queries on ``Candidate``.
    """
    return Candidate.owner_id.in_(_gone())

"""Who is acting, what their role may do, and which records they may open."""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import ColumnElement, and_, or_, select

from candidatus.enums import ChangeSource, Role, Sharing
from candidatus.errors import ConflictError, ForbiddenError, NotFoundError
from candidatus.models import Candidate, Document, User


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

    def owns(self, candidate: Candidate) -> bool:
        """Say whether a candidate belongs to this person.

        Args:
            candidate: The record.

        Returns:
            True if they are its owner.
        """
        return candidate.owner_id == self.user.id

    def may_open(self, candidate: Candidate) -> bool:
        """Say whether this person may see a candidate. Administrators are no exception.

        Args:
            candidate: The record.

        Returns:
            True for the owner, and for everyone once it is shared.
        """
        return self.owns(candidate) or candidate.sharing != Sharing.PRIVATE

    def may_edit(self, candidate: Candidate) -> bool:
        """Say whether this person may change a candidate.

        Args:
            candidate: The record.

        Returns:
            True if their role can edit, and they own it or it is shared for editing.
        """
        shared = candidate.sharing == Sharing.EDIT
        return self.can(Permission.EDIT) and (self.owns(candidate) or shared)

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

    def sees(self) -> ColumnElement[bool]:
        """Build :meth:`may_open` as a condition for queries on ``Candidate``.

        Returns:
            The condition. Every query that lists or counts candidates needs it.
        """
        return or_(Candidate.owner_id == self.user.id, Candidate.sharing != Sharing.PRIVATE)

    def sees_document(self) -> ColumnElement[bool]:
        """Build a condition for queries on ``Document``.

        Returns:
            Matches resumes on candidates this person may open, and their own waiting ones.
        """
        return or_(
            and_(Document.candidate_id.is_(None), Document.uploaded_by == self.user.id),
            Document.candidate_id.in_(select(Candidate.id).where(self.sees())),
        )

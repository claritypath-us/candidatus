"""Who is acting, and what each role may do."""

from dataclasses import dataclass
from enum import StrEnum

from candidatus.enums import ChangeSource, Role
from candidatus.errors import ForbiddenError
from candidatus.models import User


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

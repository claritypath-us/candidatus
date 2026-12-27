"""Problems a person can understand and fix. The app turns them into HTTP responses."""


class AppError(Exception):
    """Base class; ``status`` is the HTTP status it becomes."""

    status = 400


class NotFoundError(AppError):
    """The record does not exist, or this person may not know that it does."""

    status = 404


class ForbiddenError(AppError):
    """The person's role, or the record's owner, does not allow this."""

    status = 403


class ConflictError(AppError):
    """The change clashes with an existing record."""

    status = 409


class SignInError(AppError):
    """The person is not signed in, or could not be. The sign-in page explains ``code``."""

    status = 401

    def __init__(self, message: str, code: str = "failed") -> None:
        """Describe the problem.

        Args:
            message: What went wrong.
            code: One of the codes the sign-in page knows.
        """
        super().__init__(message)
        self.code = code

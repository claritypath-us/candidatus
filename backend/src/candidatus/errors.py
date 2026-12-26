"""Problems a person can understand and fix. The app turns them into HTTP responses."""


class AppError(Exception):
    """Base class; ``status`` is the HTTP status it becomes."""

    status = 400


class NotFoundError(AppError):
    """The record does not exist, or this person may not know that it does."""

    status = 404


class ForbiddenError(AppError):
    """The person's role does not allow this."""

    status = 403


class ConflictError(AppError):
    """The change clashes with an existing record."""

    status = 409


class SignInError(AppError):
    """The person is not signed in, or the details were wrong."""

    status = 401


class TooManyAttemptsError(AppError):
    """Too many wrong passwords."""

    status = 429

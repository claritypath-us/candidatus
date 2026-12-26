"""Signing in, sessions, passwords and people."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import Role
from candidatus.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    SignInError,
    TooManyAttemptsError,
)
from candidatus.models import FailedLogin, LoginSession, PasswordLink, User
from candidatus.schemas import UserCreate, UserUpdate
from candidatus.services import audit

_hasher = PasswordHasher()
_SEEN_INTERVAL = timedelta(minutes=1)


@lru_cache
def _decoy_hash() -> str:
    """Give unknown emails a hash to check, so they take as long as known ones."""
    return _hasher.hash(secrets.token_urlsafe())


def _hash_token(token: str) -> str:
    """Hash a random token for storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def _password_matches(user: User | None, password: str) -> bool:
    """Check a password in the same time whether or not the user exists."""
    stored = user.password_hash if user else None
    try:
        _hasher.verify(stored or _decoy_hash(), password)
    except (VerificationError, InvalidHashError):
        return False
    return stored is not None


def _end_access(db: Session, user: User) -> None:
    """Sign a person out everywhere and cancel their password link."""
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))


def _set_password(db: Session, user: User, password: str) -> None:
    """Store a new password and sign the person out everywhere."""
    minimum = get_settings().auth.min_password_length
    if len(password) < minimum:
        raise AppError(f"Use at least {minimum} characters.")
    user.password_hash = _hasher.hash(password)
    _end_access(db, user)


def _start_session(db: Session, user: User) -> str:
    """Create a session and return the cookie value for it."""
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=_hash_token(token), user_id=user.id))
    return token


def _clear_expired(db: Session, now: datetime) -> None:
    """Drop old sessions and old failed attempts."""
    settings = get_settings().auth
    db.execute(
        delete(FailedLogin).where(
            FailedLogin.at < now - timedelta(minutes=settings.failed_login_minutes)
        )
    )
    db.execute(
        delete(LoginSession).where(
            or_(
                LoginSession.last_seen_at < now - timedelta(hours=settings.idle_hours),
                LoginSession.created_at < now - timedelta(days=settings.max_days),
            )
        )
    )


def sign_in(db: Session, email: str, password: str, request_id: str) -> tuple[str, User]:
    """Check a password and start a session.

    Args:
        db: The current transaction.
        email: Email address as typed.
        password: Password as typed.
        request_id: For the audit log.

    Returns:
        The cookie value and the user.

    Raises:
        SignInError: If the details are wrong or the account is off.
        TooManyAttemptsError: After too many wrong passwords.
    """
    settings = get_settings().auth
    email = email.strip().lower()
    _clear_expired(db, datetime.now(UTC))
    failures = db.scalar(select(func.count()).where(FailedLogin.email == email)) or 0
    if failures >= settings.max_failed_logins:
        raise TooManyAttemptsError(
            f"Too many wrong passwords. Try again in {settings.failed_login_minutes} minutes."
        )
    user = db.scalar(select(User).where(User.email == email))
    if not _password_matches(user, password) or user is None or not user.is_active:
        db.add(FailedLogin(email=email))
        db.commit()  # The error below would otherwise undo this.
        raise SignInError("That email and password do not match.")
    db.execute(delete(FailedLogin).where(FailedLogin.email == email))
    audit.record(db, Actor(user, request_id), "signed_in", "user", entity_id=user.id)
    return _start_session(db, user), user


def find_session(db: Session, token: str) -> User | None:
    """Look up the person a cookie belongs to.

    Args:
        db: The current transaction.
        token: Cookie value.

    Returns:
        The user, or None if the session is missing or expired, or the account is off.
    """
    settings = get_settings().auth
    session = db.get(LoginSession, _hash_token(token))
    if session is None or not session.user.is_active:
        return None
    now = datetime.now(UTC)
    idle = now - session.last_seen_at
    if idle > timedelta(hours=settings.idle_hours):
        return None
    if now - session.created_at > timedelta(days=settings.max_days):
        return None
    if idle > _SEEN_INTERVAL:
        session.last_seen_at = now
    return session.user


def sign_out(db: Session, token: str) -> None:
    """End a session.

    Args:
        db: The current transaction.
        token: Cookie value.
    """
    db.execute(delete(LoginSession).where(LoginSession.token_hash == _hash_token(token)))


def change_password(db: Session, actor: Actor, current: str, new: str) -> str:
    """Change your own password.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        current: Their current password.
        new: The password they want.

    Returns:
        A new cookie value; every other session ends.

    Raises:
        AppError: If the current password is wrong or the new one is too short.
    """
    if not _password_matches(actor.user, current):
        raise AppError("Your current password is not right.")
    _set_password(db, actor.user, new)
    audit.record(db, actor, "changed_password", "user", entity_id=actor.user.id)
    return _start_session(db, actor.user)


def use_link(db: Session, token: str, password: str, request_id: str) -> tuple[str, User]:
    """Choose a password with a one-time link, and sign in.

    Args:
        db: The current transaction.
        token: The secret part of the link.
        password: The password they want.
        request_id: For the audit log.

    Returns:
        The cookie value and the user.

    Raises:
        AppError: If the link is used, expired or wrong.
    """
    link = db.get(PasswordLink, _hash_token(token), with_for_update=True)
    if link is None or link.expires_at < datetime.now(UTC) or not link.user.is_active:
        raise AppError("This link has expired or was already used. Ask for a new one.")
    user = link.user
    _set_password(db, user, password)
    db.execute(delete(FailedLogin).where(FailedLogin.email == user.email))
    audit.record(db, Actor(user, request_id), "set_password", "user", entity_id=user.id)
    return _start_session(db, user), user


def create_link(db: Session, actor: Actor | None, user: User) -> tuple[str, datetime]:
    """Make a one-time password link, replacing any earlier one.

    Args:
        db: The current transaction.
        actor: The administrator, or None for the command line.
        user: Who the link is for.

    Returns:
        The secret part of the link and when it expires.
    """
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=get_settings().auth.link_hours)
    db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))
    db.add(PasswordLink(token_hash=_hash_token(token), user_id=user.id, expires_at=expires))
    audit.record(db, actor, "created_password_link", "user", entity_id=user.id)
    return token, expires


def get_user(db: Session, user_id: UUID) -> User:
    """Find a user.

    Args:
        db: The current transaction.
        user_id: The user's id.

    Returns:
        The user.

    Raises:
        NotFoundError: If there is none.
    """
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("That person does not exist.")
    return user


def create_user(db: Session, actor: Actor | None, data: UserCreate) -> User:
    """Add a person. They cannot sign in until they use a password link.

    Args:
        db: The current transaction.
        actor: The administrator, or None for the command line.
        data: Name, email and role.

    Returns:
        The new user.

    Raises:
        ConflictError: If the email is taken.
    """
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise ConflictError("Someone with that email already has an account.")
    user = User(**data.model_dump())
    db.add(user)
    db.flush()
    changes = audit.difference({}, data.model_dump())
    audit.record(db, actor, "created", "user", entity_id=user.id, changes=changes)
    return user


def update_user(db: Session, actor: Actor, user_id: UUID, data: UserUpdate) -> User:
    """Change a person's name, role or access.

    Args:
        db: The current transaction.
        actor: The administrator.
        user_id: Who to change.
        data: Fields to change.

    Returns:
        The changed user.

    Raises:
        ConflictError: If administrators would lock themselves out.
    """
    actor.require(Permission.MANAGE_USERS)
    user = get_user(db, user_id)
    wanted = data.model_dump(exclude_none=True)
    # Nobody can remove their own admin access, so one administrator always remains.
    if user.id == actor.user.id and (
        wanted.get("role", Role.ADMIN) != Role.ADMIN or wanted.get("is_active") is False
    ):
        raise ConflictError("You cannot remove your own administrator access.")
    before = {field: getattr(user, field) for field in wanted}
    for field, value in wanted.items():
        setattr(user, field, value)
    if not user.is_active:
        _end_access(db, user)
    changes = audit.difference(before, wanted)
    audit.record(db, actor, "updated", "user", entity_id=user.id, changes=changes)
    return user

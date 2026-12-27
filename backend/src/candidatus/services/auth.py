"""Sessions, one-time sign-in links and people."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import ImportState, Role, Sharing
from candidatus.errors import ConflictError, NotFoundError, SignInError
from candidatus.models import Candidate, CandidateShare, ImportBatch, LoginSession, SignInLink, User
from candidatus.schemas import MeUpdate, UserCreate, UserOut, UserUpdate
from candidatus.services import audit
from candidatus.services.google import Account

_SEEN_INTERVAL = timedelta(minutes=1)


def _hash_token(token: str) -> str:
    """Hash a random token for storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def _end_access(db: Session, user: User) -> None:
    """Sign a person out everywhere and cancel their sign-in link."""
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.execute(delete(SignInLink).where(SignInLink.user_id == user.id))


def _start_session(db: Session, user: User, request_id: str) -> str:
    """Create a session, log it, and return the cookie value for it."""
    settings = get_settings().auth
    now = datetime.now(UTC)
    db.execute(
        delete(LoginSession).where(
            or_(
                LoginSession.last_seen_at < now - timedelta(hours=settings.idle_hours),
                LoginSession.created_at < now - timedelta(days=settings.max_days),
            )
        )
    )
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=_hash_token(token), user_id=user.id))
    audit.record(db, Actor(user, request_id), "signed_in", "user", entity_id=user.id)
    return token


def sign_in(db: Session, account: Account, request_id: str) -> str:
    """Start a session for a Google account, if its owner was invited.

    Google's permanent id decides who someone is. The address is used only the first time.

    Args:
        db: The current transaction.
        account: Who Google says it is.
        request_id: For the audit log.

    Returns:
        The cookie value.

    Raises:
        SignInError: If nobody invited this address, or the account is off.
    """
    user = db.scalar(select(User).where(User.google_id == account.id))
    if user is None:
        user = db.scalar(
            select(User)
            .where(User.email == account.email, User.google_id.is_(None))
            .with_for_update()
        )
        if user is None:
            raise SignInError(
                "This Google account was not invited. Ask an administrator to add its address.",
                "not_invited",
            )
        if user.is_active:
            user.google_id = account.id
    if not user.is_active:
        raise SignInError("Your access is turned off. Ask an administrator.", "off")
    return _start_session(db, user, request_id)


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


def create_link(db: Session, user: User) -> tuple[str, datetime]:
    """Make a one-time sign-in link, replacing any earlier one. Only the command line does this.

    Args:
        db: The current transaction.
        user: Who the link is for.

    Returns:
        The secret part of the link and when it expires.
    """
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(minutes=get_settings().auth.link_minutes)
    db.execute(delete(SignInLink).where(SignInLink.user_id == user.id))
    db.add(SignInLink(token_hash=_hash_token(token), user_id=user.id, expires_at=expires))
    audit.record(db, None, "created_sign_in_link", "user", entity_id=user.id)
    return token, expires


def use_link(db: Session, token: str, request_id: str) -> tuple[str, User]:
    """Sign in with a one-time link.

    Args:
        db: The current transaction.
        token: The secret part of the link.
        request_id: For the audit log.

    Returns:
        The cookie value and the user.

    Raises:
        SignInError: If the link is used, expired or wrong.
    """
    link = db.get(SignInLink, _hash_token(token), with_for_update=True)
    if link is None or link.expires_at < datetime.now(UTC) or not link.user.is_active:
        raise SignInError("This link has expired or was already used. Make a new one.")
    user = link.user
    db.delete(link)
    return _start_session(db, user, request_id), user


def update_me(db: Session, actor: Actor, data: MeUpdate) -> User:
    """Change your own preferences.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: What they prefer.

    Returns:
        The changed user.
    """
    user = db.get_one(User, actor.user.id)
    if data.default_group_id and data.default_group_id not in actor.groups:
        raise NotFoundError("You are not in that group.")
    before = {name: getattr(user, name) for name in MeUpdate.model_fields}
    user.default_sharing = data.default_sharing
    user.default_group_id = data.default_group_id
    changes = audit.difference(before, data.model_dump())
    if changes:
        audit.record(db, actor, "updated", "user", entity_id=user.id, changes=changes)
    return user


def people(db: Session) -> list[UserOut]:
    """List accounts, with how many candidates each person owns but nothing about them.

    Args:
        db: The current transaction.

    Returns:
        Everyone, by name.
    """
    private = func.count().filter(
        Candidate.sharing == Sharing.PRIVATE,
        ~exists().where(CandidateShare.candidate_id == Candidate.id),
    )
    owned = {
        owner: (total, hidden)
        for owner, total, hidden in db.execute(
            select(Candidate.owner_id, func.count(), private)
            .where(Candidate.merged_into_id.is_(None))
            .group_by(Candidate.owner_id)
        )
    }
    result = []
    for user in db.scalars(select(User).order_by(User.name)):
        total, hidden = owned.get(user.id, (0, 0))
        result.append(
            UserOut(
                id=user.id,
                name=user.name,
                email=user.email,
                role=user.role,
                is_active=user.is_active,
                created_at=user.created_at,
                has_signed_in=user.google_id is not None,
                candidates=total,
                private_candidates=hidden,
            )
        )
    return result


def person(db: Session, user_id: UUID) -> UserOut:
    """Describe one account to an administrator.

    Args:
        db: The current transaction.
        user_id: Whose.

    Returns:
        The account.
    """
    db.flush()
    return next(row for row in people(db) if row.id == user_id)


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
    """Invite a person. They can sign in with the Google account that has this address.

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
    if wanted.get("is_active") is False:
        _end_access(db, user)
        # Whatever is still in line waits in the holding area, instead of adding to it.
        db.execute(
            update(ImportBatch)
            .where(ImportBatch.created_by == user.id, ImportBatch.state == ImportState.RUNNING)
            .values(state=ImportState.PAUSED)
        )
    changes = audit.difference(before, wanted)
    audit.record(db, actor, "updated", "user", entity_id=user.id, changes=changes)
    return user

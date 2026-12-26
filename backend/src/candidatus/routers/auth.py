"""Signing in and out, and your own password."""

from fastapi import APIRouter, Response

from candidatus import schemas
from candidatus.access import PERMISSIONS
from candidatus.config import get_settings
from candidatus.deps import Db, Me, RequestId, Token
from candidatus.models import User
from candidatus.services import auth

router = APIRouter(prefix="/auth", tags=["Signing in"])


def _describe(user: User) -> schemas.Me:
    """Describe the signed-in person."""
    return schemas.Me(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        permissions=sorted(PERMISSIONS[user.role]),
    )


def _set_cookie(response: Response, token: str) -> None:
    """Store a session in the browser, out of reach of scripts and other sites."""
    settings = get_settings()
    response.set_cookie(
        settings.auth.cookie_name,
        token,
        max_age=settings.auth.max_days * 86_400,
        path=settings.server.base_path,
        secure=settings.auth.cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.post("/sign-in")
def sign_in(db: Db, data: schemas.SignIn, response: Response, rid: RequestId) -> schemas.Me:
    """Sign in with an email and password. Sets the session cookie."""
    token, user = auth.sign_in(db, data.email, data.password, rid)
    _set_cookie(response, token)
    return _describe(user)


@router.post("/sign-out", status_code=204)
def sign_out(db: Db, token: Token, response: Response) -> None:
    """End this session."""
    auth.sign_out(db, token)
    settings = get_settings()
    response.delete_cookie(settings.auth.cookie_name, path=settings.server.base_path)


@router.get("/me")
def me(actor: Me) -> schemas.Me:
    """Describe the signed-in person and what they may do."""
    return _describe(actor.user)


@router.post("/password")
def change_password(
    db: Db, actor: Me, data: schemas.PasswordChange, response: Response
) -> schemas.Me:
    """Change your own password. Every other session ends."""
    _set_cookie(response, auth.change_password(db, actor, data.current_password, data.new_password))
    return _describe(actor.user)


@router.post("/password-link")
def use_password_link(
    db: Db, data: schemas.PasswordFromLink, response: Response, rid: RequestId
) -> schemas.Me:
    """Choose a password with a one-time link, and sign in."""
    token, user = auth.use_link(db, data.token, data.new_password, rid)
    _set_cookie(response, token)
    return _describe(user)

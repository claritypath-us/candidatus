"""Signing in and out, and your own preferences."""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Cookie, Request, Response
from fastapi.responses import RedirectResponse

from candidatus import schemas
from candidatus.access import PERMISSIONS
from candidatus.config import get_settings
from candidatus.deps import Db, Me, RequestId, Token
from candidatus.errors import AppError, SignInError
from candidatus.models import User
from candidatus.services import auth, google

router = APIRouter(prefix="/auth", tags=["Signing in"])

_ATTEMPT = "candidatus_google"
_ATTEMPT_SECONDS = 600


def _describe(user: User) -> schemas.Me:
    """Describe the signed-in person."""
    return schemas.Me(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        permissions=sorted(PERMISSIONS[user.role]),
        default_sharing=user.default_sharing,
        default_group_id=user.default_group_id,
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


def _attempt_path() -> str:
    """Give the part of the site that may see the cookie of a sign-in under way."""
    return f"{get_settings().server.base_path}/api/v1/auth/google"


def _back(problem: str = "") -> RedirectResponse:
    """Send the browser back to the app, with the code of what went wrong, if anything."""
    page = f"#/sign-in/{problem}" if problem else ""
    return RedirectResponse(f"{get_settings().server.base_path}/{page}", 303)


@router.get("/options")
def get_options() -> schemas.SignInOptions:
    """Say whether Google sign-in is set up."""
    return schemas.SignInOptions(google=google.available())


@router.get("/google", response_class=RedirectResponse, status_code=303)
def start_google(request: Request) -> RedirectResponse:
    """Send the browser to Google's sign-in page."""
    settings = get_settings()
    if request.url.netloc != urlsplit(settings.server.public_url).netloc:
        # Google returns people to the public address, and cookies do not follow them there.
        return RedirectResponse(f"{settings.server.public_url.rstrip('/')}{_attempt_path()}", 303)
    attempt = google.new_attempt()
    try:
        response = RedirectResponse(google.start_url(attempt), 303)
    except AppError:
        return _back("not_set_up")
    response.set_cookie(
        _ATTEMPT,
        attempt.pack(),
        max_age=_ATTEMPT_SECONDS,
        path=_attempt_path(),
        secure=settings.auth.cookie_secure,
        httponly=True,
        samesite="lax",  # It must survive the way back from Google.
    )
    return response


@router.get("/google/callback", response_class=RedirectResponse, status_code=303)
def finish_google(
    db: Db,
    rid: RequestId,
    state: str = "",
    code: str = "",
    attempt: Annotated[str, Cookie(alias=_ATTEMPT)] = "",
) -> RedirectResponse:
    """Google sends the browser here. Starts a session, or explains why not."""
    if not code:
        response = _back("cancelled")
    else:
        try:
            account = google.finish(google.Attempt.unpack(attempt), state, code)
            token = auth.sign_in(db, account, rid)
        except SignInError as error:
            response = _back(error.code)
        else:
            response = _back()
            _set_cookie(response, token)
    response.delete_cookie(_ATTEMPT, path=_attempt_path())
    return response


@router.post("/link")
def use_link(db: Db, data: schemas.LinkIn, response: Response, rid: RequestId) -> schemas.Me:
    """Sign in with a one-time link that was made on the server's command line."""
    token, user = auth.use_link(db, data.token, rid)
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


@router.patch("/me")
def update_me(db: Db, actor: Me, data: schemas.MeUpdate) -> schemas.Me:
    """Change your own preferences."""
    return _describe(auth.update_me(db, actor, data))

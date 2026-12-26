"""What endpoints need from a request."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from candidatus.access import Actor
from candidatus.config import get_settings
from candidatus.db import get_db
from candidatus.errors import SignInError
from candidatus.services import auth

# "function" scope saves the transaction before the response is sent, so a failed
# save is reported and the next request always sees the change.
Db = Annotated[Session, Depends(get_db, scope="function")]


def session_token(request: Request) -> str:
    """Read the session cookie.

    Args:
        request: The current request.

    Returns:
        The cookie value, or an empty string.
    """
    return request.cookies.get(get_settings().auth.cookie_name, "")


def request_id(request: Request) -> str:
    """Read the id that the middleware gave this request.

    Args:
        request: The current request.

    Returns:
        The id used in logs and the audit log.
    """
    return str(request.state.request_id)


Token = Annotated[str, Depends(session_token)]
RequestId = Annotated[str, Depends(request_id)]


def current_actor(db: Db, token: Token, rid: RequestId) -> Actor:
    """Require a signed-in person.

    Args:
        db: The current transaction.
        token: Session cookie value.
        rid: The request's id.

    Returns:
        Who is acting.

    Raises:
        SignInError: If nobody is signed in.
    """
    user = auth.find_session(db, token) if token else None
    if user is None:
        raise SignInError("Please sign in.")
    return Actor(user, rid)


Me = Annotated[Actor, Depends(current_actor)]

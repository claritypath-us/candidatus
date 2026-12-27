"""Signing in with Google (OpenID Connect, authorization code with PKCE)."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from candidatus.config import get_settings
from candidatus.errors import AppError, SignInError
from candidatus.services import vault

log = logging.getLogger("candidatus")

_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
_GMAIL = ("@gmail.com", "@googlemail.com")
_TIMEOUT = 15
_CLOCK_SKEW = 60
_RETRY_AFTER = 60.0
_missing: dict[str, float] = {}


@dataclass(frozen=True)
class Account:
    """A Google account whose owner has just signed in."""

    id: str
    email: str


@dataclass(frozen=True)
class Attempt:
    """One sign-in under way. The browser holds it in a cookie, so nobody else can finish it."""

    state: str
    nonce: str
    verifier: str

    def pack(self) -> str:
        """Write the attempt as a cookie value.

        Returns:
            The three secrets, separated by dots.
        """
        return f"{self.state}.{self.nonce}.{self.verifier}"

    @classmethod
    def unpack(cls, value: str) -> "Attempt":
        """Read a cookie value.

        Args:
            value: What :meth:`pack` made.

        Returns:
            The attempt.

        Raises:
            SignInError: If the cookie is missing or damaged.
        """
        parts = value.split(".")
        if len(parts) != 3 or not all(parts):  # noqa: PLR2004 - state, nonce, verifier
            raise SignInError("This sign-in took too long. Please try again.")
        return cls(*parts)


def new_attempt() -> Attempt:
    """Start a sign-in.

    Returns:
        Fresh random secrets for it.
    """
    return Attempt(*(secrets.token_urlsafe(32) for _ in range(3)))


def _client() -> tuple[str, str]:
    """Find the app's own Google id and secret, in the config or else in the vault."""
    google = get_settings().auth.google
    secret = google.client_secret.get_secret_value() if google.client_secret else None
    return (
        google.client_id or vault.read(google.client_id_key),
        secret or vault.read(google.client_secret_key),
    )


def available() -> bool:
    """Say whether Google sign-in is set up. A "no" is remembered for a minute.

    Returns:
        True if the app has its Google id and secret.
    """
    if time.monotonic() < _missing.get("until", 0):
        return False
    try:
        _client()
    except AppError:
        _missing["until"] = time.monotonic() + _RETRY_AFTER
        return False
    return True


def callback_url() -> str:
    """Build the address Google sends people back to. It must be registered there.

    Returns:
        The full address.
    """
    server = get_settings().server
    return f"{server.public_url.rstrip('/')}{server.base_path}/api/v1/auth/google/callback"


def start_url(attempt: Attempt) -> str:
    """Build the address of Google's sign-in page.

    Args:
        attempt: The sign-in it is for.

    Returns:
        Where to send the browser.
    """
    challenge = hashlib.sha256(attempt.verifier.encode()).digest()
    query = {
        "client_id": _client()[0],
        "redirect_uri": callback_url(),
        "response_type": "code",
        "scope": "openid email",
        "state": attempt.state,
        "nonce": attempt.nonce,
        "code_challenge": base64.urlsafe_b64encode(challenge).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{get_settings().auth.google.authorize_url}?{urlencode(query)}"


def finish(attempt: Attempt, state: str, code: str) -> Account:
    """Trade Google's code for the identity of the person.

    Args:
        attempt: The sign-in this browser started.
        state: What Google sent back; it must belong to the same attempt.
        code: Google's one-time code.

    Returns:
        Who signed in.

    Raises:
        SignInError: If anything does not match, or Google does not vouch for the address.
    """
    if not hmac.compare_digest(state.encode(), attempt.state.encode()):
        raise SignInError("This sign-in was started somewhere else. Please try again.")
    client_id, client_secret = _client()
    try:
        reply = httpx.post(
            get_settings().auth.google.token_url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "code_verifier": attempt.verifier,
                "grant_type": "authorization_code",
                "redirect_uri": callback_url(),
            },
            timeout=_TIMEOUT,
        )
        reply.raise_for_status()
        claims = _claims(reply.json()["id_token"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        log.warning("Google sign-in failed: %s", type(error).__name__)
        raise SignInError("Google did not confirm this sign-in. Please try again.") from error
    # The token came straight from Google over TLS, so its signature needs no separate check
    # (OpenID Connect Core, section 3.1.3.7).
    genuine = (
        claims.get("iss") in _ISSUERS
        and claims.get("aud") == client_id
        and isinstance(claims.get("exp"), int | float)
        and claims["exp"] > time.time() - _CLOCK_SKEW
        and hmac.compare_digest(str(claims.get("nonce", "")).encode(), attempt.nonce.encode())
        and claims.get("sub")
    )
    if not genuine:
        log.warning("Google sign-in failed: the token does not match")
        raise SignInError("Google did not confirm this sign-in. Please try again.")
    email = str(claims.get("email", "")).strip().lower()
    # For other addresses, Google cannot promise that the account still controls the mailbox.
    vouched = claims.get("email_verified") is True and (email.endswith(_GMAIL) or claims.get("hd"))
    if not vouched:
        raise SignInError("Use a Gmail or Google Workspace address.", "address")
    return Account(id=str(claims["sub"]), email=email)


def _claims(token: str) -> dict[str, Any]:
    """Read what a token says."""
    body = token.split(".")[1]
    data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if not isinstance(data, dict):
        raise TypeError("not a token")
    return data

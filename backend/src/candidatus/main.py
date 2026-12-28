"""The web app: API, pages, error messages and request rules."""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from candidatus import worker
from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.errors import AppError
from candidatus.routers import (
    auth,
    candidates,
    documents,
    imports,
    lists,
    projects,
    searches,
    users,
)
from candidatus.schemas import Problem

log = logging.getLogger("candidatus")

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
# The interactive API pages load their scripts from a CDN.
_API_PAGES = ("/docs", "/redoc")

Handler = Callable[[Request], Awaitable[Response]]


def _problem(status: int, detail: str, fields: dict[str, str] | None = None) -> JSONResponse:
    """Build an error response."""
    return JSONResponse(Problem(detail=detail, fields=fields or {}).model_dump(), status)


async def _app_error(_: Request, error: Exception) -> JSONResponse:
    """Turn an expected problem into a response."""
    status = error.status if isinstance(error, AppError) else 500
    return _problem(status, str(error))


async def _invalid(_: Request, error: Exception) -> JSONResponse:
    """Explain which fields are invalid, without repeating what was typed."""
    fields: dict[str, str] = {}
    if isinstance(error, RequestValidationError):
        for item in error.errors():
            name = ".".join(str(part) for part in item["loc"][1:]) or "form"
            fields[name] = str(item["msg"]).removeprefix("Value error, ")
    detail = "; ".join(
        message if name == "form" else f"{name.replace('_', ' ')}: {message}"
        for name, message in fields.items()
    )
    return _problem(422, detail or "Some of the details are not valid.", fields)


async def _guard(request: Request, call_next: Handler) -> Response:
    """Refuse changes sent from other websites, add safety headers and log the request."""
    request.state.request_id = uuid4().hex
    started = time.perf_counter()
    origin = request.headers.get("origin")
    foreign = origin is not None and urlsplit(origin).netloc != request.headers.get("host")
    if foreign and request.method not in _SAFE_METHODS:
        response: Response = _problem(403, "This request came from another website.")
    else:
        try:
            response = await call_next(request)
        except Exception:
            log.exception("request %s failed", request.state.request_id)
            response = _problem(
                500, "Something went wrong and nothing was saved. Please try again."
            )
    path = request.url.path
    if not path.startswith(_API_PAGES):
        for name, value in _HEADERS.items():
            response.headers.setdefault(name, value)
    if "/api/" in path:
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = request.state.request_id
    # The query string is left out because it can hold names.
    log.info(
        "%s %s %s %.0fms %s",
        request.method,
        path,
        response.status_code,
        (time.perf_counter() - started) * 1000,
        request.state.request_id,
    )
    return response


def _health() -> dict[str, str]:
    """Report whether the app and its database work."""
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Read resumes in the background while the app runs."""
    with worker.running():
        yield


def create_app() -> FastAPI:
    """Build the app.

    Returns:
        The app, serving the API and, when configured, the pages.
    """
    settings = get_settings()
    logging.basicConfig(
        level=settings.logging.level, format="%(asctime)s %(levelname)s %(message)s"
    )
    base = settings.server.base_path
    app = FastAPI(
        title="CANDIDATUS",
        description="Private candidate database for executive recruiters.",
        version="0.6.0",
        lifespan=_lifespan,
        openapi_url="/openapi.json" if settings.server.api_docs else None,
        responses={"4XX": {"model": Problem, "description": "What went wrong"}},
    )
    app.middleware("http")(_guard)
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _invalid)

    api = APIRouter(prefix=f"{base}/api/v1")
    for module in (auth, users, lists, candidates, projects, documents, imports, searches):
        api.include_router(module.router)
    app.include_router(api)
    app.get("/health", tags=["Health"], summary="Check the app and its database")(_health)

    if settings.server.static_dir:

        @app.get("/", include_in_schema=False)
        def home() -> RedirectResponse:
            """Send visitors to the app."""
            return RedirectResponse(f"{base}/")

        app.mount(base, StaticFiles(directory=settings.server.static_dir, html=True))
    return app

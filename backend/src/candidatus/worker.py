"""Reading waiting resumes, and adding spreadsheet rows, in the background.

The line is the ``documents`` table itself, so nothing is lost when the app restarts.
"""

import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from candidatus.config import get_ai_settings, get_settings
from candidatus.db import get_engine
from candidatus.enums import DocumentStatus, ImportState
from candidatus.errors import AppError
from candidatus.models import Document, DocumentFile, ImportBatch
from candidatus.services import ai, identity, imports, meaning, parsing, reading

log = logging.getLogger("candidatus")

_PAUSE = 1.0
_PAUSE_WHEN_SPARE = 5.0
_PAUSE_AFTER_ERROR = 15.0
_PAUSE_WITHOUT_AI = 60.0
_PATIENCE = 600.0  # For preparing profiles, which fails for as long as the provider is down.
_IN_PROGRESS = (DocumentStatus.READING, DocumentStatus.PARSING)
_CRASHED = "Reading this file stopped the reader several times. You can still fill it in by hand."


def _requeue_interrupted() -> None:
    """Put back resumes that were being read when the app stopped."""
    with Session(get_engine()) as db, db.begin():
        db.execute(
            update(Document)
            .where(Document.status.in_(_IN_PROGRESS))
            .values(status=DocumentStatus.QUEUED)
        )


def _claim() -> tuple[UUID, datetime] | None:
    """Take the next waiting resume, giving up on ones that keep crashing the app.

    Someone is waiting for a single upload, so those go before batches.
    """
    limit = get_settings().resumes.max_attempts
    paused = select(ImportBatch.id).where(ImportBatch.state == ImportState.PAUSED)
    with Session(get_engine()) as db, db.begin():
        document = db.scalar(
            select(Document)
            .where(
                Document.status == DocumentStatus.QUEUED,
                or_(Document.import_id.is_(None), Document.import_id.not_in(paused)),
            )
            .order_by(Document.import_id.is_not(None), Document.uploaded_at, Document.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if document is None:
            return None
        now = datetime.now(UTC)
        document.claimed_at = now
        if document.attempts >= limit:
            document.status, document.error = DocumentStatus.FAILED, _CRASHED
        else:
            document.attempts += 1
            document.status = DocumentStatus.READING
        return document.id, now


def _save(
    document_id: UUID,
    claimed_at: datetime,
    keys: set[identity.Key] | None = None,
    **values: Any,  # noqa: ANN401
) -> bool:
    """Store progress, unless the resume was removed or claimed again in the meantime."""
    with Session(get_engine()) as db, db.begin():
        saved = db.scalar(
            update(Document)
            .where(
                Document.id == document_id,
                Document.claimed_at == claimed_at,
                Document.status.in_(_IN_PROGRESS),
            )
            .values(**values)
            .returning(Document.id)
        )
        if saved and keys is not None:
            identity.save_document(db, document_id, keys)
        return saved is not None


def run_one() -> bool:
    """Read the next waiting resume, if there is one.

    Returns:
        True if there was one, whether or not it could be read.
    """
    claim = _claim()
    if claim is None:
        return False
    try:
        _process(*claim)
    except AppError as error:
        _save(*claim, status=DocumentStatus.FAILED, error=str(error))
    except Exception:
        log.exception("resume %s could not be read", claim[0])
        message = "Something went wrong while reading this file. Try again, or fill it in by hand."
        _save(*claim, status=DocumentStatus.FAILED, error=message)
    return True


def _process(document_id: UUID, claimed_at: datetime) -> None:
    """Take the text out of one resume, then draft a profile from it."""
    with Session(get_engine()) as db:
        document = db.get(Document, document_id)
        if document is None or document.status != DocumentStatus.READING:
            return
        text, mime_type = document.text, document.mime_type
        content = None if text else db.get_one(DocumentFile, document_id).content
    if content is not None:
        started = time.perf_counter()
        result = reading.read(mime_type, content)
        text = "\f".join(result.pages)
        kept = _save(
            document_id,
            claimed_at,
            keys=identity.text_keys(text),
            text=text,
            text_method=result.method,
            page_count=len(result.pages),
            read_ms=round((time.perf_counter() - started) * 1000),
        )
        if not kept:
            return
    if not _save(document_id, claimed_at, status=DocumentStatus.PARSING):
        return
    with Session(get_engine()) as db:
        choice = ai.chosen(db)
        lists = parsing.load_terms(db)
    # No database connection is held during the minutes that the model takes.
    parsed = parsing.parse(lists, (text or "").split("\f"), choice)
    _save(
        document_id,
        claimed_at,
        keys=identity.text_keys(text or "") | identity.draft_keys(parsed.draft.candidate),
        status=DocumentStatus.REVIEW,
        draft=parsed.draft.model_dump(mode="json"),
        model=parsed.model,
        parse_ms=parsed.milliseconds,
        input_tokens=parsed.input_tokens,
        output_tokens=parsed.output_tokens,
    )
    log.info("resume %s read in %.0fs", document_id, parsed.milliseconds / 1000)


def _wanted() -> int:
    """Say how many resumes the chosen AI may read at the same time."""
    with Session(get_engine()) as db:
        return get_ai_settings().providers[ai.chosen(db).provider].parallel


def _loop(stop: threading.Event, ready: threading.Event, place: int) -> None:
    """Keep reading until told to stop. A database outage only pauses it.

    Only the first thread adds spreadsheet rows: each row must see the ones before it, or the same
    person could be added twice.
    """
    while not stop.is_set():
        try:
            if place == 0 and not ready.is_set():
                _requeue_interrupted()
                ready.set()
            if not ready.is_set() or (place and place >= _wanted()):
                pause = _PAUSE_WHEN_SPARE
            else:
                rows = place == 0 and imports.add_waiting_rows()
                pause = 0.0 if run_one() or rows else _PAUSE
        except Exception:
            log.exception("the resume reader will try again shortly")
            pause = _PAUSE_AFTER_ERROR
        stop.wait(pause)


def _embed(stop: threading.Event) -> None:
    """Keep preparing profiles for searching by meaning until told to stop."""
    while not stop.is_set():
        try:
            pause = 0.0 if meaning.run_some() else _PAUSE_WHEN_SPARE
        except AppError:
            pause = _PAUSE_WITHOUT_AI
        except Exception:
            log.exception("preparing profiles for search will be tried again shortly")
            pause = _PAUSE_AFTER_ERROR
        stop.wait(pause)


@contextmanager
def running() -> Iterator[None]:
    """Read resumes for as long as the app runs, if the config says so.

    Yields:
        Nothing; the worker runs beside the app.
    """
    if get_settings().resumes.worker:
        with _reading():
            yield
    else:
        yield


@contextmanager
def _reading() -> Iterator[None]:
    """Run the threads that read resumes and prepare profiles for search."""
    stop, ready = threading.Event(), threading.Event()
    most = max(provider.parallel for provider in get_ai_settings().providers.values())
    for place in range(most):
        threading.Thread(
            target=_loop, args=(stop, ready, place), name=f"resume-reader-{place}", daemon=True
        ).start()
    threading.Thread(target=_embed, args=(stop,), name="profile-embedder", daemon=True).start()
    try:
        yield
    finally:
        # A resume that is halfway goes back in line when the app starts again.
        stop.set()


def _unread() -> bool:
    """Say whether resumes or spreadsheet rows are waiting, or were left halfway."""
    paused = select(ImportBatch.id).where(ImportBatch.state == ImportState.PAUSED)
    resumes = select(Document.id).where(
        Document.status.in_((DocumentStatus.QUEUED, *_IN_PROGRESS)),
        or_(Document.import_id.is_(None), Document.import_id.not_in(paused)),
    )
    with Session(get_engine()) as db:
        return db.scalar(resumes.limit(1)) is not None or imports.rows_waiting(db)


def waiting() -> bool:
    """Say whether there is anything to do in the background.

    Returns:
        True if :func:`drain` would find work.
    """
    return _unread() or meaning.waiting()


def drain(limit: float) -> None:
    """Read everything that is waiting, then stop. Only one process may do this at a time.

    Args:
        limit: Stop after this many seconds, even if there is more.
    """
    end = time.monotonic() + limit
    patience = time.monotonic() + _PATIENCE
    with _reading():
        while time.monotonic() < end:
            if _unread():
                patience = time.monotonic() + _PATIENCE
            elif time.monotonic() > patience or not meaning.waiting():
                return
            time.sleep(_PAUSE)
    log.warning("stopped reading after %.0fs with more to do", limit)

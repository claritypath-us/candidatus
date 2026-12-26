"""Reading waiting resumes in the background, one at a time.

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

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.enums import DocumentStatus
from candidatus.errors import AppError
from candidatus.models import Document, DocumentFile
from candidatus.services import ai, parsing, reading

log = logging.getLogger("candidatus")

_PAUSE = 1.0
_PAUSE_AFTER_ERROR = 15.0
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
    """Take the oldest waiting resume, giving up on ones that keep crashing the app."""
    limit = get_settings().resumes.max_attempts
    with Session(get_engine()) as db, db.begin():
        document = db.scalar(
            select(Document)
            .where(Document.status == DocumentStatus.QUEUED)
            .order_by(Document.uploaded_at)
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


def _save(document_id: UUID, claimed_at: datetime, **values: Any) -> bool:  # noqa: ANN401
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
        status=DocumentStatus.REVIEW,
        draft=parsed.draft.model_dump(mode="json"),
        model=parsed.model,
        parse_ms=parsed.milliseconds,
        input_tokens=parsed.input_tokens,
        output_tokens=parsed.output_tokens,
    )
    log.info("resume %s read in %.0fs", document_id, parsed.milliseconds / 1000)


def _loop(stop: threading.Event) -> None:
    """Keep reading until told to stop. A database outage only pauses it."""
    ready = False
    while not stop.is_set():
        try:
            if not ready:
                _requeue_interrupted()
                ready = True
            pause = 0.0 if run_one() else _PAUSE
        except Exception:
            log.exception("the resume reader will try again shortly")
            pause = _PAUSE_AFTER_ERROR
        stop.wait(pause)


@contextmanager
def running() -> Iterator[None]:
    """Read resumes for as long as the app runs, if the config says so.

    Yields:
        Nothing; the worker runs beside the app.
    """
    if not get_settings().resumes.worker:
        yield
        return
    stop = threading.Event()
    threading.Thread(target=_loop, args=(stop,), name="resume-reader", daemon=True).start()
    try:
        yield
    finally:
        # A resume that is halfway goes back in line when the app starts again.
        stop.set()

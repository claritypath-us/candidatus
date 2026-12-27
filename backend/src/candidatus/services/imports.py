"""Batches: many resumes at once, or the rows of a spreadsheet."""

import logging
import zipfile
import zlib
from collections.abc import Iterator
from typing import IO, Any
from uuid import UUID

from sqlalchemy import ColumnElement, String, and_, case, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.db import get_engine
from candidatus.enums import ChangeSource, DocumentStatus, ImportState, ItemStatus
from candidatus.errors import AppError, ConflictError, NotFoundError
from candidatus.models import Candidate, Document, ImportBatch, ImportItem, User
from candidatus.schemas import (
    CandidateCreate,
    FilesAdded,
    ImportCreate,
    ImportItemOut,
    ImportItemPage,
    ImportOut,
    NoteIn,
    RowDecision,
)
from candidatus.services import audit, candidates, documents, identity, notes

log = logging.getLogger("candidatus")

_MAX_BATCHES = 50
_PAGE = 50
_ROWS_AT_ONCE = 20
_MAX_NAME = 300
_MEGABYTE = 1024 * 1024
_CRASHED = "Something went wrong while adding this row. Try again, or add this person by hand."
_BAD_ZIP_ENTRY = (RuntimeError, NotImplementedError, zipfile.BadZipFile, zlib.error, EOFError)

_status: ColumnElement[Any] = case(
    (ImportItem.status.is_not(None), cast(ImportItem.status, String)),
    (Document.status == DocumentStatus.QUEUED, ItemStatus.WAITING.value),
    (Document.status == DocumentStatus.PARSING, ItemStatus.READING.value),
    else_=cast(Document.status, String),
)


def _has_match(actor: Actor) -> ColumnElement[bool]:
    """Match items that wait for a check and may be about someone already here."""
    return and_(
        _status == ItemStatus.REVIEW.value,
        or_(ImportItem.document_id.is_(None), identity.document_has_match(actor)),
    )


# --- Adding files -------------------------------------------------------------


def start(db: Session, actor: Actor, data: ImportCreate) -> ImportOut:
    """Start a batch of resumes.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: Its name.

    Returns:
        The empty batch.
    """
    actor.require(Permission.EDIT)
    batch = ImportBatch(name=data.name, state=ImportState.RUNNING, created_by=actor.user.id)
    db.add(batch)
    db.flush()
    audit.record(db, actor, "started", "import", entity_id=batch.id)
    return get(db, actor, batch.id)


def _find(db: Session, actor: Actor, import_id: UUID, *, lock: bool = False) -> ImportBatch:
    """Find one of this person's own batches."""
    actor.require(Permission.EDIT)
    batch = db.get(ImportBatch, import_id, with_for_update=lock, populate_existing=True)
    if batch is None or batch.created_by != actor.user.id:
        raise NotFoundError("That import does not exist.")
    return batch


def add_file(
    db: Session, actor: Actor, import_id: UUID, filename: str, file: IO[bytes]
) -> FilesAdded:
    """Add one resume, or every resume in a ZIP archive, to a batch.

    A file that cannot be used is listed with the reason; it never stops the others.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: The batch.
        filename: The file's name.
        file: Its contents.

    Returns:
        How many files were added, were exact copies, or were refused.

    Raises:
        AppError: If a ZIP archive is too large or holds too many files.
        ConflictError: If the batch was cancelled.
    """
    batch = _find(db, actor, import_id, lock=True)
    if batch.is_list or batch.state == ImportState.CANCELLED:
        raise ConflictError("Files can no longer be added to this import.")
    place = db.scalar(
        select(func.coalesce(func.max(ImportItem.position), 0)).where(
            ImportItem.import_id == import_id
        )
    )
    counts = {"added": 0, "duplicates": 0, "refused": 0}
    for name, content in _files(filename, file):
        place = (place or 0) + 1
        item = ImportItem(import_id=import_id, position=place, filename=_clean(name))
        try:
            if isinstance(content, str):
                raise AppError(content)
            document, duplicate = documents.store(db, actor, name, content, import_id=import_id)
        except AppError as error:
            item.status, item.error = ItemStatus.REFUSED, str(error)
            counts["refused"] += 1
        else:
            item.document_id = document.id
            item.status = ItemStatus.DUPLICATE if duplicate else None
            counts["duplicates" if duplicate else "added"] += 1
        db.add(item)
        db.flush()
    return FilesAdded(**counts)


def _clean(name: str) -> str:
    """Keep a file name and its folders, without characters that cannot be shown."""
    shown = "".join(char for char in name.replace("\\", "/") if char.isprintable())
    return shown[-_MAX_NAME:] or "file"


def _files(filename: str, file: IO[bytes]) -> Iterator[tuple[str, bytes | str]]:
    """Yield a file, or each file in a ZIP archive. Text instead of bytes is a problem."""
    limit = get_settings().resumes.max_megabytes * _MEGABYTE
    settings = get_settings().imports
    head = file.read(4)
    file.seek(0)
    if not head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        yield filename, file.read(limit + 1)
        return
    if file.seek(0, 2) > settings.max_zip_megabytes * _MEGABYTE:
        raise AppError(
            f"This archive is larger than {settings.max_zip_megabytes} MB. Split it into parts."
        )
    file.seek(0)
    try:
        archive = zipfile.ZipFile(file)
    except zipfile.BadZipFile as error:
        raise AppError("This archive is damaged. Try making it again.") from error
    with archive:
        names = set(archive.namelist())
        if names & {"word/document.xml", "xl/workbook.xml"}:  # Office files are ZIP archives too.
            file.seek(0)
            yield filename, file.read(limit + 1)
            return
        entries = [entry for entry in archive.infolist() if _wanted(entry)]
        if not entries:
            raise AppError("This archive has no files in it.")
        if len(entries) > settings.max_files:
            raise AppError(
                f"This archive has {len(entries):,} files. The most is {settings.max_files:,}, "
                "so split it into parts."
            )
        for entry in entries:
            yield entry.filename, _unpack(archive, entry, limit)


def _wanted(entry: zipfile.ZipInfo) -> bool:
    """Leave out folders and the hidden files that computers add to archives."""
    parts = entry.filename.replace("\\", "/").split("/")
    hidden = "__MACOSX" in parts or parts[-1].startswith((".", "~$"))
    return not (entry.is_dir() or hidden or parts[-1].lower() in {"thumbs.db", "desktop.ini"})


def _unpack(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, limit: int) -> bytes | str:
    """Read one file from an archive, never more than one byte over the limit."""
    if entry.flag_bits & 1:
        return "This file is locked with a password."
    try:
        with archive.open(entry) as source:
            return source.read(limit + 1)
    except _BAD_ZIP_ENTRY:
        return "This file is damaged in the archive."


# --- Progress -----------------------------------------------------------------


def _outs(db: Session, actor: Actor, batches: list[ImportBatch]) -> list[ImportOut]:
    """Count what happened in some batches."""
    ids = [batch.id for batch in batches]
    joined = select(ImportItem.import_id).outerjoin(Document).where(ImportItem.import_id.in_(ids))
    counts: dict[UUID, dict[ItemStatus, int]] = {key: {} for key in ids}
    rows = db.execute(
        joined.add_columns(_status, func.count()).group_by(ImportItem.import_id, _status)
    )
    for key, status, count in rows:
        counts[key][ItemStatus(status)] = count
    flagged: dict[UUID, int] = dict(
        db.execute(
            joined.add_columns(func.count()).where(_has_match(actor)).group_by(ImportItem.import_id)
        ).all()
    )
    return [
        ImportOut(
            id=batch.id,
            name=batch.name,
            is_list=batch.is_list,
            state=batch.state,
            created_at=batch.created_at,
            created_by=batch.author.name,
            total=sum(counts[batch.id].values()),
            counts=counts[batch.id],
            possible_duplicates=flagged.get(batch.id, 0),
        )
        for batch in batches
    ]


def get(db: Session, actor: Actor, import_id: UUID) -> ImportOut:
    """Get a batch and its counts.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: Which batch.

    Returns:
        How far it is.
    """
    return _outs(db, actor, [_find(db, actor, import_id)])[0]


def latest(db: Session, actor: Actor) -> list[ImportOut]:
    """List your latest batches, newest first.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        Up to 50 batches with their counts.
    """
    actor.require(Permission.EDIT)
    rows = db.scalars(
        select(ImportBatch)
        .where(ImportBatch.created_by == actor.user.id)
        .options(joinedload(ImportBatch.author))
        .order_by(ImportBatch.created_at.desc())
        .limit(_MAX_BATCHES)
    )
    return _outs(db, actor, list(rows))


def items(
    db: Session,
    actor: Actor,
    import_id: UUID,
    status: ItemStatus | None,
    page: int,
    *,
    possible_duplicates: bool = False,
) -> ImportItemPage:
    """List the files or rows of a batch, in their original order.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: Which batch.
        status: Only ones with this status.
        page: Which page, starting at 1.
        possible_duplicates: Only ones that may be about someone who is already here.

    Returns:
        One page of them.
    """
    _find(db, actor, import_id)
    query = (
        select(ImportItem, Document, _status, Candidate)
        .outerjoin(Document, Document.id == ImportItem.document_id)
        .outerjoin(
            Candidate,
            and_(
                Candidate.id == func.coalesce(ImportItem.candidate_id, Document.candidate_id),
                actor.sees(),
            ),
        )
        .where(ImportItem.import_id == import_id)
    )
    if status:
        query = query.where(_status == status.value)
    if possible_duplicates:
        query = query.where(_has_match(actor))
    total = db.scalar(
        select(func.count()).select_from(query.with_only_columns(ImportItem.id).subquery())
    )
    rows = db.execute(query.order_by(ImportItem.position).limit(_PAGE).offset((page - 1) * _PAGE))
    return ImportItemPage(
        items=[
            _item(db, actor, item=item, document=document, status=name, saved=saved)
            for item, document, name, saved in rows
        ],
        total=total or 0,
        page=page,
        page_size=_PAGE,
    )


def _item(
    db: Session,
    actor: Actor,
    *,
    item: ImportItem,
    document: Document | None,
    status: str,
    saved: Candidate | None,
) -> ImportItemOut:
    """Describe one file or row."""
    result = ImportItemOut(
        id=item.id,
        name=item.filename,
        person=saved.display_name if saved else None,
        detail=None,
        status=ItemStatus(status),
        # An exact copy is not to blame for problems with the first one.
        error=item.error or (document.error if document and not item.status else None),
        document_id=item.document_id,
        candidate_id=saved.id if saved else None,
        matches=[],
        similar=[],
    )
    found = item.data or ((document.draft or {}).get("candidate") if document else None)
    if found and not saved:
        first = found.get("preferred_name") or found.get("first_name")
        result.person = " ".join(part for part in (first, found.get("last_name")) if part) or None
        job = [found.get("current_title"), found.get("current_employer")]
        result.detail = " at ".join(part for part in job if part) or None
    if result.status == ItemStatus.REVIEW:
        if document:
            result.matches, result.similar = identity.of_document(db, actor, document.id)
        elif item.data:
            row = CandidateCreate.model_validate(item.data)
            result.matches = identity.people_like(db, actor, row)
    return result


# --- Pause, cancel, retry -----------------------------------------------------


def set_paused(db: Session, actor: Actor, import_id: UUID, *, paused: bool) -> ImportOut:
    """Pause a batch, or let it go on. A resume that is being read is finished first.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: Which batch.
        paused: True to pause.

    Returns:
        The batch.

    Raises:
        ConflictError: If it was cancelled.
    """
    batch = _find(db, actor, import_id, lock=True)
    if batch.state == ImportState.CANCELLED:
        raise ConflictError("This import was cancelled.")
    batch.state = ImportState.PAUSED if paused else ImportState.RUNNING
    audit.record(db, actor, "paused" if paused else "resumed", "import", entity_id=import_id)
    db.flush()
    return get(db, actor, import_id)


def cancel(db: Session, actor: Actor, import_id: UUID) -> ImportOut:
    """Stop a batch. Files that were not read yet are deleted; the rest stays.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: Which batch.

    Returns:
        The batch.
    """
    batch = _find(db, actor, import_id, lock=True)
    if batch.state == ImportState.CANCELLED:
        return get(db, actor, import_id)
    batch.state = ImportState.CANCELLED
    db.execute(
        update(ImportItem)
        .where(ImportItem.import_id == import_id, ImportItem.status == ItemStatus.WAITING)
        .values(status=ItemStatus.CANCELLED, data=None)
    )
    waiting = list(
        db.scalars(
            select(Document.id)
            .where(Document.import_id == import_id, Document.status == DocumentStatus.QUEUED)
            .with_for_update()
        )
    )
    # Another batch may count on the same file, which was stored only once.
    shared = set(
        db.scalars(
            select(ImportItem.document_id).where(
                ImportItem.document_id.in_(waiting), ImportItem.import_id != import_id
            )
        )
    )
    unwanted = [key for key in waiting if key not in shared]
    db.execute(update(Document).where(Document.id.in_(shared)).values(import_id=None))
    db.execute(
        update(ImportItem)
        .where(ImportItem.document_id.in_(unwanted))
        .values(status=ItemStatus.CANCELLED, document_id=None)
    )
    db.execute(delete(Document).where(Document.id.in_(unwanted)))
    audit.record(db, actor, "cancelled", "import", entity_id=import_id)
    db.flush()
    return get(db, actor, import_id)


def retry(db: Session, actor: Actor, import_id: UUID) -> ImportOut:
    """Put everything that failed in a batch back in line.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        import_id: Which batch.

    Returns:
        The batch.

    Raises:
        ConflictError: If it was cancelled.
    """
    batch = _find(db, actor, import_id, lock=True)
    if batch.state == ImportState.CANCELLED:
        raise ConflictError("This import was cancelled. Open a file to try it again by itself.")
    failed = select(ImportItem.document_id).where(
        ImportItem.import_id == import_id, ImportItem.status.is_(None)
    )
    db.execute(
        update(Document)
        .where(Document.id.in_(failed), Document.status == DocumentStatus.FAILED)
        .values(status=DocumentStatus.QUEUED, error=None, attempts=0, import_id=import_id)
    )
    db.execute(
        update(ImportItem)
        .where(ImportItem.import_id == import_id, ImportItem.status == ItemStatus.FAILED)
        .values(status=ItemStatus.WAITING, error=None)
    )
    audit.record(db, actor, "retried", "import", entity_id=import_id)
    db.flush()
    return get(db, actor, import_id)


# --- Spreadsheet rows ---------------------------------------------------------


def rows_waiting(db: Session) -> bool:
    """Say whether spreadsheet rows are waiting to be added.

    Args:
        db: The current transaction.

    Returns:
        True if there are any, not counting paused imports.
    """
    query = (
        select(ImportItem.id)
        .join(ImportBatch, ImportBatch.id == ImportItem.import_id)
        .where(ImportItem.status == ItemStatus.WAITING, ImportBatch.state == ImportState.RUNNING)
    )
    return db.scalar(query.limit(1)) is not None


def add_waiting_rows() -> bool:
    """Add the next few spreadsheet rows as candidates. Runs in the background.

    A row that may be about someone who is already here waits for a person to decide.

    Returns:
        True if there were any.
    """
    with Session(get_engine()) as db, db.begin():
        rows = db.execute(
            select(ImportItem, ImportBatch)
            .join(ImportBatch, ImportBatch.id == ImportItem.import_id)
            .where(
                ImportItem.status == ItemStatus.WAITING, ImportBatch.state == ImportState.RUNNING
            )
            .order_by(ImportBatch.created_at, ImportItem.position)
            .limit(_ROWS_AT_ONCE)
            .with_for_update(of=ImportItem, skip_locked=True)
        ).all()
        for item, batch in rows:
            owner = db.get_one(User, batch.created_by)
            actor = Actor(owner, f"import-{batch.id}", ChangeSource.IMPORT)
            try:
                with db.begin_nested():
                    _add_row(db, actor, item)
            except AppError as error:
                item.status, item.error, item.data = ItemStatus.REFUSED, str(error), None
            except Exception:
                log.exception("import row %s could not be added", item.id)
                item.status, item.error = ItemStatus.FAILED, _CRASHED
        return bool(rows)


def _add_row(db: Session, actor: Actor, item: ImportItem) -> None:
    """Add one row, unless the person may be here already."""
    data = CandidateCreate.model_validate(item.data)
    if identity.people_like(db, actor, data):
        item.status = ItemStatus.REVIEW
        return
    _finish_row(item, candidates.create(db, actor, data))


def _finish_row(item: ImportItem, candidate_id: UUID | None) -> None:
    """Close a row. Its details are on the candidate now, so the copy is deleted."""
    item.status = ItemStatus.DONE if candidate_id else ItemStatus.SKIPPED
    item.candidate_id = candidate_id
    item.data = None


def _row_to_check(db: Session, actor: Actor, item_id: UUID) -> ImportItem:
    """Find a row that waits for a decision."""
    actor.require(Permission.EDIT)
    item = db.scalar(
        select(ImportItem)
        .join(ImportBatch, ImportBatch.id == ImportItem.import_id)
        .where(ImportItem.id == item_id, ImportBatch.created_by == actor.user.id)
        .with_for_update(of=ImportItem)
    )
    if item is None:
        raise NotFoundError("That row does not exist.")
    if item.status != ItemStatus.REVIEW or item.data is None:
        raise ConflictError("Someone has already decided about this row.")
    return item


def save_row(db: Session, actor: Actor, item_id: UUID, decision: RowDecision) -> None:
    """Save a row that may be about someone who is already here.

    Args:
        db: The current transaction.
        actor: The person who decided.
        item_id: Which row.
        decision: Whose profile to fill gaps in, or nobody to add a new candidate.
    """
    item = _row_to_check(db, actor, item_id)
    copier = Actor(actor.user, actor.request_id, ChangeSource.IMPORT)
    data = CandidateCreate.model_validate(item.data)
    candidate_id = decision.candidate_id
    if candidate_id is None:
        candidate_id = candidates.create(db, copier, data)
    else:
        changes = candidates.fill(candidates.get(db, actor, candidate_id), data)
        candidates.change(db, copier, candidate_id, changes)
        if data.note:
            notes.add(db, copier, candidate_id, NoteIn(content=data.note))
    _finish_row(item, candidate_id)


def skip_row(db: Session, actor: Actor, item_id: UUID) -> None:
    """Leave a row out.

    Args:
        db: The current transaction.
        actor: The person who decided.
        item_id: Which row.
    """
    _finish_row(_row_to_check(db, actor, item_id), None)


def skip_rows(db: Session, actor: Actor, import_id: UUID) -> ImportOut:
    """Leave out every row that still waits for a decision.

    Args:
        db: The current transaction.
        actor: The person who decided.
        import_id: Which batch.

    Returns:
        The batch.
    """
    _find(db, actor, import_id, lock=True)
    db.execute(
        update(ImportItem)
        .where(ImportItem.import_id == import_id, ImportItem.status == ItemStatus.REVIEW)
        .values(status=ItemStatus.SKIPPED, data=None)
    )
    audit.record(db, actor, "skipped", "import", entity_id=import_id)
    return get(db, actor, import_id)


def add_rows(db: Session, actor: Actor, name: str, rows: list[dict[str, Any]]) -> ImportOut:
    """Put the rows of a spreadsheet in line.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        name: The spreadsheet's name.
        rows: Column values for ``import_items``.

    Returns:
        The new batch.
    """
    batch = ImportBatch(
        name=_clean(name), is_list=True, state=ImportState.RUNNING, created_by=actor.user.id
    )
    db.add(batch)
    db.flush()
    db.add_all(ImportItem(import_id=batch.id, **row) for row in rows)
    audit.record(
        db, actor, "started", "import", entity_id=batch.id, changes={"rows": [None, len(rows)]}
    )
    db.flush()
    return get(db, actor, batch.id)

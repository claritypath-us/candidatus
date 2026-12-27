"""Resumes: uploading, waiting in line, reviewing and approving."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePath
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import ChangeSource, DocumentStatus
from candidatus.errors import AppError, ConflictError, NotFoundError
from candidatus.models import Candidate, Document, DocumentFile
from candidatus.schemas import (
    CandidateCreate,
    DocumentDetail,
    DocumentOut,
    EducationIn,
    PositionIn,
    ResumeApproval,
    ResumeDraft,
    ResumeQueue,
    Uploaded,
)
from candidatus.services import ai, audit, candidates, identity, reading
from candidatus.services.index import reindex

_MAX_NAME = 200
_BUSY = {DocumentStatus.QUEUED, DocumentStatus.READING, DocumentStatus.PARSING}


def upload(
    db: Session, actor: Actor, filename: str, content: bytes, target_id: UUID | None
) -> Uploaded:
    """Store a resume and put it in line to be read.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        filename: Its original name.
        content: The whole file.
        target_id: The candidate whose profile it was added from, if any.

    Returns:
        The document. An exact copy of an earlier file returns the earlier document.

    Raises:
        AppError: If the file is empty, too large or not a kind that can be read.
    """
    actor.require(Permission.EDIT)
    if target_id:
        candidates.get(db, actor, target_id, edit=True)
    document, duplicate = store(db, actor, filename, content, target_id=target_id)
    return Uploaded(document=DocumentOut.model_validate(document), duplicate=duplicate)


def store(
    db: Session,
    actor: Actor,
    filename: str,
    content: bytes,
    *,
    target_id: UUID | None = None,
    import_id: UUID | None = None,
) -> tuple[Document, bool]:
    """Check and store one file, unless this person can already see an exact copy.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        filename: Its original name.
        content: The whole file.
        target_id: The candidate whose profile it was added from, if any.
        import_id: The batch it belongs to, if any.

    Returns:
        The document, and whether it was already here.

    Raises:
        AppError: If the file is empty, too large or not a kind that can be read.
    """
    limit = get_settings().resumes.max_megabytes
    if not content:
        raise AppError("This file is empty.")
    if len(content) > limit * 1024 * 1024:
        raise AppError(f"This file is larger than {limit} MB.")
    # Browsers send only a name, but nothing stops other programs from sending a path.
    name = PurePath(filename.replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable())[-_MAX_NAME:] or "resume"
    kind = reading.detect(name, content)
    digest = hashlib.sha256(content).hexdigest()
    # The same person sending the same file twice at once must wait for the first to finish.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{actor.user.id}{digest}"))))
    # A copy that is private to someone else is not mentioned; this person gets their own.
    same = db.scalar(
        select(Document)
        .where(Document.sha256 == digest, actor.sees_document())
        .order_by(Document.uploaded_at)
        .limit(1)
    )
    if same:
        return same, True
    document = Document(
        filename=name,
        mime_type=kind,
        file_size=len(content),
        sha256=digest,
        target_id=target_id,
        import_id=import_id,
        uploaded_by=actor.user.id,
        status=DocumentStatus.QUEUED,
    )
    db.add(document)
    db.flush()
    db.add(DocumentFile(document_id=document.id, content=content))
    # The file name can hold a person's name, so it is logged only once it belongs to a
    # candidate, where erasing them clears it.
    audit.record(db, actor, "uploaded", "document", entity_id=document.id)
    db.flush()
    db.refresh(document)
    return document, False


def _get(db: Session, actor: Actor, document_id: UUID, *, lock: bool = False) -> Document:
    """Find a document that this person may see."""
    query = select(Document).where(Document.id == document_id, actor.sees_document())
    if lock:
        query = query.with_for_update()
    document = db.scalar(query.execution_options(populate_existing=True))
    if document is None:
        raise NotFoundError("That resume does not exist. Someone may have removed it.")
    return document


def queue(db: Session, actor: Actor) -> ResumeQueue:
    """List your own single resumes that are not on a candidate's record yet, newest first.

    Resumes in a batch are listed with their batch instead.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        The resumes, and which model reads them.
    """
    actor.require(Permission.EDIT)
    rows = db.scalars(
        select(Document)
        .where(
            Document.status != DocumentStatus.DONE,
            Document.import_id.is_(None),
            Document.uploaded_by == actor.user.id,
        )
        .order_by(Document.uploaded_at.desc())
    )
    return ResumeQueue(
        reader=ai.reader(db),
        max_megabytes=get_settings().resumes.max_megabytes,
        items=[DocumentOut.model_validate(row) for row in rows],
    )


def of_candidate(db: Session, actor: Actor, candidate_id: UUID) -> list[DocumentOut]:
    """List a candidate's resumes, newest first.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        candidate_id: Whose.

    Returns:
        Every version that was approved.
    """
    actor.allow(db.get(Candidate, candidate_id))
    rows = db.scalars(
        select(Document)
        .where(Document.candidate_id == candidate_id)
        .order_by(Document.uploaded_at.desc())
    )
    return [DocumentOut.model_validate(row) for row in rows]


def detail(db: Session, actor: Actor, document_id: UUID) -> DocumentDetail:
    """Get a resume with its text, its draft and people who may be the same person.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        document_id: Which resume.

    Returns:
        Everything the review page shows.
    """
    document = _get(db, actor, document_id)
    draft = ResumeDraft.model_validate(document.draft) if document.draft else None
    waiting = document.status in {DocumentStatus.REVIEW, DocumentStatus.FAILED}
    matches, similar = identity.of_document(db, actor, document_id) if waiting else ([], [])
    return DocumentDetail(
        **DocumentOut.model_validate(document).model_dump(),
        target_id=document.target_id,
        text=document.text,
        draft=draft,
        matches=matches,
        similar=similar,
    )


def file(db: Session, actor: Actor, document_id: UUID) -> tuple[Document, bytes]:
    """Get the original file.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        document_id: Which resume.

    Returns:
        The document and its contents.
    """
    document = _get(db, actor, document_id)
    stored = db.get_one(DocumentFile, document_id)
    return document, stored.content


def page_picture(db: Session, actor: Actor, document_id: UUID, number: int) -> bytes:
    """Draw one page of a PDF.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        document_id: Which resume.
        number: The page, starting at 1.

    Returns:
        A JPEG picture.

    Raises:
        NotFoundError: If the file is not a PDF or has no such page.
    """
    document, content = file(db, actor, document_id)
    if document.mime_type != reading.PDF:
        raise NotFoundError("Only PDF pages can be drawn.")
    return reading.picture_of_page(content, number)


def retry(db: Session, actor: Actor, document_id: UUID) -> None:
    """Put a resume back in line, for example after choosing another model.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        document_id: Which resume.

    Raises:
        ConflictError: If it is being read or was already approved.
    """
    actor.require(Permission.EDIT)
    document = _get(db, actor, document_id, lock=True)
    if document.status not in {DocumentStatus.REVIEW, DocumentStatus.FAILED}:
        raise ConflictError("This resume is being read, or has already been approved.")
    document.status = DocumentStatus.QUEUED
    # Someone is waiting for this one, so it no longer pauses or queues with its batch.
    document.import_id = None
    document.error = None
    document.attempts = 0


def approve(db: Session, actor: Actor, document_id: UUID, data: ResumeApproval) -> UUID:
    """Save the checked details to a new or an existing candidate, with the resume attached.

    Args:
        db: The current transaction.
        actor: The person who checked them.
        document_id: Which resume.
        data: The details, as corrected.

    Returns:
        The candidate's id.

    Raises:
        ConflictError: If the resume is still being read or was already approved.
    """
    actor.require(Permission.EDIT)
    document = _get(db, actor, document_id, lock=True)
    if document.status == DocumentStatus.DONE:
        raise ConflictError("This resume has already been approved.")
    if document.status in _BUSY:
        raise ConflictError("This resume is still being read.")
    reader = replace(actor, source=ChangeSource.RESUME)
    if data.candidate_id:
        candidate_id = data.candidate_id
        candidates.change(db, reader, candidate_id, data.candidate)
    else:
        fields = data.candidate.model_dump(exclude_unset=True)
        candidate_id = candidates.create(db, reader, CandidateCreate(**fields))
    # The current title and employer were checked on the form, so jobs must not replace them.
    entries: list[PositionIn | EducationIn] = [*data.positions, *data.education]
    for entry in entries:
        candidates.save_entry(db, reader, candidate_id, entry, sync_current=False)
    document.candidate_id = candidate_id
    document.target_id = None
    document.document_date = data.document_date
    document.status = DocumentStatus.DONE
    document.error = None
    document.reviewed_by = actor.user.id
    document.reviewed_at = datetime.now(UTC)
    identity.approve_document(db, document_id)
    audit.record(
        db, reader, "added", "document",
        entity_id=document.id, candidate_id=candidate_id,
        changes={"resume": [None, document.filename]},
    )  # fmt: skip
    reindex(db, [candidate_id])
    return candidate_id


def remove(db: Session, actor: Actor, document_id: UUID) -> None:
    """Delete a resume and its file. Details already saved to a candidate stay.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        document_id: Which resume.
    """
    actor.require(Permission.EDIT)
    document = _get(db, actor, document_id, lock=True)
    candidate_id, name = document.candidate_id, document.filename
    if candidate_id:
        actor.require(Permission.ARCHIVE)
        actor.allow(db.get(Candidate, candidate_id), edit=True)
    db.execute(delete(Document).where(Document.id == document_id))
    audit.record(
        db, actor, "removed", "document",
        entity_id=document_id, candidate_id=candidate_id,
        changes={"resume": [name, None]} if candidate_id else None,
    )  # fmt: skip
    if candidate_id:
        reindex(db, [candidate_id])

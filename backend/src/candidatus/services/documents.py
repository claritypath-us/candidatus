"""Resumes: uploading, waiting in line, reviewing and approving."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePath
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import ChangeSource, ContactKind, DocumentStatus
from candidatus.errors import AppError, ConflictError, NotFoundError
from candidatus.models import Candidate, Contact, Document, DocumentFile
from candidatus.schemas import (
    CandidateCreate,
    DocumentDetail,
    DocumentOut,
    EducationIn,
    Match,
    PositionIn,
    ResumeApproval,
    ResumeDraft,
    ResumeQueue,
    Uploaded,
)
from candidatus.services import ai, audit, candidates, reading
from candidatus.services.index import reindex
from candidatus.text import normalize, normalize_contact

_MAX_NAME = 200
_MAX_MATCHES = 5
_BUSY = {DocumentStatus.QUEUED, DocumentStatus.READING, DocumentStatus.PARSING}
_SAME = {
    ContactKind.EMAIL: "Same email",
    ContactKind.PHONE: "Same phone",
    ContactKind.LINKEDIN: "Same LinkedIn profile",
}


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
    limit = get_settings().resumes.max_megabytes
    if not content:
        raise AppError("This file is empty.")
    if len(content) > limit * 1024 * 1024:
        raise AppError(f"This file is larger than {limit} MB.")
    if target_id and db.get(Candidate, target_id) is None:
        raise NotFoundError("That candidate does not exist.")
    # Browsers send only a name, but nothing stops other programs from sending a path.
    name = PurePath(filename.replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable())[-_MAX_NAME:] or "resume"
    values = {
        "filename": name,
        "mime_type": reading.detect(name, content),
        "file_size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "target_id": target_id,
        "uploaded_by": actor.user.id,
        "status": DocumentStatus.QUEUED,
        "attempts": 0,
    }
    new_id = db.scalar(
        insert(Document)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[Document.sha256])
        .returning(Document.id)
    )
    if new_id is None:
        same = db.scalars(select(Document).where(Document.sha256 == values["sha256"])).one()
        return Uploaded(document=DocumentOut.model_validate(same), duplicate=True)
    db.add(DocumentFile(document_id=new_id, content=content))
    # The file name can hold a person's name, so it is logged only once it belongs to a
    # candidate, where erasing them clears it.
    audit.record(db, actor, "uploaded", "document", entity_id=new_id)
    db.flush()
    return Uploaded(document=DocumentOut.model_validate(_get(db, actor, new_id)), duplicate=False)


def _get(db: Session, actor: Actor, document_id: UUID, *, lock: bool = False) -> Document:
    """Find a document that this person may see."""
    document = db.get(Document, document_id, with_for_update=lock, populate_existing=True)
    if document is None or not (document.candidate_id or actor.can(Permission.EDIT)):
        raise NotFoundError("That resume does not exist. Someone may have removed it.")
    return document


def queue(db: Session, actor: Actor) -> ResumeQueue:
    """List the resumes that are not on a candidate's record yet, newest first.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        The resumes, and which model reads them.
    """
    actor.require(Permission.EDIT)
    rows = db.scalars(
        select(Document)
        .where(Document.status != DocumentStatus.DONE)
        .order_by(Document.uploaded_at.desc())
    )
    return ResumeQueue(
        reader=ai.reader(db),
        max_megabytes=get_settings().resumes.max_megabytes,
        items=[DocumentOut.model_validate(row) for row in rows],
    )


def of_candidate(db: Session, candidate_id: UUID) -> list[DocumentOut]:
    """List a candidate's resumes, newest first.

    Args:
        db: The current transaction.
        candidate_id: Whose.

    Returns:
        Every version that was approved.
    """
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
    return DocumentDetail(
        **DocumentOut.model_validate(document).model_dump(),
        target_id=document.target_id,
        text=document.text,
        draft=draft,
        matches=_matches(db, draft) if draft and waiting else [],
    )


def _matches(db: Session, draft: ResumeDraft) -> list[Match]:
    """Find people with the same contact details or name."""
    person = draft.candidate
    keys = [
        and_(Contact.kind == item.kind, Contact.normalized_value == normalized)
        for item in person.contacts
        if item.kind in _SAME and (normalized := normalize_contact(item.kind, item.value))
    ]
    found: dict[UUID, Match] = {}

    def add(candidate: Candidate, reason: str) -> None:
        """Remember a person once, with the strongest reason."""
        found.setdefault(
            candidate.id,
            Match(
                id=candidate.id,
                display_name=candidate.display_name,
                current_title=candidate.current_title,
                current_employer=candidate.current_employer,
                reason=reason,
            ),
        )

    if keys:
        rows = db.execute(
            select(Candidate, Contact.kind)
            .join(Contact, Contact.candidate_id == Candidate.id)
            .where(or_(*keys))
            .order_by(Contact.kind, Candidate.created_at)
        )
        for candidate, kind in rows:
            add(candidate, _SAME[ContactKind(kind)])
    if person.last_name and (person.first_name or person.preferred_name):
        last = normalize(person.last_name)
        firsts = {normalize(name) for name in (person.first_name, person.preferred_name) if name}
        names: list[ColumnElement[bool]] = [
            and_(
                Candidate.normalized_name.startswith(f"{first} ", autoescape=True),
                Candidate.normalized_name.endswith(f" {last}", autoescape=True),
            )
            for first in sorted(firsts)
        ]
        query = select(Candidate).where(or_(*names)).order_by(Candidate.created_at)
        for candidate in db.scalars(query.limit(_MAX_MATCHES)):
            add(candidate, "Same name")
    return list(found.values())[:_MAX_MATCHES]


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
    db.execute(delete(Document).where(Document.id == document_id))
    audit.record(
        db, actor, "removed", "document",
        entity_id=document_id, candidate_id=candidate_id,
        changes={"resume": [name, None]} if candidate_id else None,
    )  # fmt: skip
    if candidate_id:
        reindex(db, [candidate_id])

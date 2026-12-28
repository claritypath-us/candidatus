"""Files on notes, logged contact and slates. They are only kept and handed back, never read."""

from pathlib import PurePath
from uuid import UUID

from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import get_settings
from candidatus.enums import Role, Visibility
from candidatus.errors import AppError, ForbiddenError, NotFoundError
from candidatus.models import Attachment, AttachmentFile, Candidate, Interaction, Note
from candidatus.schemas import AttachmentOut
from candidatus.services import audit, slates
from candidatus.services.related import Parent

_MAX_NAME = 200
_MISSING = "That file does not exist. Someone may have removed it."


def _allow(db: Session, actor: Actor, row: Attachment, *, edit: bool) -> tuple[UUID | None, bool]:
    """Stop unless this person may see, or add to, what a file belongs to.

    Returns:
        The candidate whose history shows the file, if any, and whether it is restricted.
    """
    if row.slate_id:
        slates.find(db, actor, row.slate_id, edit=edit)
        return None, False
    if row.slate_note_id:
        slate_note = slates.find_note(db, actor, row.slate_note_id, edit=edit)
        return None, slate_note.visibility == Visibility.RESTRICTED
    parent: Note | Interaction | None
    restricted = False
    if row.note_id:
        parent = note = db.get(Note, row.note_id)
        restricted = note is not None and note.visibility == Visibility.RESTRICTED
    else:
        parent = db.get(Interaction, row.interaction_id) if row.interaction_id else None
    if parent is None or (restricted and not actor.can(Permission.RESTRICTED_NOTES)):
        raise NotFoundError(_MISSING)
    actor.allow(db.get(Candidate, parent.candidate_id), edit=edit)
    if edit and parent.created_by != actor.user.id and actor.user.role != Role.ADMIN:
        raise ForbiddenError("Only the author can change the files of this entry.")
    return parent.candidate_id, restricted


def add(
    db: Session, actor: Actor, parent: Parent, parent_id: UUID, *, filename: str, content: bytes
) -> AttachmentOut:
    """Keep a file with a note, a logged contact or a slate.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        parent: What it belongs to.
        parent_id: Which one.
        filename: Its original name.
        content: The whole file.

    Returns:
        The file's details.

    Raises:
        AppError: If the file is empty or too large.
    """
    actor.require(Permission.EDIT)
    limit = get_settings().attachments.max_megabytes
    if not content:
        raise AppError("This file is empty.")
    if len(content) > limit * 1024 * 1024:
        raise AppError(f"This file is larger than {limit} MB.")
    # Browsers send only a name, but nothing stops other programs from sending a path.
    name = PurePath(filename.replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable())[-_MAX_NAME:] or "file"
    row = Attachment(filename=name, file_size=len(content), uploaded_by=actor.user.id)
    setattr(row, parent, parent_id)
    candidate_id, restricted = _allow(db, actor, row, edit=True)
    db.add(row)
    db.flush()
    db.add(AttachmentFile(attachment_id=row.id, content=content))
    _record(db, actor, row, "added", candidate_id, restricted=restricted)
    db.flush()
    db.refresh(row)
    return AttachmentOut.model_validate(row)


def read(db: Session, actor: Actor, attachment_id: UUID) -> tuple[Attachment, bytes]:
    """Read a file.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        attachment_id: Which file.

    Returns:
        Its details and contents.
    """
    row = _find(db, actor, attachment_id, edit=False)
    return row, db.get_one(AttachmentFile, row.id).content


def _find(db: Session, actor: Actor, attachment_id: UUID, *, edit: bool) -> Attachment:
    """Find a file, if this person may see what it belongs to."""
    row = db.get(Attachment, attachment_id)
    if row is None:
        raise NotFoundError(_MISSING)
    try:
        _allow(db, actor, row, edit=edit)
    except NotFoundError as error:
        raise NotFoundError(_MISSING) from error
    return row


def remove(db: Session, actor: Actor, attachment_id: UUID) -> None:
    """Delete a file. On a note or contact, only its author or an administrator may.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        attachment_id: Which file.
    """
    row = _find(db, actor, attachment_id, edit=True)
    candidate_id, restricted = _allow(db, actor, row, edit=True)
    db.delete(row)
    _record(db, actor, row, "removed", candidate_id, restricted=restricted)


def _record(
    db: Session,
    actor: Actor,
    row: Attachment,
    action: str,
    candidate_id: UUID | None,
    *,
    restricted: bool,
) -> None:
    """Log a change to a file, without its name, which can hold a person's name."""
    audit.record(
        db, actor, action, "file",
        entity_id=row.id, candidate_id=candidate_id, restricted=restricted,
    )  # fmt: skip

"""Projects, their slates, and files on notes and slates."""

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, Response, UploadFile

from candidatus import schemas
from candidatus.config import get_settings
from candidatus.deps import Db, Me
from candidatus.services import attachments, projects, slates
from candidatus.services.related import Parent

router = APIRouter(tags=["Projects"])

# Shown in the browser when the contents match; everything else is downloaded.
_SHOWN = {b"%PDF-": "application/pdf", b"\x89PNG\r\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}


@router.get("/projects")
def list_projects(db: Db, actor: Me, *, held: bool = False) -> list[schemas.ProjectRow]:
    """Your projects and those shared with you; or, for administrators, those of leavers."""
    return projects.listed(db, actor, held=held)


@router.post("/projects", status_code=201)
def create_project(db: Db, actor: Me, data: schemas.ProjectIn) -> schemas.ProjectOut:
    """Create a project. It is private to you until you share it."""
    return projects.detail(db, actor, projects.save(db, actor, data))


@router.get("/projects/{project_id}")
def get_project(db: Db, actor: Me, project_id: UUID) -> schemas.ProjectOut:
    """A project with its slates."""
    return projects.detail(db, actor, project_id)


@router.put("/projects/{project_id}")
def update_project(
    db: Db, actor: Me, project_id: UUID, data: schemas.ProjectIn
) -> schemas.ProjectOut:
    """Replace a project's details."""
    return projects.detail(db, actor, projects.save(db, actor, data, project_id))


@router.delete("/projects/{project_id}", status_code=204)
def remove_project(db: Db, actor: Me, project_id: UUID) -> None:
    """Delete a project with its slates, their notes and files. Candidates stay. Owner only."""
    projects.remove(db, actor, project_id)


@router.post("/projects/{project_id}/close")
def close_project(db: Db, actor: Me, project_id: UUID) -> schemas.ProjectOut:
    """Close a finished project. Nothing is removed."""
    projects.set_closed(db, actor, project_id, closed=True)
    return projects.detail(db, actor, project_id)


@router.post("/projects/{project_id}/reopen")
def reopen_project(db: Db, actor: Me, project_id: UUID) -> schemas.ProjectOut:
    """Open a closed project again."""
    projects.set_closed(db, actor, project_id, closed=False)
    return projects.detail(db, actor, project_id)


@router.put("/projects/{project_id}/sharing")
def share_project(
    db: Db, actor: Me, project_id: UUID, data: schemas.SharingIn
) -> schemas.ProjectOut:
    """Let a group or everyone open a project, or stop that. Its candidates are not shared."""
    projects.share(db, actor, project_id, data)
    return projects.detail(db, actor, project_id)


@router.put("/projects/{project_id}/owner", status_code=204)
def give_project(db: Db, actor: Me, project_id: UUID, data: schemas.OwnerIn) -> None:
    """Make someone else the owner."""
    projects.transfer(db, actor, project_id, data.owner_id)


@router.post("/projects/{project_id}/slates", status_code=201)
def create_slate(db: Db, actor: Me, project_id: UUID, data: schemas.SlateIn) -> schemas.SlateOut:
    """Add a slate: one position to fill."""
    return slates.detail(db, actor, slates.save(db, actor, data, project_id=project_id))


@router.get("/slates/{slate_id}")
def get_slate(db: Db, actor: Me, slate_id: UUID) -> schemas.SlateOut:
    """A slate with its candidates, notes and files."""
    return slates.detail(db, actor, slate_id)


@router.put("/slates/{slate_id}")
def update_slate(db: Db, actor: Me, slate_id: UUID, data: schemas.SlateIn) -> schemas.SlateOut:
    """Replace a slate's details."""
    return slates.detail(db, actor, slates.save(db, actor, data, slate_id=slate_id))


@router.delete("/slates/{slate_id}", status_code=204)
def remove_slate(db: Db, actor: Me, slate_id: UUID) -> None:
    """Delete a slate with its notes and files. Candidates stay."""
    slates.remove(db, actor, slate_id)


@router.post("/slates/{slate_id}/candidates")
def add_to_slate(db: Db, actor: Me, slate_id: UUID, data: schemas.SlateAddIn) -> schemas.Changed:
    """Put candidates on a slate. Those already on it stay as they are."""
    return schemas.Changed(candidates=slates.add(db, actor, slate_id, data.candidate_ids))


@router.patch("/slate-candidates/{entry_id}")
def set_stage(db: Db, actor: Me, entry_id: UUID, data: schemas.StageIn) -> schemas.SlateOut:
    """Change how far a candidate is on a slate."""
    return slates.detail(db, actor, slates.set_stage(db, actor, entry_id, data.stage))


@router.delete("/slate-candidates/{entry_id}")
def remove_from_slate(db: Db, actor: Me, entry_id: UUID) -> schemas.SlateOut:
    """Take a candidate off a slate, with the notes about them there."""
    return slates.detail(db, actor, slates.take_off(db, actor, entry_id))


@router.post("/slate-candidates/{entry_id}/share")
def share_slate_candidate(db: Db, actor: Me, entry_id: UUID) -> schemas.SlateOut:
    """Let the groups that can open the project look at this candidate. Candidate's owner only."""
    return slates.detail(db, actor, slates.share_candidate(db, actor, entry_id))


@router.post("/slates/{slate_id}/notes", status_code=201)
def add_slate_note(
    db: Db, actor: Me, slate_id: UUID, data: schemas.SlateNoteCreate
) -> schemas.Created:
    """Write a note on a slate, or about one candidate there."""
    note = schemas.SlateNoteIn(content=data.content, visibility=data.visibility)
    return schemas.Created(
        id=slates.add_note(db, actor, note, slate_id=slate_id, entry_id=data.entry_id)
    )


@router.put("/slate-notes/{note_id}", status_code=204)
def update_slate_note(db: Db, actor: Me, note_id: UUID, data: schemas.SlateNoteIn) -> None:
    """Change a slate's note. Only its author or an administrator may."""
    slates.edit_note(db, actor, note_id, data)


@router.delete("/slate-notes/{note_id}", status_code=204)
def remove_slate_note(db: Db, actor: Me, note_id: UUID) -> None:
    """Delete a slate's note and its files. Only its author or an administrator may."""
    slates.remove_note(db, actor, note_id)


@router.post("/attachments", status_code=201)
def add_attachment(
    db: Db,
    actor: Me,
    file: UploadFile,
    parent: Annotated[Parent, Form()],
    parent_id: Annotated[UUID, Form()],
) -> schemas.AttachmentOut:
    """Keep a file of any kind with a note, a logged contact, a slate or a slate's note."""
    limit = get_settings().attachments.max_megabytes * 1024 * 1024
    content = file.file.read(limit + 1)
    return attachments.add(
        db, actor, parent, parent_id, filename=file.filename or "", content=content
    )


@router.get("/attachments/{attachment_id}/file", response_class=Response)
def get_attachment(db: Db, actor: Me, attachment_id: UUID) -> Response:
    """The file. PDFs and pictures open in the browser; others download."""
    row, content = attachments.read(db, actor, attachment_id)
    shown = next((kind for start, kind in _SHOWN.items() if content.startswith(start)), None)
    return Response(
        content,
        media_type=shown or "application/octet-stream",
        headers={
            "Content-Disposition": (
                f"{'inline' if shown else 'attachment'}; "
                f"filename*=UTF-8''{quote(row.filename, safe='')}"
            ),
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
        },
    )


@router.delete("/attachments/{attachment_id}", status_code=204)
def remove_attachment(db: Db, actor: Me, attachment_id: UUID) -> None:
    """Delete a file."""
    attachments.remove(db, actor, attachment_id)

"""Batches of resumes and candidate lists."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, Query, UploadFile

from candidatus import schemas
from candidatus.config import get_settings
from candidatus.deps import Db, Me
from candidatus.enums import ItemStatus, ListField
from candidatus.services import imports, spreadsheets

router = APIRouter(tags=["Imports"])


@router.post("/imports", status_code=201)
def start_import(db: Db, actor: Me, data: schemas.ImportCreate) -> schemas.ImportOut:
    """Start a batch of resumes. Add files to it one at a time."""
    return imports.start(db, actor, data)


@router.get("/imports")
def list_imports(db: Db, actor: Me) -> list[schemas.ImportOut]:
    """The latest batches, newest first."""
    return imports.latest(db, actor)


def _content(file: UploadFile) -> bytes:
    """Read an uploaded spreadsheet, never much more than the limit."""
    return file.file.read(get_settings().resumes.max_megabytes * 1024 * 1024 + 1)


@router.post("/imports/lists/preview")
def preview_list(actor: Me, file: UploadFile) -> schemas.ListPreview:
    """Show the columns of a CSV or XLSX file and where they would go. Nothing is saved."""
    return spreadsheets.preview(actor, file.filename or "", _content(file))


@router.post("/imports/lists", status_code=201)
def import_list(
    db: Db, actor: Me, file: UploadFile, fields: Annotated[list[ListField], Form()]
) -> schemas.ImportOut:
    """Add the people in a CSV or XLSX file. Send one field per column, in order."""
    return spreadsheets.add(db, actor, file.filename or "", _content(file), fields)


@router.get("/imports/{import_id}")
def get_import(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """A batch and how far it is."""
    return imports.get(db, actor, import_id)


@router.post("/imports/{import_id}/files", status_code=201)
def add_import_file(db: Db, actor: Me, import_id: UUID, file: UploadFile) -> schemas.FilesAdded:
    """Add one resume, or a ZIP archive of resumes, to a batch."""
    return imports.add_file(db, actor, import_id, file.filename or "", file.file)


@router.get("/imports/{import_id}/items")
def list_import_items(
    db: Db,
    actor: Me,
    import_id: UUID,
    *,
    status: ItemStatus | None = None,
    possible_duplicates: bool = False,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
) -> schemas.ImportItemPage:
    """The files or rows of a batch, one page at a time."""
    return imports.items(
        db, actor, import_id, status, page, possible_duplicates=possible_duplicates
    )


@router.post("/imports/{import_id}/pause")
def pause_import(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """Stop reading new files from a batch until it is resumed."""
    return imports.set_paused(db, actor, import_id, paused=True)


@router.post("/imports/{import_id}/resume")
def resume_import(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """Go on with a paused batch."""
    return imports.set_paused(db, actor, import_id, paused=False)


@router.post("/imports/{import_id}/cancel")
def cancel_import(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """Stop a batch and delete the files that were not read yet."""
    return imports.cancel(db, actor, import_id)


@router.post("/imports/{import_id}/retry")
def retry_import(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """Try everything that failed again."""
    return imports.retry(db, actor, import_id)


@router.post("/imports/{import_id}/skip")
def skip_import_rows(db: Db, actor: Me, import_id: UUID) -> schemas.ImportOut:
    """Leave out every spreadsheet row that still waits for a decision."""
    return imports.skip_rows(db, actor, import_id)


@router.post("/import-items/{item_id}/save", status_code=204)
def save_import_row(db: Db, actor: Me, item_id: UUID, data: schemas.RowDecision) -> None:
    """Save a spreadsheet row as a new candidate, or fill gaps on an existing one."""
    imports.save_row(db, actor, item_id, data)


@router.post("/import-items/{item_id}/skip", status_code=204)
def skip_import_row(db: Db, actor: Me, item_id: UUID) -> None:
    """Leave a spreadsheet row out."""
    imports.skip_row(db, actor, item_id)

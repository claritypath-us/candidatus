"""Candidate records, their notes and their history."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import IO, Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from candidatus import schemas
from candidatus.deps import Db, Me
from candidatus.models import Education, Position
from candidatus.services import (
    candidates,
    dashboard,
    export,
    identity,
    merging,
    notes,
    search,
    sharing,
    tagging,
)

router = APIRouter(tags=["Candidates"])

_CHUNK = 65_536
_MEDIA = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@router.get("/dashboard")
def get_dashboard(db: Db, actor: Me) -> schemas.Dashboard:
    """Totals, recently opened candidates and the latest changes."""
    return dashboard.summary(db, actor)


@router.get("/candidates")
def list_candidates(
    db: Db, actor: Me, filters: Annotated[schemas.PagedFilters, Query()]
) -> schemas.CandidatePage:
    """Find candidates by words and filters, one page at a time."""
    return search.page(db, actor, filters)


@router.post("/candidates", status_code=201)
def create_candidate(db: Db, actor: Me, data: schemas.CandidateCreate) -> schemas.CandidateOut:
    """Add a candidate."""
    return candidates.profile(db, actor, candidates.create(db, actor, data))


@router.post("/candidates/transfer")
def transfer_candidates(db: Db, actor: Me, data: schemas.TransferIn) -> schemas.Changed:
    """Give many of your candidates, or many in the holding area, to someone else."""
    return schemas.Changed(candidates=sharing.transfer(db, actor, data, data.owner_id))


@router.post("/candidates/share")
def share_candidates(db: Db, actor: Me, data: schemas.ShareManyIn) -> schemas.Changed:
    """Share many of your candidates with a group or everyone, or stop that."""
    return schemas.Changed(candidates=sharing.share(db, actor, data, data))


@router.post("/candidates/tags")
def tag_candidates(db: Db, actor: Me, data: schemas.TagManyIn) -> schemas.Changed:
    """Put tags on many of your candidates, or take them off."""
    changed = tagging.tag(db, actor, data, data.tags, remove=data.remove)
    return schemas.Changed(candidates=changed)


def _chunks(file: IO[bytes]) -> Iterator[bytes]:
    """Send a file in pieces, then close it."""
    with file:
        while chunk := file.read(_CHUNK):
            yield chunk


@router.post("/reports/search-results", response_class=StreamingResponse)
def export_candidates(db: Db, actor: Me, data: schemas.ExportRequest) -> StreamingResponse:
    """Export every candidate that matches the filters to CSV or Excel."""
    name = f"candidatus-{datetime.now(UTC):%Y-%m-%d}.{data.format}"
    return StreamingResponse(
        _chunks(export.write(db, actor, data)),
        media_type=_MEDIA[data.format],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/candidates/{candidate_id}")
def get_candidate(db: Db, actor: Me, candidate_id: UUID) -> schemas.CandidateOut:
    """Read a complete profile."""
    # An old link to a merged record shows the record it is part of now.
    result = candidates.profile(db, actor, identity.resolve(db, candidate_id))
    candidates.note_view(db, actor, result.id)
    return result


@router.patch("/candidates/{candidate_id}")
def update_candidate(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.CandidateUpdate
) -> schemas.CandidateOut:
    """Change the fields that are sent. Every change is logged with its old value."""
    candidates.change(db, actor, candidate_id, data)
    return candidates.profile(db, actor, candidate_id)


@router.delete("/candidates/{candidate_id}", status_code=204)
def erase_candidate(db: Db, actor: Me, candidate_id: UUID) -> None:
    """Permanently delete a candidate. Its owner may, and administrators who can open it."""
    candidates.erase(db, actor, candidate_id)


@router.put("/candidates/{candidate_id}/sharing")
def share_candidate(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.SharingIn
) -> schemas.CandidateOut:
    """Let a group or everyone see or edit a candidate, or stop that. Owner only."""
    sharing.share(db, actor, schemas.Selection(candidate_ids=[candidate_id]), data)
    return candidates.profile(db, actor, candidate_id)


@router.put("/candidates/{candidate_id}/owner", status_code=204)
def give_candidate(db: Db, actor: Me, candidate_id: UUID, data: schemas.OwnerIn) -> None:
    """Make someone else the owner. You can open it afterwards only if it is shared with you."""
    chosen = schemas.Selection(candidate_ids=[candidate_id])
    sharing.transfer(db, actor, chosen, data.owner_id)


@router.post("/candidates/{candidate_id}/archive")
def archive_candidate(db: Db, actor: Me, candidate_id: UUID) -> schemas.CandidateOut:
    """Archive a candidate. The record stays complete and searchable."""
    candidates.set_archived(db, actor, candidate_id, archived=True)
    return candidates.profile(db, actor, candidate_id)


@router.post("/candidates/{candidate_id}/restore")
def restore_candidate(db: Db, actor: Me, candidate_id: UUID) -> schemas.CandidateOut:
    """Bring a candidate back from the archive."""
    candidates.set_archived(db, actor, candidate_id, archived=False)
    return candidates.profile(db, actor, candidate_id)


@router.post("/candidates/{candidate_id}/verify")
def verify_candidate(db: Db, actor: Me, candidate_id: UUID) -> schemas.CandidateOut:
    """Record that you have just checked this profile."""
    candidates.mark_verified(db, actor, candidate_id)
    return candidates.profile(db, actor, candidate_id)


@router.get("/duplicates")
def list_duplicates(
    db: Db, actor: Me, page: Annotated[int, Query(ge=1, le=100_000)] = 1
) -> schemas.DuplicatePage:
    """Pairs of candidates who may be one person, the most likely first."""
    return identity.duplicates(db, actor, page)


@router.post("/duplicates/different", status_code=204)
def mark_different(db: Db, actor: Me, data: schemas.DifferentPeopleIn) -> None:
    """Record that two candidates are different people, so they are not listed again."""
    identity.mark_different(db, actor, data.first_id, data.second_id)


@router.post("/candidates/{candidate_id}/merge")
def merge_candidate(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.MergeIn
) -> schemas.CandidateOut:
    """Merge another record into this one, which keeps its id. It can be undone."""
    merging.merge(db, actor, candidate_id, data.candidate_id, set(data.take))
    return candidates.profile(db, actor, candidate_id)


@router.post("/merges/{merge_id}/undo")
def undo_merge(db: Db, actor: Me, merge_id: UUID) -> schemas.CandidateOut:
    """Separate two records again. Returns the one that was merged."""
    return candidates.profile(db, actor, merging.undo(db, actor, merge_id))


@router.post("/candidates/{candidate_id}/positions", status_code=201)
def add_position(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.PositionIn
) -> schemas.CandidateOut:
    """Add a job. A current job also sets the candidate's current title and employer."""
    candidates.save_entry(db, actor, candidate_id, data)
    return candidates.profile(db, actor, candidate_id)


@router.put("/candidates/{candidate_id}/positions/{position_id}")
def update_position(
    db: Db, actor: Me, candidate_id: UUID, position_id: UUID, data: schemas.PositionIn
) -> schemas.CandidateOut:
    """Replace a job."""
    candidates.save_entry(db, actor, candidate_id, data, position_id)
    return candidates.profile(db, actor, candidate_id)


@router.delete("/candidates/{candidate_id}/positions/{position_id}")
def remove_position(
    db: Db, actor: Me, candidate_id: UUID, position_id: UUID
) -> schemas.CandidateOut:
    """Remove a job. The history keeps its contents."""
    candidates.remove_entry(db, actor, candidate_id, Position, position_id)
    return candidates.profile(db, actor, candidate_id)


@router.post("/candidates/{candidate_id}/education", status_code=201)
def add_education(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.EducationIn
) -> schemas.CandidateOut:
    """Add a degree, certification or license."""
    candidates.save_entry(db, actor, candidate_id, data)
    return candidates.profile(db, actor, candidate_id)


@router.put("/candidates/{candidate_id}/education/{education_id}")
def update_education(
    db: Db, actor: Me, candidate_id: UUID, education_id: UUID, data: schemas.EducationIn
) -> schemas.CandidateOut:
    """Replace an education entry."""
    candidates.save_entry(db, actor, candidate_id, data, education_id)
    return candidates.profile(db, actor, candidate_id)


@router.delete("/candidates/{candidate_id}/education/{education_id}")
def remove_education(
    db: Db, actor: Me, candidate_id: UUID, education_id: UUID
) -> schemas.CandidateOut:
    """Remove an education entry. The history keeps its contents."""
    candidates.remove_entry(db, actor, candidate_id, Education, education_id)
    return candidates.profile(db, actor, candidate_id)


@router.get("/candidates/{candidate_id}/history")
def get_history(db: Db, actor: Me, candidate_id: UUID) -> schemas.History:
    """Notes, logged contact and changes that you may see."""
    return notes.history(db, actor, candidate_id)


@router.get("/candidates/{candidate_id}/notes")
def list_notes(db: Db, actor: Me, candidate_id: UUID) -> list[schemas.NoteOut]:
    """Notes that you may see, newest first."""
    return notes.visible_notes(db, actor, candidate_id)


@router.post("/candidates/{candidate_id}/notes", status_code=201)
def add_note(db: Db, actor: Me, candidate_id: UUID, data: schemas.NoteIn) -> schemas.Created:
    """Add a note."""
    return schemas.Created(id=notes.add(db, actor, candidate_id, data))


@router.put("/notes/{note_id}", status_code=204)
def update_note(db: Db, actor: Me, note_id: UUID, data: schemas.NoteIn) -> None:
    """Change a note. Only its author or an administrator may."""
    notes.edit(db, actor, note_id, data)


@router.delete("/notes/{note_id}", status_code=204)
def remove_note(db: Db, actor: Me, note_id: UUID) -> None:
    """Delete a note. Only its author or an administrator may."""
    notes.remove(db, actor, note_id)


@router.post("/candidates/{candidate_id}/interactions", status_code=201)
def log_interaction(
    db: Db, actor: Me, candidate_id: UUID, data: schemas.InteractionIn
) -> schemas.Created:
    """Log a call, email, meeting or other contact."""
    return schemas.Created(id=notes.log_interaction(db, actor, candidate_id, data))


@router.delete("/interactions/{interaction_id}", status_code=204)
def remove_interaction(db: Db, actor: Me, interaction_id: UUID) -> None:
    """Delete a logged contact. Only the person who logged it or an administrator may."""
    notes.remove_interaction(db, actor, interaction_id)

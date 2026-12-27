"""Resumes: upload, review and approval, and the AI model that reads them."""

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, Response, UploadFile

from candidatus import schemas
from candidatus.config import get_settings
from candidatus.deps import Db, Me
from candidatus.services import ai, candidates, documents
from candidatus.services.reading import JPEG, PDF, PNG

router = APIRouter(tags=["Resumes"])

_SHOWN_IN_BROWSER = {PDF, PNG, JPEG}


@router.post("/documents", status_code=201)
def upload_document(
    db: Db, actor: Me, file: UploadFile, candidate_id: Annotated[UUID | None, Form()] = None
) -> schemas.Uploaded:
    """Upload a resume (PDF, DOCX, TXT, JPG or PNG). It is read in the background."""
    limit = get_settings().resumes.max_megabytes * 1024 * 1024
    content = file.file.read(limit + 1)
    return documents.upload(db, actor, file.filename or "", content, candidate_id)


@router.get("/documents")
def list_waiting_documents(db: Db, actor: Me) -> schemas.ResumeQueue:
    """Resumes that are being read or need a review, newest first."""
    return documents.queue(db, actor)


@router.get("/documents/{document_id}")
def get_document(db: Db, actor: Me, document_id: UUID) -> schemas.DocumentDetail:
    """A resume with its text, the draft profile, and people who may be the same person."""
    return documents.detail(db, actor, document_id)


@router.get("/documents/{document_id}/file", response_class=Response)
def get_document_file(db: Db, actor: Me, document_id: UUID) -> Response:
    """The original file. PDFs and pictures open in the browser; others download."""
    document, content = documents.file(db, actor, document_id)
    shown = document.mime_type in _SHOWN_IN_BROWSER
    return Response(
        content,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": (
                f"{'inline' if shown else 'attachment'}; "
                f"filename*=UTF-8''{quote(document.filename, safe='')}"
            ),
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
        },
    )


@router.get("/documents/{document_id}/pages/{number}", response_class=Response)
def get_document_page(db: Db, actor: Me, document_id: UUID, number: int) -> Response:
    """One page of a PDF as a JPEG picture, shown beside the review form."""
    return Response(documents.page_picture(db, actor, document_id, number), media_type="image/jpeg")


@router.post("/documents/{document_id}/retry", status_code=204)
def retry_document(db: Db, actor: Me, document_id: UUID) -> None:
    """Read a resume again with the model that is chosen now."""
    documents.retry(db, actor, document_id)


@router.post("/documents/{document_id}/approve")
def approve_document(
    db: Db, actor: Me, document_id: UUID, data: schemas.ResumeApproval
) -> schemas.CandidateOut:
    """Save the checked details to a new or an existing candidate."""
    return candidates.profile(db, actor, documents.approve(db, actor, document_id, data))


@router.delete("/documents/{document_id}", status_code=204)
def remove_document(db: Db, actor: Me, document_id: UUID) -> None:
    """Delete a resume. Details already saved to a candidate stay."""
    documents.remove(db, actor, document_id)


@router.get("/candidates/{candidate_id}/documents")
def list_candidate_documents(db: Db, actor: Me, candidate_id: UUID) -> list[schemas.DocumentOut]:
    """A candidate's resumes, newest first."""
    return documents.of_candidate(db, actor, candidate_id)


@router.get("/ai")
def get_ai(db: Db, actor: Me) -> schemas.AiOptions:
    """The model that reads resumes, and the providers on offer. Administrators only."""
    return ai.options(db, actor)


@router.get("/ai/{provider_id}/models")
def list_ai_models(actor: Me, provider_id: str) -> list[str]:
    """The models a provider offers right now. Administrators only."""
    return ai.models(actor, provider_id)


@router.put("/ai", status_code=204)
def choose_ai(db: Db, actor: Me, data: schemas.AiChoiceIn) -> None:
    """Choose the model that reads resumes. A cloud provider needs `allow_cloud`."""
    ai.choose(db, actor, data)

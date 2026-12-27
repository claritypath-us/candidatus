"""Searching by meaning: passages of each profile, turned into vectors by an AI model.

Passages are written whenever a candidate is reindexed; a background thread sends them to the model.
Search by words never depends on any of this.
"""

import logging
from collections.abc import Iterable
from functools import lru_cache
from uuid import UUID

import httpx
from sqlalchemy import ColumnElement, delete, func, insert, or_, select, text, update
from sqlalchemy.orm import Session

from candidatus.config import AiProvider, get_ai_settings
from candidatus.db import get_engine
from candidatus.enums import PassageKind, TermKind
from candidatus.errors import AppError
from candidatus.models import DIMENSIONS, Candidate, Passage, Term
from candidatus.schemas import MeaningStatus
from candidatus.services import ai, vault

log = logging.getLogger("candidatus")

_MAX_TEXT = 4000
_AT_ONCE = 32
_TIMEOUT = 60
_NEAREST = 600
_MAX_FOUND = 200
_UNAVAILABLE = "That part of search is not available right now. Search by words still works."


# --- Passages -----------------------------------------------------------------


def _join(*parts: str | None, by: str = " ") -> str:
    """Join the parts that have text."""
    return by.join(part.strip() for part in parts if part and part.strip())


def _passages(person: Candidate, names: dict[UUID, str]) -> list[tuple[PassageKind, str, str]]:
    """Write the passages of one profile. Contact details and notes stay out."""
    current = _join(person.current_title, person.current_employer, by=" at ")
    terms: dict[TermKind, list[str]] = {}
    for link in person.terms:
        terms.setdefault(TermKind(link.term.kind), []).append(link.term.name)
    lists = [
        f"{kind.replace('_', ' ').capitalize()}: {', '.join(sorted(terms[kind]))}."
        for kind in TermKind
        if kind in terms
    ]
    overview = _join(person.profile_summary, *lists, by="\n")
    result = [(PassageKind.PROFILE, current, overview)] if current or overview else []
    for job in person.positions:
        years = _join(job.start_date, "now" if job.is_current else job.end_date, by=" to ")
        about = [names[key] for key in (job.industry_id, job.function_id) if key]
        flags = [
            "Board experience." if job.board_experience else None,
            "Mergers and acquisitions experience." if job.ma_experience else None,
        ]
        body = _join(
            years,
            job.location,
            f"{', '.join(about)}." if about else None,
            job.responsibilities,
            job.achievements,
            job.pnl_responsibility,
            job.geographic_scope,
            *flags,
            by="\n",
        )
        result.append((PassageKind.JOB, f"{job.title} at {job.employer}", body))
    schools = [
        _join(row.degree, row.field_of_study, row.institution, by=", ") for row in person.education
    ]
    if schools:
        result.append((PassageKind.EDUCATION, "Education", "\n".join(schools)))
    return [(kind, heading, body[:_MAX_TEXT]) for kind, heading, body in result]


def save(
    db: Session, ids: Iterable[UUID], people: Iterable[Candidate], names: dict[UUID, str]
) -> None:
    """Rewrite the passages of some candidates, keeping the ones that did not change.

    Args:
        db: The current transaction.
        ids: Whose old passages to check.
        people: Who gets new ones, with everything on the profile loaded.
        names: Names of the industries and functions of their jobs.
    """
    wanted = {(person.id, *passage) for person in people for passage in _passages(person, names)}
    have = {
        (row.candidate_id, PassageKind(row.kind), row.heading, row.text): row.id
        for row in db.execute(
            select(
                Passage.id, Passage.candidate_id, Passage.kind, Passage.heading, Passage.text
            ).where(Passage.candidate_id.in_(list(ids)))
        )
    }
    gone = [key for passage, key in have.items() if passage not in wanted]
    if gone:
        db.execute(delete(Passage).where(Passage.id.in_(gone)))
    fresh = [
        {"candidate_id": person, "kind": kind, "heading": heading, "text": body}
        for person, kind, heading, body in wanted - have.keys()
    ]
    if fresh:
        db.execute(insert(Passage), fresh)


# --- The model ----------------------------------------------------------------


def _provider(db: Session) -> AiProvider | None:
    """Find who makes the vectors, or None if that is off.

    Whoever keeps resumes on this computer does not want profiles sent out for search either.
    """
    ai_settings = get_ai_settings()
    provider = ai_settings.providers[ai_settings.embedder.provider]
    if provider.cloud and not (ai_settings.has_vault and ai.reader(db).cloud):
        return None
    return provider if provider.embeddings_url else None


def _vectors(provider: AiProvider, texts: list[str]) -> list[list[float]]:
    """Ask the model for one vector per text."""
    embedder = get_ai_settings().embedder
    headers = {"Authorization": f"Bearer {vault.read(provider.key)}"} if provider.key else {}
    try:
        reply = httpx.post(
            str(provider.embeddings_url),
            json={"model": embedder.model, "input": texts, "encoding_format": "float"},
            headers=headers,
            timeout=_TIMEOUT,
        )
        reply.raise_for_status()
        rows = sorted(reply.json()["data"], key=lambda row: row["index"])
        vectors = [row["embedding"] for row in rows]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        # The provider's own message may repeat the text, so only its kind is logged.
        log.warning("making vectors failed: %s", type(error).__name__)
        raise AppError(_UNAVAILABLE) from error
    if len(vectors) != len(texts) or any(len(vector) != DIMENSIONS for vector in vectors):
        raise AppError(f"{embedder.model} does not give {DIMENSIONS} numbers per text.")
    return vectors


@lru_cache(maxsize=500)
def _of_words(url: str, words: str) -> list[float]:  # noqa: ARG001 - part of the cache key
    """Turn search words into a vector, once per wording."""
    ai_settings = get_ai_settings()
    return _vectors(ai_settings.providers[ai_settings.embedder.provider], [words])[0]


def _waiting() -> ColumnElement[bool]:
    """Match passages that the current model has not seen."""
    return or_(Passage.model.is_(None), Passage.model != get_ai_settings().embedder.model)


def waiting() -> bool:
    """Say whether any passage still has to be sent to the model.

    Returns:
        False too while searching by meaning is off.
    """
    with Session(get_engine()) as db:
        if _provider(db) is None:
            return False
        return db.scalar(select(Passage.id).where(_waiting()).limit(1)) is not None


def run_some() -> bool:
    """Send a few waiting passages to the model. Runs in the background.

    Returns:
        True if there were any.
    """
    model = get_ai_settings().embedder.model
    with Session(get_engine()) as db:
        provider = _provider(db)
        if provider is None:
            return False
        waiting = db.execute(
            select(Passage.id, Passage.heading, Passage.text).where(_waiting()).limit(_AT_ONCE)
        ).all()
    if not waiting:
        return False
    # No database connection is held while the model works.
    vectors = _vectors(provider, [f"{heading}\n{body}" for _, heading, body in waiting])
    with Session(get_engine()) as db, db.begin():
        for (key, _, _), vector in zip(waiting, vectors, strict=True):
            db.execute(
                update(Passage).where(Passage.id == key).values(embedding=vector, model=model)
            )
    return True


def status(db: Session) -> MeaningStatus:
    """Say whether searching by meaning works, and how far it is.

    Args:
        db: The current transaction.

    Returns:
        Whether it is on, who does it, and how many candidates still wait.
    """
    ai_settings = get_ai_settings()
    model = ai_settings.embedder.model
    provider = _provider(db)
    waiting = db.scalar(
        select(func.count(Passage.candidate_id.distinct())).where(
            or_(Passage.model.is_(None), Passage.model != model)
        )
    )
    return MeaningStatus(
        on=provider is not None,
        provider=ai_settings.providers[ai_settings.embedder.provider].name,
        model=model,
        waiting=waiting or 0,
        reader=ai.reader(db),
    )


# --- Finding ------------------------------------------------------------------


def nearest(db: Session, words: str, *conditions: ColumnElement[bool]) -> list[UUID]:
    """Find the candidates whose profile is closest in meaning.

    Args:
        db: The current transaction.
        words: What to look for.
        conditions: What else must be true of ``Candidate``, including who may see it.

    Returns:
        Their ids, the closest first.

    Raises:
        AppError: If searching by meaning is off or the model cannot be reached.
    """
    provider = _provider(db)
    if provider is None:
        raise AppError("Searching by meaning needs a cloud AI model. Choose one in Settings.")
    embedder = get_ai_settings().embedder
    vector = _of_words(str(provider.embeddings_url), words)
    # Keep looking when the filters leave out many of the first ones found.
    db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    db.execute(text("SET LOCAL hnsw.ef_search = 200"))
    distance = Passage.embedding.cosine_distance(vector)
    rows = db.execute(
        select(Passage.candidate_id, distance)
        .join(Candidate, Candidate.id == Passage.candidate_id)
        .where(Passage.model == embedder.model, *conditions)
        .order_by(distance)
        .limit(_NEAREST)
    )
    best: dict[UUID, float] = {}
    for person, away in rows:
        best.setdefault(person, 1 - away)
    if not best:
        return []
    enough = max(embedder.min_similarity, max(best.values()) - embedder.max_drop)
    return [person for person, score in best.items() if score >= enough][:_MAX_FOUND]


def closest_passages(
    db: Session, words: str, ids: list[UUID], each: int
) -> dict[UUID, list[tuple[str, str]]]:
    """Find the passages that explain why candidates were found by meaning.

    Args:
        db: The current transaction.
        words: What was looked for.
        ids: Which candidates.
        each: How many passages per candidate.

    Returns:
        Heading and text per candidate, the closest first.
    """
    provider = _provider(db)
    if provider is None or not ids:
        return {}
    vector = _of_words(str(provider.embeddings_url), words)
    rows = db.execute(
        select(Passage.candidate_id, Passage.heading, Passage.text)
        .where(Passage.candidate_id.in_(ids), Passage.model == get_ai_settings().embedder.model)
        .order_by(Passage.embedding.cosine_distance(vector))
    )
    result: dict[UUID, list[tuple[str, str]]] = {}
    for person, heading, body in rows:
        found = result.setdefault(person, [])
        if len(found) < each:
            found.append((heading, body))
    return result


def names_of(db: Session, people: Iterable[Candidate]) -> dict[UUID, str]:
    """Look up the names of the industries and functions of jobs.

    Args:
        db: The current transaction.
        people: Candidates with jobs loaded.

    Returns:
        Names by id.
    """
    ids = {
        key
        for person in people
        for job in person.positions
        for key in (job.industry_id, job.function_id)
        if key
    }
    return {term.id: term.name for term in db.scalars(select(Term).where(Term.id.in_(ids)))}

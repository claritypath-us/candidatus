"""Showing why a candidate was found: the lines of the record that match."""

import re
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.enums import Visibility
from candidatus.models import Document, Note, Passage
from candidatus.schemas import CandidateFilters, Evidence, Piece
from candidatus.services import meaning, words

_EACH = 2
_LONGEST = 260
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")


def _shorten(text: str, patterns: list[re.Pattern[str]]) -> str:
    """Cut a long line around its first match."""
    text = " ".join(text.split())
    if len(text) <= _LONGEST:
        return text
    first = min((m.start() for p in patterns if (m := p.search(text))), default=0)
    start = max(0, first - _LONGEST // 3)
    if start:
        start = text.find(" ", start) + 1
    end = text.rfind(" ", start, start + _LONGEST)
    cut = text[start : end if end > start else start + _LONGEST]
    return f"{'…' if start else ''}{cut}{'…' if start + len(cut) < len(text) else ''}"


def _best_lines(
    texts: Iterable[tuple[str, str]], patterns: list[re.Pattern[str]]
) -> list[tuple[str, str]]:
    """Pick the lines that match the most words, one per part of the record at first."""
    found = []
    seen: set[str] = set()
    for place, (heading, body) in enumerate(texts):
        for line in [heading, *_SENTENCE.split(body)]:
            score = sum(bool(pattern.search(line)) for pattern in patterns)
            plain = " ".join(line.casefold().split())
            if score and plain not in seen:
                seen.add(plain)
                found.append((-score, place, heading, line))
    found.sort(key=lambda row: row[:2])
    return [(heading, line) for _, _, heading, line in found[:_EACH]]


def explain(
    db: Session, actor: Actor, filters: CandidateFilters, ids: list[UUID]
) -> dict[UUID, list[Evidence]]:
    """Collect the reasons why some candidates were found.

    Args:
        db: The current transaction.
        actor: The signed-in person; restricted notes are used only if they may read them.
        filters: What was looked for.
        ids: The candidates on the page, which this person may open.

    Returns:
        Up to two short quotes per candidate.
    """
    node = words.parse(filters.q) if filters.q else None
    patterns = [words.pattern(leaf) for leaf in words.wanted(node)] if node else []
    result: dict[UUID, list[Evidence]] = {}
    if patterns and ids:
        for person, texts in _texts(db, actor, ids).items():
            result[person] = [
                _quote(heading, line, patterns) for heading, line in _best_lines(texts, patterns)
            ]
    if filters.about:
        closest = meaning.closest_passages(db, filters.about, ids, _EACH)
        hints = [
            words.pattern(words.Leaf(word))
            for word in set(re.findall(r"\w[\w&]{3,}", filters.about))
        ]
        for person, passages in closest.items():
            quotes = result.setdefault(person, [])
            for heading, body in passages[: _EACH - len(quotes)]:
                lines = _best_lines([(heading, body)], hints)
                shown = next((line for _, line in lines if line != heading), body or heading)
                quotes.append(_quote(heading, shown, []))
    return result


def _quote(heading: str, line: str, patterns: list[re.Pattern[str]]) -> Evidence:
    """Build one quote, with the matches marked."""
    pieces = words.mark(_shorten(line, patterns), patterns)
    return Evidence(
        where="" if line == heading else heading,
        pieces=[Piece(text=text, match=match) for text, match in pieces],
    )


def _texts(db: Session, actor: Actor, ids: list[UUID]) -> dict[UUID, list[tuple[str, str]]]:
    """Collect everything the word search looks at: profile first, then notes, then resumes."""
    result: dict[UUID, list[tuple[str, str]]] = {key: [] for key in ids}
    for person, heading, body in db.execute(
        select(Passage.candidate_id, Passage.heading, Passage.text)
        .where(Passage.candidate_id.in_(ids))
        .order_by(Passage.kind.desc(), Passage.heading)  # The profile first.
    ):
        result[person].append((heading, body))
    notes = select(Note.candidate_id, Note.content).where(Note.candidate_id.in_(ids))
    if not actor.can(Permission.RESTRICTED_NOTES):
        notes = notes.where(Note.visibility == Visibility.TEAM)
    for person, body in db.execute(notes):
        result[person].append(("Note", body))
    resumes = select(Document.candidate_id, Document.text).where(Document.candidate_id.in_(ids))
    for owner, content in db.execute(resumes):
        if owner and content:
            result[owner].append(("Resume", content.replace("\f", "\n")))
    return result

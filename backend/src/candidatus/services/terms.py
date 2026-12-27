"""Extendable lists (industries, skills and so on) and tags."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import read_yaml
from candidatus.enums import TermKind
from candidatus.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from candidatus.models import Candidate, CandidateTag, CandidateTerm, Position, Tag, Term
from candidatus.schemas import TagCount, TermCreate, TermUpdate
from candidatus.services import audit
from candidatus.services.index import reindex
from candidatus.text import normalize


def _new_term(kind: TermKind, name: str, parent_id: UUID | None = None) -> Term:
    """Build a list entry."""
    return Term(kind=kind, name=name, normalized_name=normalize(name), parent_id=parent_id)


def seed(db: Session) -> int:
    """Load the starting lists into an empty database.

    Args:
        db: The current transaction.

    Returns:
        How many entries were added; 0 if the lists already exist.
    """
    if db.scalar(select(Term.id).limit(1)):
        return 0
    count = 0
    for kind, entries in read_yaml("taxonomy.yml").items():
        for entry in entries:
            families = entry if isinstance(entry, dict) else {entry: []}
            for name, children in families.items():
                parent = _new_term(TermKind(kind), name)
                db.add(parent)
                db.flush()
                db.add_all(_new_term(TermKind(kind), child, parent.id) for child in children)
                count += 1 + len(children)
    return count


def create(db: Session, actor: Actor, data: TermCreate) -> Term:
    """Add an entry to a list.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        data: The list, the name and an optional parent.

    Returns:
        The new entry.

    Raises:
        ConflictError: If the list already has it.
        AppError: If the parent is in another list or is itself a child.
    """
    actor.require(Permission.MANAGE_LISTS)
    _check_free(db, data.kind, data.name)
    if data.parent_id:
        parent = db.get(Term, data.parent_id)
        if parent is None or parent.kind != data.kind or parent.parent_id:
            raise AppError("Choose a top-level entry from the same list as the parent.")
    term = _new_term(data.kind, data.name, data.parent_id)
    db.add(term)
    db.flush()
    changes = audit.difference({}, data.model_dump())
    audit.record(db, actor, "created", "term", entity_id=term.id, changes=changes)
    return term


def update(db: Session, actor: Actor, term_id: UUID, data: TermUpdate) -> Term:
    """Rename an entry, or hide it from new choices.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        term_id: Which entry.
        data: Fields to change.

    Returns:
        The changed entry.

    Raises:
        NotFoundError: If there is no such entry.
        ConflictError: If the new name is taken.
    """
    actor.require(Permission.MANAGE_LISTS)
    term = db.get(Term, term_id)
    if term is None:
        raise NotFoundError("That entry does not exist.")
    before = {"name": term.name, "is_active": term.is_active}
    if data.is_active is not None:
        term.is_active = data.is_active
    if data.name is not None and data.name != term.name:
        _check_free(db, term.kind, data.name, except_id=term.id)
        term.name, term.normalized_name = data.name, normalize(data.name)
        db.flush()
        links = select(CandidateTerm.candidate_id).where(CandidateTerm.term_id == term.id)
        jobs = select(Position.candidate_id).where(
            or_(Position.industry_id == term.id, Position.function_id == term.id)
        )
        reindex(db, {*db.scalars(links), *db.scalars(jobs)})
    changes = audit.difference(before, {"name": term.name, "is_active": term.is_active})
    audit.record(db, actor, "updated", "term", entity_id=term.id, changes=changes)
    return term


def _check_free(db: Session, kind: TermKind, name: str, *, except_id: UUID | None = None) -> None:
    """Stop if a list already has this name."""
    found = db.scalar(
        select(Term).where(Term.kind == kind, Term.normalized_name == normalize(name))
    )
    if found and found.id != except_id:
        hint = "" if found.is_active else " It is hidden; show it again instead."
        raise ConflictError(f"“{found.name}” is already in this list.{hint}")


def _distinct(names: Iterable[str]) -> dict[str, str]:
    """Map each normalized name to its first spelling."""
    result: dict[str, str] = {}
    for name in names:
        result.setdefault(normalize(name), name)
    return result


def find_or_create_skills(db: Session, names: Iterable[str]) -> list[Term]:
    """Turn skill names into list entries, adding the ones that are new.

    Args:
        db: The current transaction.
        names: Skill names as typed.

    Returns:
        One entry per distinct skill.
    """
    wanted = _distinct(names)
    query = select(Term).where(Term.kind == TermKind.SKILL, Term.normalized_name.in_(wanted))
    found = {term.normalized_name: term for term in db.scalars(query)}
    for key, name in wanted.items():
        if key not in found:
            found[key] = _new_term(TermKind.SKILL, name)
            db.add(found[key])
    db.flush()
    return list(found.values())


def find_tags(db: Session, names: Iterable[str]) -> list[Tag]:
    """Look up tags by name.

    Args:
        db: The current transaction.
        names: Tag names as typed.

    Returns:
        The ones that exist.
    """
    return list(db.scalars(select(Tag).where(Tag.normalized_name.in_(_distinct(names)))))


def find_or_create_tags(db: Session, names: Iterable[str]) -> list[Tag]:
    """Turn tag names into tags, adding the ones that are new.

    Args:
        db: The current transaction.
        names: Tag names as typed.

    Returns:
        One tag per distinct name.
    """
    wanted = _distinct(names)
    found = {tag.normalized_name: tag for tag in find_tags(db, wanted.values())}
    for key, name in wanted.items():
        if key not in found:
            found[key] = Tag(name=name, normalized_name=key)
            db.add(found[key])
    db.flush()
    return list(found.values())


def visible_tags(db: Session, actor: Actor) -> list[TagCount]:
    """List the tags on candidates that this person may open, and how many of those have each.

    Args:
        db: The current transaction.
        actor: The signed-in person.

    Returns:
        Tags by name. A tag, or how often it is used, can itself be private, so what this person
        may not open is left out. Like ordinary lists, the number leaves out the holding area.
    """
    # Counted before the names are joined, which keeps this quick with many thousands of tags.
    used = (
        select(
            CandidateTag.tag_id,
            func.count().filter(actor.sees(held=False)).label("candidates"),
        )
        .join(Candidate, Candidate.id == CandidateTag.candidate_id)
        .where(actor.sees(), Candidate.merged_into_id.is_(None))
        .group_by(CandidateTag.tag_id)
        .subquery()
    )
    rows = db.execute(
        select(Tag.id, Tag.name, used.c.candidates)
        .join(used, used.c.tag_id == Tag.id)
        .order_by(Tag.normalized_name)
    )
    return [TagCount(id=row.id, name=row.name, candidates=row.candidates) for row in rows]


def delete_tag(db: Session, actor: Actor, tag_id: UUID) -> None:
    """Remove a tag from every candidate that this person may change.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        tag_id: Which tag.

    Raises:
        NotFoundError: If there is no such tag.
        ForbiddenError: If it is only on candidates that others share for viewing.
    """
    actor.require(Permission.MANAGE_LISTS)
    tag = next((tag for tag in visible_tags(db, actor) if tag.id == tag_id), None)
    if tag is None:
        raise NotFoundError("That tag does not exist.")
    name = tag.name
    mine = select(Candidate.id).where(actor.edits())
    changed = set(
        db.scalars(
            delete(CandidateTag)
            .where(CandidateTag.tag_id == tag_id, CandidateTag.candidate_id.in_(mine))
            .returning(CandidateTag.candidate_id)
        )
    )
    if not changed:
        raise ForbiddenError("This tag is only on profiles that others share for viewing.")
    if not db.scalar(select(CandidateTag.tag_id).where(CandidateTag.tag_id == tag_id).limit(1)):
        db.execute(delete(Tag).where(Tag.id == tag_id))
    reindex(db, changed)
    changes = {"name": [name, None], "candidates": [len(changed), None]}
    audit.record(db, actor, "deleted", "tag", entity_id=tag_id, changes=changes)

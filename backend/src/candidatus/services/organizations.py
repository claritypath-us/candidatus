"""Recognising one company or school under its different names.

``Acme, Inc.`` and ``ACME`` are matched automatically, because only the legal form differs. Anything
else, such as ``IBM`` and ``International Business Machines``, a person joins.
"""

from collections import Counter
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, exists, func, or_, select, text, union_all, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from candidatus.access import Actor, Permission
from candidatus.enums import OrganizationKind
from candidatus.errors import AppError, NotFoundError
from candidatus.models import (
    Candidate,
    DifferentOrganizations,
    Education,
    Organization,
    OrganizationName,
    Position,
)
from candidatus.schemas import OrganizationOut, OrganizationPage, OrganizationPair
from candidatus.services import audit
from candidatus.text import organization_key

_PAGE = 25
_MAX_PAIRS = 20
_ALIKE = 0.6
_USES = (Position.company_id, Education.school_id, Candidate.current_company_id)


def link(db: Session, people: Iterable[Candidate]) -> None:
    """Point each job, school and current employer to its organization.

    Args:
        db: The current transaction.
        people: Candidates with jobs and education loaded.
    """
    uses: list[tuple[Any, str, OrganizationKind, str]] = []
    company, school = OrganizationKind.COMPANY, OrganizationKind.SCHOOL
    for person in people:
        found: list[tuple[Any, str, OrganizationKind, str | None]] = [
            (person, "current_company_id", company, person.current_employer),
            *((job, "company_id", company, job.employer) for job in person.positions),
            *((row, "school_id", school, row.institution) for row in person.education),
        ]
        for row, column, kind, name in found:
            key = organization_key(name) if name else ""
            if key:
                uses.append((row, column, kind, key))
            else:
                setattr(row, column, None)
    for kind in OrganizationKind:
        keys = {key for _, _, use, key in uses if use is kind}
        ids = _find_or_create(db, kind, keys)
        for row, column, use, key in uses:
            if use is kind and getattr(row, column) != ids[key]:
                setattr(row, column, ids[key])
    db.flush()


def _find_or_create(db: Session, kind: OrganizationKind, keys: set[str]) -> dict[str, UUID]:
    """Look up organizations by name, adding the ones that are new."""
    query = select(OrganizationName.key, OrganizationName.organization_id).where(
        OrganizationName.kind == kind, OrganizationName.key.in_(keys)
    )
    known: dict[str, UUID] = dict(db.execute(query).all())
    for key in sorted(keys - known.keys()):  # In a fixed order, so two uploads cannot deadlock.
        fresh = Organization(kind=kind)
        db.add(fresh)
        db.flush()
        added = db.scalar(
            insert(OrganizationName)
            .values(kind=kind, key=key, organization_id=fresh.id)
            .on_conflict_do_nothing()
            .returning(OrganizationName.organization_id)
        )
        if added is None:  # Someone else added it a moment ago.
            db.delete(fresh)
            db.flush()
            added = db.scalars(
                select(OrganizationName.organization_id).where(
                    OrganizationName.kind == kind, OrganizationName.key == key
                )
            ).one()
        known[key] = added
    return known


def named(kind: OrganizationKind, name: str) -> Select[UUID]:
    """Find organizations that have exactly this name under any spelling.

    Args:
        kind: Companies or schools.
        name: As typed in a filter.

    Returns:
        A query for their ids.
    """
    return select(OrganizationName.organization_id).where(
        OrganizationName.kind == kind, OrganizationName.key == organization_key(name)
    )


def _visible(actor: Actor, kind: OrganizationKind) -> Any:  # noqa: ANN401 - a subquery
    """List organization, spelling and candidate for everything this person may open."""
    open_to_me = [Candidate.merged_into_id.is_(None), actor.sees()]
    if kind is OrganizationKind.SCHOOL:
        return (
            select(
                Education.school_id.label("id"),
                Education.institution.label("name"),
                Education.candidate_id.label("person"),
            )
            .join(Candidate, Candidate.id == Education.candidate_id)
            .where(Education.school_id.is_not(None), *open_to_me)
            .subquery()
        )
    jobs = (
        select(
            Position.company_id.label("id"),
            Position.employer.label("name"),
            Position.candidate_id.label("person"),
        )
        .join(Candidate, Candidate.id == Position.candidate_id)
        .where(Position.company_id.is_not(None), *open_to_me)
    )
    current = select(Candidate.current_company_id, Candidate.current_employer, Candidate.id).where(
        Candidate.current_company_id.is_not(None), *open_to_me
    )
    return union_all(jobs, current).subquery()


def _describe(db: Session, rows: Any, ids: Iterable[UUID]) -> dict[UUID, OrganizationOut]:  # noqa: ANN401
    """Collect the spellings that this person can see, the most common one first."""
    spellings: dict[UUID, Counter[str]] = {}
    people: dict[UUID, set[UUID]] = {}
    for key, name, person in db.execute(select(rows).where(rows.c.id.in_(list(ids)))):
        spellings.setdefault(key, Counter())[name] += 1
        people.setdefault(key, set()).add(person)
    return {
        key: OrganizationOut(
            id=key,
            names=[name for name, _ in sorted(names.items(), key=lambda row: (-row[1], row[0]))],
            distinct=len({organization_key(name) for name in names}),
            candidates=len(people[key]),
        )
        for key, names in spellings.items()
    }


def page(
    db: Session, actor: Actor, kind: OrganizationKind, words: str | None, number: int
) -> OrganizationPage:
    """List companies or schools of candidates this person may open, the most common first.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        kind: Companies or schools.
        words: Only names that contain this.
        number: Which page, starting at 1.

    Returns:
        One page, and pairs with similar names that may be the same.
    """
    actor.require(Permission.MANAGE_LISTS)
    rows = _visible(actor, kind)
    people = func.count(rows.c.person.distinct())
    query = select(rows.c.id).group_by(rows.c.id)
    if words:
        query = query.where(rows.c.name.icontains(words, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ids = list(
        db.scalars(
            query.order_by(people.desc(), func.min(rows.c.name))
            .limit(_PAGE)
            .offset((number - 1) * _PAGE)
        )
    )
    pairs = [] if words or number > 1 else _alike(db, kind, select(rows.c.id))
    found = _describe(db, rows, {*ids, *(key for pair in pairs for key in pair)})
    return OrganizationPage(
        items=[found[key] for key in ids],
        alike=[OrganizationPair(first=found[one], second=found[two]) for one, two in pairs],
        total=total,
        page=number,
        page_size=_PAGE,
    )


def _alike(db: Session, kind: OrganizationKind, visible: Select[UUID]) -> list[tuple[UUID, UUID]]:
    """Find pairs of organizations with similar names."""
    db.execute(text(f"SET LOCAL pg_trgm.similarity_threshold = {_ALIKE}"))
    one, two = aliased(OrganizationName), aliased(OrganizationName)
    score = func.max(func.similarity(one.key, two.key))
    query = (
        select(one.organization_id, two.organization_id)
        .join(two, (two.kind == one.kind) & two.key.op("%")(one.key))
        .where(
            one.kind == kind,
            one.organization_id < two.organization_id,
            one.organization_id.in_(visible),
            two.organization_id.in_(visible),
            ~exists().where(
                DifferentOrganizations.first_id == one.organization_id,
                DifferentOrganizations.second_id == two.organization_id,
            ),
        )
        .group_by(one.organization_id, two.organization_id)
        .order_by(score.desc(), one.organization_id, two.organization_id)
        .limit(_MAX_PAIRS)
    )
    return [(first, second) for first, second in db.execute(query)]


def _find(db: Session, actor: Actor, *ids: UUID) -> list[Organization]:
    """Find organizations of candidates this person may open."""
    actor.require(Permission.MANAGE_LISTS)
    if len(set(ids)) != len(ids):
        raise AppError("Choose two different names.")
    found = []
    for key in ids:
        row = db.get(Organization, key, with_for_update=True)
        rows = _visible(actor, OrganizationKind(row.kind) if row else OrganizationKind.COMPANY)
        used = db.scalar(select(rows.c.id).where(rows.c.id == key).limit(1))
        if row is None or used is None:
            raise NotFoundError("That name does not exist. Reload to see the current list.")
        found.append(row)
    return found


def join(db: Session, actor: Actor, kept_id: UUID, other_id: UUID) -> None:
    """Record that two names belong to one company or school. Candidates keep their own wording.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        kept_id: The organization to keep.
        other_id: The one that is the same.

    Raises:
        AppError: If one is a company and the other a school.
    """
    kept, other = _find(db, actor, kept_id, other_id)
    if kept.kind != other.kind:
        raise AppError("A company and a school cannot be joined.")
    for column in _USES:
        db.execute(update(column.class_).where(column == other_id).values({column: kept_id}))
    db.execute(
        update(OrganizationName)
        .where(OrganizationName.organization_id == other_id)
        .values(organization_id=kept_id)
    )
    db.delete(other)
    audit.record(db, actor, "joined", "organization", entity_id=kept_id)


def separate(db: Session, actor: Actor, organization_id: UUID) -> None:
    """Give every spelling its own organization again.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        organization_id: Which one was joined by mistake.
    """
    (organization,) = _find(db, actor, organization_id)
    names = db.scalars(
        select(OrganizationName)
        .where(OrganizationName.organization_id == organization_id)
        .order_by(OrganizationName.key)
    ).all()
    ids = {names[0].key: organization_id}
    for name in names[1:]:
        fresh = Organization(kind=organization.kind)
        db.add(fresh)
        db.flush()
        name.organization_id = ids[name.key] = fresh.id
    wording = {
        Position.company_id: Position.employer,
        Education.school_id: Education.institution,
        Candidate.current_company_id: Candidate.current_employer,
    }
    for column, spelling in wording.items():
        table = column.class_
        for (used,) in db.execute(select(spelling).where(column == organization_id).distinct()):
            target = ids.get(organization_key(used or ""), organization_id)
            if target != organization_id:
                db.execute(
                    update(table)
                    .where(column == organization_id, spelling == used)
                    .values({column: target})
                )
    audit.record(db, actor, "separated", "organization", entity_id=organization_id)


def mark_different(db: Session, actor: Actor, one: UUID, two: UUID) -> None:
    """Remember that two similar names are different, so they are not suggested again.

    Args:
        db: The current transaction.
        actor: The person who checked.
        one: The first organization.
        two: The other one.
    """
    _find(db, actor, one, two)
    first, second = sorted((one, two), key=lambda key: key.bytes)
    db.execute(
        insert(DifferentOrganizations)
        .values(first_id=first, second_id=second)
        .on_conflict_do_nothing()
    )


def matches(kind: OrganizationKind, name: str) -> list[ColumnElement[bool]]:
    """Build conditions that match any spelling of a company or school.

    Args:
        kind: Companies or schools.
        name: As typed in a filter.

    Returns:
        Conditions for a query on ``Candidate``; one of them must hold.
    """
    ids = named(kind, name)
    if kind is OrganizationKind.SCHOOL:
        return [
            exists().where(Education.candidate_id == Candidate.id, Education.school_id.in_(ids))
        ]
    job = exists().where(Position.candidate_id == Candidate.id, Position.company_id.in_(ids))
    return [or_(Candidate.current_company_id.in_(ids), job)]

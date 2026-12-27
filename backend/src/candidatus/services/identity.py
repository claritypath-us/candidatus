"""Recognising the same person, or nearly the same resume, in two records.

Every profile and resume has a few keys in ``identity_keys``. Records that share one are shown to a
person, who decides; nothing is ever joined or thrown away automatically.
"""

import hashlib
import random
import re
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import ColumnElement, and_, case, delete, exists, func, insert, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from candidatus.access import Actor, Permission
from candidatus.enums import ContactKind, DocumentStatus, IdentityKind
from candidatus.errors import AppError
from candidatus.models import Candidate, DifferentPeople, Document, IdentityKey
from candidatus.schemas import CandidateUpdate, DuplicatePage, DuplicatePair, Match, SimilarResume
from candidatus.text import normalize, normalize_contact

Key = tuple[IdentityKind, str]

REASONS = {
    IdentityKind.EMAIL: "Same email",
    IdentityKind.LINKEDIN: "Same LinkedIn profile",
    IdentityKind.PHONE: "Same phone",
    IdentityKind.TEXT: "Almost the same resume",
    IdentityKind.NAME: "Same name",
}
_STRENGTH = {kind: place for place, kind in enumerate(REASONS)}
_CONTACTS = {
    ContactKind.EMAIL: IdentityKind.EMAIL,
    ContactKind.PHONE: IdentityKind.PHONE,
    ContactKind.LINKEDIN: IdentityKind.LINKEDIN,
}
_PHONE_DIGITS = 10  # Leaves out a country code that only one of the two has.
_MAX_MATCHES = 5
_MAX_SHARED = 200
_PAGE = 25

# MinHash: resumes that share 9 in 10 three-word phrases nearly always share a key; ones that
# share half of them almost never do.
_BANDS = 8
_ROWS = 8
_MIN_WORDS = 30
_PRIME = (1 << 61) - 1
_random = random.Random(20261226)  # noqa: S311 - must give the same numbers every time
_HASHES = [(_random.randrange(1, _PRIME), _random.randrange(_PRIME)) for _ in range(_BANDS * _ROWS)]


def resolve(db: Session, candidate_id: UUID) -> UUID:
    """Follow merges, so that old links keep working.

    Args:
        db: The current transaction.
        candidate_id: The id of a record that may have been merged into another.

    Returns:
        The id of the record to show.
    """
    into = select(Candidate.merged_into_id).where(Candidate.id == candidate_id)
    while found := db.scalar(into):
        candidate_id = found
        into = select(Candidate.merged_into_id).where(Candidate.id == candidate_id)
    return candidate_id


def family(db: Session, candidate_id: UUID) -> list[UUID]:
    """List a record and every record that was merged into it, directly or not.

    Args:
        db: The current transaction.
        candidate_id: The record that was kept.

    Returns:
        Their ids.
    """
    tree = select(Candidate.id).where(Candidate.id == candidate_id).cte("family", recursive=True)
    tree = tree.union(select(Candidate.id).join(tree, Candidate.merged_into_id == tree.c.id))
    return list(db.scalars(select(tree.c.id)))


def person_keys(
    firsts: Iterable[str | None], last: str | None, contacts: Iterable[tuple[ContactKind, str]]
) -> set[Key]:
    """Collect what identifies a person.

    Args:
        firsts: Their first and preferred names.
        last: Their last name.
        contacts: Kind and value of each contact detail.

    Returns:
        Keys to compare with other records.
    """
    keys: set[Key] = set()
    if last:
        keys |= {(IdentityKind.NAME, normalize(f"{first} {last}")) for first in firsts if first}
    for kind, value in contacts:
        plain = normalize_contact(kind, value)
        if kind is ContactKind.ALTERNATE_NAME and " " in plain:
            keys.add((IdentityKind.NAME, plain))
        elif kind in _CONTACTS and plain:
            is_number = kind is ContactKind.PHONE and plain.isdigit()
            keys.add((_CONTACTS[kind], plain[-_PHONE_DIGITS:] if is_number else plain))
    return keys


def text_keys(text: str) -> set[Key]:
    """Make fingerprints that nearly identical texts have in common.

    Args:
        text: The text of a resume.

    Returns:
        Keys to compare with other resumes; none if the text is very short.
    """
    words = re.findall(r"\w+", normalize(text))
    if len(words) < _MIN_WORDS:
        return set()
    phrases = {" ".join(words[start : start + 3]) for start in range(len(words) - 2)}
    numbers = [
        int.from_bytes(hashlib.blake2b(phrase.encode(), digest_size=7).digest())
        for phrase in phrases
    ]
    lowest = [min((a * number + b) % _PRIME for number in numbers) for a, b in _HASHES]
    keys: set[Key] = set()
    for band in range(_BANDS):
        rows = repr((band, lowest[band * _ROWS : (band + 1) * _ROWS]))
        keys.add((IdentityKind.TEXT, hashlib.blake2b(rows.encode(), digest_size=12).hexdigest()))
    return keys


def draft_keys(person: CandidateUpdate) -> set[Key]:
    """Collect what identifies the person in a draft or a spreadsheet row.

    Args:
        person: The details that were read.

    Returns:
        Keys to compare with other records.
    """
    contacts = [(item.kind, item.value) for item in person.contacts]
    return person_keys((person.first_name, person.preferred_name), person.last_name, contacts)


def save_candidates(db: Session, ids: Iterable[UUID], people: Iterable[Candidate]) -> None:
    """Replace the keys of some candidates. Called whenever a candidate is reindexed.

    Args:
        db: The current transaction.
        ids: Whose old keys to drop.
        people: Who gets new ones, with contacts loaded.
    """
    db.execute(delete(IdentityKey).where(IdentityKey.candidate_id.in_(list(ids))))
    rows = [
        {"candidate_id": person.id, "kind": kind, "value": value}
        for person in people
        for kind, value in person_keys(
            (person.first_name, person.preferred_name),
            person.last_name,
            [(ContactKind(row.kind), row.value) for row in person.contacts],
        )
    ]
    if rows:
        db.execute(insert(IdentityKey), rows)


def save_document(db: Session, document_id: UUID, keys: set[Key]) -> None:
    """Replace the keys of a resume.

    Args:
        db: The current transaction.
        document_id: Which resume.
        keys: Its new keys.
    """
    db.execute(delete(IdentityKey).where(IdentityKey.document_id == document_id))
    if keys:
        rows = [{"document_id": document_id, "kind": kind, "value": value} for kind, value in keys]
        db.execute(insert(IdentityKey), rows)


def approve_document(db: Session, document_id: UUID) -> None:
    """Forget who the AI thought a resume was about, now that a person has decided.

    Args:
        db: The current transaction.
        document_id: Which resume.
    """
    db.execute(
        delete(IdentityKey).where(
            IdentityKey.document_id == document_id, IdentityKey.kind != IdentityKind.TEXT
        )
    )


def _strongest(rows: Iterable[tuple[UUID, IdentityKind]]) -> dict[UUID, IdentityKind]:
    """Keep the best reason per record, and put the best matches first."""
    best: dict[UUID, IdentityKind] = {}
    for record, kind in rows:
        found = IdentityKind(kind)
        if record not in best or _STRENGTH[found] < _STRENGTH[best[record]]:
            best[record] = found
    ordered = sorted(best.items(), key=lambda item: _STRENGTH[item[1]])
    return dict(ordered[:_MAX_MATCHES])


def _matches(db: Session, actor: Actor, found: dict[UUID, IdentityKind]) -> list[Match]:
    """Describe the people who were found."""
    query = select(Candidate).where(Candidate.id.in_(found), actor.sees())
    people = {row.id: row for row in db.scalars(query.options(joinedload(Candidate.owner)))}
    return [
        Match(
            id=person.id,
            display_name=person.display_name,
            current_title=person.current_title,
            current_employer=person.current_employer,
            reason=REASONS[kind],
            owner=person.owner.name,
            can_edit=actor.may_edit(person),
        )
        for record, kind in found.items()
        if (person := people.get(record))
    ]


def people_like(db: Session, actor: Actor, person: CandidateUpdate) -> list[Match]:
    """Find candidates who may be the person in a spreadsheet row.

    Args:
        db: The current transaction.
        actor: Whose row it is. Records private to others are never mentioned.
        person: The details in the row.

    Returns:
        The best matches first.
    """
    keys = [
        and_(IdentityKey.kind == kind, IdentityKey.value == value)
        for kind, value in draft_keys(person)
    ]
    if not keys:
        return []
    rows = db.execute(
        select(IdentityKey.candidate_id, IdentityKey.kind)
        .join(Candidate, Candidate.id == IdentityKey.candidate_id)
        .where(or_(*keys), actor.sees())
        .limit(_MAX_SHARED)
    )
    return _matches(db, actor, _strongest((record, kind) for record, kind in rows if record))


def of_document(
    db: Session, actor: Actor, document_id: UUID
) -> tuple[list[Match], list[SimilarResume]]:
    """Find who a resume may belong to, and other waiting resumes like it.

    Args:
        db: The current transaction.
        actor: Who is asking. Records private to others are never mentioned.
        document_id: Which resume.

    Returns:
        Candidates and waiting resumes, the best matches first.
    """
    mine, other = aliased(IdentityKey), aliased(IdentityKey)
    shared = (
        select(other.kind)
        .select_from(mine)
        .join(other, and_(other.kind == mine.kind, other.value == mine.value))
        .outerjoin(Document, Document.id == other.document_id)
        .where(mine.document_id == document_id)
        .distinct()
        .limit(_MAX_SHARED)
    )
    person = func.coalesce(other.candidate_id, Document.candidate_id)
    people = db.execute(
        shared.add_columns(person).join(Candidate, Candidate.id == person).where(actor.sees())
    )
    twins = db.execute(
        shared.add_columns(Document.id).where(
            Document.id != document_id,
            Document.status != DocumentStatus.DONE,
            Document.uploaded_by == actor.user.id,
        )
    )
    similar = _strongest((record, kind) for kind, record in twins)
    names = dict(
        db.execute(select(Document.id, Document.filename).where(Document.id.in_(similar))).all()
    )
    return (
        _matches(db, actor, _strongest((record, kind) for kind, record in people)),
        [
            SimilarResume(id=record, filename=names[record], reason=REASONS[kind])
            for record, kind in similar.items()
        ],
    )


def document_has_match(actor: Actor) -> ColumnElement[bool]:
    """Build a condition: the document may belong to someone already here, or have a twin.

    Args:
        actor: Who is asking. Records private to others do not count.

    Returns:
        A condition for a query that selects from ``Document``.
    """
    mine, other = aliased(IdentityKey), aliased(IdentityKey)
    return exists().where(
        mine.document_id == Document.id,
        other.kind == mine.kind,
        other.value == mine.value,
        or_(
            other.candidate_id.in_(select(Candidate.id).where(actor.sees())),
            and_(
                other.document_id != Document.id,
                other.document_id.in_(select(Document.id).where(actor.sees_document())),
            ),
        ),
    )


def _pair(one: UUID, two: UUID) -> tuple[UUID, UUID]:
    """Put two ids in the order PostgreSQL sorts them."""
    return (one, two) if one.bytes < two.bytes else (two, one)


def duplicates(db: Session, actor: Actor, page: int) -> DuplicatePage:
    """List pairs of candidates who may be one person, the most likely first.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        page: Which page, starting at 1.

    Returns:
        One page of pairs. Pairs that were marked as different people are left out.
    """
    actor.require(Permission.EDIT)
    one, two = aliased(IdentityKey), aliased(IdentityKey)
    strength = func.min(case(_STRENGTH, value=one.kind))
    visible = select(Candidate.id).where(actor.sees())
    pairs = (
        select(one.candidate_id.label("first"), two.candidate_id.label("second"), strength)
        .join(two, and_(two.kind == one.kind, two.value == one.value))
        .where(
            one.candidate_id < two.candidate_id,
            one.candidate_id.in_(visible),
            two.candidate_id.in_(visible),
            ~exists().where(
                DifferentPeople.first_id == one.candidate_id,
                DifferentPeople.second_id == two.candidate_id,
            ),
        )
        .group_by(one.candidate_id, two.candidate_id)
    )
    total = db.scalar(select(func.count()).select_from(pairs.subquery())) or 0
    rows = db.execute(
        pairs.order_by(strength, one.candidate_id, two.candidate_id)
        .limit(_PAGE)
        .offset((page - 1) * _PAGE)
    ).all()
    kinds = list(REASONS)
    items = []
    for first, second, place in rows:
        if first and second:  # Always true; the columns also hold resumes' keys.
            left, right = _matches(db, actor, dict.fromkeys((first, second), kinds[place]))
            both = select(func.count()).where(
                Candidate.id.in_([first, second]), Candidate.owner_id == actor.user.id
            )
            items.append(
                DuplicatePair(
                    first=left,
                    second=right,
                    reason=REASONS[kinds[place]],
                    can_merge=actor.can(Permission.ARCHIVE) and db.scalar(both) == 2,  # noqa: PLR2004
                )
            )
    return DuplicatePage(items=items, total=total, page=page, page_size=_PAGE)


def mark_different(db: Session, actor: Actor, one: UUID, two: UUID) -> None:
    """Remember that two candidates are different people, so they are not listed again.

    Args:
        db: The current transaction.
        actor: The person who checked.
        one: The first candidate.
        two: The other one.

    Raises:
        AppError: If both are the same record.
    """
    actor.require(Permission.EDIT)
    if one == two:
        raise AppError("Choose two different profiles.")
    first, second = _pair(one, two)
    for candidate_id in (first, second):
        actor.allow(db.get(Candidate, candidate_id))
    if db.get(DifferentPeople, (first, second)) is None:
        db.add(DifferentPeople(first_id=first, second_id=second, decided_by=actor.user.id))

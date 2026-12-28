"""Finding candidates with words and filters."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Integer,
    Select,
    String,
    Uuid,
    and_,
    case,
    cast,
    exists,
    false,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import InstrumentedAttribute, Session, joinedload, selectinload

from candidatus.access import Actor, Permission, is_held
from candidatus.config import get_settings
from candidatus.enums import InteractionType, OrganizationKind, Sharing, TermKind
from candidatus.models import (
    Candidate,
    CandidateSearch,
    CandidateShare,
    CandidateTag,
    CandidateTerm,
    Education,
    Interaction,
    Position,
    Term,
)
from candidatus.schemas import (
    CandidateFilters,
    CandidatePage,
    CandidateRow,
    Evidence,
    PagedFilters,
    SlateRef,
)
from candidatus.services import evidence, meaning, organizations, related, words
from candidatus.text import state_forms, variants

_SHORT_FORM = 4
_ALL_OF = {TermKind.SKILL, TermKind.LEADERSHIP}
Text = InstrumentedAttribute[str] | InstrumentedAttribute[str | None]


def last_contact() -> ColumnElement[date]:
    """Build the date of a candidate's latest contact.

    Returns:
        A subquery for use beside ``Candidate``.
    """
    return (
        select(func.max(Interaction.occurred_on))
        .where(
            Interaction.candidate_id == Candidate.id,
            Interaction.interaction_type != InteractionType.RESUME_RECEIVED,
        )
        .correlate(Candidate)
        .scalar_subquery()
    )


def _contains(text: str, *columns: Text) -> ColumnElement[bool]:
    """Match when any column contains the text, ignoring case."""
    return or_(*(column.icontains(text, autoescape=True) for column in columns))


def _job(*conditions: ColumnElement[bool]) -> ColumnElement[bool]:
    """Match when one job meets every condition."""
    return exists().where(Position.candidate_id == Candidate.id, *conditions)


def _start_of(day: date) -> datetime:
    """Turn a date into the moment it begins, in UTC."""
    return datetime.combine(day, time.min, UTC)


def _career_years() -> ColumnElement[int]:
    """Count years from the first job's start to the last job's end, or to now."""
    this_year = datetime.now(UTC).year
    start = cast(func.left(Position.start_date, 4), Integer)
    end = case(
        (Position.is_current, this_year),
        else_=cast(func.left(func.coalesce(Position.end_date, Position.start_date), 4), Integer),
    )
    return (
        select(func.max(end) - func.min(start))
        .where(Position.candidate_id == Candidate.id)
        .correlate(Candidate)
        .scalar_subquery()
    )


def _term_conditions(db: Session, term_ids: Iterable[UUID]) -> list[ColumnElement[bool]]:
    """Match chosen categories, counting a parent's children and the jobs' own categories."""
    wanted = set(term_ids)
    family: dict[UUID, set[UUID]] = {term_id: {term_id} for term_id in wanted}
    kinds: dict[UUID, TermKind] = {}
    for term in db.scalars(
        select(Term).where(or_(Term.id.in_(wanted), Term.parent_id.in_(wanted)))
    ):
        if term.id in wanted:
            kinds[term.id] = term.kind
        if term.parent_id in wanted:
            family[term.parent_id].add(term.id)
    groups: list[set[UUID]] = []
    for kind in TermKind:
        members = [family[term_id] for term_id in wanted if kinds.get(term_id) == kind]
        if kind in _ALL_OF:
            groups += members
        elif members:
            groups.append(set().union(*members))
    # An id that no longer exists matches nobody, instead of being ignored.
    groups += [{term_id} for term_id in wanted - kinds.keys()]
    return [
        or_(
            exists().where(
                CandidateTerm.candidate_id == Candidate.id, CandidateTerm.term_id.in_(group)
            ),
            _job(or_(Position.industry_id.in_(group), Position.function_id.in_(group))),
        )
        for group in groups
    ]


def _word_match(actor: Actor, typed: str) -> tuple[ColumnElement[bool], ColumnElement[Any]]:
    """Match search words, and rank by where they were found."""
    allowed = actor.can(Permission.RESTRICTED_NOTES)
    text = CandidateSearch.full_text if allowed else CandidateSearch.team_text
    node = words.parse(typed)
    if node is None:
        return false(), literal(0)
    query = words.to_query(node)
    matching = select(CandidateSearch.candidate_id).where(text.op("@@")(query))
    # Also match the start or middle of a name, which word search cannot.
    plain = words.plain_words(node)
    in_name = (
        and_(*(Candidate.normalized_name.contains(word, autoescape=True) for word in plain))
        if plain
        else false()
    )
    found = Candidate.id.in_(matching.union(select(Candidate.id).where(in_name)))
    rank = (
        select(func.ts_rank_cd(text, query))
        .where(CandidateSearch.candidate_id == Candidate.id)
        .correlate(Candidate)
        .scalar_subquery()
    )
    return found, case((in_name, 10), else_=0) + rank


def _title(text: str, *columns: Text) -> ColumnElement[bool]:
    """Match a job title. Short forms such as COO match only as a whole word."""
    found = []
    for form in variants(text):
        if len(form) <= _SHORT_FORM and form.isalpha():
            found += [column.regexp_match(rf"\m{form}\M", "i") for column in columns]
        else:
            found.append(_contains(form, *columns))
    return or_(*found)


def _place(text: str) -> ColumnElement[bool]:
    """Match a place. States match by their code and their name."""
    whole = func.concat_ws(
        ", ", Candidate.location_city, Candidate.location_state, Candidate.location_country
    )
    state = state_forms(text)
    if state is None:
        return cast(whole, String).icontains(text, autoescape=True)
    code, name = state
    in_state = func.lower(Candidate.location_state).in_([code, name])
    return (
        in_state
        if len(text) == len(code)
        else or_(in_state, cast(whole, String).icontains(name, autoescape=True))
    )


def _text_conditions(filters: CandidateFilters) -> list[ColumnElement[bool]]:
    """Match the filters that are typed as text."""
    found = []
    if filters.title:
        match = _title(filters.title, Candidate.current_title)
        if filters.past_titles:
            match = or_(match, _job(_title(filters.title, Position.title)))
        found.append(match)
    if filters.employer:
        found.append(
            or_(
                _contains(filters.employer, Candidate.current_employer),
                _job(_contains(filters.employer, Position.employer)),
                *organizations.matches(OrganizationKind.COMPANY, filters.employer),
            )
        )
    if filters.location:
        found.append(_place(filters.location))
    if filters.education:
        columns = (Education.institution, Education.degree, Education.field_of_study)
        found.append(
            or_(
                exists().where(
                    Education.candidate_id == Candidate.id, _contains(filters.education, *columns)
                ),
                *organizations.matches(OrganizationKind.SCHOOL, filters.education),
            )
        )
    return found


def _date_conditions(filters: CandidateFilters) -> list[ColumnElement[bool]]:
    """Match the filters on dates and years."""
    found: list[ColumnElement[bool]] = []
    if filters.min_years is not None:
        found.append(_career_years() >= filters.min_years)
    if filters.added_from:
        found.append(Candidate.created_at >= _start_of(filters.added_from))
    if filters.added_to:
        found.append(Candidate.created_at < _start_of(filters.added_to + timedelta(days=1)))
    if filters.contacted_since:
        found.append(last_contact() >= filters.contacted_since)
    if filters.not_contacted_since:
        latest = last_contact()
        found.append(or_(latest.is_(None), latest < filters.not_contacted_since))
    return found


def build(db: Session, actor: Actor, filters: CandidateFilters) -> Select[Candidate]:
    """Turn search words and filters into a query.

    Args:
        db: The current transaction.
        actor: The signed-in person; only what they may read counts.
        filters: What to look for.

    Returns:
        A sorted query for candidates.
    """
    if filters.scope == "held":
        actor.require(Permission.MANAGE_USERS)
    conditions = [
        Candidate.merged_into_id.is_(None),
        actor.sees(held=False) if filters.scope != "held" else is_held(),
        *_text_conditions(filters),
        *_date_conditions(filters),
        *_term_conditions(db, filters.term),
        *(
            exists().where(CandidateTag.candidate_id == Candidate.id, CandidateTag.tag_id == tag)
            for tag in filters.tag
        ),
    ]
    if filters.status:
        conditions.append(Candidate.relationship_status.in_(filters.status))
    if filters.owner:
        conditions.append(Candidate.owner_id == filters.owner)
    if filters.group:
        members = filters.group in actor.groups  # Others cannot tell what a group holds.
        in_group = exists().where(
            CandidateShare.candidate_id == Candidate.id, CandidateShare.group_id == filters.group
        )
        conditions.append(in_group if members else false())
    if filters.scope in {"mine", "shared"}:
        mine = Candidate.owner_id == actor.user.id
        conditions.append(mine if filters.scope == "mine" else ~mine)
    if filters.board:
        conditions.append(_job(Position.board_experience.is_(True)))
    if filters.ma:
        conditions.append(_job(Position.ma_experience.is_(True)))
    if filters.hide_archived:
        conditions.append(Candidate.archived_at.is_(None))

    newest = Candidate.created_at.desc()
    last_name = func.lower(func.coalesce(Candidate.last_name, Candidate.display_name))
    orders: dict[str, ColumnElement[Any]] = {
        "added": newest,
        "name": last_name.asc(),
        "title": func.lower(Candidate.current_title).asc().nulls_last(),
        "employer": func.lower(Candidate.current_employer).asc().nulls_last(),
        "last_contact": last_contact().desc().nulls_last(),
        "relevance": newest,
    }
    if filters.q:
        match, rank = _word_match(actor, filters.q)
        conditions.append(match)
        orders["relevance"] = rank.desc()
    if filters.about:
        # Everything else narrows the search first, so good matches are not crowded out.
        closest = meaning.nearest(db, filters.about, *conditions)
        conditions.append(Candidate.id.in_(closest))
        if closest:
            order = func.array_position(cast(closest, ARRAY(Uuid)), Candidate.id)
            orders["relevance"] = order.asc()
    sort = filters.sort or "relevance"
    return select(Candidate).where(*conditions).order_by(orders[sort], newest, Candidate.id)


def page(db: Session, actor: Actor, filters: PagedFilters) -> CandidatePage:
    """Find one page of candidates.

    Args:
        db: The current transaction.
        actor: The signed-in person.
        filters: What to look for, and which page.

    Returns:
        The page and the total number found.
    """
    size = get_settings().search.page_size
    query = build(db, actor, filters)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.execute(
        query.add_columns(last_contact())
        .options(
            selectinload(Candidate.tags),
            joinedload(Candidate.owner),
            selectinload(Candidate.shares),
        )
        .offset((filters.page - 1) * size)
        .limit(size)
    ).all()
    reasons = evidence.explain(db, actor, filters, [person.id for person, _ in rows])
    on = related.slates(db, actor, [person.id for person, _ in rows])
    return CandidatePage(
        items=[
            _row(actor, person, contacted, reasons, on.get(person.id, []))
            for person, contacted in rows
        ],
        total=total,
        page=filters.page,
        page_size=size,
    )


def _row(
    actor: Actor,
    person: Candidate,
    contacted: date | None,
    reasons: dict[UUID, list[Evidence]],
    on: list[SlateRef],
) -> CandidateRow:
    """Build a list row."""
    place = [person.location_city, person.location_state, person.location_country]
    return CandidateRow(
        id=person.id,
        display_name=person.display_name,
        current_title=person.current_title,
        current_employer=person.current_employer,
        location=", ".join(part for part in place if part) or None,
        relationship_status=person.relationship_status,
        tags=[tag.name for tag in person.tags],
        last_contact_on=contacted,
        created_at=person.created_at,
        archived_at=person.archived_at,
        owner=person.owner.name,
        is_mine=actor.owns(person),
        is_shared=person.sharing != Sharing.PRIVATE or bool(person.shares),
        slates=on,
        evidence=reasons.get(person.id, []),
    )

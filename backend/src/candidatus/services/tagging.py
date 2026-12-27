"""Putting tags on many candidates at once, or taking them off."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from candidatus.access import Actor, Permission
from candidatus.models import Candidate
from candidatus.schemas import Selection
from candidatus.services import audit, sharing, terms
from candidatus.services.index import reindex


def tag(db: Session, actor: Actor, chosen: Selection, names: Sequence[str], *, remove: bool) -> int:
    """Add tags to candidates, or remove them.

    Args:
        db: The current transaction.
        actor: The owner, or an administrator for the holding area.
        chosen: Which candidates.
        names: The tags. New ones are created when adding.
        remove: True to take them off.

    Returns:
        How many candidates changed.
    """
    actor.require(Permission.EDIT)
    ids = [person.id for person in sharing.pick(db, actor, chosen)]
    if not ids:
        return 0
    tags = terms.find_tags(db, names) if remove else terms.find_or_create_tags(db, names)
    wanted = {row.id for row in tags}
    changed = []
    people = select(Candidate).where(Candidate.id.in_(ids)).options(selectinload(Candidate.tags))
    for person in db.scalars(people):
        before = list(person.tags)
        others = [row for row in before if row.id not in wanted]
        after = others if remove else others + tags
        if len(after) == len(before):
            continue
        person.tags = after
        changed.append(person.id)
        changes = {"tags": [sorted(row.name for row in rows) for rows in (before, after)]}
        audit.record(
            db, actor, "updated", "candidate",
            entity_id=person.id, candidate_id=person.id, changes=changes,
        )  # fmt: skip
    db.flush()
    reindex(db, changed)
    return len(changed)

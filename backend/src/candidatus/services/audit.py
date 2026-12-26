"""Recording who changed what."""

from collections.abc import Mapping
from datetime import date
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from candidatus.access import Actor
from candidatus.enums import ChangeSource
from candidatus.models import AuditEntry


def _plain(value: Any) -> Any:  # noqa: ANN401 - any column type can be recorded
    """Turn a column value into something JSON can hold."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, date):  # Includes datetime.
        return value.isoformat()
    return value


def difference(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, list[Any]]:
    """Compare two snapshots of a record.

    Args:
        before: Field values before the change; empty for a new record.
        after: Field values after the change; empty for a removed record.

    Returns:
        ``{field: [old, new]}`` for each field that differs.
    """
    changes = {}
    for field in {**before, **after}:
        old, new = _plain(before.get(field)), _plain(after.get(field))
        if old != new and (old or new):
            changes[field] = [old, new]
    return changes


def record(
    db: Session,
    actor: Actor | None,
    action: str,
    entity: str,
    *,
    entity_id: UUID | None = None,
    candidate_id: UUID | None = None,
    changes: dict[str, Any] | None = None,
    restricted: bool = False,
) -> None:
    """Add an entry to the audit log.

    Args:
        db: The current transaction.
        actor: Who did it; None for the command line.
        action: What they did, such as ``created``.
        entity: What it was done to, such as ``position``.
        entity_id: Which one.
        candidate_id: The candidate it belongs to, if any.
        changes: Old and new values by field.
        restricted: True if only people with restricted access may see this entry.
    """
    db.add(
        AuditEntry(
            user_id=actor.user.id if actor else None,
            request_id=actor.request_id if actor else "command-line",
            candidate_id=candidate_id,
            entity=entity,
            entity_id=entity_id,
            action=action,
            changes=changes or {},
            source=actor.source if actor else ChangeSource.SYSTEM,
            restricted=restricted,
        )
    )

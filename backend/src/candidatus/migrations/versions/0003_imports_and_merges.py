"""imports and merges

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from candidatus.enums import ContactKind
from candidatus.services.identity import person_keys, text_keys

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "imports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("is_list", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_imports_created_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_imports")),
    )
    op.create_table(
        "candidate_merges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kept_id", sa.Uuid(), nullable=False),
        sa.Column("merged_id", sa.Uuid(), nullable=False),
        sa.Column("record", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("merged_by", sa.Uuid(), nullable=False),
        sa.Column(
            "merged_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("undo_request_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["kept_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_merges_kept_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["merged_by"], ["users.id"], name=op.f("fk_candidate_merges_merged_by")
        ),
        sa.ForeignKeyConstraint(
            ["merged_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_merges_merged_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_merges")),
    )
    op.create_index(
        op.f("ix_candidate_merges_kept_id"), "candidate_merges", ["kept_id"], unique=False
    )
    op.create_index(
        op.f("ix_candidate_merges_merged_id"), "candidate_merges", ["merged_id"], unique=False
    )
    op.create_table(
        "different_people",
        sa.Column("first_id", sa.Uuid(), nullable=False),
        sa.Column("second_id", sa.Uuid(), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["users.id"], name=op.f("fk_different_people_decided_by")
        ),
        sa.ForeignKeyConstraint(
            ["first_id"],
            ["candidates.id"],
            name=op.f("fk_different_people_first_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["second_id"],
            ["candidates.id"],
            name=op.f("fk_different_people_second_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("first_id", "second_id", name=op.f("pk_different_people")),
    )
    op.create_index(
        op.f("ix_different_people_second_id"), "different_people", ["second_id"], unique=False
    )
    op.create_table(
        "identity_keys",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_identity_keys_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_identity_keys_document_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_keys")),
    )
    op.create_index(
        op.f("ix_identity_keys_candidate_id"), "identity_keys", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_identity_keys_document_id"), "identity_keys", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_identity_keys_kind_value"), "identity_keys", ["kind", "value"], unique=False
    )
    op.create_table(
        "import_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_import_items_candidate_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_import_items_document_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["imports.id"],
            name=op.f("fk_import_items_import_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_items")),
    )
    op.create_index(
        op.f("ix_import_items_candidate_id"), "import_items", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_import_items_document_id"), "import_items", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_import_items_import_id_position"),
        "import_items",
        ["import_id", "position"],
        unique=False,
    )
    op.add_column("candidates", sa.Column("merged_into_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_candidates_merged_into_id"), "candidates", ["merged_into_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_candidates_merged_into_id"),
        "candidates",
        "candidates",
        ["merged_into_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.add_column("documents", sa.Column("import_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_documents_import_id"), "documents", ["import_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_documents_import_id"),
        "documents",
        "imports",
        ["import_id"],
        ["id"],
        ondelete="SET NULL",
    )
    _add_keys()


def _add_keys() -> None:
    """Give existing profiles and resumes the keys that find duplicates."""
    db = op.get_bind()
    keys = sa.table(
        "identity_keys", *map(sa.column, ("candidate_id", "document_id", "kind", "value"))
    )
    contacts: dict[object, list[tuple[ContactKind, str]]] = {}
    for row in db.execute(sa.text("SELECT candidate_id, kind, value FROM candidate_contacts")):
        contacts.setdefault(row.candidate_id, []).append((ContactKind(row.kind), row.value))
    rows = []
    people = "SELECT id, first_name, preferred_name, last_name FROM candidates"
    for row in db.execute(sa.text(people)):
        found = person_keys(
            (row.first_name, row.preferred_name), row.last_name, contacts.get(row.id, [])
        )
        rows += [
            {"candidate_id": row.id, "document_id": None, "kind": kind, "value": value}
            for kind, value in found
        ]
    for row in db.execute(sa.text("SELECT id, status, text, draft FROM documents")):
        found = text_keys(row.text or "")
        person = (row.draft or {}).get("candidate") if row.status != "done" else None
        if person:
            listed = [
                (ContactKind(item["kind"]), item["value"]) for item in person.get("contacts") or []
            ]
            names = (person.get("first_name"), person.get("preferred_name"))
            found |= person_keys(names, person.get("last_name"), listed)
        rows += [
            {"candidate_id": None, "document_id": row.id, "kind": kind, "value": value}
            for kind, value in found
        ]
    if rows:
        db.execute(sa.insert(keys), rows)


def downgrade() -> None:
    op.drop_constraint(op.f("fk_documents_import_id"), "documents", type_="foreignkey")
    op.drop_index(op.f("ix_documents_import_id"), table_name="documents")
    op.drop_column("documents", "import_id")
    op.drop_constraint(op.f("fk_candidates_merged_into_id"), "candidates", type_="foreignkey")
    op.drop_index(op.f("ix_candidates_merged_into_id"), table_name="candidates")
    op.drop_column("candidates", "merged_into_id")
    op.drop_index(op.f("ix_import_items_import_id_position"), table_name="import_items")
    op.drop_index(op.f("ix_import_items_document_id"), table_name="import_items")
    op.drop_index(op.f("ix_import_items_candidate_id"), table_name="import_items")
    op.drop_table("import_items")
    op.drop_index(op.f("ix_identity_keys_kind_value"), table_name="identity_keys")
    op.drop_index(op.f("ix_identity_keys_document_id"), table_name="identity_keys")
    op.drop_index(op.f("ix_identity_keys_candidate_id"), table_name="identity_keys")
    op.drop_table("identity_keys")
    op.drop_index(op.f("ix_different_people_second_id"), table_name="different_people")
    op.drop_table("different_people")
    op.drop_index(op.f("ix_candidate_merges_merged_id"), table_name="candidate_merges")
    op.drop_index(op.f("ix_candidate_merges_kept_id"), table_name="candidate_merges")
    op.drop_table("candidate_merges")
    op.drop_table("imports")

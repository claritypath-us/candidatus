"""companies and schools, passages for searching by meaning, saved searches

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
    )
    op.create_table(
        "different_organizations",
        sa.Column("first_id", sa.Uuid(), nullable=False),
        sa.Column("second_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["first_id"],
            ["organizations.id"],
            name=op.f("fk_different_organizations_first_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["second_id"],
            ["organizations.id"],
            name=op.f("fk_different_organizations_second_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("first_id", "second_id", name=op.f("pk_different_organizations")),
    )
    op.create_index(
        op.f("ix_different_organizations_second_id"),
        "different_organizations",
        ["second_id"],
        unique=False,
    )
    op.create_table(
        "organization_names",
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_organization_names_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("kind", "key", name=op.f("pk_organization_names")),
    )
    op.create_index(
        "ix_organization_names_key_trgm",
        "organization_names",
        ["key"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"key": "gin_trgm_ops"},
    )
    op.create_index(
        op.f("ix_organization_names_organization_id"),
        "organization_names",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "saved_searches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "filters", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "opened_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_saved_searches_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_searches")),
    )
    op.create_index(op.f("ix_saved_searches_user_id"), "saved_searches", ["user_id"], unique=False)
    op.create_table(
        "candidate_passages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("heading", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_passages_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_passages")),
    )
    op.create_index(
        op.f("ix_candidate_passages_candidate_id"),
        "candidate_passages",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ix_candidate_passages_embedding",
        "candidate_passages",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        op.f("ix_candidate_passages_model"), "candidate_passages", ["model"], unique=False
    )
    op.add_column("candidate_education", sa.Column("school_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_candidate_education_school_id"), "candidate_education", ["school_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_candidate_education_school_id"),
        "candidate_education",
        "organizations",
        ["school_id"],
        ["id"],
    )
    op.add_column("candidate_positions", sa.Column("company_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_candidate_positions_company_id"),
        "candidate_positions",
        ["company_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_candidate_positions_company_id"),
        "candidate_positions",
        "organizations",
        ["company_id"],
        ["id"],
    )
    op.add_column("candidates", sa.Column("current_company_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_candidates_current_company_id"), "candidates", ["current_company_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_candidates_current_company_id"),
        "candidates",
        "organizations",
        ["current_company_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_candidates_current_company_id"), "candidates", type_="foreignkey")
    op.drop_index(op.f("ix_candidates_current_company_id"), table_name="candidates")
    op.drop_column("candidates", "current_company_id")
    op.drop_constraint(
        op.f("fk_candidate_positions_company_id"), "candidate_positions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_candidate_positions_company_id"), table_name="candidate_positions")
    op.drop_column("candidate_positions", "company_id")
    op.drop_constraint(
        op.f("fk_candidate_education_school_id"), "candidate_education", type_="foreignkey"
    )
    op.drop_index(op.f("ix_candidate_education_school_id"), table_name="candidate_education")
    op.drop_column("candidate_education", "school_id")
    op.drop_index(op.f("ix_candidate_passages_model"), table_name="candidate_passages")
    op.drop_index(
        "ix_candidate_passages_embedding",
        table_name="candidate_passages",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_index(op.f("ix_candidate_passages_candidate_id"), table_name="candidate_passages")
    op.drop_table("candidate_passages")
    op.drop_index(op.f("ix_saved_searches_user_id"), table_name="saved_searches")
    op.drop_table("saved_searches")
    op.drop_index(op.f("ix_organization_names_organization_id"), table_name="organization_names")
    op.drop_index(
        "ix_organization_names_key_trgm",
        table_name="organization_names",
        postgresql_using="gin",
        postgresql_ops={"key": "gin_trgm_ops"},
    )
    op.drop_table("organization_names")
    op.drop_index(
        op.f("ix_different_organizations_second_id"), table_name="different_organizations"
    )
    op.drop_table("different_organizations")
    op.drop_table("organizations")

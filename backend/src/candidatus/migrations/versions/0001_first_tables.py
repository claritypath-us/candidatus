"""first tables

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # An administrator installs these once (scripts/init-db.zsh); this confirms they are there.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "failed_logins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_failed_logins")),
    )
    op.create_index(op.f("ix_failed_logins_email"), "failed_logins", ["email"], unique=False)
    op.create_table(
        "tags",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
        sa.UniqueConstraint("normalized_name", name=op.f("uq_tags_normalized_name")),
    )
    op.create_table(
        "terms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["parent_id"], ["terms.id"], name=op.f("fk_terms_parent_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_terms")),
        sa.UniqueConstraint("kind", "normalized_name", name=op.f("uq_terms_kind_normalized_name")),
    )
    op.create_index(op.f("ix_terms_parent_id"), "terms", ["parent_id"], unique=False)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("changes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("restricted", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_audit_log_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index(op.f("ix_audit_log_at"), "audit_log", ["at"], unique=False)
    op.create_index(
        op.f("ix_audit_log_candidate_id_at"), "audit_log", ["candidate_id", "at"], unique=False
    )
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("first_name", sa.Text(), nullable=True),
        sa.Column("middle_name", sa.Text(), nullable=True),
        sa.Column("last_name", sa.Text(), nullable=True),
        sa.Column("preferred_name", sa.Text(), nullable=True),
        sa.Column("suffix", sa.Text(), nullable=True),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("current_title", sa.Text(), nullable=True),
        sa.Column("current_employer", sa.Text(), nullable=True),
        sa.Column("career_status", sa.String(length=32), nullable=True),
        sa.Column("location_city", sa.Text(), nullable=True),
        sa.Column("location_state", sa.Text(), nullable=True),
        sa.Column("location_country", sa.Text(), nullable=True),
        sa.Column("preferred_location", sa.Text(), nullable=True),
        sa.Column("relocation", sa.String(length=32), nullable=True),
        sa.Column("relationship_status", sa.String(length=32), nullable=False),
        sa.Column("profile_summary", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_candidates_created_by")
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_candidates_owner_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidates")),
    )
    op.create_index("ix_candidates_created_at_id", "candidates", ["created_at", "id"], unique=False)
    op.create_index(
        "ix_candidates_normalized_name_trgm",
        "candidates",
        ["normalized_name"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"normalized_name": "gin_trgm_ops"},
    )
    op.create_index(op.f("ix_candidates_owner_id"), "candidates", ["owner_id"], unique=False)
    op.create_index(
        op.f("ix_candidates_relationship_status"),
        "candidates",
        ["relationship_status"],
        unique=False,
    )
    op.create_table(
        "login_sessions",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_login_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_login_sessions")),
    )
    op.create_index(op.f("ix_login_sessions_user_id"), "login_sessions", ["user_id"], unique=False)
    op.create_table(
        "password_links",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_password_links_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_password_links")),
        sa.UniqueConstraint("user_id", name=op.f("uq_password_links_user_id")),
    )
    op.create_table(
        "candidate_contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_contacts_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_contacts")),
    )
    op.create_index(
        op.f("ix_candidate_contacts_candidate_id"),
        "candidate_contacts",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ix_candidate_contacts_lookup",
        "candidate_contacts",
        ["kind", "normalized_value"],
        unique=False,
    )
    op.create_table(
        "candidate_education",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("is_certification", sa.Boolean(), nullable=False),
        sa.Column("institution", sa.Text(), nullable=True),
        sa.Column("degree", sa.Text(), nullable=True),
        sa.Column("field_of_study", sa.Text(), nullable=True),
        sa.Column("graduation_year", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_education_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_education")),
    )
    op.create_index(
        op.f("ix_candidate_education_candidate_id"),
        "candidate_education",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "candidate_interactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("interaction_type", sa.String(length=32), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(length=32), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_interactions_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_candidate_interactions_created_by")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_interactions")),
    )
    op.create_index(
        op.f("ix_candidate_interactions_candidate_id_occurred_on"),
        "candidate_interactions",
        ["candidate_id", "occurred_on"],
        unique=False,
    )
    op.create_table(
        "candidate_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("note_type", sa.String(length=32), nullable=False),
        sa.Column("visibility", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_notes_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_candidate_notes_created_by")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_notes")),
    )
    op.create_index(
        op.f("ix_candidate_notes_candidate_id"), "candidate_notes", ["candidate_id"], unique=False
    )
    op.create_table(
        "candidate_positions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("employer", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("function_id", sa.Uuid(), nullable=True),
        sa.Column("industry_id", sa.Uuid(), nullable=True),
        sa.Column("ownership_id", sa.Uuid(), nullable=True),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("start_date", sa.Text(), nullable=True),
        sa.Column("end_date", sa.Text(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("responsibilities", sa.Text(), nullable=True),
        sa.Column("achievements", sa.Text(), nullable=True),
        sa.Column("revenue_band", sa.String(length=32), nullable=True),
        sa.Column("employee_band", sa.String(length=32), nullable=True),
        sa.Column("team_size", sa.Integer(), nullable=True),
        sa.Column("pnl_responsibility", sa.Text(), nullable=True),
        sa.Column("geographic_scope", sa.Text(), nullable=True),
        sa.Column("board_experience", sa.Boolean(), nullable=False),
        sa.Column("ma_experience", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "end_date ~ '^\\d{4}(-(0[1-9]|1[0-2]))?$'", name=op.f("ck_candidate_positions_end_date")
        ),
        sa.CheckConstraint(
            "start_date ~ '^\\d{4}(-(0[1-9]|1[0-2]))?$'",
            name=op.f("ck_candidate_positions_start_date"),
        ),
        sa.CheckConstraint(
            "NOT (is_current AND end_date IS NOT NULL)",
            name=op.f("ck_candidate_positions_current_has_no_end"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_positions_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["function_id"], ["terms.id"], name=op.f("fk_candidate_positions_function_id")
        ),
        sa.ForeignKeyConstraint(
            ["industry_id"], ["terms.id"], name=op.f("fk_candidate_positions_industry_id")
        ),
        sa.ForeignKeyConstraint(
            ["ownership_id"], ["terms.id"], name=op.f("fk_candidate_positions_ownership_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_positions")),
    )
    op.create_index(
        op.f("ix_candidate_positions_candidate_id"),
        "candidate_positions",
        ["candidate_id"],
        unique=False,
    )
    op.create_table(
        "candidate_search",
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("team_text", postgresql.TSVECTOR(), nullable=False),
        sa.Column("restricted_text", postgresql.TSVECTOR(), nullable=False),
        sa.Column(
            "full_text",
            postgresql.TSVECTOR(),
            sa.Computed("team_text || restricted_text", persisted=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_search_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("candidate_id", name=op.f("pk_candidate_search")),
    )
    op.create_index(
        op.f("ix_candidate_search_full_text"),
        "candidate_search",
        ["full_text"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        op.f("ix_candidate_search_team_text"),
        "candidate_search",
        ["team_text"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "candidate_tags",
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_tags_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name=op.f("fk_candidate_tags_tag_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("candidate_id", "tag_id", name=op.f("pk_candidate_tags")),
    )
    op.create_index(op.f("ix_candidate_tags_tag_id"), "candidate_tags", ["tag_id"], unique=False)
    op.create_table(
        "candidate_terms",
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("term_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_terms_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["term_id"], ["terms.id"], name=op.f("fk_candidate_terms_term_id")),
        sa.PrimaryKeyConstraint("candidate_id", "term_id", name=op.f("pk_candidate_terms")),
    )
    op.create_index(
        op.f("ix_candidate_terms_term_id"), "candidate_terms", ["term_id"], unique=False
    )
    op.create_table(
        "candidate_views",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column(
            "viewed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_views_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_candidate_views_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "candidate_id", name=op.f("pk_candidate_views")),
    )
    op.create_index(
        op.f("ix_candidate_views_candidate_id"), "candidate_views", ["candidate_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_candidate_views_candidate_id"), table_name="candidate_views")
    op.drop_table("candidate_views")
    op.drop_index(op.f("ix_candidate_terms_term_id"), table_name="candidate_terms")
    op.drop_table("candidate_terms")
    op.drop_index(op.f("ix_candidate_tags_tag_id"), table_name="candidate_tags")
    op.drop_table("candidate_tags")
    op.drop_index(
        op.f("ix_candidate_search_team_text"), table_name="candidate_search", postgresql_using="gin"
    )
    op.drop_index(
        op.f("ix_candidate_search_full_text"), table_name="candidate_search", postgresql_using="gin"
    )
    op.drop_table("candidate_search")
    op.drop_index(op.f("ix_candidate_positions_candidate_id"), table_name="candidate_positions")
    op.drop_table("candidate_positions")
    op.drop_index(op.f("ix_candidate_notes_candidate_id"), table_name="candidate_notes")
    op.drop_table("candidate_notes")
    op.drop_index(
        op.f("ix_candidate_interactions_candidate_id_occurred_on"),
        table_name="candidate_interactions",
    )
    op.drop_table("candidate_interactions")
    op.drop_index(op.f("ix_candidate_education_candidate_id"), table_name="candidate_education")
    op.drop_table("candidate_education")
    op.drop_index("ix_candidate_contacts_lookup", table_name="candidate_contacts")
    op.drop_index(op.f("ix_candidate_contacts_candidate_id"), table_name="candidate_contacts")
    op.drop_table("candidate_contacts")
    op.drop_table("password_links")
    op.drop_index(op.f("ix_login_sessions_user_id"), table_name="login_sessions")
    op.drop_table("login_sessions")
    op.drop_index(op.f("ix_candidates_relationship_status"), table_name="candidates")
    op.drop_index(op.f("ix_candidates_owner_id"), table_name="candidates")
    op.drop_index(
        "ix_candidates_normalized_name_trgm",
        table_name="candidates",
        postgresql_using="gin",
        postgresql_ops={"normalized_name": "gin_trgm_ops"},
    )
    op.drop_index("ix_candidates_created_at_id", table_name="candidates")
    op.drop_table("candidates")
    op.drop_index(op.f("ix_audit_log_candidate_id_at"), table_name="audit_log")
    op.drop_index(op.f("ix_audit_log_at"), table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("users")
    op.drop_index(op.f("ix_terms_parent_id"), table_name="terms")
    op.drop_table("terms")
    op.drop_table("tags")
    op.drop_index(op.f("ix_failed_logins_email"), table_name="failed_logins")
    op.drop_table("failed_logins")

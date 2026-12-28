"""projects, slates and attached files

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("finishes_on", sa.Date(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("sharing", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("finishes_on >= starts_on", name=op.f("ck_projects_dates")),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name=op.f("fk_projects_owner_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index(op.f("ix_projects_owner_id"), "projects", ["owner_id"], unique=False)
    op.create_table(
        "project_shares",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("access", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["group_id"], ["groups.id"], name=op.f("fk_project_shares_group_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_shares_project_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", "group_id", name=op.f("pk_project_shares")),
    )
    op.create_index(
        op.f("ix_project_shares_group_id"), "project_shares", ["group_id"], unique=False
    )
    op.create_table(
        "slates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=True),
        sa.Column("job_description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_slates_project_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_slates")),
    )
    op.create_index(op.f("ix_slates_project_id"), "slates", ["project_id"], unique=False)
    op.create_table(
        "slate_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slate_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["added_by"], ["users.id"], name=op.f("fk_slate_candidates_added_by")
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_slate_candidates_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["slate_id"],
            ["slates.id"],
            name=op.f("fk_slate_candidates_slate_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_slate_candidates")),
        sa.UniqueConstraint(
            "slate_id", "candidate_id", name=op.f("uq_slate_candidates_slate_id_candidate_id")
        ),
    )
    op.create_index(
        op.f("ix_slate_candidates_candidate_id"), "slate_candidates", ["candidate_id"], unique=False
    )
    op.create_table(
        "slate_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slate_id", sa.Uuid(), nullable=False),
        sa.Column("slate_candidate_id", sa.Uuid(), nullable=True),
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
            ["created_by"], ["users.id"], name=op.f("fk_slate_notes_created_by")
        ),
        sa.ForeignKeyConstraint(
            ["slate_candidate_id"],
            ["slate_candidates.id"],
            name=op.f("fk_slate_notes_slate_candidate_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["slate_id"], ["slates.id"], name=op.f("fk_slate_notes_slate_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_slate_notes")),
    )
    op.create_index(
        op.f("ix_slate_notes_slate_candidate_id"),
        "slate_notes",
        ["slate_candidate_id"],
        unique=False,
    )
    op.create_index(op.f("ix_slate_notes_slate_id"), "slate_notes", ["slate_id"], unique=False)
    op.create_table(
        "attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("note_id", sa.Uuid(), nullable=True),
        sa.Column("interaction_id", sa.Uuid(), nullable=True),
        sa.Column("slate_id", sa.Uuid(), nullable=True),
        sa.Column("slate_note_id", sa.Uuid(), nullable=True),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "num_nonnulls(note_id, interaction_id, slate_id, slate_note_id) = 1",
            name=op.f("ck_attachments_one_parent"),
        ),
        sa.ForeignKeyConstraint(
            ["interaction_id"],
            ["candidate_interactions.id"],
            name=op.f("fk_attachments_interaction_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["note_id"],
            ["candidate_notes.id"],
            name=op.f("fk_attachments_note_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["slate_id"], ["slates.id"], name=op.f("fk_attachments_slate_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["slate_note_id"],
            ["slate_notes.id"],
            name=op.f("fk_attachments_slate_note_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["users.id"], name=op.f("fk_attachments_uploaded_by")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attachments")),
    )
    op.create_index(
        op.f("ix_attachments_interaction_id"), "attachments", ["interaction_id"], unique=False
    )
    op.create_index(op.f("ix_attachments_note_id"), "attachments", ["note_id"], unique=False)
    op.create_index(op.f("ix_attachments_slate_id"), "attachments", ["slate_id"], unique=False)
    op.create_index(
        op.f("ix_attachments_slate_note_id"), "attachments", ["slate_note_id"], unique=False
    )
    op.create_table(
        "attachment_files",
        sa.Column("attachment_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["attachment_id"],
            ["attachments.id"],
            name=op.f("fk_attachment_files_attachment_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("attachment_id", name=op.f("pk_attachment_files")),
    )


def downgrade() -> None:
    op.drop_table("attachment_files")
    op.drop_index(op.f("ix_attachments_slate_note_id"), table_name="attachments")
    op.drop_index(op.f("ix_attachments_slate_id"), table_name="attachments")
    op.drop_index(op.f("ix_attachments_note_id"), table_name="attachments")
    op.drop_index(op.f("ix_attachments_interaction_id"), table_name="attachments")
    op.drop_table("attachments")
    op.drop_index(op.f("ix_slate_notes_slate_id"), table_name="slate_notes")
    op.drop_index(op.f("ix_slate_notes_slate_candidate_id"), table_name="slate_notes")
    op.drop_table("slate_notes")
    op.drop_index(op.f("ix_slate_candidates_candidate_id"), table_name="slate_candidates")
    op.drop_table("slate_candidates")
    op.drop_index(op.f("ix_slates_project_id"), table_name="slates")
    op.drop_table("slates")
    op.drop_index(op.f("ix_project_shares_group_id"), table_name="project_shares")
    op.drop_table("project_shares")
    op.drop_index(op.f("ix_projects_owner_id"), table_name="projects")
    op.drop_table("projects")

"""Google sign-in instead of passwords; owners and sharing

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("failed_logins")
    op.drop_table("password_links")
    op.create_table(
        "sign_in_links",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sign_in_links_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_sign_in_links")),
        sa.UniqueConstraint("user_id", name=op.f("uq_sign_in_links_user_id")),
    )
    op.drop_column("users", "password_hash")
    op.add_column("users", sa.Column("google_id", sa.Text(), nullable=True))
    op.create_unique_constraint(op.f("uq_users_google_id"), "users", ["google_id"])
    # The defaults only fill existing rows. Nothing becomes visible to others by itself.
    for table, column in (("users", "default_sharing"), ("candidates", "sharing")):
        op.add_column(
            table, sa.Column(column, sa.String(32), nullable=False, server_default="private")
        )
        op.alter_column(table, column, server_default=None)
    op.execute(
        "UPDATE candidates SET owner_id = coalesce(created_by, "
        "(SELECT id FROM users ORDER BY role <> 'admin', created_at LIMIT 1)) "
        "WHERE owner_id IS NULL"
    )
    op.alter_column("candidates", "owner_id", nullable=False)
    op.drop_constraint(op.f("uq_documents_sha256"), "documents", type_="unique")
    op.create_index(op.f("ix_documents_sha256"), "documents", ["sha256"])
    op.create_index(op.f("ix_documents_uploaded_by"), "documents", ["uploaded_by"])


def downgrade() -> None:
    op.drop_index(op.f("ix_documents_uploaded_by"), table_name="documents")
    op.drop_index(op.f("ix_documents_sha256"), table_name="documents")
    op.create_unique_constraint(op.f("uq_documents_sha256"), "documents", ["sha256"])
    op.alter_column("candidates", "owner_id", nullable=True)
    op.drop_column("candidates", "sharing")
    op.drop_column("users", "default_sharing")
    op.drop_constraint(op.f("uq_users_google_id"), "users", type_="unique")
    op.drop_column("users", "google_id")
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.drop_table("sign_in_links")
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
        "failed_logins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_failed_logins")),
    )
    op.create_index(op.f("ix_failed_logins_email"), "failed_logins", ["email"])

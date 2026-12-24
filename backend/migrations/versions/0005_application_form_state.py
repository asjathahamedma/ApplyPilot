"""Persist generic application form progress and snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0005_application_form_state"
down_revision = "0004_normalized_job_dedupe"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "applications",
        sa.Column("form_state", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "applications",
        sa.Column("form_snapshots", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("applications", "form_snapshots")
    op.drop_column("applications", "form_state")

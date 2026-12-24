"""Enforce normalized cross-platform job deduplication."""

from alembic import op
import sqlalchemy as sa

revision = "0004_normalized_job_dedupe"
down_revision = "0003_search_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("dedupe_key", sa.String(length=1200), nullable=True))
    op.create_index("uq_jobs_normalized_dedupe", "jobs", ["dedupe_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_jobs_normalized_dedupe", table_name="jobs")
    op.drop_column("jobs", "dedupe_key")

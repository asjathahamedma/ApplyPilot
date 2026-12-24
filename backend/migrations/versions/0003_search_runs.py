"""Add persistent search run controls and progress."""

from alembic import op
import sqlalchemy as sa

revision = "0003_search_runs"
down_revision = "0002_pending_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "search_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "search_config_id",
            sa.Integer(),
            sa.ForeignKey("search_configs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("platforms", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("control", sa.String(length=20), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("found_count", sa.Integer(), nullable=False),
        sa.Column("queued_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_search_runs_search_config_id", "search_runs", ["search_config_id"])
    op.create_index("ix_search_runs_status", "search_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_search_runs_status", table_name="search_runs")
    op.drop_index("ix_search_runs_search_config_id", table_name="search_runs")
    op.drop_table("search_runs")

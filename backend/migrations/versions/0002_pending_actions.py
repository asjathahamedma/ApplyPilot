"""Expand pending actions for the human-in-the-loop workflow.

Revision ID: 0002_pending_actions
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_pending_actions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("pending_actions") as batch_op:
        batch_op.add_column(
            sa.Column(
                "job_id",
                sa.Integer(),
                nullable=True,
            )
        )
        batch_op.create_foreign_key(
            "fk_pending_actions_job_id_jobs", "jobs", ["job_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.add_column(sa.Column("screenshot", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("ai_suggestion", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="300")
        )
        batch_op.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_pending_actions_job_id", ["job_id"])


def downgrade() -> None:
    with op.batch_alter_table("pending_actions") as batch_op:
        batch_op.drop_index("ix_pending_actions_job_id")
        batch_op.drop_constraint("fk_pending_actions_job_id_jobs", type_="foreignkey")
        batch_op.drop_column("expires_at")
        batch_op.drop_column("timeout_seconds")
        batch_op.drop_column("ai_suggestion")
        batch_op.drop_column("screenshot")
        batch_op.drop_column("job_id")

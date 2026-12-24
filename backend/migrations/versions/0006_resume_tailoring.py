"""Persist per-job tailored resume outputs and review state."""

from alembic import op
import sqlalchemy as sa

revision = "0006_resume_tailoring"
down_revision = "0005_application_form_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("tailored_resumes") as batch:
        batch.add_column(
            sa.Column(
                "job_id",
                sa.Integer(),
                sa.ForeignKey(
                    "jobs.id",
                    ondelete="SET NULL",
                    name="fk_tailored_resumes_job_id_jobs",
                ),
                nullable=True,
            )
        )
        batch.add_column(
            sa.Column("diff_data", sa.JSON(), nullable=False, server_default="[]")
        )
        batch.add_column(
            sa.Column("status", sa.String(length=40), nullable=False, server_default="pending_review")
        )
        batch.add_column(
            sa.Column("validation_issues", sa.JSON(), nullable=False, server_default="[]")
        )
        batch.create_index("ix_tailored_resumes_job_id", ["job_id"])


def downgrade() -> None:
    with op.batch_alter_table("tailored_resumes") as batch:
        batch.drop_index("ix_tailored_resumes_job_id")
        batch.drop_column("validation_issues")
        batch.drop_column("status")
        batch.drop_column("diff_data")
        batch.drop_column("job_id")

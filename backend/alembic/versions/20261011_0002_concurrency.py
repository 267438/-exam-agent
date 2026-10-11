"""Immutable generation batches and model-call accounting identity."""
from alembic import op
import sqlalchemy as sa

revision = "20261011_0002"
down_revision = "20261011_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("llm_usage_event", sa.Column("call_id", sa.String(36), nullable=True))
    op.create_unique_constraint("uq_llm_usage_event_call_id", "llm_usage_event", ["call_id"])
    for table in ("ai_learning_generated_day", "custom_course", "custom_course_lesson"):
        op.add_column(table, sa.Column("generation_version", sa.Integer(), nullable=False, server_default="0"))
        op.add_column(table, sa.Column("execution_token", sa.String(36), nullable=True))


def downgrade():
    for table in ("custom_course_lesson", "custom_course", "ai_learning_generated_day"):
        op.drop_column(table, "execution_token")
        op.drop_column(table, "generation_version")
    op.drop_constraint("uq_llm_usage_event_call_id", "llm_usage_event", type_="unique")
    op.drop_column("llm_usage_event", "call_id")

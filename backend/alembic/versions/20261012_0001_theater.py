"""Practice theater runs and append-only events."""
from alembic import op
import sqlalchemy as sa

revision = "20261012_0001"
down_revision = "20261011_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "theater_run",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=50), nullable=False),
        sa.Column("case_slug", sa.String(length=80), nullable=False),
        sa.Column("case_version", sa.String(length=40), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("content_snapshot", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("current_scene", sa.String(length=40), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("parent_run_id", sa.String(length=36), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_theater_run_user_id"), "theater_run", ["user_id"], unique=False)
    op.create_index(
        "uq_theater_active_case",
        "theater_run",
        ["user_id", "case_slug"],
        unique=True,
        sqlite_where=sa.text("status = 'active'"),
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "theater_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=50), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("scene_id", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("client_request_id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "client_request_id", name="uq_theater_event_request"),
        sa.UniqueConstraint("run_id", "seq", name="uq_theater_event_seq"),
    )
    op.create_index(op.f("ix_theater_event_run_id"), "theater_event", ["run_id"], unique=False)
    op.create_index(op.f("ix_theater_event_user_id"), "theater_event", ["user_id"], unique=False)


def downgrade():
    op.drop_index(op.f("ix_theater_event_user_id"), table_name="theater_event")
    op.drop_index(op.f("ix_theater_event_run_id"), table_name="theater_event")
    op.drop_table("theater_event")
    op.drop_index("uq_theater_active_case", table_name="theater_run")
    op.drop_index(op.f("ix_theater_run_user_id"), table_name="theater_run")
    op.drop_table("theater_run")

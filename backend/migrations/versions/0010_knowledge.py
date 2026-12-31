"""手动向量化批次、父子块原文映射和清理队列。"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.create_table(
        "index_run",
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("job.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("paper_version.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("model_digest", sa.String(64), nullable=False),
        sa.Column("strategy", sa.String(32), nullable=False),
        sa.Column("written", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
    )
    op.create_table(
        "index_chunk",
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("index_run.job_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("parent", sa.Integer(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
    )
    op.create_table(
        "pending_index_removal",
        sa.Column("run_id", sa.Uuid(), primary_key=True),
        sa.Column("after", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("pending_index_removal")
    op.drop_table("index_chunk")
    op.drop_table("index_run")

"""按原件保存翻译任务和译文。"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "translation",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("job.id"), primary_key=True),
        sa.Column("parse_id", sa.Uuid(), sa.ForeignKey("parse_run.id"), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("first", sa.Integer, nullable=False),
        sa.Column("last", sa.Integer, nullable=False),
        sa.UniqueConstraint("parse_id", "first", "last"),
    )
    op.create_index("ix_translation_parse_id", "translation", ["parse_id"])
    op.create_table(
        "translated_segment",
        sa.Column(
            "parse_id", sa.Uuid(), sa.ForeignKey("parse_run.id"), primary_key=True
        ),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("part", sa.Integer, primary_key=True),
        sa.Column("text", sa.Text, nullable=False),
    )


def downgrade():
    raise RuntimeError("请先备份译文并确认回退范围")

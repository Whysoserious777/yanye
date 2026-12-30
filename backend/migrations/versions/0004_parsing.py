"""论文解析和授权。"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    def ref(name, target, primary=False):
        return sa.Column(
            name,
            sa.Uuid(),
            sa.ForeignKey(target + ".id"),
            nullable=False,
            primary_key=primary,
        )

    op.create_table(
        "parse_consent",
        ref("owner_id", "account", True),
        sa.Column("grant_id", sa.Uuid()),
    )
    op.create_table(
        "parse_run",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        ref("version_id", "paper_version"),
        sa.UniqueConstraint("version_id"),
        sa.Column("parser_version", sa.String(40), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("batch_id", sa.String(128)),
        sa.Column(
            "next_poll_at", sa.DateTime(timezone=True), nullable=False, index=True
        ),
        sa.Column("ticket", sa.Uuid()),
        sa.Column("polls", sa.Integer, nullable=False),
        sa.Column("error", sa.String(40)),
    )
    op.create_table(
        "parse_waiter",
        ref("job_id", "job", True),
        ref("parse_id", "parse_run"),
        sa.Column("grant_id", sa.Uuid()),
    )
    op.create_index("ix_parse_waiter_parse_id", "parse_waiter", ["parse_id"])
    op.create_table(
        "paragraph",
        ref("parse_id", "parse_run", True),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("page_no", sa.Integer),
        sa.Column("section_path", sa.Text),
        sa.Column("bbox", sa.JSON),
        sa.Column("text", sa.Text, nullable=False),
    )


def downgrade():
    raise RuntimeError("保留解析记录，降级需另行确认")

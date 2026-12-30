"""单篇总结、选段问答与原文证据。"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.create_table(
        "short_operation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("account.id"),
            nullable=False,
        ),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("paper_version.id"),
            nullable=False,
        ),
        sa.Column("parse_id", sa.Uuid(), sa.ForeignKey("parse_run.id")),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error_code", sa.String(40)),
        sa.Column("profile_id", sa.Uuid()),
        sa.Column("revision", sa.Integer()),
        sa.Column("grant_id", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_short_operation_owner_id", "short_operation", ["owner_id"])
    op.create_index(
        "ix_short_operation_version_id", "short_operation", ["version_id"]
    )
    op.create_index("ix_short_operation_parse_id", "short_operation", ["parse_id"])
    op.create_index(
        "ix_short_operation_active", "short_operation", ["version_id", "kind", "state"]
    )
    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("account.id"),
            nullable=False,
        ),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("paper_version.id"),
            nullable=False,
        ),
        sa.Column("parse_id", sa.Uuid(), sa.ForeignKey("parse_run.id")),
        sa.Column("paragraph_ordinal", sa.Integer()),
        sa.Column("page_no", sa.Integer()),
        sa.Column("bbox", sa.JSON()),
        sa.Column("section_path", sa.Text()),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer()),
        sa.Column("end_char", sa.Integer()),
        sa.Column("kind", sa.String(24), nullable=False),
    )
    op.create_index("ix_evidence_owner_id", "evidence", ["owner_id"])
    op.create_index("ix_evidence_version_id", "evidence", ["version_id"])
    op.create_index(
        "ix_evidence_version", "evidence", ["version_id", "paragraph_ordinal"]
    )


def downgrade():
    raise RuntimeError("请先备份总结与证据并确认回退范围")

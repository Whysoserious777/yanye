"""检索题录与模型用量，升级只新增列和表。"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    for name, dtype in [
        ("abstract", sa.Text),
        ("links", sa.JSON),
        ("open_pdf_url", sa.Text),
    ]:
        op.add_column("paper", sa.Column(name, dtype))

    def field(name, dtype):
        return sa.Column(name, dtype, nullable=False)

    def owned(table, *fields):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column(
                "owner_id", sa.Uuid(), sa.ForeignKey("account.id"), nullable=False
            ),
            field("created_at", sa.DateTime(timezone=True)),
            *fields,
        )
        op.create_index("ix_" + table + "_owner_id", table, ["owner_id"])

    owned(
        "model_profile",
        field("name", sa.String(80)),
        field("provider", sa.String(30)),
        field("model", sa.String(160)),
        field("base_url", sa.String(500)),
        field("revision", sa.Integer),
        field("tested", sa.Boolean),
        sa.UniqueConstraint("owner_id", "id"),
    )
    op.create_table(
        "model_settings",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("account.id"), primary_key=True),
        sa.Column("main_profile_id", sa.Uuid()),
        field("bindings", sa.JSON),
        field("fee_mode", sa.String(10)),
        field("threshold", sa.Integer),
        sa.ForeignKeyConstraint(
            ["owner_id", "main_profile_id"],
            ["model_profile.owner_id", "model_profile.id"],
        ),
    )
    owned(
        "model_call",
        field("model", sa.String(160)),
        field("operation", sa.String(20)),
        field("elapsed_ms", sa.Integer),
        field("status", sa.String(40)),
        sa.Column("tokens", sa.BigInteger),
    )
    owned(
        "cost_preview",
        field("digest", sa.String(64)),
        field("used", sa.Boolean),
        field("expires_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    raise RuntimeError("降级涉及移除数据，请先备份并确认人工迁移方案")

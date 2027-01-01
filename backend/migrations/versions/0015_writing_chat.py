"""文稿自定义方向和分文稿的写作讨论。"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.add_column(
        "manuscript",
        sa.Column("requirements", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "manuscript",
        sa.Column("custom_direction", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "writing_discussion",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("account.id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "manuscript_id",
            sa.Uuid(),
            sa.ForeignKey("manuscript.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("turns", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_column("manuscript", "requirements")
    op.drop_table("writing_discussion")
    op.drop_column("manuscript", "custom_direction")

"""为文稿增加已选成果快照和大纲。"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.add_column(
        "manuscript",
        sa.Column("research", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column("manuscript", sa.Column("outline", sa.JSON()))


def downgrade():
    op.drop_column("manuscript", "outline")
    op.drop_column("manuscript", "research")

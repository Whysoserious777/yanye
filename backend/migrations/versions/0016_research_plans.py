"""分别保存研究型和综述型写作方案。"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    op.add_column(
        "manuscript",
        sa.Column("research_plans", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade():
    op.drop_column("manuscript", "research_plans")

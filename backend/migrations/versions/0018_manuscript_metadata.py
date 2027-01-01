"""文稿独立保存题录和双语摘要。"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    for name in ("archived_refs", "front_matter"):
        op.add_column(
            "manuscript", sa.Column(name, sa.JSON, nullable=False, server_default="{}")
        )


def downgrade():
    for name in ("front_matter", "archived_refs"):
        op.drop_column("manuscript", name)

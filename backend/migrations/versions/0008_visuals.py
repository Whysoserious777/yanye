"""保留原件图表定位信息。"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.add_column("parse_run", sa.Column("visuals", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("parse_run", "visuals")

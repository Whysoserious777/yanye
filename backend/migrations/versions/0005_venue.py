"""为论文增加期刊或会议名称。"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column("paper", sa.Column("venue", sa.String(500), nullable=True))


def downgrade():
    raise RuntimeError("保留已填写的期刊与会议名称，请使用向前迁移")

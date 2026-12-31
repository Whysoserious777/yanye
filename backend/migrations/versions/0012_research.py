"""为课题研究任务保存输入、证据与逐步结果。"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.add_column("job", sa.Column("research", sa.JSON()))
    op.add_column("job", sa.Column("project_id", sa.Uuid()))
    op.create_index("ix_job_project", "job", ["owner_id", "project_id", "created_at"])


def downgrade():
    op.drop_index("ix_job_project", table_name="job")
    op.drop_column("job", "project_id")
    op.drop_column("job", "research")

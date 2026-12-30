"""持久记录已解除引用但尚未清理的磁盘文件。"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table(
        "pending_pdf_removal",
        sa.Column("storage_key", sa.String(160), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_pending_pdf_removal_retry_at", "pending_pdf_removal", ["retry_at"]
    )


def downgrade():
    raise RuntimeError("请先确认待清理原件已处理完毕")

"""新增课题材料版本与文稿。"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def common():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("account.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "project_id"], ["project.owner_id", "project.id"]
        ),
    )


def upgrade():
    op.create_table(
        "material",
        *common(),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Uuid()),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False),
        sa.Column("sent_approval_id", sa.Uuid()),
        sa.Column("approval_id", sa.Uuid()),
        sa.Column("batch", sa.String(128)),
        sa.ForeignKeyConstraint(
            ["owner_id", "file_id"], ["file_object.owner_id", "file_object.id"]
        ),
        sa.UniqueConstraint("group_id", "revision"),
    )
    op.create_index("ix_material_project", "material", ["project_id", "created_at"])
    op.create_index("ix_material_file", "material", ["file_id"])
    op.create_table(
        "manuscript",
        *common(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("citation_style", sa.String(16), nullable=False),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column("materials", sa.JSON(), nullable=False),
        sa.Column("papers", sa.JSON(), nullable=False),
        sa.Column("doc_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_manuscript_project", "manuscript", ["project_id", "created_at"])


def downgrade():
    op.drop_table("manuscript")
    op.drop_table("material")

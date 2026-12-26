"""初始化账号及个人库。"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # 首版账号、课题、文件及论文版本表结构迁移
    op.create_table(
        "account",
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("nickname", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("used_bytes", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("used_bytes >= 0", name="nonnegative_usage"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
    )
    op.create_table(
        "login_throttle",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "file_object",
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=160), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "digest"),
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index(
        op.f("ix_file_object_owner_id"), "file_object", ["owner_id"], unique=False
    )
    op.create_table(
        "paper",
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("authors", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("doi", sa.String(length=300), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "doi"),
        sa.UniqueConstraint("owner_id", "id"),
    )
    op.create_index(op.f("ix_paper_owner_id"), "paper", ["owner_id"], unique=False)
    op.create_table(
        "project",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "id"),
    )
    op.create_index(op.f("ix_project_owner_id"), "project", ["owner_id"], unique=False)
    op.create_table(
        "session",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_session_owner_id"), "session", ["owner_id"], unique=False)
    op.create_table(
        "paper_source",
        sa.Column("paper_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("source_id", sa.String(length=300), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id"],
            ["paper.owner_id", "paper.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "source", "source_id"),
    )
    op.create_index(
        op.f("ix_paper_source_owner_id"), "paper_source", ["owner_id"], unique=False
    )
    op.create_table(
        "paper_version",
        sa.Column("paper_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("file_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "file_id"],
            ["file_object.owner_id", "file_object.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id"],
            ["paper.owner_id", "paper.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "paper_id", "id"),
        sa.UniqueConstraint("paper_id", "file_id"),
        sa.UniqueConstraint("paper_id", "version_no"),
    )
    op.create_index(
        op.f("ix_paper_version_owner_id"), "paper_version", ["owner_id"], unique=False
    )
    op.create_table(
        "project_paper",
        sa.Column("paper_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("project_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id"],
            ["paper.owner_id", "paper.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "project_id"],
            ["project.owner_id", "project.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["account.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "paper_id"),
    )
    op.create_index(
        op.f("ix_project_paper_owner_id"), "project_paper", ["owner_id"], unique=False
    )
    op.create_table(
        "current_version",
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("paper_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("version_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id", "version_id"],
            ["paper_version.owner_id", "paper_version.paper_id", "paper_version.id"],
        ),
        sa.PrimaryKeyConstraint("paper_id"),
    )
    # 本次迁移结束


def downgrade():
    # 首版账号、课题、文件及论文版本表结构迁移
    op.drop_table("current_version")
    op.drop_index(op.f("ix_project_paper_owner_id"), table_name="project_paper")
    op.drop_table("project_paper")
    op.drop_index(op.f("ix_paper_version_owner_id"), table_name="paper_version")
    op.drop_table("paper_version")
    op.drop_index(op.f("ix_paper_source_owner_id"), table_name="paper_source")
    op.drop_table("paper_source")
    op.drop_index(op.f("ix_session_owner_id"), table_name="session")
    op.drop_table("session")
    op.drop_index(op.f("ix_project_owner_id"), table_name="project")
    op.drop_table("project")
    op.drop_index(op.f("ix_paper_owner_id"), table_name="paper")
    op.drop_table("paper")
    op.drop_index(op.f("ix_file_object_owner_id"), table_name="file_object")
    op.drop_table("file_object")
    op.drop_table("login_throttle")
    op.drop_table("account")
    # 本次迁移结束

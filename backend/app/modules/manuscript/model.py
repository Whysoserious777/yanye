"""写作与材料原件均由所属课题约束。"""

import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, owned_fk, uid


class Material(Owned, Base):
    __tablename__ = "material"
    project_id = col(uid(), nullable=False)
    group_id = col(uid(), nullable=False)
    revision = col(sa.Integer, nullable=False)
    file_id = col(uid())
    name = col(sa.String(255), nullable=False)
    kind = col(sa.String(16), nullable=False)
    content = col(sa.JSON, nullable=False)
    ready = col(sa.Boolean, nullable=False)
    sent_approval_id = col(uid())
    approval_id = col(uid())
    batch = col(sa.String(128))
    __table_args__ = (
        owned_fk("project_id", "project"),
        owned_fk("file_id", "file_object"),
        sa.UniqueConstraint("group_id", "revision"),
        sa.Index("ix_material_project", "project_id", "created_at"),
        sa.Index("ix_material_file", "file_id"),
    )


class Manuscript(Owned, Base):
    __tablename__ = "manuscript"
    project_id = col(uid(), nullable=False)
    title = col(sa.String(200), nullable=False)
    kind = col(sa.String(16), nullable=False)
    language = col(sa.String(2), nullable=False)
    citation_style = col(sa.String(16), nullable=False)
    lock_version = col(sa.Integer, nullable=False, default=1)
    materials = col(sa.JSON, nullable=False)
    papers = col(sa.JSON, nullable=False)
    research = col(sa.JSON, nullable=False, default=list, server_default="[]")
    requirements = col(sa.Text, nullable=False, default="", server_default="")
    research_plans = col(sa.JSON, nullable=False, default=dict, server_default="{}")
    custom_direction = col(sa.Text, nullable=False, default="", server_default="")
    archived_refs = col(sa.JSON, nullable=False, default=dict, server_default="{}")
    front_matter = col(sa.JSON, nullable=False, default=dict, server_default="{}")
    outline = col(sa.JSON)
    doc_json = col(sa.JSON, nullable=False, default=list)
    __table_args__ = (
        owned_fk("project_id", "project"),
        sa.Index("ix_manuscript_project", "project_id", "created_at"),
    )


class Discussion(Owned, Base):
    __tablename__ = "writing_discussion"
    manuscript_id = col(
        uid(), sa.ForeignKey("manuscript.id"), nullable=False, index=True
    )
    title = col(sa.String(100), nullable=False)
    turns = col(sa.JSON, nullable=False, default=list)
    revision = col(sa.Integer, nullable=False, default=1)


class Revision(Owned, Base):
    __tablename__ = "manuscript_revision"
    manuscript_id = col(
        uid(), sa.ForeignKey("manuscript.id"), nullable=False, index=True
    )
    version = col(sa.Integer, nullable=False)
    name = col(sa.String(100), nullable=False)
    kind = col(sa.String(20), nullable=False)
    content = col(sa.JSON, nullable=False)
    lease_until = col(sa.DateTime(timezone=True))

import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, now, owned_fk, timestamp, uid


class Paper(Owned, Base):
    __tablename__ = "paper"
    venue = col(sa.String(500))
    abstract = col(sa.Text)
    links = col(sa.JSON)
    open_pdf_url = col(sa.Text)
    title = col(sa.String(500), nullable=False)
    authors = col(sa.Text, nullable=False, default="")
    year = col(sa.Integer)
    doi = col(sa.String(300))
    updated_at = col(timestamp, nullable=False, default=now, onupdate=now)
    __table_args__ = (
        sa.UniqueConstraint("owner_id", "id"),
        sa.UniqueConstraint("owner_id", "doi"),
    )


class PaperSource(Owned, Base):
    __tablename__ = "paper_source"
    paper_id = col(uid(), nullable=False)
    source = col(sa.String(80), nullable=False)
    source_id = col(sa.String(300), nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        sa.UniqueConstraint("owner_id", "source", "source_id"),
    )


class PaperVersion(Owned, Base):
    __tablename__ = "paper_version"
    paper_id = col(uid(), nullable=False)
    file_id = col(uid(), nullable=False)
    filename = col(sa.String(255), nullable=False)
    version_no = col(sa.Integer, nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        owned_fk("file_id", "file_object"),
        sa.UniqueConstraint("paper_id", "version_no"),
        sa.UniqueConstraint("paper_id", "file_id"),
        sa.UniqueConstraint("owner_id", "paper_id", "id"),
    )


# 单独登记当前版本，用三列外键约束归属，同时避免两张表相互依赖。
class CurrentVersion(Base):
    __tablename__ = "current_version"
    owner_id = col(uid(), nullable=False)
    paper_id = col(uid(), primary_key=True)
    version_id = col(uid(), nullable=False)
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["owner_id", "paper_id", "version_id"],
            ["paper_version.owner_id", "paper_version.paper_id", "paper_version.id"],
        ),
    )

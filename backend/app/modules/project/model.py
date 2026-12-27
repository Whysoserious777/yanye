import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Owned, owned_fk, uid


class Project(Owned, Base):
    __tablename__ = "project"
    title = col(sa.String(200), nullable=False)
    goal = col(sa.Text, nullable=False, default="")
    __table_args__ = (sa.UniqueConstraint("owner_id", "id"),)


class ProjectPaper(Owned, Base):
    __tablename__ = "project_paper"
    paper_id = col(uid(), nullable=False)
    project_id = col(uid(), nullable=False)
    __table_args__ = (
        owned_fk("paper_id", "paper"),
        owned_fk("project_id", "project"),
        sa.UniqueConstraint("project_id", "paper_id"),
    )

import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, uid


class Translation(Base):
    __tablename__ = "translation"
    job_id = col(uid(), sa.ForeignKey("job.id"), primary_key=True)
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"), nullable=False, index=True)
    version_id = col(uid(), nullable=False)
    profile_id = col(uid(), nullable=False)
    revision = col(sa.Integer, nullable=False)
    first = col(sa.Integer, nullable=False)
    last = col(sa.Integer, nullable=False)
    __table_args__ = (sa.UniqueConstraint("parse_id", "first", "last"),)


class Segment(Base):
    __tablename__ = "translated_segment"
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"), primary_key=True)
    ordinal = col(sa.Integer, primary_key=True)
    part = col(sa.Integer, primary_key=True)
    text = col(sa.Text, nullable=False)

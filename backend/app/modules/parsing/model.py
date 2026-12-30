import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, Record, now, timestamp, uid


class Consent(Base):
    __tablename__ = "parse_consent"
    owner_id = col(uid(), sa.ForeignKey("account.id"), primary_key=True)
    grant_id = col(uid())


class Run(Record, Base):
    __tablename__ = "parse_run"
    version_id = col(
        uid(), sa.ForeignKey("paper_version.id"), unique=True, nullable=False
    )
    parser_version = col(sa.String(40), nullable=False, default="mineru-v4-vlm")
    state = col(sa.String(24), nullable=False, default="queued")
    visuals = col(sa.JSON)
    batch_id = col(sa.String(128))
    next_poll_at = col(timestamp, nullable=False, default=now, index=True)
    ticket = col(uid())
    polls = col(sa.Integer, nullable=False, default=0)
    error = col(sa.String(40))


class Waiter(Base):
    __tablename__ = "parse_waiter"
    job_id = col(uid(), sa.ForeignKey("job.id"), primary_key=True)
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"), nullable=False, index=True)
    grant_id = col(uid())


class Paragraph(Base):
    __tablename__ = "paragraph"
    parse_id = col(uid(), sa.ForeignKey("parse_run.id"), primary_key=True)
    ordinal = col(sa.Integer, primary_key=True)
    page_no = col(sa.Integer)
    section_path = col(sa.Text)
    bbox = col(sa.JSON)
    text = col(sa.Text, nullable=False)

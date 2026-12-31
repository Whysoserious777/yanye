import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col
from sqlalchemy.orm import relationship

from app.infrastructure.database.base import Base, Owned, Record, now, timestamp, uid
from app.modules.translation.model import Translation


class Job(Owned, Base):
    __tablename__ = "job"
    __table_args__ = (
        sa.UniqueConstraint("owner_id", "idempotency_key"),
        sa.Index("ix_job_pick", "state", "next_run_at", "created_at"),
        sa.Index("ix_job_unread", "owner_id", "unread", "created_at"),
    )
    translation = relationship(Translation, uselist=False, viewonly=True)
    kind = col(sa.String(24), nullable=False)
    research = col(sa.JSON)
    project_id = col(uid())
    scenario = col(sa.String(24), nullable=False)
    idempotency_key = col(sa.String(100), nullable=False)
    payload_digest = col(sa.String(64), nullable=False)
    state = col(sa.String(24), nullable=False, default="queued")
    attempt = col(sa.Integer, nullable=False, default=0)
    completed = col(sa.Integer, nullable=False, default=0)
    next_run_at = col(timestamp, nullable=False, default=now)
    lease_until = col(timestamp)
    unread = col(sa.Boolean, nullable=False, default=False)
    error_code = col(sa.String(40))
    wait_reason = col(sa.String(40))
    cancel_reason = col(sa.String(40))


class Step(Record, Base):
    __tablename__ = "job_step"
    __table_args__ = (sa.UniqueConstraint("job_id", "step_key"),)
    job_id = col(uid(), sa.ForeignKey("job.id"), nullable=False)
    step_key = col(sa.Integer, nullable=False)
    state = col(sa.String(24), nullable=False)
    output_ref = col(sa.String(100))
    error_code = col(sa.String(40))

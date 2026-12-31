from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.orm import mapped_column as col

from app.infrastructure.database.base import Base, now, timestamp, uid


class IndexRun(Base):
    __tablename__ = "index_run"
    job_id = col(uid(), sa.ForeignKey("job.id", ondelete="CASCADE"), primary_key=True)
    version_id = col(
        uid(), sa.ForeignKey("paper_version.id"), nullable=False, index=True
    )
    model_digest = col(sa.String(64), nullable=False)
    strategy = col(sa.String(32), nullable=False)
    written = col(sa.Integer, nullable=False, default=0)
    total = col(sa.Integer, nullable=False, default=0)


class Chunk(Base):
    __tablename__ = "index_chunk"
    run_id = col(
        uid(), sa.ForeignKey("index_run.job_id", ondelete="CASCADE"), primary_key=True
    )
    seq = col(sa.Integer, primary_key=True)
    parent = col(sa.Integer, nullable=False)
    ordinal = col(sa.Integer, nullable=False)
    start_char = col(sa.Integer, nullable=False)
    end_char = col(sa.Integer, nullable=False)


class PendingRemoval(Base):
    __tablename__ = "pending_index_removal"
    run_id = col(uid(), primary_key=True)
    after = col(timestamp, nullable=False, default=now)


def schedule_removal(db, jid, in_flight=False):
    # 给已经发出的写入请求留出完成时间，避免清理后又收到迟到的向量。
    if not db.get(PendingRemoval, jid):
        delay = timedelta(minutes=2) if in_flight else timedelta()
        db.add(PendingRemoval(run_id=jid, after=now() + delay))
